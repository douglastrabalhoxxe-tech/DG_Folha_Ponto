#!/bin/bash
# Instala/atualiza a unit folha-ponto.service no systemd.
# Uso: sudo bash scripts/linux/install_service.sh [BASE_DIR]
# NOTA: não embute credenciais; usa o diretório informado ou o do projeto.

set -euo pipefail

BASE_DIR="${1:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
UNIT_SRC="${BASE_DIR}/scripts/linux/folha-ponto.service.template"
UNIT_DST="/etc/systemd/system/folha-ponto.service"
VENV_PYTHON="${BASE_DIR}/.venv/bin/python"

if [ "$(id -u)" -ne 0 ]; then
  echo "Execute com sudo: sudo bash $0 [BASE_DIR]" >&2
  exit 1
fi

if [ ! -x "${VENV_PYTHON}" ]; then
  echo "Virtualenv não encontrada em ${VENV_PYTHON}. Crie antes: cd ${BASE_DIR} && python3 -m venv .venv" >&2
  exit 1
fi

if [ ! -f "${UNIT_SRC}" ]; then
  echo "Template da unit não encontrado em ${UNIT_SRC}" >&2
  exit 1
fi

sed -e "s|@BASE_DIR@|${BASE_DIR}|g" "${UNIT_SRC}" > "${UNIT_DST}"
systemctl daemon-reload
echo "Unit instalada: ${UNIT_DST}"
echo "Ativar no boot:  sudo systemctl enable --now folha-ponto.service"
echo "Verificar:       sudo systemctl status folha-ponto.service"
echo "Logs:           journalctl -u folha-ponto.service -n 20 --no-pager"
