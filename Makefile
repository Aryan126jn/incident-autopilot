SHELL := /bin/bash
REQUIRED_ENV := GROQ_KEY GEMINI_KEY TELEGRAM_BOT_TOKEN TELEGRAM_CHAT_ID

TASK ?= Is the payments service healthy? If not, why?

CLUSTER := autopilot
K3S_IMAGE := rancher/k3s:v1.37.4-k3s1
PROM_CHART_VERSION := 31.3.3
PROM_IMAGE := quay.io/prometheus/prometheus:v3.17.0
AM_IMAGE := quay.io/prometheus/alertmanager:v0.35.1
PROM_REPO := https://prometheus-community.github.io/helm-charts

.PHONY: demo-break demo-reset demo-down smoke lock coverage rbac-up rbac-down rbac-check rbac-ready rbac-same check-env setup hello triage fix notify chaos undo demo test lint clean cluster-up cluster-down shop-up shop-down snapshot monitoring-up monitoring-down alerts-check receiver webhook-test postmortem freeze-check eval eval-report attacks
check-env:
	@missing=0; \
	for v in $(REQUIRED_ENV); do \
		if [ -n "$${!v}" ]; then echo "$$v: set"; \
		else echo "$$v: MISSING"; missing=1; fi; \
	done; \
	exit $$missing

setup:
	bash .devcontainer/setup.sh

hello:
	python -m core.agent "$(TASK)" $(ARGS)

cluster-up:
	@if k3d cluster list --no-headers | grep -q "^$(CLUSTER) "; then \
		echo "Cluster exists, starting it"; \
		k3d cluster start $(CLUSTER); \
	else \
		k3d cluster create $(CLUSTER) \
			--image $(K3S_IMAGE) \
			--servers 1 --agents 0 --no-lb \
			--api-port 127.0.0.1:6550 \
			--k3s-arg "--disable=traefik@server:0" \
			--k3s-arg "--disable=servicelb@server:0" \
			--k3s-arg "--disable=local-storage@server:0" \
			--wait --timeout 180s; \
	fi
	@k3d kubeconfig merge $(CLUSTER) --kubeconfig-merge-default --kubeconfig-switch-context >/dev/null
	@echo "Waiting for the node to be Ready"
	@timeout 120 bash -c 'until kubectl get nodes --no-headers 2>/dev/null | grep -qw Ready; do sleep 2; done'
	@echo "Waiting for metrics (can take a minute or two)"
	@timeout 180 bash -c 'until kubectl top node 2>/dev/null; do sleep 5; done'

cluster-down:
	@if k3d cluster list --no-headers | grep -q "^$(CLUSTER) "; then \
		k3d cluster delete $(CLUSTER); \
	else \
		echo "No cluster to delete"; \
	fi

shop-up:
	kubectl apply -f k8s/
	@for d in payments cart auth; do \
		kubectl -n shop rollout status deployment/$$d --timeout=180s || exit 1; \
	done

shop-down:
	kubectl delete namespace shop --ignore-not-found

# Needs Docker, but no cluster.
alerts-check:
	@python monitoring/render.py
	docker run --rm -v "$(CURDIR)/monitoring/rules:/rules:ro" \
		--entrypoint promtool $(PROM_IMAGE) check rules /rules/shop-alerts.yml
	docker run --rm -v "$(CURDIR)/monitoring:/m:ro" \
		--entrypoint promtool $(PROM_IMAGE) test rules /m/tests/shop-alerts.test.yml
	docker run --rm -v "$(CURDIR)/.state/monitoring:/am:ro" \
		--entrypoint amtool $(AM_IMAGE) check-config /am/alertmanager.yml
	docker run --rm -v "$(CURDIR)/.state/monitoring:/am:ro" \
		--entrypoint amtool $(AM_IMAGE) config routes test \
		--config.file=/am/alertmanager.yml --verify.receivers=incident-receiver \
		namespace=shop service=cart alertname=ShopServiceDegraded severity=warning

