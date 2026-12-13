---
layout: post
title: "Building Custom Kubernetes Operators with Kubebuilder"
date: 2026-02-15
tags: [Kubernetes, Go]
read_time: 8
excerpt: "A practical guide to building production-ready Kubernetes Operators using Kubebuilder, covering CRD design, reconciliation loops, and testing strategies."
---

Kubernetes Operators encode day-2 operational knowledge (provisioning, failovers, upgrades) into a controller running inside the cluster. Here is a practical walkthrough of building one with [Kubebuilder](https://kubebuilder.io), based on patterns I used while working on Postgres operators at EnterpriseDB.

## When Does an Operator Make Sense?

Helm charts work well for stateless apps, but stateful systems like databases or message queues need runtime lifecycle management:

- **Provisioning:** Turning a single high-level Custom Resource into StatefulSets, Services, Secrets, and PVCs.
- **Scaling:** Adding or removing replicas safely while respecting application state and quorum.
- **Backup and recovery:** Running scheduled backups and automating restores or point-in-time recovery.
- **Rolling upgrades:** Updating instances one at a time after running application-level health checks.

## Getting Started with Kubebuilder

First, scaffold a new project:

```bash
kubebuilder init --domain example.com --repo github.com/example/my-operator
kubebuilder create api --group app --version v1 --kind Database
```

This gives you a well-structured project with:
- `api/v1/` — Your Custom Resource Definition (CRD) types
- `controllers/` — Reconciliation logic
- `config/` — Kustomize manifests for deployment

## Designing Your CRD

The CRD spec is the user-facing API. Keep it simple and declarative:

```go
type DatabaseSpec struct {
    // Engine is the database engine (e.g., "postgres", "mysql")
    Engine string `json:"engine"`

    // Version is the database engine version
    Version string `json:"version"`

    // Replicas is the number of database instances
    // +kubebuilder:validation:Minimum=1
    // +kubebuilder:validation:Maximum=5
    Replicas int32 `json:"replicas"`

    // Storage defines the persistent volume configuration
    Storage StorageSpec `json:"storage"`
}

type DatabaseStatus struct {
    // Phase represents the current lifecycle phase
    Phase DatabasePhase `json:"phase,omitempty"`

    // ReadyReplicas is the count of ready instances
    ReadyReplicas int32 `json:"readyReplicas,omitempty"`

    // Conditions represent the latest observations
    Conditions []metav1.Condition `json:"conditions,omitempty"`
}
```

Use kubebuilder markers for validation, defaulting, and printer columns. This generates the OpenAPI schema automatically.

## The Reconciliation Loop

The heart of any operator is the `Reconcile` function. It follows a **level-triggered** approach — you always reconcile to the desired state, regardless of what event triggered the reconciliation:

```go
func (r *DatabaseReconciler) Reconcile(ctx context.Context, req ctrl.Request) (ctrl.Result, error) {
    log := log.FromContext(ctx)

    // 1. Fetch the custom resource
    var db appv1.Database
    if err := r.Get(ctx, req.NamespacedName, &db); err != nil {
        return ctrl.Result{}, client.IgnoreNotFound(err)
    }

    // 2. Ensure dependent resources exist
    if err := r.ensureStatefulSet(ctx, &db); err != nil {
        return ctrl.Result{}, err
    }

    if err := r.ensureService(ctx, &db); err != nil {
        return ctrl.Result{}, err
    }

    // 3. Update status
    if err := r.updateStatus(ctx, &db); err != nil {
        return ctrl.Result{}, err
    }

    return ctrl.Result{}, nil
}
```

Three things matter most in `Reconcile`:

- Make every step **idempotent**, because reconcile can run twice back-to-back or get interrupted halfway.
- Set owner references with `controllerutil.SetControllerReference` so Kubernetes garbage-collects child resources automatically when the parent CR is deleted.
- Keep `.status` updated via the status subresource so callers and `kubectl get` reflect reality rather than what the spec requested.

## Testing Strategies

Kubebuilder integrates with [envtest](https://pkg.go.dev/sigs.k8s.io/controller-runtime/pkg/envtest), which spins up a real API server and etcd for integration tests:

```go
func TestDatabaseReconciler(t *testing.T) {
    ctx := context.Background()

    // Create a Database resource
    db := &appv1.Database{
        ObjectMeta: metav1.ObjectMeta{
            Name:      "test-db",
            Namespace: "default",
        },
        Spec: appv1.DatabaseSpec{
            Engine:   "postgres",
            Version:  "16",
            Replicas: 2,
        },
    }
    Expect(k8sClient.Create(ctx, db)).To(Succeed())

    // Verify the StatefulSet was created
    Eventually(func() bool {
        var sts appsv1.StatefulSet
        err := k8sClient.Get(ctx, types.NamespacedName{
            Name:      "test-db",
            Namespace: "default",
        }, &sts)
        return err == nil
    }, timeout, interval).Should(BeTrue())
}
```

## Production Considerations

A few things that only show up once an operator hits real clusters:

1. **Use finalizers** when you manage external resources (cloud load balancers, DNS records, object-storage buckets) that Kubernetes garbage collection won't clean up.
2. **Configure rate limiting and concurrency** so a node outage doesn't cause a thundering herd of reconciles across hundreds of CRs.
3. **Emit Kubernetes events** (`r.Recorder.Event`) on key state transitions so operators can debug issues with `kubectl describe`.
4. **Enable leader election** if you run more than one operator replica.
5. **Export Prometheus metrics** for reconcile latency, error counts, and work-queue depth (controller-runtime gives you most of these out of the box).

Kubebuilder handles the scaffolding, but the real work is getting ownership, finalizers, and error requeuing right. Start with a narrow CR spec, cover the reconcile loop with `envtest`, and check out [CloudNativePG](https://cloudnative-pg.io) if you want a solid reference for how a production database operator structures its controllers.
