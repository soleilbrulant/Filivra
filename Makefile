.PHONY: check check-ui apple

check:
	.venv/bin/python -m pytest -q
	.venv/bin/python -m ruff check .
	.venv/bin/python -m ruff format --check src tests experiments
	.venv/bin/python -m pip --no-cache-dir --disable-pip-version-check check

check-ui:
	node --check src/financial_evidence_engine/static/app.js
	node --check src/financial_evidence_engine/static/research.js
	node --check src/financial_evidence_engine/static/ui.js
	node --test tests/test_dashboard_ui.mjs

apple: evidence/bin/fee-apple

evidence/bin/fee-apple: native/Planner.swift
	mkdir -p evidence/bin evidence/build/module-cache evidence/build/tmp
	TMPDIR="$(CURDIR)/evidence/build/tmp" swiftc -parse-as-library \
		-module-cache-path "$(CURDIR)/evidence/build/module-cache" $< -o $@
