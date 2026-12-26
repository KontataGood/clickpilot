#!/usr/bin/env bash
set -euo pipefail
export PYTHONPATH=src
python -m pytest -q tests/test_config*.py tests/test_hotkeys.py tests/test_entrypoint.py tests/test_boundaries.py
python -m ruff check --isolated --select E4,E7,E9,F,I run_clickpilot.py src/clickpilot/{config,hotkeys}.py tests/{conftest,test_config_characterization,test_clicker_lifecycle,test_window_isolated,test_entrypoint,test_boundaries}.py
python -m mypy --strict src/clickpilot/{config,hotkeys}.py tests/{test_entrypoint,test_boundaries}.py
