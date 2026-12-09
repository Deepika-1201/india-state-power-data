PY := .venv/bin/python
RUN := PYTHONPATH=src $(PY) -m powerdata

.PHONY: setup fetch run status demo analyze forecast test all clean

setup:            ## create the virtualenv and install pinned dependencies
	python3 -m venv .venv
	$(PY) -m pip install -r requirements.txt

fetch:            ## optional: download fresh raw files from the live websites into data/samples
	$(RUN) fetch

run:              ## landing -> bronze -> silver -> gold (safe to repeat)
	$(RUN) run

status:
	$(RUN) status

demo:             ## offline rerun / late file / correction / stale version / corrupt file demonstration
	$(RUN) demo

analyze: run      ## example analytical results -> reports/analysis.md
	$(RUN) analyze

forecast: run     ## MCP backtest, ablation and next-day forecast -> reports/forecast_report.md
	$(RUN) forecast

test:
	$(PY) -m pytest -q

all: run demo analyze forecast test

clean:            ## delete generated warehouses (samples and reports are kept)
	rm -rf warehouse