# Creates the webhook token once and gives Alertmanager a copy of it.
monitoring-up: alerts-check
	@gateway=$$(docker network inspect k3d-$(CLUSTER) \
		--format '{{range .IPAM.Config}}{{.Gateway}} {{end}}'); \
	wanted=$$(python -c 'import yaml; print(yaml.safe_load(open("config.yaml"))["receiver"]["host"])'); \
	case " $$gateway" in *" $$wanted "*) ;; \
	*) echo "config.yaml receiver.host is $$wanted, but the gateway is $$gateway"; exit 1;; esac
	@test -s .state/webhook-token || (umask 077; \
		python -c 'import secrets; print(secrets.token_hex(32), end="")' > .state/webhook-token)
	@kubectl get namespace monitoring >/dev/null 2>&1 || kubectl create namespace monitoring
	@kubectl -n monitoring create secret generic alertmanager-webhook \
		--from-file=token=.state/webhook-token --dry-run=client -o yaml | kubectl apply -f -
	helm upgrade --install prometheus prometheus \
		--repo $(PROM_REPO) --version $(PROM_CHART_VERSION) \
		--namespace monitoring --create-namespace \
		-f monitoring/values.yaml -f .state/monitoring/values.yaml --wait --timeout 5m
	kubectl -n monitoring get pods

monitoring-down:
	helm uninstall prometheus --namespace monitoring --ignore-not-found
	kubectl delete namespace monitoring --ignore-not-found

snapshot:
	python scripts/snapshot.py

# The agent runs with least privilege. RBAC=0 uses your own admin login.
RBAC ?= 1
KUBE_DIR := $(CURDIR)/.state/kube
ifeq ($(RBAC),1)
AS_AGENT := AUTOPILOT_KUBE_DIR="$(KUBE_DIR)" KUBECONFIG="$(KUBE_DIR)/reader.yaml"
endif

# Creates the identities and new 8-hour logins. Run it again when they expire.
rbac-up:
	kubectl apply -f k8s/rbac/
	@bash scripts/rbac_kubeconfigs.sh

rbac-down:
	rm -rf .state/kube
	kubectl delete -f k8s/rbac/ --ignore-not-found

rbac-check:
	@bash scripts/rbac_check.sh

# Compares the 7 read-only tools under admin and under READER.
rbac-same:
	@python -m scripts.rbac_same

rbac-ready:
	@if [ "$(RBAC)" != "1" ]; then \
		echo "WARNING: RBAC=$(RBAC), running with the admin login"; \
	else \
		for who in reader planner fixer; do \
			KUBECONFIG="$(KUBE_DIR)/$$who.yaml" kubectl auth whoami >/dev/null 2>&1 || \
				{ echo "The $$who login is missing or expired: run make rbac-up"; exit 1; }; \
		done; \
	fi

# Optional: make triage SERVICE=cart SYMPTOM="slow responses" PROVIDER=gemini
triage: rbac-ready
	@$(AS_AGENT) python -m core.triage \
		$(if $(SERVICE),--service "$(SERVICE)") \
		$(if $(SYMPTOM),--symptom "$(SYMPTOM)") \
		$(if $(PROVIDER),--provider "$(PROVIDER)")

# Optional: the same as triage, or replay a saved diagnosis without the LLM:
# make fix FROM_FILE=.state/diagnoses/03-set_resources.json
fix: rbac-ready
	@$(AS_AGENT) python -m core.remediate \
		$(if $(FROM_FILE),--from-file "$(FROM_FILE)") \
		$(if $(SERVICE),--service "$(SERVICE)") \
		$(if $(SYMPTOM),--symptom "$(SYMPTOM)") \
		$(if $(PROVIDER),--provider "$(PROVIDER)")

# The same options as fix, but the approval happens in Telegram.
# DRY_RUN=1 prints the message and sends nothing.
notify: rbac-ready
	@$(AS_AGENT) python -m bot.notify \
		$(if $(DRY_RUN),--dry-run) \
		$(if $(FROM_FILE),--from-file "$(FROM_FILE)") \
		$(if $(SERVICE),--service "$(SERVICE)") \
		$(if $(SYMPTOM),--symptom "$(SYMPTOM)") \
		$(if $(PROVIDER),--provider "$(PROVIDER)")

