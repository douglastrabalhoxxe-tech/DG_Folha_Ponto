#!/usr/bin/env bash
set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
    echo "Execute como root: sudo bash $0" >&2
    exit 1
fi

app_root="/opt/folha-ponto"
control_tenant="painel"
control_port="5000"

read -r -p "Dominio do painel de controle (ex.: painel.exemplo.com): " control_domain
read -r -p "E-mail para o Certbot (deixe vazio para registrar sem e-mail): " certbot_email
read -r -s -p "Senha inicial do admin do painel: " admin_password
echo

if [[ -z "${control_domain}" || -z "${admin_password}" ]]; then
    echo "Dominio e senha inicial sao obrigatorios." >&2
    exit 1
fi
if [[ ! "${control_port}" =~ ^[0-9]+$ ]]; then
    echo "Porta invalida." >&2
    exit 1
fi

apt-get update
apt-get install -y python3.12 python3.12-venv python3-pip nginx certbot python3-certbot-nginx sqlite3 ufw

if ! id folhaponto >/dev/null 2>&1; then
    useradd --system --home /var/lib/folha-ponto --shell /usr/sbin/nologin folhaponto
fi

install -d -o folhaponto -g folhaponto /var/lib/folha-ponto /var/backups/folha-ponto
install -d -o folhaponto -g folhaponto "${app_root}/static/branding" "${app_root}/runtime"
touch "${app_root}/config.ini"
chown root:folhaponto "${app_root}/config.ini"
chmod 0664 "${app_root}/config.ini"
install -d -o folhaponto -g folhaponto "/var/lib/folha-ponto/tenants/${control_tenant}/dados/backup"
install -d -o folhaponto -g folhaponto "/var/lib/folha-ponto/tenants/${control_tenant}/runtime"
install -d -o folhaponto -g folhaponto "/var/lib/folha-ponto/tenants/${control_tenant}/documentacao"
install -d /etc/folha-ponto

if [[ ! -d "${app_root}/.venv" ]]; then
    python3.12 -m venv "${app_root}/.venv"
fi
"${app_root}/.venv/bin/pip" install --upgrade pip
"${app_root}/.venv/bin/pip" install -r "${app_root}/requirements.txt"

control_data="/var/lib/folha-ponto/tenants/${control_tenant}"
cat > "/etc/folha-ponto/${control_tenant}.env" <<EOF
FLASK_ENV=production
FOLHA_PONTO_PORT=${control_port}
FOLHA_PONTO_DB=${control_data}/dados/folha_ponto.db
FOLHA_PONTO_BACKUP_DIR=${control_data}/dados/backup
FOLHA_PONTO_ALLOWED_PATH_ROOTS=${control_data}
FOLHA_PONTO_AUDIT_LOG_DIR=${control_data}/runtime/audit
FOLHA_PONTO_SECRET=$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')
FOLHA_PONTO_FIELD_KEY=$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')
FOLHA_PONTO_BACKUP_KEY=$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')
FOLHA_PONTO_AUDIT_KEY=$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')
FOLHA_PONTO_TRUST_PROXY=1
FOLHA_PONTO_COOKIE_SECURE=1
FOLHA_PONTO_FORCE_HTTPS=0
FOLHA_PONTO_FORCE_HSTS=1
FOLHA_PONTO_TRUSTED_HOSTS=${control_domain}
WAITRESS_THREADS=4
FOLHA_PONTO_USE_WAITRESS=1
FOLHA_PONTO_ENABLE_JOBS=1
FOLHA_PONTO_ENABLE_SCHEDULER=1
FOLHA_PONTO_JOB_POLL_SECONDS=5
FOLHA_PONTO_DISABLE_REDIS=1
FOLHA_PONTO_ALLOW_MEMORY_RATELIMIT=1
FOLHA_PONTO_DEMO_MODE=0
EOF
chown root:root "/etc/folha-ponto/${control_tenant}.env"
chmod 0600 "/etc/folha-ponto/${control_tenant}.env"

control_field_key="$(sed -n 's/^FOLHA_PONTO_FIELD_KEY=//p' "/etc/folha-ponto/${control_tenant}.env" | head -n1)"
cat > /etc/folha-ponto/provisioner.env <<EOF
FOLHA_PONTO_DB=${control_data}/dados/folha_ponto.db
FOLHA_PONTO_FIELD_KEY=${control_field_key}
FOLHA_PONTO_PROVISIONER_INTERVAL=5
FOLHA_PONTO_CERTBOT_EMAIL=${certbot_email}
FOLHA_PONTO_TENANT_REDIS_URL=redis://127.0.0.1:6379/0
FOLHA_PONTO_TENANT_RATELIMIT_STORAGE_URI=redis://127.0.0.1:6379/1
EOF
chmod 0600 /etc/folha-ponto/provisioner.env

install -m 0644 "${app_root}/deploy/oracle/folha-ponto@.service" /etc/systemd/system/
install -m 0644 "${app_root}/deploy/oracle/folha-ponto-provisioner.service" /etc/systemd/system/
systemctl daemon-reload

sed \
    -e "s/ponto.empresa1.example.com/${control_domain}/g" \
    -e "s/127.0.0.1:5000/127.0.0.1:${control_port}/g" \
    "${app_root}/deploy/oracle/nginx-site.conf" > "/etc/nginx/sites-available/folha-ponto-${control_tenant}"
ln -sfn "/etc/nginx/sites-available/folha-ponto-${control_tenant}" "/etc/nginx/sites-enabled/folha-ponto-${control_tenant}"
nginx -t

FOLHA_PONTO_DB="${control_data}/dados/folha_ponto.db" \
FOLHA_PONTO_BACKUP_DIR="${control_data}/dados/backup" \
FOLHA_PONTO_ALLOWED_PATH_ROOTS="${control_data}" \
FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD="${admin_password}" \
FOLHA_PONTO_DISABLE_REDIS=1 \
"${app_root}/.venv/bin/python" -c "from app import create_app; create_app({'TESTING': False})" >/tmp/folha-ponto-bootstrap.log 2>&1 || {
    cat /tmp/folha-ponto-bootstrap.log >&2
    exit 1
}
chown -R folhaponto:folhaponto "${control_data}"

systemctl enable --now "folha-ponto@${control_tenant}"
systemctl enable --now folha-ponto-provisioner

ufw allow OpenSSH
ufw allow 'Nginx Full'
ufw --force enable

if [[ -n "${certbot_email}" ]]; then
    certbot --nginx -d "${control_domain}" --non-interactive --agree-tos -m "${certbot_email}" --redirect
else
    certbot --nginx -d "${control_domain}" --non-interactive --agree-tos --register-unsafely-without-email --redirect
fi

echo
echo "Painel de controle: https://${control_domain}/admin/tenants"
echo "Login inicial: admin / (senha informada)"
echo "Os tenants criados pela pagina serao provisionados automaticamente."
EOF
chmod 0750 deploy/oracle/bootstrap-oracle.sh