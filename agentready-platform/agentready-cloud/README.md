# AgentReady Cloud

Hosted storefront checks (published here to be read; see [LICENSE](LICENSE)). The first milestone
provides an asynchronous HTTPS reader. No public endpoint or deployment is configured.

## Commercial pilot

See [ADR-001](docs/adr/001-agency-pilot.md) for the operator workflow, launch
gates and proposed ownership across the four repositories. The pilot has
no public submission form or automated billing.

## Local verification

Use Python 3.12 or 3.13.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/python -m unittest discover -s tests -t tests
```

Call `await agentready_cloud.client.fetch(url)` to obtain the status code and raw
body. Use only authorized storefronts. See [network policy](SECURITY.md).

## Public storefront checks

From the AgentReady Cloud checkout, use the environment above and the
AgentReady CLI source containing the public command. Adjust the checkout path.
Replace shop.example only with a host you have written permission to check.

```sh
export PYTHONPATH="$(cd .. && pwd)/src"
export AGENTREADY_STAGING_HOST=shop.example
export AGENTREADY_ALLOWED_HOSTS=shop.example
export AGENTREADY_WRITTEN_PERMISSION=yes
.venv/bin/python -m agentready.cli --dry-run public
```

Remove `--dry-run` to send three sequential GET requests without redirects
or retries. Each has a 20-second deadline. The version 1 JSON reports Store
API namespace discovery, a date-shaped UCP version, and one product's ID,
name, stock flag, price and currency. Exit 0 means all signals passed, 1
means at least one failed, and 2 means configuration or authorization failed.
These checks do not verify checkout or full protocol compliance.

Add `--html shop.html` after `public` to create a standalone report
from the same responses, and `--language pl`, `de` or `tr` for another language. JSON remains on stdout. Existing files are preserved.
Exit 2 with `report_write_failed` retains the checks in JSON. Dry runs write no file.