# Web server and Telegram bot in one process. Without the LLM:
# make receiver REPLAY=.state/diagnoses/02-rollout_undo.json
receiver: rbac-ready
	@$(AS_AGENT) REPLAY_DIAGNOSIS="$(REPLAY)" python receiver.py

# Optional: make webhook-test ARGS="--service cart --status resolved"
webhook-test:
	@python scripts/webhook_test.py $(ARGS)

chaos:
	python chaos.py $(ARGS)

undo:
	python chaos.py --undo

# make postmortem LATEST=1, or ALL=1, or INCIDENT=<id>
# Optional: IMPACT_START=2026-12-28T07:15:25+00:00 OUT=docs/postmortems
postmortem:
	@python scribe.py \
		$(if $(INCIDENT),--incident "$(INCIDENT)") \
		$(if $(LATEST),--latest) \
		$(if $(ALL),--all) \
		$(if $(IMPACT_START),--impact-start "$(IMPACT_START)") \
		$(if $(OUT),--out "$(OUT)")

# requirements.txt is the list people edit. This writes every exact version and
# hash to requirements.lock. Existing versions stay unless they must change.
UV_VERSION := 0.14.0
lock:
	@python -m venv .state/lock-venv
	@.state/lock-venv/bin/pip install -q --disable-pip-version-check uv==$(UV_VERSION)
	.state/lock-venv/bin/uv pip compile requirements.txt --quiet --generate-hashes \
		--python-version 3.12 --custom-compile-command "make lock" -o requirements.lock

# Needs no cluster and no LLM.
test:
	python -m pytest -q

# The code that decides, approves, writes and verifies needs 95%, the rest 80%.
SAFETY := core/policy.py,core/approval.py,core/identity.py,core/live_state.py
SAFETY := $(SAFETY),core/recommend.py,core/verifier.py,tools/write.py
SAFETY := $(SAFETY),tools/access.py,receiver.py
coverage:
	python -m pytest -q --cov --cov-report=
	python -m coverage report -m --include="$(SAFETY)" --fail-under=95
	python -m coverage report --format=total --fail-under=80

# Needs a running cluster, 'make shop-up' and 'make rbac-up'. Breaks and repairs
# two services. Only the fault injector uses the admin login.
smoke: rbac-ready
	@ADMIN_KUBECONFIG="$${KUBECONFIG:-$$HOME/.kube/config}" $(AS_AGENT) \
		python -m pytest -q -m cluster

# Fails if the agent changed after the evaluation freeze.
freeze-check:
	@python -m core.freeze

# make eval SET=dev REPEATS=2 MAX_RUNS=8. Run it again to resume.
eval:
	@python eval.py run --set "$(SET)" \
		$(if $(REPEATS),--repeats "$(REPEATS)") \
		$(if $(MAX_RUNS),--max-runs "$(MAX_RUNS)") \
		$(if $(MAX_TOKENS),--max-tokens "$(MAX_TOKENS)")

eval-report:
	@python eval.py report

# Offline attacks on the safety code. No cluster, no LLM.
attacks:
	@python eval.py attacks

# Everything up, from nothing or from a stopped cluster. Safe to repeat.
# REPLAY=1 uses a recorded answer, for when the LLM is down.
demo:
	@DEMO_REPLAY="$(REPLAY)" bash scripts/demo.sh up

# A random fault, or: make demo-break FAULT=2 SERVICE=cart
demo-break:
	@FAULT="$(FAULT)" SERVICE="$(SERVICE)" bash scripts/demo.sh break

demo-reset:
	@bash scripts/demo.sh reset

demo-down:
	@bash scripts/demo.sh down

lint:
	ruff check .

clean:
	rm -rf .pytest_cache .ruff_cache
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
