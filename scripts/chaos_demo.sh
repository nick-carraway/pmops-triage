#!/usr/bin/env bash
set -euo pipefail

bash scripts/check.sh
git status --short
git log --oneline -n 10
