#!/usr/bin/env bash
set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
    echo "Execute como root: sudo $0 <tenant> <dominio> <porta>" >&2
    exit 1
fi

tenant="${1:?Informe o identificador do tenant.}"
domain="${2:?Informe o dominio publico.}"
port="${3:?Informe a porta local.}"

if [[ ! "${tenant}" =~ ^[a-z0-9][a-z0-9-]*$ ]]; then
    echo "Tenant invalido. Use apenas letras minusculas, numeros e hifen." >&2
    exit 1
fi
if [[ ! "${port}" =~ ^[0-9]+$ ]] || (( port < 1024 || port > 65535 )); then
    echo "Porta invalida." >&2
    exit 1
fi

app_root="${FOLHA_PONTO_APP_ROOT:-/opt/folha-ponto}"
data_root_base="${FOLHA_PONTO_TENANTS_ROOT:-/var/lib/folha-ponto/tenants}"
env_dir="${FOLHA_PONTO_ENV_DIR:-/etc/folha-ponto}"
service_user="${FOLHA_PONTO_SERVICE_USER:-folhaponto}"
service_group="${FOLHA_PONTO_SERVICE_GROUP:-folhaponto}"
data_root="${data_root_base}/${tenant}"
env_file="${env_dir}/${tenant}.env"
nginx_site="/etc/nginx/sites-available/folha-ponto-${tenant}"
template_dir="${app_root}/deploy/oracle"

install -d -o "${service_user}" -g "${service_group}" \
    "${data_root}/dados/backup" \
    "${data_root}/runtime" \
    "${data_root}/branding" \
    "${data_root}/documentacao"
install -d "${env_dir}"

if [[ ! -f "${env_file}" ]]; then
    sed \
        -e "s/empresa1/${tenant}/g" \
        -e "s/ponto.empresa1.example.com/${domain}/g" \
        -e "s/^FOLHA_PONTO_PORT=.*/FOLHA_PONTO_PORT=${port}/" \
        "${template_dir}/env.production.example" > "${env_file}"
    chown root:root "${env_file}"
    chmod 0600 "${env_file}"
fi

if [[ "${FOLHA_PONTO_SKIP_UNIT_INSTALL:-0}" != "1" ]]; then
    install -m 0644 "${template_dir}/folha-ponto@.service" /etc/systemd/system/
fi
systemctl daemon-reload

sed \
    -e "s/ponto.empresa1.example.com/${domain}/g" \
    -e "s/127.0.0.1:5000/127.0.0.1:${port}/g" \
    "${template_dir}/nginx-site.conf" > "${nginx_site}"
ln -sfn "${nginx_site}" "/etc/nginx/sites-enabled/folha-ponto-${tenant}"
nginx -t
systemctl reload nginx

if grep -q '<gere-' "${env_file}"; then
    echo "Arquivos criados. Preencha os segredos em ${env_file} antes de iniciar."
    echo "Depois execute: sudo systemctl enable --now folha-ponto@${tenant}"
else
    if [[ -n "${FOLHA_PONTO_TENANT_SEED:-}" ]]; then
        PYTHONPATH="${app_root}" \
        FOLHA_PONTO_TENANT_ENV_FILE="${env_file}" \
            "${app_root}/.venv/bin/python" \
            "${FOLHA_PONTO_TENANT_SEED_SCRIPT:-${app_root}/deploy/oracle/seed-tenant.py}"
        chown -R "${service_user}:${service_group}" "${data_root}"
    fi
    systemctl enable "folha-ponto@${tenant}"
    systemctl restart "folha-ponto@${tenant}"
fi

echo "Site Nginx criado em ${nginx_site}."
echo "Para HTTPS: sudo certbot --nginx -d ${domain}"
