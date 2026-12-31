#!/usr/bin/env bash
set -euo pipefail

tenant="${1:?Uso: $0 <tenant>}"
env_file="/etc/folha-ponto/${tenant}.env"
app_root="/opt/folha-ponto"
venv="${app_root}/.venv/bin/python"

if [[ ! -r "${env_file}" ]]; then
    echo "Arquivo de ambiente nao encontrado ou sem leitura: ${env_file}" >&2
    exit 1
fi

if [[ "${EUID}" -eq 0 ]]; then
    exec runuser -u folhaponto -- /bin/bash -c \
        "set -a; . $(printf '%q' "${env_file}"); set +a; cd $(printf '%q' "${app_root}"); $(printf '%q' "${venv}") -c 'from servicos.backup_service import backup_db; print(backup_db())'"
else
    set -a
    . "${env_file}"
    set +a
    cd "${app_root}"
    "${venv}" -c 'from servicos.backup_service import backup_db; print(backup_db())'
fi