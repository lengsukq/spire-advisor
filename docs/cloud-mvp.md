# SpireAdvisor Cloud — phase 1 / 云端第一阶段

Development baseline: upstream v1.8.0. The original local server and
binary protocol remain unchanged. The cloud entry point uses a single
operator-pinned, SHA-256-verified EMA checkpoint and CPU inference.
Each authenticated connection owns its Engine, game history and UXGuard;
model calls are serialized to protect shared model internals.

## Build on the Huawei Cloud host / 在华为云原生构建

Use a dedicated checkout, not an existing service's project directory.
Check available memory, disk, port 7091, firewall and certificate first.
The initial compose file binds loopback only; do not publish an
unauthenticated legacy endpoint. Build only after resource checks:

```sh
docker compose -f compose.cloud.yml build
docker compose -f compose.cloud.yml up -d
docker compose -f compose.cloud.yml ps
```

The environment file defaults to /opt/spire-advisor-data/cloud.env.
Copy the template there, set the official asset digest, and supply the
selected checkpoint in /opt/spire-advisor-data/models. Put the TLS
certificate, key, and accounts.json under /opt/spire-advisor-data/secrets.
The container runs as UID 10001; grant only this service access to
the required files. Keep secrets and weights outside the Git checkout.
Accounts JSON maps account IDs to SHA-256 digests of high-entropy
random tokens. Never commit the original tokens.

## Mod configuration / 客户端配置

Restart the game after editing SpireAdvisor.config.json:

```json
{
  "connection_mode": "cloud",
  "server_host": "your-certificate-hostname.example",
  "server_port": 7091,
  "access_token": "YOUR_RANDOM_TOKEN",
  "auto_manage_server": false
}
```

Merge these fields into the existing configuration rather than
overwriting other settings. Treat the config as sensitive. TLS validates
the server certificate and hostname; certificate bypass is unsupported.
Set connection_mode to local to use the original non-TLS protocol.
Cloud mode never starts the managed Python process.

## Current limitations / 当前限制

This is an unvalidated development MVP, not a production release.
Single pinned model only; no cross-connection session recovery, multi-model
cache, admin dashboard or public gateway yet. Connection-local history
is discarded when disconnected. The health check verifies TCP readiness
only. Real model parity, game version compatibility, native image build
on AMD64/ARM64 and C# Mod builds still require validation.
Do not expose the service publicly until these checks and resource
budgets have been validated.
