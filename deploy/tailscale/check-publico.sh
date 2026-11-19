#!/usr/bin/env bash
# Verificacao SOMENTE LEITURA da publicacao via Tailscale Funnel.
#
# Uso:
#   bash deploy/tailscale/check-publico.sh [URL]
#   CHECK_TIMEOUT=20 bash deploy/tailscale/check-publico.sh https://ponto.tail4df93c.ts.net
#
# Nao autentica, nao altera estado, nao escreve em disco. Faz apenas GET/HEAD.
# Codigo de saida 0 = tudo essencial passou; 1 = pelo menos um item falhou.

set -uo pipefail

BASE_URL="${1:-https://ponto.tail4df93c.ts.net}"
BASE_URL="${BASE_URL%/}"
TIMEOUT="${CHECK_TIMEOUT:-15}"
LOCAL_URL="${CHECK_LOCAL_URL:-http://127.0.0.1:5000}"

HOST="${BASE_URL#*://}"
HOST="${HOST%%/*}"

falhas=0
avisos=0

ok()    { printf '  [ok]    %s\n' "$*"; }
warn()  { printf '  [aviso] %s\n' "$*"; avisos=$((avisos + 1)); }
fail()  { printf '  [falha] %s\n' "$*"; falhas=$((falhas + 1)); }
titulo(){ printf '\n== %s ==\n' "$*"; }

# GET que devolve apenas o codigo HTTP (000 em falha de conexao).
http_code() {
    curl -sS -o /dev/null --max-time "$TIMEOUT" -w '%{http_code}' "$@" 2>/dev/null || echo '000'
}

headers_of() {
    curl -sS -D - -o /dev/null --max-time "$TIMEOUT" "$@" 2>/dev/null || true
}

header_value() {
    # $1 = dump de cabecalhos, $2 = nome (case-insensitive)
    printf '%s' "$1" | tr -d '\r' | awk -v alvo="$(printf '%s' "$2" | tr '[:upper:]' '[:lower:]')" '
        BEGIN { IGNORECASE = 1 }
        index(tolower($0), alvo ":") == 1 { sub(/^[^:]*:[ ]*/, ""); print; exit }
    '
}

printf 'Auditoria de publicacao: %s (host: %s)\n' "$BASE_URL" "$HOST"

titulo '1. Saude da aplicacao'
saude_body="$(curl -sS --max-time "$TIMEOUT" "$BASE_URL/health" 2>/dev/null || true)"
saude_code="$(http_code "$BASE_URL/health")"
if [ "$saude_code" = "200" ]; then
    if printf '%s' "$saude_body" | grep -q '"status"[[:space:]]*:[[:space:]]*"ok"'; then
        ok "/health 200 e status=ok"
    else
        warn "/health 200, mas corpo inesperado: ${saude_body:0:120}"
    fi
else
    fail "/health respondeu $saude_code (esperado 200)"
fi

titulo '2. Cabecalhos de seguranca'
home_headers="$(headers_of "$BASE_URL/")"
if [ -z "$home_headers" ]; then
    fail "sem resposta de cabecalhos em $BASE_URL/"
else
    for par in 'X-Content-Type-Options:nosniff' 'Referrer-Policy:' 'X-Frame-Options:'; do
        nome="${par%%:*}"
        valor="$(header_value "$home_headers" "$nome")"
        if [ -n "$valor" ]; then
            ok "$nome: $valor"
        else
            fail "$nome ausente"
        fi
    done

    hsts="$(header_value "$home_headers" 'Strict-Transport-Security')"
    if [ -n "$hsts" ]; then
        ok "Strict-Transport-Security: $hsts"
    else
        warn "sem HSTS (o proxy pode nao enviar X-Forwarded-Proto; nao ligue FORCE_HTTPS sem confirmar)"
    fi

    csp="$(header_value "$home_headers" 'Content-Security-Policy')"
    if [ -n "$csp" ]; then
        ok "Content-Security-Policy presente"
    else
        warn "sem CSP (FOLHA_PONTO_ENABLE_CSP pode estar desligado)"
    fi
