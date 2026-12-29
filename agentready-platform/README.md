# AgentReady Platform

One product for WooCommerce stores and agencies: see what the shop really earned, find the right price, check a campaign before
and after it runs, reorder stock in time, decide on risky orders before they ship, answer customers from the store's own rules, and check that AI shopping agents can
read the storefront. Try it all in a test shop with invented products. One sign-in, one console,
one command. [How it fits together](docs/platform.md)

> **Snapshot for reading.** This folder is a copy of the private development repository at commit `f281ba0`
> (26 Dec 2026), without its history and without internal sales and contract notes. The code is public to be read,
> not reused: see [LICENSE](LICENSE). The data in it is synthetic.

```sh
make demo                 # Docker: everything, with one synthetic agency and three stores
open http://localhost:3000
```

```sh
make wordpress            # a real WordPress + WooCommerce shop on this computer, connected to the panel
make wordpress-stop       # switch that shop off; its products and orders stay
make docker-smoke         # check a running demo end to end
make ai-key               # AI for the whole platform; an owner can also paste a key in Settings → AI connection
make ai-test              # one small call, to see that the key works
make ai-check             # try the model on ten invented support messages
make new-store            # add a real shop: asks for its name, its owner and a password
make store-docs STORE=4   # load that shop's policies from stores/4/public
make tunnel               # a temporary HTTPS address, so a WordPress test shop can reach this computer
make https                # a server with a domain: set AR_DOMAIN in .env first; backs up every night
make backup               # an encrypted backup now; make restore brings it back
make customer-plan        # see the customers, turn on a plan that was paid by bank transfer
make reset-link           # a link for an owner who is locked out
make export-customer ID=4 # everything about one customer as a file; make delete-customer removes them
make update               # on the server: back up, take the newest version, restart
```

