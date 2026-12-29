PYTHON ?= python3.12
VENV := $(CURDIR)/.venv
PY := $(VENV)/bin/python
COMPOSE := docker compose
.PHONY: setup setup-console test test-db smoke build audit env up down demo demo-stores logs ps dev dev-demo console-check \
	https tunnel tunnel-stop ai-check ai-key ai-test docker-smoke wordpress wordpress-stop new-store store-docs new-password \
	backup backup-list backup-verify restore update preflight

## --- run the product ------------------------------------------------------------------------------------

env:  ## create .env with random secrets, or fill empty ones; never changes a value you set
	python3 scripts/platform_env.py

preflight:
	@python3 scripts/preflight.py

up: preflight env  ## the whole platform in Docker; the console is on http://localhost:3000
	$(COMPOSE) up -d --build --wait

demo-stores: up
	$(COMPOSE) run --rm -T init python deploy/platform_init.py --skip-bootstrap \
		--seed-demo /run/platform/demo-credentials.json

demo: demo-stores  ## up, plus one synthetic agency with three stores, 40 orders and 6 tickets
	$(COMPOSE) run --rm -T --no-deps commerceflow-api python scripts/send_test_webhook.py --all \
		--url http://commerceflow-api:8001/webhooks/woocommerce > /dev/null
	$(COMPOSE) run --rm -T --no-deps commerceflow-api python scripts/send_test_tickets.py \
		--url http://commerceflow-api:8001/tickets > /dev/null
	$(COMPOSE) exec -T gateway python -m agentready_gateway.cli example-messages
	@echo "Console: http://localhost:3000 - demo sign-in details:"
	@$(COMPOSE) run --rm -T --no-deps --entrypoint cat init /run/platform/demo-credentials.json

wordpress: demo-stores  ## a WooCommerce example shop on http://localhost:8090, connected to the panel
	@python3 scripts/wordpress.py

wordpress-stop:  ## switch the example shop off; its products and orders stay
	@python3 scripts/wordpress.py stop

new-store:  ## add a real shop: asks for its name, its owner and a password (the platform must be running)
	@$(COMPOSE) exec $(TTY) gateway python -m agentready_gateway.cli new-store

store-docs:  ## load a shop's policies from stores/<number>/{public,support,internal}: make store-docs STORE=4
	@test -n "$(STORE)" || { echo "Write the store number, for example: make store-docs STORE=4"; exit 2; }
	@$(COMPOSE) run --rm -T --no-deps -v "$(CURDIR)/stores:/stores:ro" init python deploy/store_docs.py $(STORE)

new-password:  ## give a person a new password
	@$(COMPOSE) exec $(TTY) gateway python -m agentready_gateway.cli set-password

reset-link:  ## a one-time link for a person who is locked out
	@$(COMPOSE) exec $(TTY) gateway python -m agentready_gateway.cli reset-link

customer-plan:  ## see the customers and turn on a plan that was paid by bank transfer
	@$(COMPOSE) exec $(TTY) gateway python -m agentready_gateway.cli plan

export-customer:  ## everything about one customer in customer.json: make export-customer ID=4
	@umask 077; $(COMPOSE) exec -T gateway python -m agentready_gateway.cli export-customer $(ID) > customer.json \
		&& echo "Written: customer.json. Send it safely and delete it here afterwards." || { rm -f customer.json; exit 2; }

delete-customer:  ## delete one customer with all shops, orders and people
	@$(COMPOSE) exec $(TTY) gateway python -m agentready_gateway.cli delete-customer

mail-test:  ## send one e-mail with the SMTP settings in .env
	@$(COMPOSE) exec $(TTY) gateway python -m agentready_gateway.cli mail-test

down:  ## stop the platform; the database volume stays
	$(COMPOSE) --profile backup down --remove-orphans

https: env  ## the platform on a server with a domain: set AR_DOMAIN in .env first
	$(COMPOSE) -f compose.yaml -f deploy/https.yaml --profile backup up -d --build --wait

