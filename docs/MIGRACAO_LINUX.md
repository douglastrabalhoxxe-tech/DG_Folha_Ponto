# Migração Windows → Linux (produção)

> Este guia descreve a transição de uma instância instalada em Windows para
> Linux (ex.: Ubuntu Server ou Debian headless VPS). Dados permanecem em
> SQLite no mesmo formato. **Não** há migração de schema.

## 1. Pré-requisitos no host Linux

```bash
# Ubuntu 24.04+ / Debian 12+
sudo apt update && sudo apt install -y python3 python3-venv python3-pip \
  libsqlite3-dev nginx curl
```

## 2. Clonar o repositório

```bash
git clone https://github.com/douglastrabalhoxxe-tech/DG_Folha_Ponto.git /opt/folha-ponto
cd /opt/folha-ponto
```

## 3. Bootstrap do desenvolvedor (cria venv + instala dependências)

```bash
bash scripts/linux/setup_developer.sh
# isso cria: .venv/, .env (de .env.example), config.ini (de config.ini.example),
#            dados/, valida boot sintético
```

Como `.env`/`config.ini` estão gitignored, eles são **seus segredos**, não
vêm com o repositório.

## 4. Configurar produção

Copie uma das referências para `/etc/folha-ponto/` (permissão 0600):

```bash
sudo cp /opt/folha-ponto/deploy/oracle/env.production.example \
        /etc/folha-ponto/prod.env
```

E substitua: `FOLHA_PONTO_SECRET`, `FOLHA_PONTO_FIELD_KEY`,
`FOLHA_PONTO_BACKUP_KEY`, `FOLHA_PONTO_AUDIT_KEY`,
`FOLHA_PONTO_DB=/var/lib/folha-ponto/folha_ponto.db`,
`FOLHA_PONTO_ALLOWED_PATH_ROOTS=/var/lib/folha-ponto`,
`FOLHA_PONTO_TRUSTED_HOSTS=seu.dominio.com`.

## 5. Restaurar dados (opcional)

```bash
sudo mkdir -p /var/lib/folha-ponto
sudo cp /path/to/dados/folha_ponto.db /var/lib/folha-ponto/folha_ponto.db
sudo chown -R www-data:www-data /var/lib/folha-ponto
sudo chmod 600 /var/lib/folha-ponto/folha_ponto.db
```

## 6. Instalar o serviço systemd

Em servidor dedicado, instale a unit **de sistema** (exige root):

```bash
sudo bash scripts/linux/install_service.sh --system
sudo systemctl status folha-ponto.service
journalctl -u folha-ponto.service -n 50 --no-pager
```

Em estação de trabalho o padrão é a unit **de usuário** (sem `sudo`), que sobe
no boot com `loginctl enable-linger`:

```bash
bash scripts/linux/install_service.sh
systemctl --user enable --now folha-ponto.service
systemctl --user status folha-ponto.service
journalctl --user -u folha-ponto.service -n 50 --no-pager
```

Escolha um escopo só: uma unit em `~/.config/systemd/user/` não é vista por
`sudo systemctl`, e uma unit em `/etc/systemd/system/` não é vista por
`systemctl --user`. A unit usa o `.venv` do projeto, `FOLHA_PONTO_USE_WAITRESS=1`,
e `Restart=always`.

> **Bind (S-03, 2026-12-03)**: o padrão da aplicação é `FOLHA_PONTO_HOST=127.0.0.1`
> (local-only). O template da unit systemd define `FOLHA_PONTO_HOST=0.0.0.0`
> explicitamente para o servidor atender a LAN/tablet. Se você remover essa
> linha, o serviço passa a aceitar apenas conexões locais.

## 7. Proxy reverso (nginx)

```nginx
server {
    listen 80;
    server_name seu.dominio.com;
    client_max_body_size 20M;

    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

## 8. Validação pós-migração

```bash
curl -fsS http://127.0.0.1:5000/health
curl -fsS http://127.0.0.1:5000/ready
```

Os dois devem retornar 200 com `{"status":"ok"}`.

## 9. Próximo passo opcional: Redis

Por padrão, `FOLHA_PONTO_DISABLE_REDIS=1` (rate limit em memória, sem Redis).
Se quiser Redis, instale `redis-server` e ajuste:

```bash
FOLHA_PONTO_DISABLE_REDIS=0
REDIS_URL=redis://127.0.0.1:6379/0
RATELIMIT_STORAGE_URI=redis://127.0.0.1:6379/1
```

## 10. Sobre o PR para CI/CD

A branch `ci/smoke-test` está pronta (workflow GitHub Actions), mas push
de workflows requer escopo `workflow` no token. Se quiser, autorize:

```bash
gh auth refresh -h github.com -s workflow
```
