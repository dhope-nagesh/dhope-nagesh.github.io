---
layout: post
title: "TLS and mTLS Explained: How They Work and When to Use Each"
date: 2026-12-23 00:21:00 +0530
tags: [Security, TLS, Microservices, Go]
read_time: 11
excerpt: "How one-way TLS and mutual TLS (mTLS) work at the handshake level, where each fits in production systems, and practical Go and OpenSSL examples."
---

A common misconception about TLS is that "mutual TLS" encrypts traffic in both directions while standard TLS only encrypts one way. That isn't true. Both standard TLS and mTLS establish the exact same bidirectional encrypted tunnel.

The difference is **who proves their identity** during the handshake before any application bytes move across the wire.

## How Standard TLS Works

Transport Layer Security (TLS) gives a client three guarantees when connecting to a server:

1. **Confidentiality:** Traffic is encrypted with symmetric session keys negotiated during the handshake.
2. **Integrity:** Tampered packets fail authentication checks and are dropped.
3. **Server authentication:** The server proves it controls the private key matching a certificate signed by a Certificate Authority (CA) the client trusts.

Notice what is missing from that list: **client identity**. In standard one-way TLS, the server never asks the client for a certificate.

![Standard TLS 1.3 Handshake Flow](/assets/images/tls-vs-mtls/tls-handshake-flow.svg)

In a TLS 1.3 handshake, authentication happens in one round trip:

1. **ClientHello:** The client sends its supported TLS versions, cipher suites, and an ephemeral key share.
2. **ServerHello + Certificate + CertificateVerify + Finished:** The server picks the cipher suite, computes its key share, sends its certificate chain, and signs a transcript of the handshake using its private key (`CertificateVerify`).
3. **Client verification:** The client checks that the server's certificate chains back to a trusted CA in its OS or container trust store, hasn't expired, and lists the requested hostname in its Subject Alternative Name (`SAN`) extension.
4. **Finished:** The client sends its own `Finished` message, and encrypted application data begins flowing.

Because the client stays anonymous at the TLS layer, any user or service authentication (cookies, OAuth tokens, JWTs, API keys) has to happen inside HTTP or gRPC headers *after* the tunnel is open.

## How Mutual TLS (mTLS) Works

Mutual TLS (mTLS) runs the exact same TLS handshake with one extra requirement: **the server demands a certificate from the client too.**

![Mutual TLS (mTLS) Handshake Flow](/assets/images/tls-vs-mtls/mtls-handshake-flow.svg)

During step 2, the server includes a `CertificateRequest` message. Before the tunnel opens:

- The client responds with its own X.509 certificate and a `CertificateVerify` signature proving it holds the matching private key.
- The server validates that the client certificate was issued by a trusted **Client CA** (usually a private internal CA rather than a public browser CA), is within its validity window, and optionally matches an expected identity in its `CN` or `SAN` fields.
- If the client sends no certificate, presents an expired one, or fails the signature check, the server aborts the connection during the TLS handshake before your HTTP router, gRPC interceptor, or database auth layer ever sees a byte.

That is why mTLS is harder to spoof than a bearer token alone. A leaked JWT can be replayed from anywhere until it expires; a client certificate is useless unless the attacker also steals the corresponding private key.

## TLS vs. mTLS Side by Side