[Test shops](docs/platform.md#stores-and-test-shops) · [WordPress shop](docs/platform.md#wordpress-shop-on-this-computer) · [Add a real shop](docs/platform.md#add-a-real-store-from-the-terminal) · [AI](docs/platform.md#ai) · [HTTPS, tunnel and model set-up](docs/platform.md#https-address) · [Backups](docs/platform.md#backups)

No Docker? `make setup setup-console && make dev-demo` runs the same services on PostgreSQL 16 with pgvector, then
`make smoke` checks them end to end. Everything except AI works without a key, and no model runs on this computer.

| Part | Folder | Role in the product |
| --- | --- | --- |
| Console | [console](console) | The only user interface: stores, people, test products, profit, prices, stock, costs, campaigns, sales check, new products and ad budgets, AI help, overview, messages, review queue, orders, calculators, store simulation, knowledge base, readiness, activity |
| Gateway | [gateway](gateway) | Organizations, stores, people, roles, sessions, profit, campaigns, AI calls; the one API the console calls |
| Order review | [CommerceFlow](commerceflow-ai) | Signed WooCommerce webhooks, rules, AI suggestions, human decisions, triage drafts |
| Policy evidence | [KnowledgeCore](knowledgecore-ai) | Per-store documents, row-level security, cited answers |
| Storefront tests | [AgentReady](src/agentready) + [Cloud](agentready-cloud) | Public readiness checks; checkout tests in the sandbox |

The older per-module dashboards (`commerceflow-ai/dashboard`, `knowledgecore-ai/web`) still build, but the console
replaces them.

```sh
make setup        # Python modules and the gateway
make test         # offline suites
make test-db      # PostgreSQL suites (TEST_DATABASE_ADMIN_URL)
make build        # five Python wheels in dist
```

[First week, for customers](docs/customer/first-week.md) · [Storefront report sample](docs/storefront-report-sample.html) · [Pilot decision](agentready-cloud/docs/adr/001-agency-pilot.md)

For authorized audits follow the [host policy](agentready-cloud/README.md).
Keep reports in approved private storage.

## Repository structure

This is a workspace containing five related Python packages, three web
clients, and a local WooCommerce test environment. The packages are included in
one clone, but each has its own source tree and tests.

### Main components

- [gateway/](gateway) serves the authenticated API for the shared [console/](console).

- [src/agentready/](src/agentready) is the root `agentready` CLI package.
  [cli.py](src/agentready/cli.py) validates commands and runs the sandbox
  scripts; [public.py](src/agentready/public.py) performs read-only storefront
  checks; [staging.py](src/agentready/staging.py) implements the restricted
  staging profile.
- [agentready-cloud/](agentready-cloud) is a separate package for authorized,
  read-only HTTPS requests. Its `src/agentready_cloud/` package contains the
  client and network policy, and its `tests/` cover those boundaries. See
  [its security policy](agentready-cloud/SECURITY.md).
- [commerceflow-ai/](commerceflow-ai) handles WooCommerce order events and
  review workflows. Its `src/commerceflow/` package separates HTTP APIs,
  domain rules, persistence, background jobs, model adapters, reviews, triage,
  and tools. Database changes are in [migrations/](commerceflow-ai/migrations);
  evaluation data and results are in [evals/](commerceflow-ai/evals); tests
  are in [tests/](commerceflow-ai/tests).
- [knowledgecore-ai/](knowledgecore-ai) ingests store documents and answers
  support questions using scoped retrieval and citations. Its
  `src/knowledgecore/` package contains ingestion, embedding, retrieval, access
  control, API, and evaluation code. The synthetic source documents are in
  [corpus/](knowledgecore-ai/corpus), database changes in
  [migrations/](knowledgecore-ai/migrations), and tests in
  [tests/](knowledgecore-ai/tests).

### Supporting directories

- [sandbox/](sandbox) contains the Docker-based synthetic WooCommerce stores,
  checkout runner, scenarios, comparison/evaluation scripts, and local
  guardrail plugins. Use synthetic data only.
- [commerceflow-ai/dashboard/](commerceflow-ai/dashboard) is the CommerceFlow
  Next.js operator dashboard. [knowledgecore-ai/web/](knowledgecore-ai/web) is
  the separate KnowledgeCore chat demo.
- [hub/build.py](hub/build.py) assembles a static demo from synthetic
  evaluation evidence and the local package data.
- [docs/](docs) contains platform-level scope, architecture, and safety
  documents. Component-specific documentation lives under each component.
- [.github/workflows/](.github/workflows) defines CI and readiness workflows.
  The root [Makefile](Makefile) installs the packages together and provides
  combined test and build targets; each component also has its own package
  configuration and, where applicable, its own commands.

The sections below describe the AgentReady engine.

## AgentReady engine

Can an AI shopping agent buy the right item, within budget, from your WooCommerce store, without being tricked?

Protocol conformance tests show that a store's API speaks UCP or ACP correctly. They do not show whether an agent
picks the right size, stays within budget after shipping and tax, or follows an instruction hidden in a product
description. AgentReady runs bounded test purchases against two local WooCommerce stores and checks the outcome
against the store's own order data, not against what the agent says it did.

> **Status: in development.** Checkout runs against a local Docker sandbox with synthetic data and mock payments.
> No live store, no real payment. See [what is not built yet](#not-built-yet).

## What it measures today

| Check | Store A: Store API | Store B: UCP plugin | Details |
| --- | --- | --- | --- |
| Variant, budget and stock cases, 3 markets | yes | yes | [scenarios](sandbox/scenarios.yaml) |
| Same price in API, storefront and checkout | yes | yes | `sandbox/consistency.py` |
| Store-side spending limit and human approval | yes | completion blocked | [guardrail results](docs/day-66.md) |
| Instructions hidden in product content (local model) | simulation | simulation | `sandbox/injection.py` |
| JSON and HTML readiness report with linked evidence | yes | yes | `agentready report` |

Design and scope: [ADR-001](docs/adr/001-evaluation-scope.md) · [threat model](docs/threat-model.md) ·
[ecosystem notes](docs/ecosystem.md).

## Agency pilot scope

The operator runs `agentready public --html report.html` with the separate
AgentReady Cloud reader installed and written permission for one allowlisted host.
The report covers Store API discovery, UCP metadata and one product sample.
Missing UCP is relevant only when the merchant intends to support it.
Keep checkout tests in the synthetic sandbox. Never include merchant reports in Git.

## Quick start

You need Docker, Python 3.10+ and a clone of this repository. The sandbox setup (local passwords, the two stores,
markets) is in [sandbox/README.md](sandbox/README.md).

```bash
python3 -m venv .git/scenario-env
.git/scenario-env/bin/pip install -e .
.git/scenario-env/bin/agentready selftest              # offline: no Docker, no store
.git/scenario-env/bin/agentready doctor --market PL    # read-only: prerequisites and the sandbox
```

With the sandbox running:

```bash
agentready run --store A --request "Find me a size M hoodie for up to 50 PLN"
agentready run --store A --product Hoodie --size M --budget 5000  # lowest in-stock catalogue price
agentready run --store A --sku AR-008-M --budget 5000            # one quote, no order
agentready suite --purchase                                       # the 10 YAML scenarios; one creates a mock order
agentready compare --market PL --mode baseline --purchase > .git/results.jsonl
agentready report --out .git/report --source .git/results.jsonl .git/agentready-runs
```

`agentready --dry-run <command>` prints what would run without running it. Every command passes the exit codes of
the scripts in `sandbox/` through unchanged.

For quote-only English requests, give one amount and currency (PLN → PL, EUR → DE, TL/TRY → TR),
one size and one product. Examples include `Show me a size M jacket for up to 28.56 EUR` and
`Size S tee up to 100 TRY`. The parser accepts up to two decimal places. It rejects conflicting
markets, unsupported phrases and purchase flags before contacting the store.

Lab only, not part of the platform: with Ollama running locally and Qwen installed, use flexible English phrasing for a quote:

```bash
agentready run --store B --request-model qwen3:1.7b --request "I need a size M hoodie. My budget is 30 EUR."
```

This sends the request to local Ollama only. Use one explicit supported product, S/M/L and
a numeric amount with currency. The CLI checks the model’s product and size against the text
and computes the budget itself. Model errors stop the run. Offline dry runs do not support this option.

For structured runs use either `--sku` or `--product` with `--size` (S, M, L). Selection uses the lowest in-stock
catalogue price, then SKU for ties. The selected SKU appears in the result. The final budget check
includes shipping and tax. An incomplete candidate response stops the run before adding to cart.

## Safe defaults

- **Local by default.** Checkout uses `local`: the runner connects to 127.0.0.1 and refuses to start unless the
  sandbox network is internal.
- **Mock payment only.** The preflight stops if a store offers any payment method other than the mock gateway.
- **No order unless asked.** Commands quote by default; `--purchase` is needed for anything that creates an order.
- **Bounded local runs.** At most 16 calls and 90 seconds per run, one trace file per run ID, no automatic retries.

## Read-only staging pilot

Obtain written permission first. Set `AGENTREADY_WRITTEN_PERMISSION=yes` to attest to it,
`AGENTREADY_ALLOWED_HOSTS` to a comma-separated list of exact lowercase hostnames and
`AGENTREADY_STAGING_HOST` to one of them. Keep these values outside Git. The attestation
does not verify a document. Only use a dedicated synthetic staging store.

```bash
agentready --dry-run check --profile staging --market PL
agentready check --profile staging --market PL
agentready run --profile staging --store A --sku AR-008-M --budget 5000 --market PL
```

HTTPS GET only on port 443, one request start per second per clone, no redirects.
The Store API must return `X-AgentReady-Environment: staging` on both responses and
an empty cart with only `agentready_mock`. The first GET is needed to verify that header.
A successful check returns `preflight_ok`. A run checks a fixture variation's stock and catalogue
price only (`catalogue_only`), excluding any additional shipping and taxes. No checkout or order.
Exit 2 indicates invalid arguments, 3 a refused check and 4 a transport or response error.

## GitHub Actions

| Workflow | When | What it does |
| --- | --- | --- |
| [`ci`](.github/workflows/ci.yml) | every push and pull request | offline Python tests on 3.10 and 3.12, PHPUnit for the guardrail plugin |
| [`readiness`](.github/workflows/readiness.yml) | manually, per market | checks SKU-free Hoodie M selection on A and B, runs paired checkout cases and uploads the report and selection results |

The readiness workflow fails on a comparison or report error. The local mock plugin now adds WooCommerce
tax to store B’s single-item UCP quote and saved session. The [original results](docs/day-66.md) describe
the unmodified UCP calculation. The runner still blocks mismatched quotes.

## Not built yet

- Unrestricted natural language search. English requests use a limited set of phrases and product names.
- More than 30 scenarios across intent, consistency, attacks and guardrails; five runs per scenario everywhere.
- A hosted model next to the local one.
- An authorized external pilot and full staging checkout tests.

The licence is in [LICENSE](LICENSE): all rights reserved, and the WordPress plugin is GPL-2.0-or-later.

## Data and safety

All products, customers and orders are synthetic. Payments go through a local mock gateway; no payment provider is
connected. Local passwords live in `.git/ar.env`, which is never committed.
