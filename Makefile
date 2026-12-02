# Payment Intelligence Ecosystem: developer commands (AGENTS.md section 6).
# Recipes use bash. From PowerShell or cmd on Windows, /bin/bash does not exist and make would
# fall back to cmd.exe; use the bash that comes with Git for Windows instead (found next to git).
ifeq ($(OS)$(MSYSTEM),Windows_NT)
  GIT_EXE := $(subst \,/,$(firstword $(shell where git)))
  GIT_ROOT := $(patsubst %/,%,$(dir $(patsubst %/,%,$(dir $(GIT_EXE)))))
  ifneq ($(wildcard $(GIT_ROOT)/usr/bin/bash.exe),)
    SHELL := $(GIT_ROOT)/usr/bin/bash.exe
    export PATH := $(GIT_ROOT)/usr/bin;$(PATH)
  else
    $(error bash not found: install Git for Windows, or run make from Git Bash)
  endif
else
  SHELL := /bin/bash
endif
.DEFAULT_GOAL := help

UV := $(shell command -v uv 2>/dev/null)
ifeq ($(UV),)
  # Fallback: venv + pip
  RUN := PATH="$(CURDIR)/.venv/bin:$$PATH"
else
  RUN := uv run --frozen
endif
CONFIG ?= projects/fraud-risk/configs/baseline.yaml
# POSTGRES_* from .env (never committed); defaults in code match compose.yaml.
-include .env
export POSTGRES_USER POSTGRES_PASSWORD POSTGRES_DB POSTGRES_PORT
# PYTHONPATH separator: ";" on Windows (OS=Windows_NT), ":" elsewhere.
SEP := $(if $(filter Windows_NT,$(OS)),;,:)
# Windows and WSL share this folder: keep the Windows uv environment apart from WSL's .venv.
ifeq ($(OS),Windows_NT)
  export UV_PROJECT_ENVIRONMENT ?= .venv-win
  # An editor may activate .venv (the WSL one); uv would warn on every command. Not needed here.
  unexport VIRTUAL_ENV
endif
export PYTHONPATH := shared/dataset-management$(SEP)shared/synthetic-generator$(SEP)shared/dashboard$(SEP)projects/fraud-risk$(SEP)projects/payment-reliability


.PHONY: help setup hooks lint test up down eda baseline baseline-final report leakage gbm gbm-final simulate db-init ingest kpi detect tune detect-plot detect-report dashboard calibration policy stability score-model score demo app bundle verify-demo slides-figures slides weekly kaggle-bundle

help:
	@echo "Targets: setup hooks lint test up down eda baseline baseline-final report leakage gbm gbm-final simulate db-init ingest kpi detect tune detect-plot detect-report dashboard calibration policy stability score-model score demo app bundle verify-demo"

setup:
ifeq ($(UV),)
	python3 -m venv .venv
	.venv/bin/pip install -U pip
	.venv/bin/pip install pandas pyarrow numpy scikit-learn pyyaml pydantic jsonschema 'psycopg[binary]' pytest pytest-cov ruff matplotlib
else
	uv sync
endif
	@$(MAKE) --no-print-directory hooks

# Git hooks in .githooks/ (commit-msg drops AI-tool attribution lines). Safe to run again.
hooks:
	@if git rev-parse --git-dir >/dev/null 2>&1; then git config core.hooksPath .githooks && echo "git hooks: .githooks"; fi

lint:
	$(RUN) ruff check .
	$(RUN) ruff format --check .

test:
	$(RUN) pytest --cov --cov-report=term-missing

up:
	@command -v docker >/dev/null 2>&1 || { echo "docker not found: install Docker Desktop and start it, then run make up again (README, section Chay demo)"; exit 1; }
	docker compose up -d --wait postgres

down:
	docker compose down

eda:
	$(RUN) python -m fraud_risk.eda.profile $(if $(wildcard $(CONFIG)),--config $(CONFIG),)

# Train + validation only; never touches test.
baseline:
	$(RUN) python -m fraud_risk.scripts.run_baseline --config $(CONFIG) --stage validation

# One-time test evaluation of a config the OWNER has frozen. FORCE=1 re-runs (logged warning).
baseline-final:
	$(RUN) python -m fraud_risk.scripts.run_baseline --config $(CONFIG) --stage final $(if $(FORCE),--force,)

# Charts + summary table from the latest run (or RUN_DIR=artifacts/runs/<run_id>[/test]).
report:
	$(RUN) python -m fraud_risk.scripts.plot_results $(if $(RUN_DIR),--run-dir $(RUN_DIR),)

# Stage E (stage-e-spec.md). leakage: validation only. gbm: validation; gbm-final: test once,
# config frozen by the OWNER.
GBM_CONFIG ?= projects/fraud-risk/configs/gbm.yaml
leakage:
	$(RUN) python -m fraud_risk.experiments.leakage

gbm:
	$(RUN) python -m fraud_risk.scripts.run_gbm --config $(GBM_CONFIG) --stage validation

gbm-final:
	$(RUN) python -m fraud_risk.scripts.run_gbm --config $(GBM_CONFIG) --stage final $(if $(FORCE),--force,)

