#!/usr/bin/env bash
set -euo pipefail
cd "${HAILA_PROJECT_DIR:-$HOME/HAILA}"
if [ -x .venv/bin/python ]; then
  HAILA_TEST_PYTHON="$PWD/.venv/bin/python"
else
  echo 'Ambiente .venv não encontrado. Ative o ambiente Python usado pelo make backend e execute: PYTHONPATH=backend python -m haila.smollm3_smoke'
  exit 1
fi
export USE_TF=0
export TRANSFORMERS_NO_TF=1
PYTHONPATH=backend "$HAILA_TEST_PYTHON" -m haila.smollm3_smoke "$@"
