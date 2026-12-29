# Outbound network policy

Each GET requires an ASCII HTTPS URL with a DNS name on port 443. Only IPv4
answers are requested. The client rejects the entire answer set if any returned
address fails policy. It connects to the first approved address and verifies TLS
against the original DNS name. Each redirect repeats these checks.

The request budget is 20 seconds across DNS, TLS, redirects and reads. Up to five
redirects and 2,000,000 body bytes are allowed. The client sends no cookies or
credentials and does not decompress content.

Tests use simulated DNS and streams. Before exposing this client to untrusted
users, enforce network-level egress restrictions, verify provider-specific
internal routes, limit concurrency and test against an authorized staging store.
Cancelling a DNS wait may leave a resolver thread running until the OS returns.
