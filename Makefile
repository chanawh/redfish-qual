.PHONY: setup test demo clean

setup:
	python3 -m venv .venv
	.venv/bin/pip install -e . pytest

test:
	.venv/bin/python -m pytest -q

demo:
	.venv/bin/python scripts/run_demo.py

clean:
	rm -rf .pytest_cache redfish-qual-out
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
