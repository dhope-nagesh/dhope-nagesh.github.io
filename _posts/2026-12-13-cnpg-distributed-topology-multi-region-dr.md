---
layout: post
title: "CloudNativePG Distributed Topology: Multi-Region DR, Controlled Switchover, and Unplanned Failover"
date: 2026-12-13
tags: [Kubernetes, PostgreSQL]
read_time: 12
og_image: /assets/images/cnpg-distributed-topology/og-cover.jpg
excerpt: "A hands-on guide to multi-region disaster recovery in CloudNativePG using Distributed Topology — covering mTLS streaming replication, zero-data-loss switchovers with demotionToken, unplanned failover, and a full local lab in kind."
---

High availability inside a single Kubernetes cluster is largely a solved problem in [CloudNativePG (CNPG)](https://cloudnative-pg.io). When a primary pod fails, the operator uses Kubernetes Leases and quorum checks to automatically promote a healthy standby within seconds.

Cross-region Disaster Recovery (DR) is a very different beast. In a multi-region setup, an automated failover triggered by a transient cross-region network partition is dangerous — it can easily create a split-brain scenario where two primaries accept diverging writes at the same time. For that reason, CNPG intentionally keeps **cross-cluster promotion operator-initiated**.

In CNPG, a **Replica Cluster** is an independent Kubernetes `Cluster` resource — typically deployed in a secondary region, availability zone, or separate Kubernetes cluster — kept in continuous physical recovery from a primary cluster via streaming replication and/or a WAL archive.

In this guide, we'll examine how CNPG's **Distributed Topology** works under the hood, walk through a complete local lab in `kind` with mTLS streaming replication, and run through production-style runbooks for both planned switchovers and unplanned failovers.

## Replica Cluster Topologies

Depending on your Disaster Recovery (DR) requirements, CNPG supports two replica cluster patterns:

| Feature | Distributed Topology (`primary` + `source` + `self`) | Standalone Replica Cluster (`enabled: true` + `source`) |
| :--- | :--- | :--- |
| **Primary Use Case** | Multi-region DR with planned role reversals | Read-only offloading or one-way migrations |
| **Controlled Switchover** | **Supported** (zero data loss via `demotionToken`) | **Not supported** (promotion is one-way) |
| **Unplanned Failover** | **Supported** (promotes replica; old primary must be re-cloned) | **Supported** (promotes replica; old primary must be re-cloned) |

In a **Distributed Topology**, both clusters reference each other symmetrically under `.spec.externalClusters` and declare which cluster currently holds the primary role via `.spec.replica`. Because both clusters already know how to connect to each other, reversing roles during planned maintenance or DR drills doesn't require tearing down and rebuilding the former primary.

![CNPG Distributed Topology Architecture](/assets/images/cnpg-distributed-topology/distributed-topology-architecture.svg)

## How Switchover vs. Failover Works Under the Hood

Understanding what PostgreSQL and CNPG do during a role change is critical before running these commands in production.

![Controlled Switchover vs. Unplanned Failover](/assets/images/cnpg-distributed-topology/switchover-vs-failover.svg)

### Controlled Switchover (Planned, RPO = 0)

A controlled switchover achieves **zero data loss (RPO = 0)** by coordinating a clean handoff between the two clusters:

1. **Demote the Current Primary:** You update `.spec.replica.primary` on the active primary to point to the replica cluster. CNPG gracefully shuts down PostgreSQL, flushes all remaining WAL records, and writes a cryptographic **`demotionToken`** to `.status.demotionToken` encoding the exact final timeline and WAL LSN.
2. **Promote the Replica:** You pass that token into `.spec.replica.promotionToken` on the replica cluster while updating `.spec.replica.primary` to itself. The replica verifies it has replayed up to that exact LSN before promoting to read-write.
3. **Automatic Re-sync:** Because the old primary shut down cleanly and shares a common timeline history, it automatically switches into continuous recovery and streams from the new primary without needing a rebuild.

### Unplanned Failover (Disaster Recovery)

When the primary region goes dark abruptly, there is no graceful shutdown and no `demotionToken`:

1. **Fence the Old Primary:** Ensure the failed primary cannot accept writes (via network isolation, DNS removal, or cluster deletion) to avoid split-brain corruption.
2. **Force-Promote the Replica:** Update `.spec.replica.primary` on the replica to itself **without** a `promotionToken`. CNPG immediately stops waiting for new WALs, replays whatever WALs it already possesses, promotes to read-write, and increments the PostgreSQL timeline.
3. **Rebuild the Old Primary:** Because the old primary crashed without a clean shutdown, its timeline has diverged. Once recovered, it must be deleted and re-bootstrapped from the new primary via `pg_basebackup` or object store recovery.

## Hands-On Lab: Testing Distributed Topology in `kind`

You don't need two cloud regions to practice these workflows. You can test the entire lifecycle — bootstrap, mTLS streaming replication, zero-downtime switchover, switchback, and unplanned failover — on a single local `kind` cluster by separating the two CNPG clusters into `eu` and `us` namespaces.

> **Note: Why deploy both clusters in different namespaces of a single Kubernetes cluster instead of two separate Kubernetes sites?**
>
> In production, `cluster-eu` and `cluster-us` would live in completely separate Kubernetes clusters across different regions or data centers (each running its own CNPG operator). However, setting up two separate Kubernetes clusters locally introduces cross-cluster networking overhead — such as LoadBalancers, TLS passthrough gateways, Cilium ClusterMesh, or VPC peering — before you can even test PostgreSQL replication.
>
> Using two namespaces (`eu` and `us`) inside a single `kind` cluster lets us rely on built-in Kubernetes DNS (`*.svc.cluster.local`) for cross-cluster routing while keeping everything about CNPG's Distributed Topology identical: `cluster-eu` and `cluster-us` remain completely independent `Cluster` resources with separate pods, PVCs, Secrets, and mTLS replication streams. When moving to separate Kubernetes clusters in production, the only difference is replacing the `.svc.cluster.local` hosts in `.spec.externalClusters` with externally routable endpoints (e.g., cross-region LoadBalancers or service mesh endpoints) and targeting the respective `kubectl` context for each site.

### Step 1: Spin Up `kind` and Install CNPG

Create a local `kind` cluster, install the CloudNativePG operator (v1.25.0), and create namespaces representing the two regions:

```bash
# Create the local Kubernetes cluster
kind create cluster --name cnpg-dr

# Install the CloudNativePG operator
kubectl apply --server-side -f \
  https://raw.githubusercontent.com/cloudnative-pg/cloudnative-pg/release-1.25/releases/cnpg-1.25.0.yaml

# Create namespaces representing two regions
kubectl create namespace eu
kubectl create namespace us
```

### Step 2: Configure Shared mTLS Certificates

For both clusters to authenticate as `streaming_replica` with `sslmode: verify-full`, they need a shared Certificate Authority (CA) and PKCS#1 (`-----BEGIN RSA PRIVATE KEY-----`) formatted private keys.

> **Tip:** OpenSSL 3.x defaults to PKCS#8 (`-----BEGIN PRIVATE KEY-----`), which causes CNPG's certificate generator to fail with `invalid private key PEM block type`. Always pass `-traditional` when generating RSA keys for CNPG.

Generate the CA and client certificates, then create the secrets in both `eu` and `us` namespaces:

```bash
# 1. Generate a PKCS#1 CA key and self-signed CA certificate
openssl genrsa -traditional -out ca-rsa.key 2048
openssl req -new -x509 -days 365 -key ca-rsa.key -out ca.crt -subj "/CN=cnpg-dr-ca"

# 2. Generate a PKCS#1 client key and certificate for CN=streaming_replica
openssl genrsa -traditional -out client-rsa.key 2048
openssl req -new -key client-rsa.key -out client.csr -subj "/CN=streaming_replica"
openssl x509 -req -in client.csr -CA ca.crt -CAkey ca-rsa.key -CAcreateserial -out client.crt -days 365

# 3. Create the secrets in both namespaces
for ns in eu us; do
  kubectl create secret generic common-ca-secret \
    --from-file=ca.crt=ca.crt \
    --from-file=ca.key=ca-rsa.key \
    -n $ns

  kubectl create secret tls replication-tls-secret \
    --cert=client.crt \
    --key=client-rsa.key \
    -n $ns
done
```

### Step 3: Deploy the Primary Cluster (`cluster-eu`)

Save the following manifest as `cluster-eu.yaml`. Both `.spec.replica.self` and `.spec.replica.primary` are set to `cluster-eu`, while `.spec.externalClusters` defines the connection details for both `cluster-eu` and `cluster-us`:

```yaml
apiVersion: postgresql.cnpg.io/v1
kind: Cluster
metadata:
  name: cluster-eu
  namespace: eu
spec:
  instances: 2
  storage:
    size: 2Gi

  certificates:
    serverCASecret: common-ca-secret
    clientCASecret: common-ca-secret
    replicationTLSSecret: replication-tls-secret

  replica:
    self: cluster-eu
    primary: cluster-eu
    source: cluster-us

  externalClusters:
    - name: cluster-eu
      connectionParameters:
        host: cluster-eu-rw.eu.svc.cluster.local
        user: streaming_replica
        sslmode: verify-full
      sslCert:
        name: replication-tls-secret
        key: tls.crt
      sslKey:
        name: replication-tls-secret
        key: tls.key
      sslRootCert:
        name: common-ca-secret
        key: ca.crt

    - name: cluster-us
      connectionParameters:
        host: cluster-us-rw.us.svc.cluster.local
        user: streaming_replica
        sslmode: verify-full
      sslCert:
        name: replication-tls-secret
        key: tls.crt
      sslKey:
        name: replication-tls-secret
        key: tls.key
      sslRootCert:
        name: common-ca-secret
        key: ca.crt
```

Apply the manifest and wait for `cluster-eu` to become healthy:

```bash
kubectl apply -f cluster-eu.yaml
kubectl get cluster -n eu -w
```

### Step 4: Deploy the Replica Cluster (`cluster-us`)

Save the following manifest as `cluster-us.yaml`. Notice that `.spec.bootstrap.pg_basebackup.source` clones `cluster-eu`, and `.spec.replica.primary` points to `cluster-eu`:

```yaml
apiVersion: postgresql.cnpg.io/v1
kind: Cluster
metadata:
  name: cluster-us
  namespace: us
spec:
  instances: 2
  storage:
    size: 2Gi

  certificates:
    serverCASecret: common-ca-secret
    clientCASecret: common-ca-secret
    replicationTLSSecret: replication-tls-secret

  bootstrap:
    pg_basebackup:
      source: cluster-eu

  replica:
    self: cluster-us
    primary: cluster-eu
    source: cluster-eu

  externalClusters:
    - name: cluster-eu
      connectionParameters:
        host: cluster-eu-rw.eu.svc.cluster.local
        user: streaming_replica
        sslmode: verify-full
      sslCert:
        name: replication-tls-secret
        key: tls.crt
      sslKey:
        name: replication-tls-secret
        key: tls.key
      sslRootCert:
        name: common-ca-secret
        key: ca.crt

    - name: cluster-us
      connectionParameters:
        host: cluster-us-rw.us.svc.cluster.local
        user: streaming_replica
        sslmode: verify-full
      sslCert:
        name: replication-tls-secret
        key: tls.crt
      sslKey:
        name: replication-tls-secret
        key: tls.key
      sslRootCert:
        name: common-ca-secret
        key: ca.crt
```

Apply `cluster-us.yaml` and verify cross-namespace streaming replication:

```bash
kubectl apply -f cluster-us.yaml

# Wait until cluster-us reaches "Cluster in continuous recovery"
kubectl get cluster -n us -w

# Insert a test row in EU and verify it in US
kubectl exec -it cluster-eu-1 -n eu -- psql -U postgres -c \
  "CREATE TABLE dr_test (id serial PRIMARY KEY, site text); INSERT INTO dr_test (site) VALUES ('written-in-eu');"

kubectl exec -it cluster-us-1 -n us -- psql -U postgres -c \
  "SELECT * FROM dr_test;"
```

Once `SELECT * FROM dr_test;` returns `'written-in-eu'` on `cluster-us-1`, your distributed topology is up and replicating over mTLS.

## Runbook A: Controlled Switchover & Switchback

With both clusters healthy, you can test a planned role reversal — for example, migrating traffic out of `eu` during regional maintenance and returning later.

### Switchover (`cluster-eu` → `cluster-us`)

Demote `cluster-eu`, extract its `.status.demotionToken`, and promote `cluster-us`:

```bash
# 1. Demote cluster-eu
kubectl patch cluster cluster-eu -n eu --type=merge \
  -p '{"spec":{"replica":{"primary":"cluster-us","source":"cluster-us"}}}'

# 2. Extract the demotionToken once cluster-eu finishes shutting down
TOKEN=$(kubectl get cluster cluster-eu -n eu -o jsonpath='{.status.demotionToken}')
echo "Demotion Token: $TOKEN"

# 3. Promote cluster-us using the token
kubectl patch cluster cluster-us -n us --type=merge \
  -p "{\"spec\":{\"replica\":{\"primary\":\"cluster-us\",\"promotionToken\":\"$TOKEN\"}}}"

# 4. Verify reverse replication
kubectl exec -it cluster-us-1 -n us -- psql -U postgres -c \
  "INSERT INTO dr_test (site) VALUES ('written-in-us-after-switchover');"

kubectl exec -it cluster-eu-1 -n eu -- psql -U postgres -c \
  "SELECT * FROM dr_test;"
```

Notice step 4: `cluster-eu` automatically reconfigured itself as a replica of `cluster-us` and replicated the new row without a `pg_basebackup` rebuild.

### Switchback (`cluster-us` → `cluster-eu`)

There is one subtle detail when switching back: `cluster-us` still has the old `promotionToken` in its `.spec.replica`. When demoting `cluster-us`, explicitly clear its previous `promotionToken` (`"promotionToken": null`) so CNPG generates a fresh `demotionToken`:

```bash
# 1. Demote cluster-us and clear its old promotionToken
kubectl patch cluster cluster-us -n us --type=merge \
  -p '{"spec":{"replica":{"primary":"cluster-eu","source":"cluster-eu","promotionToken":null}}}'

# 2. Retrieve the new demotionToken
TOKEN=$(kubectl get cluster cluster-us -n us -o jsonpath='{.status.demotionToken}')

# 3. Promote cluster-eu
kubectl patch cluster cluster-eu -n eu --type=merge \
  -p "{\"spec\":{\"replica\":{\"primary\":\"cluster-eu\",\"promotionToken\":\"$TOKEN\"}}}"
```

## Runbook B: Unplanned Failover & Primary Rebuild

When `cluster-eu` suffers an abrupt outage, no `demotionToken` exists. After fencing the failed primary, promote `cluster-us` without a token to increment the PostgreSQL timeline, then rebuild `cluster-eu`:

```bash
# 1. Simulate an unplanned outage (fence/delete cluster-eu without demoting)
kubectl delete cluster cluster-eu -n eu

# 2. Force-promote cluster-us without a promotionToken
kubectl patch cluster cluster-us -n us --type=merge \
  -p '{"spec":{"replica":{"primary":"cluster-us","promotionToken":null}}}'

# 3. Commit new writes on cluster-us (now on Timeline 2)
kubectl exec -it cluster-us-1 -n us -- psql -U postgres -c \
  "INSERT INTO dr_test (site) VALUES ('written-in-us-after-unplanned-failover');"

# 4. Clean up old PVCs and re-bootstrap cluster-eu from cluster-us
kubectl delete pvc -l cnpg.io/cluster=cluster-eu -n eu --ignore-not-found

cat <<EOF | kubectl apply -f -
apiVersion: postgresql.cnpg.io/v1
kind: Cluster
metadata:
  name: cluster-eu
  namespace: eu
spec:
  instances: 2
  storage:
    size: 2Gi
  certificates:
    serverCASecret: common-ca-secret
    clientCASecret: common-ca-secret
    replicationTLSSecret: replication-tls-secret
  bootstrap:
    pg_basebackup:
      source: cluster-us
  replica:
    self: cluster-eu
    primary: cluster-us
    source: cluster-us
  externalClusters:
    - name: cluster-eu
      connectionParameters:
        host: cluster-eu-rw.eu.svc.cluster.local
        user: streaming_replica
        sslmode: verify-full
      sslCert:
        name: replication-tls-secret
        key: tls.crt
      sslKey:
        name: replication-tls-secret
        key: tls.key
      sslRootCert:
        name: common-ca-secret
        key: ca.crt
    - name: cluster-us
      connectionParameters:
        host: cluster-us-rw.us.svc.cluster.local
        user: streaming_replica
        sslmode: verify-full
      sslCert:
        name: replication-tls-secret
        key: tls.crt
      sslKey:
        name: replication-tls-secret
        key: tls.key
      sslRootCert:
        name: common-ca-secret
        key: ca.crt
EOF

# 5. Confirm cluster-eu catches up on the new timeline
kubectl exec -it cluster-eu-1 -n eu -- psql -U postgres -c "SELECT * FROM dr_test;"
```

## Key Takeaways for Production

When taking CNPG Distributed Topology from a `kind` lab into real multi-region production clusters, keep three guardrails in place:

- **Always verify PEM key headers:** Ensure CA and replication TLS secrets use traditional PKCS#1 (`-----BEGIN RSA PRIVATE KEY-----`) or EC (`-----BEGIN EC PRIVATE KEY-----`) headers, or let CNPG generate the CA secret natively.
- **Add Object Store WAL Archiving:** In production multi-region deployments, configure `barmanObjectStore` inside `.spec.externalClusters` alongside streaming replication so replicas can catch up from S3/GCS if transient network drops exceed `wal_keep_size`.
- **Never promote without fencing:** Always isolate or fence the old primary's DNS/LoadBalancer endpoint before running an unplanned promotion without a `promotionToken`.
