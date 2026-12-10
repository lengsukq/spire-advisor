# Cloud development validation / 开发验收记录

## Verified on Mac mini and MacBook

- Python strict regression: 53 passed, one dependency deprecation warning. Unhandled thread exceptions are treated as failures.
- Six official v2.1 EMA character checkpoints downloaded, SHA-256 checked and loaded on Apple ARM64 CPU: Ironclad, Silent, Defect, Regent, Necrobinder, Fool.
- Two independent TLS connections, distinct roles and identical game IDs: real model outputs match local inference on synthetic observations. Auto switching and reset-flags handling verified. Loopback sample: Ironclad 8.8 ms, Silent 7.1 ms; peak test-process RSS 481.3 MiB; CPU time 1.02 s, wall time 1.22 s. Not a cloud or load-test benchmark.
- Account authentication/rate limits, legacy private TCP isolation, resume-store ownership/expiration, administrator API and model registry exercised by tests. Static JavaScript syntax check passed.
- C# Release build against actual v0.114.0 game references on MacBook: zero warnings, zero errors. No game save or installed game modified.

## Huawei ECS read-only gate

- Source checked out separately at `/opt/spire-advisor`; native Docker build planned on ECS, not macOS.
- Preflight observed 262 MiB available memory, 20.29 GiB free disk and successful 7091 bind probe. Required memory gate: 1300 MiB. Build/start blocked to preserve existing services.

## Not yet accepted

Native Linux image build, runtime memory/CPU and concurrent pressure, external TLS certificate and firewall, actual game integration on both versions, public network latency, browser interaction and real client reconnect are pending. v0.113.1 compatibility is unverified. The administration page is static rather than Vue. No claim of a production deployment is made.
