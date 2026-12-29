# Campaign pilot distribution boundary

Roadmap F1, task 03. This is the release contract for WooCommerce stores using PLN. Customers use the hosted [platform](platform.md). The one thing they install is the plugin zip from Settings → Shop connection. `gateway/tests/test_package.py` checks on every push that nothing else is inside.

## What the current build contains

| Source and maintainer | Where it runs | Release decision |
| --- | --- | --- |
| requirements-platform.txt, pyproject.toml, README.md, deploy/ (platform) | Python image installation and bootstrap | Internal only |
| src/, sandbox/ (AgentReady) | Storefront checks and test fixtures | Keep tests and fixtures internal |
| agentready-cloud/ (Cloud) | Public page reader used by the gateway | Internal only |
| commerceflow-ai/ (CommerceFlow) | Order API, worker and optional sync | Internal only, including development WordPress plugins |
| knowledgecore-ai/ (KnowledgeCore) | Policy retrieval service | Internal only |
| gateway/ (platform) | Sessions, access control and current discount calculations | Internal only |
| console/ (console) | Next.js build and Node.js server | Hosted UI only |

The COPY instructions in deploy/python.Dockerfile put all Python sources above in the same image. The root .dockerignore filters the build context, not the business logic. console/Dockerfile copies package.json and package-lock.json, then the filtered console directory into the build stage. Its runtime receives .next/standalone and .next/static. Never ship either current image to a merchant.

## Three release lists

1. **WordPress connector** — reads products, orders and refunds and sends them only after an administrator opts in, from WP-Cron. It never sends customer data. No checkout hooks, store writes or external calls in the checkout path. The development reader role is not the connector.
2. **Merchant runner** — approved files today: none. Validate currency, normalize amounts, replace identifiers, keep the mapping and previously approved reports local. Only share versioned data types with the private service.
3. **Private API** — retain gateway/src/agentready_gateway/insights.py and the service code above on operator infrastructure. Only the private API may generate scenarios, optimize discounts or decide licensing. The current single-row simulator does not implement basket replay or licensing.

Before approving a customer artifact, enumerate each allowed file and dependency, inspect the built archive and reject unlisted files or imports of private modules. Never include a checkout of this repository, credentials, demo data or production configuration.

## Proposed basket exchange

The connector reads two lines locally. The runner replaces both SKUs with batch-scoped codes. The authenticated API derives store access from the session. Example amounts are integer grosz, excluding tax.

```json
{"basket":"b1","currency":"PLN","rules":"v1",
 "lines":[{"item":"p1","units":1,"sales":12000,"cost":8000},
          {"item":"p2","units":1,"sales":8000,"cost":5000}],
 "shipping_collected":1000,"carrier":1500,"payment":500,"packaging":200}
```

Allow only the fields shown. Exclude customer text, addresses, contact details, real order IDs, SKUs and store keys. Reject missing costs and unsupported currencies. Count shipping and fees once per basket. The T01 reference contribution is 200 + 10 − 130 − 15 − 5 − 2 = 58 PLN. This is a test expectation, not a measured store result.

If the service is unreachable, keep timestamped prior reports readable and mark new optimization requests pending. Retry with the same request ID after recovery. Never apply a coupon automatically. Revoking connector access stops future reads without interrupting sales.

## Local verification at 7422062

The existing Docker volumes were reused without bootstrap or seed. All 16 checks in scripts/smoke.py passed from the worker over the internal network. Chromium opened the review detail, tickets, knowledge and readiness pages for Oakline Home. Six drafts appeared, three marked with verified policy sources. This checks the existing demo only. A clean install from an empty database now runs in CI on every push (`make demo`, smoke test, HTTPS, a new shop, restart and restore), and the customer package has its own test. A source-by-source review of drafts by a person remains outstanding.
