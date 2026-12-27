#!/usr/bin/env bash
set -euo pipefail
export PYTHONPATH=src
python -m pytest -q tests/test_config*.py tests/test_hotkeys.py tests/test_entrypoint.py tests/test_boundaries.py tests/test_rollback_probe.py tests/test_timer_summary.py
python -m ruff check --isolated --select E4,E7,E9,F,I run_clickpilot.py src/clickpilot/{config,hotkeys}.py tests/{conftest,test_config_characterization,test_config_rollback,test_clicker_lifecycle,test_window_isolated,test_entrypoint,test_timer_summary,test_rollback_probe,test_boundaries}.py tools/{benchmark_clicker,compare_timer_modes,measure_session,probe_rollback,summarize_timer}.py
MYPYPATH=src python -m mypy --explicit-package-bases --strict src/clickpilot/{config,hotkeys}.py tests/{test_entrypoint,test_timer_summary,test_rollback_probe,test_boundaries,test_config_rollback}.py tools/{probe_rollback,summarize_timer}.py

# The pure slice must not rely on the desktop stubs in tests/conftest.py.
python -m pytest -q --noconftest tests/core
python -m ruff check --isolated --select E4,E7,E9,F,I src/clickpilot/core tests/core
MYPYPATH=src python -m mypy --explicit-package-bases --strict src/clickpilot/core tests/core
