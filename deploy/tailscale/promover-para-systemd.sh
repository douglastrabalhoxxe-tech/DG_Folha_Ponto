#!/usr/bin/env bash
# Promove a instancia manual do Folha Ponto para a unit systemd de usuario.
#
# Contexto: quando o app foi iniciado a mao (`python app.py` em um terminal),
# ele ocupa a porta 5000 e a unit `folha-ponto.service` nao consegue subir.
# Este script encerra somente o processo manual que esta na porta, recarrega o
# systemd, garante o enable e reinicia a unit, conferindo /health no final.
#
# Nao toca em banco, dados, `.env` ou configuracoes. Nao usa sudo.
# Uso:  bash deploy/tailscale/promover-para-systemd.sh
set -euo pipefail

UNIT="folha-ponto.service"
PORT="5000"
HEALTH="http://127.0.0.1:${PORT}/health"

if ! command -v systemctl >/dev/null 2>&1; then
  echo "ERRO: systemctl nao encontrado." >&2
  exit 1
fi

if ! command -v ss >/dev/null 2>&1; then
  echo "ERRO: 'ss' (iproute2) nao encontrado; sem ele nao da para identificar a porta." >&2
  exit 1
fi

echo "== 1/4 verificando instancias na porta ${PORT} =="
mapfile -t pids < <(
  ss -lptnH "sport = :${PORT}" 2>/dev/null \
    | grep -oE 'pid=[0-9]+' | cut -d= -f2 | sort -u || true
)

unit_ja_rodando=false
encerrados=0
for pid in "${pids[@]:-}"; do
  [[ -z "${pid}" ]] && continue
  cgroup="$(cat "/proc/${pid}/cgroup" 2>/dev/null || true)"
  if [[ "${cgroup}" == *"${UNIT}"* ]]; then
    echo "  pid=${pid} ja pertence a ${UNIT}; unit ja esta no comando"
    unit_ja_rodando=true
    continue
  fi
  echo "  pid=${pid} manual (cgroup: ${cgroup##*:}); enviando SIGTERM"
  kill -TERM "${pid}" 2>/dev/null || true
  encerrados=$((encerrados + 1))
done
[[ "${encerrados}" -eq 0 ]] && echo "  nenhum processo manual encontrado"

if [[ "${unit_ja_rodando}" == true ]]; then
  echo "== 2/4 unit ja rodando; pulando espera de porta livre =="
else
  echo "== 2/4 aguardando a porta ${PORT} liberar =="
  for _ in $(seq 1 30); do
    if ! ss -lntH "sport = :${PORT}" 2>/dev/null | grep -q .; then
      echo "  porta livre"
      break
    fi
    sleep 0.5
  done
  if ss -lntH "sport = :${PORT}" 2>/dev/null | grep -q .; then
    echo "ERRO: porta ${PORT} continua ocupada; nada foi reiniciado." >&2
    ss -lptnH "sport = :${PORT}" >&2 || true
    exit 1
  fi
fi

echo "== 3/4 daemon-reload + enable + restart ${UNIT} =="
systemctl --user daemon-reload
systemctl --user enable "${UNIT}" >/dev/null 2>&1 || true
systemctl --user restart "${UNIT}"

echo "== 4/4 aguardando /health =="
for _ in $(seq 1 40); do
  code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 2 "${HEALTH}" 2>/dev/null || true)"
  if [[ "${code}" == "200" ]]; then
    pid="$(ss -lptnH "sport = :${PORT}" 2>/dev/null | grep -oE 'pid=[0-9]+' | cut -d= -f2 | head -1)"
    echo "  /health 200 (pid=${pid:-?})"
    echo
    echo "OK: app agora roda sob ${UNIT} e sobe junto com o Linux (enable + linger)."
    exit 0
  fi
  sleep 0.5
done

echo "ERRO: a unit subiu mas /health nao respondeu 200." >&2
echo "Diagnostico: systemctl --user status ${UNIT}  |  journalctl --user -u ${UNIT} -n 50" >&2
exit 1
