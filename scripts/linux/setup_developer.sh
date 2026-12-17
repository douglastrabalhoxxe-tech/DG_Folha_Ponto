#!/usr/bin/env bash
# Setup do ambiente de desenvolvimento Linux para o DG Folha Ponto.
# Uso:
#   bash scripts/linux/setup_developer.sh
# Requisitos: python3 (>= 3.10), pip, internet para pip install.

set -euo pipefail

APP_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "${APP_ROOT}"

echo "==> APP_ROOT=${APP_ROOT}"

# ---- 1. Python virtualenv ------------------------------------------------
if ! command -v python3 >/dev/null 2>&1; then
  echo "ERRO: python3 não encontrado. Instale-o antes (ex.: sudo apt install python3 python3-venv)." >&2
  exit 1
fi

if [[ ! -d "${APP_ROOT}/.venv" ]]; then
  echo "==> Criando virtualenv em .venv/"
  python3 -m venv "${APP_ROOT}/.venv"
else
  echo "==> Virtualenv já existe; reutilizando .venv/"
fi

PIP="${APP_ROOT}/.venv/bin/pip"
PY="${APP_ROOT}/.venv/bin/python"

# ---- 2. Dependências ------------------------------------------------------
echo "==> Atualizando pip"
"${PIP}" install --upgrade pip >/dev/null

if [[ -f "${APP_ROOT}/requirements.txt" ]]; then
  echo "==> Instalando requirements.txt"
  "${PIP}" install -r "${APP_ROOT}/requirements.txt"
else
  echo "ERRO: requirements.txt não encontrado em ${APP_ROOT}" >&2
  exit 1
fi

# ---- 3. Arquivos de configuração exemplo ---------------------------------
if [[ ! -f "${APP_ROOT}/.env" ]]; then
  echo "==> Copiando .env.example para .env (ajuste os valores antes de usar)"
  cp "${APP_ROOT}/.env.example" "${APP_ROOT}/.env"
  echo "    IMPORTANTE: edite .env e substitua os placeholders por segredos seus."
fi
if [[ ! -f "${APP_ROOT}/config.ini" ]]; then
  echo "==> Copiando config.ini.example para config.ini (ajuste a porta/segredos)"
  cp "${APP_ROOT}/config.ini.example" "${APP_ROOT}/config.ini"
fi

mkdir -p "${APP_ROOT}/dados" "${APP_ROOT}/dados/backup"

# ---- 4. Inicialização mínima ------------------------------------------------
echo "==> Validando boot sintético (schema + migrações)"
"${PY}" - <<'PY'
import os
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_ALLOW_MEMORY_RATELIMIT", "1")
os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "<senha-admin-de-teste>")

from nucleo.database import set_db_path_for_testing, init_db
import tempfile
tmpdir = tempfile.mkdtemp(prefix="folha-setup-")
set_db_path_for_testing(os.path.join(tmpdir, "setup-test.db"))
init_db()
print("    OK — boot sintético aprovado")
PY

# ---- 5. Próximos passos --------------------------------------------------
cat <<EOF

Pronto! Você tem agora:
  .venv/         — ambiente isolado (não commitado)
  .env           — configuração local (também gitignored)
  config.ini     — configuração local (também gitignored)
  dados/         — banco de desenvolvimento (gitignored)

Para subir a aplicação:
  source .venv/bin/activate
  python app.py

Para rodar os testes:
  FOLHA_PONTO_DISABLE_REDIS=1 .venv/bin/python -m pytest -q

IMPORTANTE: nunca commite .env, config.ini, dados/ ou qualquer segredo.
EOF