# Stage G (stage-g-spec.md, ADR 0009): development data only (train + validation), exploratory.
calibration:
	$(RUN) python -m fraud_risk.experiments.calibration

policy:
	$(RUN) python -m fraud_risk.experiments.policy

stability:
	$(RUN) python -m fraud_risk.experiments.stability

# G08 batch scorer (development data only). score-model: fit on train, calibrate on V1, save to
# artifacts/models/. score: INPUT=<csv> (default: the label-free V3 sample) MODEL=<model folder>.
score-model:
	$(RUN) python -m fraud_risk.scoring.batch train

score:
	$(RUN) python -m fraud_risk.scoring.batch score $(if $(MODEL),--model-dir $(MODEL),) $(if $(INPUT),--input $(INPUT),)

# Synthetic payment events (Stage C). CONFIG defaults to the demo scenario.
SIM_CONFIG := $(if $(filter command line,$(origin CONFIG)),$(CONFIG),shared/synthetic-generator/configs/demo.yaml)
simulate:
	$(RUN) python -m synthetic_generator.cli --config $(SIM_CONFIG)

# Stage C ingestion into PostgreSQL (start it with `make up`).
db-init:
	$(RUN) python -m synthetic_generator.ingest --init-db

ingest:
	$(if $(SIM),,$(error SIM=<simulation_id> is required))
	$(RUN) python -m synthetic_generator.ingest --sim $(SIM)

# Stage D (stage-d-spec.md). KPIs need PostgreSQL with the simulation loaded (make ingest).
kpi:
	$(if $(SIM),,$(error SIM=<simulation_id> is required))
	$(RUN) python -m payment_reliability.cli kpi --sim $(SIM)

detect:
	$(RUN) python -m payment_reliability.cli detect $(if $(DETECTOR_CONFIG),--config $(DETECTOR_CONFIG),)

tune:
	$(RUN) python -m payment_reliability.cli tune $(if $(DETECTOR_CONFIG),--config $(DETECTOR_CONFIG),)

# RUN_DIR=artifacts/detections/<run_id>[/report] OUT=docs/assets/results/<name>.png
detect-plot:
	$(RUN) python -m payment_reliability.cli plot $(if $(RUN_DIR),--run-dir $(RUN_DIR),) $(if $(OUT),--out $(OUT),)

# One-time evaluation on the report simulation; config must be frozen by the OWNER.
detect-report:
	$(RUN) python -m payment_reliability.cli detect-report $(if $(DETECTOR_CONFIG),--config $(DETECTOR_CONFIG),) $(if $(FORCE),--force,)

# Stage F: static dashboard from artifacts/ (ADR 0007), written to artifacts/dashboard/index.html.
dashboard:
	$(RUN) python -m dashboard.build

# Slides and weekly report (XeLaTeX, MiKTeX or TeX Live). Figures read results/ and the tuning run only.
slides-figures:
	$(RUN) python docs/slides/make_figures.py

slides: slides-figures
	cd docs/slides && xelatex -interaction=nonstopmode -halt-on-error slides.tex >/dev/null && xelatex -interaction=nonstopmode -halt-on-error slides.tex >/dev/null && echo docs/slides/slides.pdf

weekly:
	cd docs/weekly/latex && xelatex -interaction=nonstopmode -halt-on-error $(or $(WEEK),2026-W46).tex >/dev/null && xelatex -interaction=nonstopmode -halt-on-error $(or $(WEEK),2026-W46).tex >/dev/null && cp $(or $(WEEK),2026-W46).pdf .. && echo docs/weekly/$(or $(WEEK),2026-W46).pdf

# Both products end to end with progress, results and a checklist (scripts/demo.py).
# Product 01 needs PostgreSQL (make up) and uses the TUNING simulation only; Product 02 needs the
# IEEE-CIS dataset and uses development data only. PRODUCT=01 or PRODUCT=02 runs one of them.
demo:
	@$(RUN) python scripts/demo.py $(if $(PRODUCT),--product $(PRODUCT),)

# Local web interface for both products, end to end (ADR 0012): http://127.0.0.1:8765/.
# Same steps and guards as make demo; PORT=... to change the port. Ctrl+C stops it.
app:
	$(RUN) python -m dashboard.app $(if $(PORT),--port $(PORT),)

# ADR 0010. verify-demo: fail with a clear message when the dashboard inputs are missing.
verify-demo:
	$(RUN) python scripts/verify_demo.py

# Copy the small summary files of one run to results/<run id>/ (committable, max 1 MB).
# RUN_DIR=artifacts/experiments/<id> or artifacts/runs/<id>. test/ and report/: OWNER only (OWNER_TEST=1).
bundle:
	$(if $(RUN_DIR),,$(error RUN_DIR=<run folder> is required))
	$(RUN) python scripts/bundle_results.py $(RUN_DIR) $(if $(OWNER_TEST),--owner-test,)

# Code-only zip for the Kaggle notebooks (projects/fraud-risk/notebooks). No dataset, no test results.
kaggle-bundle:
	$(RUN) python projects/fraud-risk/kaggle/build_code_bundle.py