backup: env  ## an encrypted backup now; `make https` also makes one every night
	$(COMPOSE) build -q backup
	$(COMPOSE) run --rm -T backup once

backup-list:
	$(COMPOSE) run --rm -T --no-deps backup list

backup-verify:  ## prove that the newest backup restores, without touching live data
	$(COMPOSE) run --rm -T backup verify $(ID)

restore: env  ## replace everything with the newest backup, or with ID=<id from make backup-list>
	sh scripts/restore.sh $(ID)

update: backup  ## on a server: back up, take the newest version, restart
	git pull --ff-only
	$(MAKE) https

tunnel:  ## a temporary HTTPS address, so a WordPress test shop can reach this computer
	sh scripts/tunnel.sh

tunnel-stop:
	$(COMPOSE) -f compose.yaml -f deploy/tunnel.yaml rm -sf tunnel edge

ai-key: env  ## turn AI on or off: asks for OpenAI or Anthropic and the API key, restarts and tries it
	@python3 scripts/ai_key.py
	@if grep -q '^AR_DOMAIN=.' .env; then $(MAKE) -s https; else $(COMPOSE) up -d --build --wait; fi
	@$(MAKE) -s ai-test

ai-test:  ## one very small call: does the key work?
	@$(COMPOSE) exec -T gateway python -m agentready_gateway.cli ai-test

ai-check:  ## ten support messages through the model set in .env; costs a fraction of a cent
	$(COMPOSE) run --rm -T --no-deps commerceflow-api python -m commerceflow.cli ai-check

docker-smoke:  ## end-to-end checks inside a running `make demo`
	$(COMPOSE) run --rm -T --no-deps --entrypoint cat init /run/platform/demo-credentials.json \
		| $(COMPOSE) exec -T gateway sh -c 'umask 077; cat > /tmp/demo.json'
	$(COMPOSE) exec -T gateway python - --gateway http://127.0.0.1:8000 --console http://console:3000 \
		--credentials /tmp/demo.json < scripts/smoke.py
	$(COMPOSE) exec -T gateway rm /tmp/demo.json

logs:
	$(COMPOSE) logs -f --tail=100

ps:
	$(COMPOSE) ps

dev: env  ## the same platform without Docker (local PostgreSQL 16 + pgvector 0.8, Node.js, make setup setup-console)
	"$(PY)" scripts/dev.py

dev-demo: env
	"$(PY)" scripts/dev.py --demo

## --- develop ----------------------------------------------------------------------------------------------

setup:
	$(PYTHON) -m venv .venv
	"$(PY)" -m pip install -c requirements-platform.txt -e . -e agentready-cloud -e 'commerceflow-ai[dev]' \
		-e 'knowledgecore-ai[dev]' -e 'gateway[dev]'
	"$(PY)" -m pip check

setup-console:
	cd console && npm ci --no-audit --no-fund

build:
	"$(PY)" -m pip wheel --no-deps --wheel-dir dist . ./agentready-cloud ./commerceflow-ai ./knowledgecore-ai ./gateway

test:
	"$(VENV)/bin/agentready" selftest
	PYTHONPATH=sandbox "$(PY)" -m unittest hub.test_platform
	cd agentready-cloud && "$(PY)" -m unittest discover -s tests -t tests
	cd commerceflow-ai && "$(PY)" -m pytest -m 'not db and not browser'
	cd knowledgecore-ai && "$(PY)" -m pytest -m 'not db'
	cd gateway && "$(PY)" -m pytest -m 'not db'

test-db:  ## database suites; TEST_DATABASE_ADMIN_URL is a PostgreSQL 16 + pgvector 0.8 superuser URL
	"$(PY)" scripts/test_databases.py

smoke:  ## end-to-end checks against a running, demo-seeded platform
	"$(PY)" scripts/smoke.py

console-check:
	cd console && npx tsc --noEmit && npx eslint . && npm run build

audit:
	"$(VENV)/bin/agentready" public --html readiness-report.html

.PHONY: shopper
shopper:
	PYTHONPATH=commerceflow-ai/src "$(PY)" scripts/shopper.py
