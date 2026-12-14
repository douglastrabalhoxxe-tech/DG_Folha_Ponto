#!/usr/bin/env bash
# run-full-tests-kaggle.sh — dispara a bateria completa no Kaggle
# Uso: ./scripts/kaggle/run-full-tests-kaggle.sh [--no-wait] [--skip-dataset-push] [--skip-kernel-push] [--timeout SEGUNDOS] [--poll-interval SEGUNDOS]
# O script usa o runner local só para orquestração; a suíte pesada roda no kernel do Kaggle.

set -euo pipefail

NO_WAIT=false
SKIP_DATASET_PUSH=false
SKIP_KERNEL_PUSH=false
TIMEOUT=27000
POLL_INTERVAL=60

while [[ $# -gt 0 ]]; do
    case "$1" in
        --no-wait) NO_WAIT=true ;;
        --skip-dataset-push) SKIP_DATASET_PUSH=true ;;
        --skip-kernel-push) SKIP_KERNEL_PUSH=true ;;
        --timeout) TIMEOUT="${2:-}"; shift ;;
        --poll-interval) POLL_INTERVAL="${2:-}"; shift ;;
        *) echo "Opção desconhecida: $1" >&2; exit 1 ;;
    esac
    shift
done

# Token Kaggle: env var ou ~/.kaggle/access_token
if [[ -z "${KAGGLE_API_TOKEN:-}" ]]; then
    if [[ -f "$HOME/.kaggle/access_token" ]]; then
        export KAGGLE_API_TOKEN="$(cat "$HOME/.kaggle/access_token" | tr -d '\n\r')"
    fi
fi
if [[ -z "${KAGGLE_API_TOKEN:-}" ]]; then
    echo "ERRO: KAGGLE_API_TOKEN não definido. Configure em ~/.kaggle/access_token ou exporte a variável." >&2
    exit 1
fi

REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
SCRIPT_PATH="$REPO_ROOT/scripts/kaggle/push_cloud_tests.py"
if [[ ! -f "$SCRIPT_PATH" ]]; then
    echo "ERRO: Script não encontrado: $SCRIPT_PATH" >&2
    exit 1
fi

ARGS=("--work-dir" "${TMPDIR:-/tmp}/dgfp-kaggle" "--timeout" "$TIMEOUT" "--poll-interval" "$POLL_INTERVAL")
$NO_WAIT && ARGS+=("--no-wait")
$SKIP_DATASET_PUSH && ARGS+=("--skip-dataset-push")
$SKIP_KERNEL_PUSH && ARGS+=("--skip-kernel-push")

echo "=== DG Folha Ponto — Bateria completa no Kaggle ==="
echo "Repo:   $REPO_ROOT"
echo "Script: $SCRIPT_PATH"
echo "Args:   ${ARGS[*]}"
echo

python "$SCRIPT_PATH" "${ARGS[@]}"
EXIT_CODE=$?

if [[ $EXIT_CODE -ne 0 ]]; then
    echo "Execução falhou (exit $EXIT_CODE). Veja logs em ${TMPDIR:-/tmp}/dgfp-kaggle/artifacts/logs/" >&2
    exit $EXIT_CODE
fi

SUMMARY="${TMPDIR:-/tmp}/dgfp-kaggle/artifacts/summary.json"
if [[ -f "$SUMMARY" ]]; then
    echo
    echo "=== Resumo (summary.json) ==="
    python - "$SUMMARY" <<'PY'
import json, sys
with open(sys.argv[1], encoding="utf-8") as f:
    d = json.load(f)
print(f"all_ok={d.get('all_ok')}")
print(f"failed_steps={d.get('failed_steps')}")
print(f"elapsed_seconds={d.get('elapsed_seconds')}")
PY
fi

echo
echo "Artefatos em: ${TMPDIR:-/tmp}/dgfp-kaggle/artifacts"