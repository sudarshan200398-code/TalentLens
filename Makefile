PY ?= .venv/bin/python

.PHONY: install data ingest test eval demo serve clean
install:
	python3 -m venv .venv && .venv/bin/pip install -e ".[llm,graph,api,dev]"
data:
	$(PY) scripts/generate_sample_data.py
ingest:
	$(PY) -m hr_agent.cli ingest data/resumes
test:
	$(PY) -m pytest
eval:
	$(PY) eval/run_eval.py
demo: ingest
	$(PY) -m hr_agent.cli ask "Top 3 candidates for JD-002"
	$(PY) -m hr_agent.cli ask "Find Python developers in Bangalore with 5+ years"
serve:
	$(PY) -m hr_agent.cli serve
clean:
	rm -rf data/runtime data/tracker/*.xlsx eval/reports/*
