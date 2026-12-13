---
layout: post
title: "Designing gRPC Microservices in Go: Patterns and Pitfalls"
date: 2025-12-10
tags: [Go, Microservices]
read_time: 12
excerpt: "Practical lessons from building gRPC microservices in Go at scale, covering proto design, error handling, interceptors, and observability."
---

After building several gRPC microservices at EnterpriseDB for cluster provisioning, tagging, and notification systems, I ran into the same set of design mistakes and sharp edges more than once. Here are the patterns I now stick to when designing gRPC services in Go.

## Why gRPC?

REST is still the default for public APIs, but for internal service-to-service calls gRPC solves several problems out of the box:

- **Strong typing:** Protobuf schemas enforce contracts at compile time instead of relying on runtime JSON checks.
- **Efficiency:** Binary serialization over HTTP/2 multiplexing keeps payload overhead and connection counts low.
- **Code generation:** Client and server stubs are generated across languages from a single `.proto` source.
- **Streaming:** Server, client, and bidirectional streaming are built into the protocol.
- **Deadlines:** Request timeouts propagate automatically across service hops via `context.Context`.

## Protobuf Design Principles

Your `.proto` files are the API contract. Design them carefully:

```protobuf
syntax = "proto3";
package cluster.v1;

option go_package = "github.com/example/api/cluster/v1;clusterv1";

service ClusterService {
  rpc CreateCluster(CreateClusterRequest) returns (CreateClusterResponse);
  rpc GetCluster(GetClusterRequest) returns (GetClusterResponse);
  rpc ListClusters(ListClustersRequest) returns (ListClustersResponse);
  rpc DeleteCluster(DeleteClusterRequest) returns (DeleteClusterResponse);
}

message CreateClusterRequest {
  string name = 1;
  string engine_version = 2;
  int32 replicas = 3;
  string region = 4;
  map<string, string> labels = 5;
}

message CreateClusterResponse {
  Cluster cluster = 1;
}
```

A few rules save a lot of migration pain later:

1. **Wrap every RPC input and output in its own message.** Even if an RPC only takes a single `id`, use `GetClusterRequest` and `GetClusterResponse`. Returning a bare string or reusing a shared message makes adding fields backwards-incompatible later.
2. **Version your packages (`v1`, `v2`).** It gives consumers an explicit upgrade path when breaking changes are unavoidable.
3. **Use standard well-known types.** Reach for `google.protobuf.Timestamp` and `google.protobuf.Duration` instead of string-formatted dates or integer milliseconds.

## Server Structure

Here's how I typically structure a gRPC service in Go:

```go
type ClusterServer struct {
    clusterv1.UnimplementedClusterServiceServer
    store   store.ClusterStore
    logger  *slog.Logger
}

func NewClusterServer(store store.ClusterStore, logger *slog.Logger) *ClusterServer {
    return &ClusterServer{
        store:  store,
        logger: logger,
    }
}

func (s *ClusterServer) CreateCluster(
    ctx context.Context,
    req *clusterv1.CreateClusterRequest,
) (*clusterv1.CreateClusterResponse, error) {
    // 1. Validate
    if req.GetName() == "" {
        return nil, status.Error(codes.InvalidArgument, "name is required")
    }

    // 2. Execute business logic
    cluster, err := s.store.Create(ctx, req)
    if err != nil {
        if errors.Is(err, store.ErrAlreadyExists) {
            return nil, status.Error(codes.AlreadyExists, "cluster already exists")
        }
        return nil, status.Error(codes.Internal, "failed to create cluster")
    }

    // 3. Return response
    return &clusterv1.CreateClusterResponse{
        Cluster: toProto(cluster),
    }, nil
}
```

Always embed `Unimplemented*Server`. Without it, adding a new RPC to the `.proto` file breaks compilation until every implementation is updated.

## Error Handling Done Right

gRPC has a well-defined set of status codes. Use them correctly:

| Code | When to Use |
|------|------------|
| `InvalidArgument` | Bad input from client |
| `NotFound` | Resource doesn't exist |
| `AlreadyExists` | Duplicate creation attempt |
| `PermissionDenied` | Auth succeeded but unauthorized |
| `Unauthenticated` | Missing or invalid credentials |
| `Internal` | Unexpected server error |
| `Unavailable` | Transient failure, client should retry |

For richer errors, use `errdetails`:

```go
st := status.New(codes.InvalidArgument, "invalid request")
st, _ = st.WithDetails(&errdetails.BadRequest{
    FieldViolations: []*errdetails.BadRequest_FieldViolation{
        {Field: "replicas", Description: "must be between 1 and 5"},
    },
})
return nil, st.Err()
```

## Interceptors for Cross-Cutting Concerns

Interceptors (middleware) keep your handlers clean. Here's a typical stack:

```go
server := grpc.NewServer(
    grpc.ChainUnaryInterceptor(
        // Recovery from panics
        recovery.UnaryServerInterceptor(),
        // Request logging
        logging.UnaryServerInterceptor(logger),
        // Prometheus metrics
        grpcprom.UnaryServerInterceptor,
        // Request validation
        validator.UnaryServerInterceptor(),
        // Auth
        auth.UnaryServerInterceptor(authFunc),
    ),
)
```

The [grpc-ecosystem/go-grpc-middleware](https://github.com/grpc-ecosystem/go-grpc-middleware) library provides battle-tested interceptors for most common needs.

## Observability

When something breaks across five hops, you want metrics, traces, and structured logs wired in from the start:

### Metrics (Prometheus)

```go
grpcprom := grpcprometheus.NewServerMetrics(
    grpcprometheus.WithServerHandlingTimeHistogram(),
)
grpcprom.InitializeMetrics(server)
```

This exposes request rate, error rate, and latency histograms broken down by gRPC method.

### Tracing (OpenTelemetry)

```go
server := grpc.NewServer(
    grpc.StatsHandler(otelgrpc.NewServerHandler()),
)
```

Distributed tracing across gRPC calls lets you see the full request path through your microservices.

### Structured Logging

```go
func loggingInterceptor(logger *slog.Logger) grpc.UnaryServerInterceptor {
    return func(ctx context.Context, req any, info *grpc.UnaryServerInfo, handler grpc.UnaryHandler) (any, error) {
        start := time.Now()
        resp, err := handler(ctx, req)
        logger.InfoContext(ctx, "gRPC call",
            "method", info.FullMethod,
            "duration", time.Since(start),
            "code", status.Code(err).String(),
        )
        return resp, err
    }
}
```

## Common Pitfalls

1. **Dropping request context:** Always pass the incoming `ctx` to downstream calls so deadlines and cancellations propagate. Creating a fresh `context.Background()` mid-request silently bypasses timeouts.
2. **Mismanaging client connections:** A single `grpc.ClientConn` multiplexes concurrent RPCs over HTTP/2, so reuse it as a long-lived client rather than opening a connection per request. Only add a connection pool when profiling shows single-connection saturation.
3. **Hitting the 4MB message limit:** gRPC caps inbound messages at 4MB by default. For large payloads, switch to streaming or raise the limit intentionally rather than bumping it blindly.
4. **Skipping health checks:** Implement the [gRPC Health Checking Protocol](https://github.com/grpc/grpc/blob/master/doc/health-checking.md) so Kubernetes readiness and liveness probes can talk to the service natively.
5. **Turning off reflection in dev:** Register the gRPC reflection service in non-production environments so `grpcurl` and `grpcui` work without local `.proto` files.

Getting the `.proto` contracts right up front and keeping cross-cutting concerns in interceptors pays off quickly once multiple teams start depending on your service.
