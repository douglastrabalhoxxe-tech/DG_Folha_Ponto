#!/bin/bash
# Instala/atualiza a unit folha-ponto.service no systemd.
#
# Uso:
#   bash scripts/linux/install_service.sh [BASE_DIR]        # unit de USUARIO (padrao)
#   sudo bash scripts/linux/install_service.sh --system [BASE_DIR]   # unit de SISTEMA
#
# Padrao (sem sudo): grava em ~/.config/systemd/user/folha-ponto.service,
# habilita em default.target e tenta `loginctl enable-linger` para iniciar no
# boot sem login. Para um servidor multi-usuario, use --system.
# NOTA: nao embute credenciais; usa o diretorio informado ou o do projeto.

set -euo pipefail

usage() {
  sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'
}

SCOPE="user"
BASE_DIR=""
for arg in "$@"; do
  case "$arg" in
    --system) SCOPE="system" ;;
    --user) SCOPE="user" ;;
    -h|--help) usage; exit 0 ;;
    -*) echo "Opcao desconhecida: $arg" >&2; usage; exit 2 ;;
    *) BASE_DIR="$arg" ;;
  esac
done

BASE_DIR="${BASE_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
VENV_PYTHON="${BASE_DIR}/.venv/bin/python"

if [ ! -x "${VENV_PYTHON}" ]; then
  echo "Virtualenv nao encontrada em ${VENV_PYTHON}. Crie antes: cd ${BASE_DIR} && python3 -m venv .venv" >&2
  exit 1
fi

if [ "${SCOPE}" = "system" ]; then
  UNIT_SRC="${BASE_DIR}/scripts/linux/folha-ponto.service.template"
  UNIT_DST="/etc/systemd/system/folha-ponto.service"
  if [ "$(id -u)" -ne 0 ]; then
    echo "Escopo --system exige root: sudo bash $0 --system [BASE_DIR]" >&2
    exit 1
  fi
else
  UNIT_SRC="${BASE_DIR}/scripts/linux/folha-ponto.user.service.template"
  UNIT_DST="${HOME}/.config/systemd/user/folha-ponto.service"
fi

if [ ! -f "${UNIT_SRC}" ]; then
  echo "Template da unit nao encontrado em ${UNIT_SRC}" >&2
  exit 1
fi

mkdir -p "$(dirname "${UNIT_DST}")"
sed -e "s|@BASE_DIR@|${BASE_DIR}|g" "${UNIT_SRC}" > "${UNIT_DST}"

if [ "${SCOPE}" = "system" ]; then
  systemctl daemon-reload
  systemctl enable --now folha-ponto.service
  echo "Unit de sistema instalada: ${UNIT_DST}"
  echo "Status:  sudo systemctl status folha-ponto.service"
  echo "Logs:    journalctl -u folha-ponto.service -n 20 --no-pager"
else
  systemctl --user daemon-reload
  systemctl --user enable --now folha-ponto.service
  echo "Unit de usuario instalada: ${UNIT_DST}"
  if command -v loginctl >/dev/null 2>&1; then
    if loginctl enable-linger "${USER}" 2>/dev/null; then
      echo "Linger habilitado para ${USER}: a unit inicia no boot sem login."
    else
      echo "Aviso: nao foi possivel habilitar linger; rode: sudo loginctl enable-linger ${USER}" >&2
    fi
  fi
  echo "Status:  systemctl --user status folha-ponto.service"
  echo "Logs:    journalctl --user -u folha-ponto.service -n 20 --no-pager"
fi
