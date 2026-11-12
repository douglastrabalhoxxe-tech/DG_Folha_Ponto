#!/usr/bin/env bash
set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
    echo "Execute como root: sudo $0" >&2
    exit 1
fi

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
app_root="$(cd "${script_dir}/../.." && pwd)"
if [[ -n "${FOLHA_PONTO_SERVICE_USER:-}" ]]; then
    service_user="${FOLHA_PONTO_SERVICE_USER}"
else
    service_user="${SUDO_USER:-}"
    if [[ -z "${service_user}" || "${service_user}" == "root" ]]; then
        service_user="$(stat -c '%U' "${app_root}")"
    fi
fi
service_group="${FOLHA_PONTO_SERVICE_GROUP:-$(id -gn "${service_user}")}"
tenants_root="${FOLHA_PONTO_TENANTS_ROOT:-/var/lib/folha-ponto/tenants}"
env_dir="${FOLHA_PONTO_ENV_DIR:-/etc/folha-ponto}"

if [[ ! -x "${app_root}/.venv/bin/python" ]]; then
    echo "Ambiente virtual ausente em ${app_root}/.venv." >&2
    exit 1
fi

env_file="${app_root}/.env"
if [[ ! -f "${env_file}" ]]; then
    echo "Arquivo ${env_file} nao encontrado." >&2
    exit 1
fi

field_key="$(sed -n 's/^FOLHA_PONTO_FIELD_KEY=//p' "${env_file}" | head -n1)"
control_db="$(sed -n 's/^FOLHA_PONTO_DB=//p' "${env_file}" | head -n1)"
control_db="${control_db:-${app_root}/dados/folha_ponto.db}"

if [[ -z "${field_key}" ]]; then
    echo "FOLHA_PONTO_FIELD_KEY ausente em ${env_file}." >&2
    exit 1
fi
if [[ ! -f "${control_db}" ]]; then
    echo "Banco de controle nao encontrado em ${control_db}." >&2
    exit 1
fi

provisioner_env="${env_dir}/provisioner.env"
redis_url="${FOLHA_PONTO_TENANT_REDIS_URL:-}"
ratelimit_storage_uri="${FOLHA_PONTO_TENANT_RATELIMIT_STORAGE_URI:-}"
if [[ -f "${provisioner_env}" ]]; then
    if [[ -z "${redis_url}" ]]; then
        redis_url="$(sed -n 's/^FOLHA_PONTO_TENANT_REDIS_URL=//p' "${provisioner_env}" | head -n1)"
    fi
    if [[ -z "${ratelimit_storage_uri}" ]]; then
        ratelimit_storage_uri="$(sed -n 's/^FOLHA_PONTO_TENANT_RATELIMIT_STORAGE_URI=//p' "${provisioner_env}" | head -n1)"
    fi
fi
redis_url="${redis_url:-redis://127.0.0.1:6379/0}"
ratelimit_storage_uri="${ratelimit_storage_uri:-redis://127.0.0.1:6379/1}"

echo "Instalando Nginx e Certbot..."
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y nginx certbot python3-certbot-nginx

echo "Criando diretorios..."
install -d -o "${service_user}" -g "${service_group}" /var/lib/folha-ponto
install -d -o "${service_user}" -g "${service_group}" "${tenants_root}"
install -d "${env_dir}"

if [[ -d "${app_root}/dados" ]]; then
    chgrp "${service_group}" "${app_root}/dados"
    chmod g+s "${app_root}/dados"
fi

if command -v loginctl >/dev/null 2>&1; then
    loginctl enable-linger "${service_user}" || true
fi

echo "Gravando ambiente do provisionador..."
cat > "${provisioner_env}" <<EOF
FOLHA_PONTO_DB=${control_db}
FOLHA_PONTO_FIELD_KEY=${field_key}
FOLHA_PONTO_PROVISIONER_INTERVAL=5
FOLHA_PONTO_CERTBOT_EMAIL=
FOLHA_PONTO_APP_ROOT=${app_root}
FOLHA_PONTO_TENANTS_ROOT=${tenants_root}
FOLHA_PONTO_ENV_DIR=${env_dir}
FOLHA_PONTO_SERVICE_USER=${service_user}
FOLHA_PONTO_SERVICE_GROUP=${service_group}
FOLHA_PONTO_TENANT_REDIS_URL=${redis_url}
FOLHA_PONTO_TENANT_RATELIMIT_STORAGE_URI=${ratelimit_storage_uri}
FOLHA_PONTO_SKIP_UNIT_INSTALL=1
EOF
chown root:root "${provisioner_env}"
chmod 0600 "${provisioner_env}"

echo "Gravando unidade systemd por tenant..."
cat > /etc/systemd/system/folha-ponto@.service <<EOF
[Unit]
Description=Folha Ponto - tenant %i
After=network.target
Wants=network.target

[Service]
Type=simple
User=${service_user}
Group=${service_group}
WorkingDirectory=${app_root}
EnvironmentFile=${env_dir}/%i.env
ExecStart=${app_root}/.venv/bin/python ${app_root}/app.py
Restart=always
RestartSec=5
TimeoutStopSec=30
KillSignal=SIGTERM
NoNewPrivileges=true
PrivateTmp=true
ReadWritePaths=${app_root} /var/lib/folha-ponto/tenants/%i
UMask=0027
StandardOutput=journal
StandardError=journal
SyslogIdentifier=folha-ponto-%i

[Install]
WantedBy=multi-user.target
EOF

echo "Gravando unidade systemd do provisionador..."
cat > /etc/systemd/system/folha-ponto-provisioner.service <<EOF
[Unit]
Description=Folha Ponto - agente de provisionamento de tenants
After=network.target
Wants=network.target

[Service]
Type=simple
User=root
Group=root
WorkingDirectory=${app_root}
EnvironmentFile=${env_dir}/provisioner.env
ExecStart=${app_root}/.venv/bin/python ${app_root}/deploy/oracle/provision-agent.py
Restart=always
RestartSec=5
UMask=0002
PrivateTmp=true
StandardOutput=journal
StandardError=journal
SyslogIdentifier=folha-ponto-provisioner

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now nginx
systemctl enable folha-ponto-provisioner
systemctl restart folha-ponto-provisioner

if ufw status | grep -q "Status: active"; then
    ufw allow 'Nginx Full'
fi

echo
echo "Provisionador local configurado."
echo "Painel: /admin/tenants"
echo "Unidades: folha-ponto@<tenant>.service e folha-ponto-provisioner.service"
echo "Para HTTPS, o dominio precisa apontar para este servidor e o Certbot ser executado pelo agente."