| Aspect | Standard TLS | Mutual TLS (mTLS) |
|---|---|---|
| **Who authenticates** | Server only | Both client and server |
| **Encryption** | Bidirectional (symmetric session keys) | Bidirectional (same TLS 1.2 / 1.3 ciphers) |
| **Trust anchor** | Public root CAs (Mozilla/OS bundle, Let's Encrypt) | Private internal CA (cert-manager, Vault, SPIFFE) |
| **Client identity** | Application layer (JWT, cookie, API key) | Transport layer (X.509 `SAN` / `CN`) |
| **Best suited for** | Public websites, mobile APIs, external webhooks | Service-to-service RPCs, DB replication, zero-trust meshes |
| **Operational overhead** | Low (server cert only, automated via ACME) | Higher (must issue, distribute, and rotate client certs) |

![Where TLS and mTLS Fit in a Production Architecture](/assets/images/tls-vs-mtls/tls-vs-mtls-architecture.svg)

In most production architectures, you use **both**:

- **At the public edge:** Browsers and mobile apps don't carry client certificates, and distributing private certs to millions of end users is impractical. Use one-way TLS with a public CA on your load balancer or Ingress, and authenticate callers with OAuth or API keys.
- **Inside the cluster or across data centers:** The number of callers is bounded and under your control (microservices, workers, database replicas). Terminating edge TLS at the gateway and switching to mTLS internally ensures a compromised pod on the same network cannot talk to internal gRPC services or databases without a valid workload certificate.

For example, in [CloudNativePG Distributed Topology](/blog/cnpg-distributed-topology-multi-region-dr/), cross-cluster PostgreSQL streaming replication uses mTLS (`sslmode: verify-full`) with `CN=streaming_replica` so replica clusters authenticate cryptographically without static replication passwords.

## Hands-On: Running mTLS Locally with OpenSSL and Go

To see mTLS reject unauthenticated callers at the handshake layer, let's generate a private CA, a server certificate with a proper `SAN`, and a client certificate, then wire them into a minimal Go server and client.

### 1. Generate the CA, Server, and Client Certificates

Modern Go (`crypto/tls`) and `curl` reject server certificates that only set `CN=localhost` without a `subjectAltName` extension. Always include `SAN` explicitly:

```bash
# 1. Create a private Certificate Authority
openssl genrsa -out ca.key 2048
openssl req -new -x509 -days 365 -key ca.key -out ca.crt -subj "/CN=internal-ca"

# 2. Create the server key and CSR
openssl genrsa -out server.key 2048
openssl req -new -key server.key -out server.csr -subj "/CN=localhost"

cat <<EOF > server-ext.cnf
subjectAltName = DNS:localhost,IP:127.0.0.1
extendedKeyUsage = serverAuth
EOF

openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial \
  -out server.crt -days 365 -extfile server-ext.cnf

# 3. Create the client key and certificate
openssl genrsa -out client.key 2048
openssl req -new -key client.key -out client.csr -subj "/CN=orders-service"

cat <<EOF > client-ext.cnf
extendedKeyUsage = clientAuth
EOF

openssl x509 -req -in client.csr -CA ca.crt -CAkey ca.key -CAcreateserial \
  -out client.crt -days 365 -extfile client-ext.cnf
```

### 2. Go Server Enforcing mTLS

On the server side, set `ClientAuth: tls.RequireAndVerifyClientCert` and pass your internal CA pool to `ClientCAs`:

```go
package main

import (
	"crypto/tls"
	"crypto/x509"
	"fmt"
	"log"
	"net/http"
	"os"
)

func main() {
	caPEM, err := os.ReadFile("ca.crt")
	if err != nil {
		log.Fatal(err)
	}

	caPool := x509.NewCertPool()
	if !caPool.AppendCertsFromPEM(caPEM) {
		log.Fatal("failed to parse CA certificate")
	}

	mux := http.NewServeMux()
	mux.HandleFunc("/healthz", func(w http.ResponseWriter, r *http.Request) {
		// PeerCertificates[0] is the verified leaf cert sent by the client
		if r.TLS == nil || len(r.TLS.PeerCertificates) == 0 {
			http.Error(w, "missing client certificate", http.StatusUnauthorized)
			return
		}
		clientCN := r.TLS.PeerCertificates[0].Subject.CommonName
		fmt.Fprintf(w, "authenticated caller: %s\n", clientCN)
	})

	server := &http.Server{
		Addr:    ":8443",
		Handler: mux,
		TLSConfig: &tls.Config{
			MinVersion: tls.VersionTLS13,
			ClientCAs:  caPool,
			ClientAuth: tls.RequireAndVerifyClientCert,
		},
	}

	log.Println("mTLS server listening on :8443")
	log.Fatal(server.ListenAndServeTLS("server.crt", "server.key"))
}
```

Test it with `curl` first without a client cert, then with one:

```bash
# Fails during the TLS handshake (bad certificate / certificate required)
curl --cacert ca.crt https://localhost:8443/healthz

# Succeeds and prints: authenticated caller: orders-service
curl --cacert ca.crt --cert client.crt --key client.key https://localhost:8443/healthz
```

### 3. Go Client Presenting a Client Certificate

In Go, an mTLS client sets both `RootCAs` (to verify the server) and `Certificates` (to authenticate itself):

```go
package main

import (
	"crypto/tls"
	"crypto/x509"
	"fmt"
	"io"
	"log"
	"net/http"
	"os"
)

func main() {
	caPEM, err := os.ReadFile("ca.crt")
	if err != nil {
		log.Fatal(err)
	}
	caPool := x509.NewCertPool()
	if !caPool.AppendCertsFromPEM(caPEM) {
		log.Fatal("failed to parse CA certificate")
	}

	clientCert, err := tls.LoadX509KeyPair("client.crt", "client.key")
	if err != nil {
		log.Fatal(err)
	}

	client := &http.Client{
		Transport: &http.Transport{
			TLSClientConfig: &tls.Config{
				MinVersion:   tls.VersionTLS13,
				RootCAs:      caPool,
				Certificates: []tls.Certificate{clientCert},
			},
		},
	}

	resp, err := client.Get("https://localhost:8443/healthz")
	if err != nil {
		log.Fatal(err)
	}
	defer resp.Body.Close()

	body, _ := io.ReadAll(resp.Body)
	fmt.Print(string(body))
}
```

## Common Pitfalls in Production

Most TLS and mTLS outages come down to certificate formatting, validation shortcuts, or rotation gaps rather than broken cryptography:

1. **Disabling verification with `InsecureSkipVerify: true`:** Leaving this enabled in staging code that slips into production turns TLS into unauthenticated encryption, allowing an attacker to intercept traffic with any self-signed cert. Pass the internal `RootCAs` pool instead.
2. **Putting hostnames in `CN` without `SAN`:** Since Go 1.15 and modern OpenSSL/browsers, `CommonName` is ignored for hostname matching. Always populate `subjectAltName` (`DNS:`, `IP:`, or a `URI:` SPIFFE ID for workload identity).
3. **OpenSSL 3.x key format mismatches:** OpenSSL 3 defaults to PKCS#8 (`-----BEGIN PRIVATE KEY-----`) for RSA keys, while some operators and tools (like CloudNativePG's certificate loader) expect traditional PKCS#1 (`-----BEGIN RSA PRIVATE KEY-----`). Pass `-traditional` to `openssl genrsa` if a tool rejects your key header.
4. **Static certificate loading without rotation:** Calling `tls.LoadX509KeyPair` once at startup means rotating a Kubernetes Secret leaves the process serving an expiring certificate until the pod restarts. In Go, implement `GetCertificate` / `GetClientCertificate` (or watch the mounted secret file) to reload keys without dropping connections.
5. **Conflating mTLS identity with authorization:** Passing mTLS tells you *which workload* called (`orders-service`), not whether it is allowed to perform a specific action on behalf of a given user. Keep authorization checks (like gRPC interceptors or OPA policies) explicit.

Start with standard TLS at your edge where clients are untrusted and numerous, and use mTLS internally wherever you control both sides of the wire and want cryptographic workload identity.
