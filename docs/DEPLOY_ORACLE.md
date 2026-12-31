# Implantação Oracle Always Free (single-tenant e multi-instância)

Este guia prepara o Folha Ponto para uma VM Linux (Oracle Always Free) sem
alterar o comportamento da aplicação. A estratégia recomendada é **uma instância
por empresa**, com banco, segredos, porta, serviço e backup separados. Isso é mais
seguro e simples do que multi-tenant dentro do mesmo processo.

## Recomendação de shape

- Preferir **Ampere A1** (ARM) com ao menos 2 OCPU e 12 GB de RAM.
- Evitar o micro x86 de 1 GB para uso real com OpenCV/ONNX.
- Usar Ubuntu LTS, disco com espaço para banco, fotos, biometria, backups e APKs.

## Pré-requisitos

```bash
sudo apt update
sudo apt install -y python3.12 python3.12-venv python3-pip nginx certbot python3-certbot-nginx sqlite3 ufw
sudo useradd --system --home /var/lib/folha-ponto --shell /usr/sbin/nologin folhaponto || true
sudo mkdir -p /opt/folha-ponto /var/lib/folha-ponto /etc/folha-ponto /var/backups/folha-ponto
sudo chown -R folhaponto:folhaponto /var/lib/folha-ponto /var/backups/folha-ponto
```

Copie o projeto para `/opt/folha-ponto`, incluindo `dados/modelos_face/`,
`runtime/apk/` e `runtime/keys/` quando aplicável. Não copie `.venv` do Windows.

## Ambiente Python

```bash
cd /opt/folha-ponto
python3.12 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt
```

## Configuração por tenant

Crie um arquivo por empresa em `/etc/folha-ponto/<tenant>.env`, com base em
`deploy/oracle/env.production.example`. Cada empresa deve ter:

- `FOLHA_PONTO_DB` próprio;
- `FOLHA_PONTO_BACKUP_DIR` próprio;
- `FOLHA_PONTO_ALLOWED_PATH_ROOTS` apontando para a raiz de dados da empresa;
- `FOLHA_PONTO_PORT` único;
- `FOLHA_PONTO_TRUSTED_HOSTS` com o domínio da empresa;
- segredos próprios (`SECRET`, `FIELD_KEY`, `BACKUP_KEY`, `AUDIT_KEY`).

Os segredos também podem ficar em um `config.ini` por tenant, mas para múltiplas
instâncias compartilhando código é mais seguro usar variáveis de ambiente.

## Redis (opcional)

O padrão do servidor Linux/Oracle é operar sem Redis: `FOLHA_PONTO_DISABLE_REDIS=1`
e `FOLHA_PONTO_ALLOW_MEMORY_RATELIMIT=1`. Nesse modo, o rate limit fica em
memória e cada processo tem seus próprios contadores; para várias instâncias ou
reinícios frequentes, prefira Redis.

Para instalar e habilitar Redis local:

```bash
sudo apt-get update
sudo apt-get install -y redis-server
sudo systemctl enable --now redis-server
redis-cli ping
```

Ajuste `/etc/redis/redis.conf` para manter o serviço restrito ao próprio host:

```conf
bind 127.0.0.1
protected-mode yes
supervised systemd
maxmemory 128mb
maxmemory-policy allkeys-lru
```

Depois reinicie e valide:

```bash
sudo systemctl restart redis-server
redis-cli ping
```

O retorno esperado é `PONG`. Não exponha a porta 6379. Se o Redis for remoto,
use TLS, autenticação forte e firewall. Se a porta 6379 já estiver em uso,
escolha outra porta no `/etc/redis/redis.conf` (por exemplo 6380) e ajuste
`FOLHA_PONTO_TENANT_REDIS_URL` e `FOLHA_PONTO_TENANT_RATELIMIT_STORAGE_URI` em
`/etc/folha-ponto/provisioner.env`.

No env de cada tenant, substitua o bloco de rate limit por:

```bash
FOLHA_PONTO_DISABLE_REDIS=0
REDIS_URL=redis://127.0.0.1:6379/0
RATELIMIT_STORAGE_URI=redis://127.0.0.1:6379/1
```

Remova `FOLHA_PONTO_ALLOW_MEMORY_RATELIMIT=1`. O banco 0 é usado pelo cache e o
banco 1 pelo rate limit; separar os bancos evita colisão de chaves. Reinicie
`folha-ponto@<tenant>` e confira `/health`, `/ready` e os logs. O cache cai para
memória local se o Redis ficar indisponível, mas o rate limit de produção não
deve operar sem Redis sem uma decisão explícita.