fi

titulo '3. Sessao e cookie Secure'
login_headers="$(headers_of "$BASE_URL/app/funcionario/login")"
login_code="$(http_code "$BASE_URL/app/funcionario/login")"
if [ "$login_code" = "200" ] || [ "$login_code" = "302" ]; then
    ok "pagina de login respondeu $login_code"
else
    fail "pagina de login respondeu $login_code"
fi
cookie_line="$(printf '%s' "$login_headers" | tr -d '\r' | grep -i '^set-cookie:' | head -1 || true)"
if [ -n "$cookie_line" ]; then
    if printf '%s' "$cookie_line" | grep -qi ';[[:space:]]*secure'; then
        ok "cookie de sessao com flag Secure"
    else
        fail "cookie de sessao SEM flag Secure (COOKIE_SECURE=1 aplicado?)"
    fi
    if printf '%s' "$cookie_line" | grep -qi 'httponly'; then
        ok "cookie de sessao HttpOnly"
    else
        warn "cookie de sessao sem HttpOnly"
    fi
    if printf '%s' "$cookie_line" | grep -qi 'samesite'; then
        ok "cookie de sessao com SameSite"
    else
        warn "cookie de sessao sem SameSite"
    fi
    if printf '%s' "$cookie_line" | grep -qi 'domain='; then
        warn "cookie com Domain explicito em host unico"
    fi
else
    warn "login nao devolveu Set-Cookie (talvez precise de CSRF/POST); flag Secure nao verificada"
fi

titulo '4. PWA (manifest e service worker)'
manifest_body="$(curl -sS --max-time "$TIMEOUT" "$BASE_URL/static/ponto_tec_corte_manifest.webmanifest" 2>/dev/null || true)"
manifest_code="$(http_code "$BASE_URL/static/ponto_tec_corte_manifest.webmanifest")"
if [ "$manifest_code" = "200" ] && printf '%s' "$manifest_body" | grep -q '"start_url"'; then
    ok "manifest servido (200)"
    for campo in '"id"' '"scope"' '"display"' '"icons"'; do
        if printf '%s' "$manifest_body" | grep -q "$campo"; then
            ok "manifest contem $campo"
        else
            warn "manifest sem $campo"
        fi
    done
else
    fail "manifest respondeu $manifest_code ou sem start_url"
fi

sw_headers="$(headers_of "$BASE_URL/app/funcionario/sw.js")"
sw_code="$(http_code "$BASE_URL/app/funcionario/sw.js")"
if [ "$sw_code" = "200" ]; then
    ok "service worker respondendo 200"
    sw_scope="$(header_value "$sw_headers" 'Service-Worker-Allowed')"
    if [ -n "$sw_scope" ]; then
        ok "Service-Worker-Allowed: $sw_scope"
    else
        warn "service worker sem Service-Worker-Allowed (push no iOS pode falhar)"
    fi
else
    fail "service worker respondeu $sw_code"
fi

titulo '5. Origem publica e Host'
http_publico="$(http_code "http://$HOST/health")"
if [ "$http_publico" = "000" ]; then
    ok "porta 80 nao publicada (esperado no Funnel)"
else
    warn "http://$HOST respondeu $http_publico (Funnel deveria expor apenas 443)"
fi

host_forjado="$(http_code -H 'Host: exemplo-invalido.test' "$LOCAL_URL/health")"
if [ "$host_forjado" = "400" ] || [ "$host_forjado" = "421" ]; then
    ok "Host alheio recusado na origem ($host_forjado)"
elif [ "$host_forjado" = "000" ]; then
    warn "app local nao respondeu em $LOCAL_URL (pulando teste de Host)"
else
    warn "Host alheio retornou $host_forjado na origem (esperado 400/421)"
fi

titulo 'Resumo'
printf '  falhas: %d | avisos: %d\n' "$falhas" "$avisos"
if [ "$falhas" -gt 0 ]; then
    printf '  resultado: REPROVADO\n'
    exit 1
fi
printf '  resultado: OK\n'
exit 0
