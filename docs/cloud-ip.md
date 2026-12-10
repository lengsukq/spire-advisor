# Direct IP connection (personal cloud build)

Select Cloud (IP / hostname), enter 150.40.181.232 or 10.0.111.2, port 7091,
and your own player token. No system certificate installation is required.
The personal cloud's public key SHA-256 is pinned for these two addresses.
Other hosts use standard platform TLS validation. Name mismatch, expiry, and
unexpected public keys are rejected before a token is sent.

Renew the server certificate with the same private key and both IP SANs
before its expiration (2027-01-09 UTC). If rotating the server key, rebuild
the personal Mod with its new public-key pin. Do not distribute the private
key or player tokens with the Mod.

局域网、公网 IP 均可填写，不需要手动安装系统证书。仅对上述两个
自有服务器地址使用内置公钥校验；其他服务器仍执行系统标准证书验证。