A opção **Usar Redis** do formulário `/admin/tenants` grava esse bloco no env do
tenant. Se o Redis configurado no provisionador não estiver acessível, a
solicitação falha com erro em vez de cair silenciosamente para memória.

## Serviço systemd

Instale `deploy/oracle/folha-ponto@.service` como:

```bash
sudo cp deploy/oracle/folha-ponto@.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now folha-ponto@empresa1
```

O nome da instância (`empresa1`) deve coincidir com o arquivo
`/etc/folha-ponto/empresa1.env`.

## Nginx e HTTPS

Crie um site por domínio com base em `deploy/oracle/nginx-site.conf`, ajustando
`server_name` e a porta local da instância. Depois:

```bash
sudo nginx -t
sudo systemctl reload nginx
sudo certbot --nginx -d ponto.empresa1.example.com
```

Na aplicação, use:

```bash
FOLHA_PONTO_TRUST_PROXY=1
FOLHA_PONTO_COOKIE_SECURE=1
FOLHA_PONTO_FORCE_HTTPS=0
FOLHA_PONTO_FORCE_HSTS=1
```

O HTTPS termina no Nginx; o Flask não precisa forçar HTTPS internamente.

## Firewall

```bash
sudo ufw allow OpenSSH
sudo ufw allow 'Nginx Full'
sudo ufw enable
```

Não exponha a porta 5000 publicamente. Ela deve responder apenas em
`127.0.0.1`.

## Backup

Use o backup criptografado da aplicação e guarde a chave fora do servidor. Para
cada tenant, agende um backup periódico em diretório isolado e envie o arquivo
para armazenamento externo. Teste restauração em diretório isolado antes de
depender dela.

## Multiempresa

Para cada nova empresa:

1. crie `/var/lib/folha-ponto/tenants/<empresa>`;
2. crie `/etc/folha-ponto/<empresa>.env`;
3. escolha uma porta livre;
4. crie o site Nginx com o domínio da empresa;
5. habilite `folha-ponto@<empresa>`;
6. configure backup próprio.

Não é recomendado colocar várias empresas no mesmo banco ou no mesmo processo.
O isolamento por instância reduz risco de vazamento entre tenants e simplifica
backup/restauração.

## Verificação

```bash
curl -fsS http://127.0.0.1:PORTA/health
curl -fsS http://127.0.0.1:PORTA/ready
sudo systemctl status folha-ponto@empresa1 --no-pager
sudo journalctl -u folha-ponto@empresa1 -n 100 --no-pager
```

## Instalacao automatizada

Para uma VM nova, execute como root:

```bash
sudo bash /opt/folha-ponto/deploy/oracle/bootstrap-oracle.sh
```

O assistente instala dependencias, cria o painel de controle, gera segredos,
configura systemd, Nginx, firewall e HTTPS. Depois, acesse
`https://dominio/admin/tenants` para criar empresas.

## Provisionamento pela interface web

A pagina oculta `/admin/tenants` (sem link no menu) permite que um administrador
cadastre uma nova empresa e enfileire a criacao do tenant. O formulario reune
nome, CNPJ, endereco, cidade, UF, CEP, telefone, e-mail, logo, dominio, porta e
senha inicial do admin. O identificador do tenant e a porta sao opcionais: em
branco, o identificador e gerado a partir do nome da empresa e a porta livre e
escolhida automaticamente. A aplicacao Flask nao executa comandos privilegiados;
o processamento fica com o agente `folha-ponto-provisioner`, executado como root.

O agente cria o ambiente isolado, grava a empresa e o logo no banco do tenant,
define a senha inicial do admin e inicia o servico. O logo fica em
`/var/lib/folha-ponto/tenants/<tenant>/branding` e e servido por
`/tenant-logo/<arquivo>`; a geracao de favicons usa o mesmo diretorio isolado.

Instalacao do agente:

```bash
sudo cp deploy/oracle/folha-ponto-provisioner.service /etc/systemd/system/
sudo cp deploy/oracle/provisioner.env.example /etc/folha-ponto/provisioner.env
sudo systemctl daemon-reload
sudo systemctl enable --now folha-ponto-provisioner
```

Ajuste `FOLHA_PONTO_DB` em `/etc/folha-ponto/provisioner.env` para o banco
principal. `FOLHA_PONTO_FIELD_KEY` deve ser a mesma chave da instancia de
controle, pois o agente descriptografa a senha inicial do admin antes de semear
o tenant. A pagina mostra o status de cada solicitacao.

