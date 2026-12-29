#!/usr/bin/env bash
set -euo pipefail

export MYPYPATH=.
uv run ruff check .
uv run mypy --explicit-package-bases app tests
uv run pytest -q