O agente grava `FOLHA_PONTO_DOCUMENTACAO_DIR` no diretorio isolado do tenant, de
modo que anexos e justificativas nao se misturem entre empresas. Com Redis
desabilitado, cada instancia em `FLASK_ENV=production` recebe
`FOLHA_PONTO_ALLOW_MEMORY_RATELIMIT=1`; sem isso o primeiro boot e bloqueado
pelo rate limit persistente. O formulario tambem oferece a opcao **Usar Redis**;
quando marcada, o agente grava `FOLHA_PONTO_DISABLE_REDIS=0`, `REDIS_URL` e
`RATELIMIT_STORAGE_URI` no tenant e valida a conexao antes de provisionar. A
opcao vem desmarcada por padrao. Se a emissao HTTPS falhar, o tenant continua
em HTTP, com cookies `Secure` e HSTS desativados, e o motivo fica registrado no
status da solicitacao.

## Servidor local (Linux Mint)

Para transformar o proprio PC em servidor de tenants sem criar o usuario
`folhaponto`, execute a partir do repositorio:

```bash
sudo bash scripts/linux/configurar_servidor_local.sh
```

O script instala Nginx e Certbot, cria `/var/lib/folha-ponto/tenants` e
`/etc/folha-ponto`, grava `/etc/folha-ponto/provisioner.env` com a
`FOLHA_PONTO_FIELD_KEY` do `.env` local, instala as units e habilita o agente.
Os tenants rodam como o usuario da sessao (`douglas`), reutilizando o `.venv` do
repositorio. O painel de controle permanece no servico de usuario
`folha-ponto` na porta 5000; cada tenant usa uma porta propria. Garanta o
autostart com `systemctl --user enable --now folha-ponto` e
`loginctl enable-linger douglas`. O script e idempotente e pode ser executado
novamente para atualizar as units. Ele preserva
`FOLHA_PONTO_TENANT_REDIS_URL` e `FOLHA_PONTO_TENANT_RATELIMIT_STORAGE_URI` de
um `provisioner.env` existente; assim, uma porta alternativa, como 6380,
sobrevive a reexecucoes.

O diretorio `dados/` recebe `setgid` e o agente usa `UMask=0002` para que os
arquivos WAL/SHM criados como root continuem graváveis pelo usuario da
aplicacao. Os arquivos de ambiente ficam em `0600 root:root`; o systemd os le
como root antes de reduzir privilegios, portanto o processo da aplicacao nao
precisa le-los. O HTTPS depende de DNS publico apontando para o servidor; sem
isso, a empresa e criada em HTTP e o Certbot deve ser executado depois.

Validacao local em 09/11/2026: um tenant sintetico foi criado pelo agente,
com health e login conferidos, escuta restrita a `127.0.0.1`, arquivos de
ambiente `0600 root:root` e remocao completa ao final. Nenhum dado real foi
usado. Nesse servidor, o Redis nativo foi habilitado na porta 6380 porque a 6379
ja estava ocupada por outro servico; o provisionador local usa essa porta para a
opcao **Usar Redis**.

## Limitações atuais

- O Dockerfile referencia `scripts/dev/instalar_modelos_reconhecimento_facial.py`,
  que não existe neste checkout; para Docker, corrija esse passo antes de usar.
- Assets de branding usam `FOLHA_PONTO_BRANDING_DIR` quando definido. O agente
  grava logos e favicons no diretório isolado de cada tenant; instalações
  antigas sem essa variável continuam usando `static/branding` compartilhado.
- O aplicativo ainda é single-tenant por processo; multiempresa é obtida por
  múltiplas instâncias, não por seleção de tenant no login.
- O diretório de fotos de aceite é isolado por tenant, mas o keyring
  `config/segredos/fotos_faciais.keys.json` ainda é compartilhado. Para
  isolamento criptográfico completo, provisione um keyring por tenant e
  inclua-o no backup.
- As chaves VAPID de push continuam compartilhadas em
  `dados/vapid_keys.json`; isso não mistura dados, mas significa a mesma
  identidade de push para todos os tenants.
- Todas as instâncias rodam com o mesmo usuário de serviço. Os arquivos de
  ambiente são `0600 root:root`, mas os diretórios de dados dos tenants são
  legíveis pelo mesmo usuário. Para isolamento por SO, crie um usuário por
  tenant; isso exige ajustar as units, permissões e backups.
