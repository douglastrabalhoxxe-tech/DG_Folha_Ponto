# Multiempresa — Etapa 0 (mapeamento somente leitura)

**Data:** 2026-12-03
**Escopo:** modelo “um banco SQLite por empresa, um processo por empresa”.
**Natureza desta entrega:** **inspecionado** (leitura de código e scripts). Nada foi
implementado, alterado, executado ou testado em runtime nesta etapa. Não houve
acesso a dados operacionais, `.env` de produção, serviços, firewall, Cloudflare ou
Oracle.

> **Regra transversal:** onde o comportamento real divergiu do esperado, este
> documento registra a divergência e **não** presume a correção. A Etapa 0 termina
> aqui, aguardando validação antes de qualquer implementação das Etapas 1–4.

---

## 0. Resumo executivo

O projeto **já tem** uma base real de multiempresa no modo Oracle/Linux:

- painel de controle na porta **5000** grava pedidos em `tenant_provisioning_requests`;
- um agente root (`folha-ponto-provisioner.service`) consome a fila;
- cada empresa vira uma instância systemd `folha-ponto@<tenant>` com **banco, backup,
  porta, domínio, `SECRET_KEY`, `FIELD_KEY`, `BACKUP_KEY`, `AUDIT_KEY`, branding e
  documentação próprios**;
- o provisionamento é **idempotente por tenant** (reaproveita o pedido existente se o
  status não for `pendente`/`processando`/`concluido`) e **não tem rollback**.

Porém, o isolamento é **incompleto**: biometria facial, fotos de funcionários, chaves
de criptografia de tablet e de assinatura, chaves VAPID de push, árvore de código,
`config.ini`, catálogo de APK/assetlinks e Redis (db 0/1 sem prefixo por tenant)
continuam **compartilhados** entre instâncias. Também **não existe marcador de
identidade do tenant** no boot: nada em `app.py`, `nucleo/`, `servicos/`, `rotas/`
ou `modelos/` lê `FOLHA_PONTO_TENANT` para falhar fechado se a instância abrir o
banco/chave errados.

Conclusão: o modelo “processo por empresa” é **viável e já parcialmente implementado**
no Linux/Oracle, mas **não é seguro nem completo** enquanto os itens da §5 não forem
isolados e um marcador de identidade não for validado no boot. O Windows e o k8s
continuam explicitamente **single-tenant** (serviço único / deployment único).

---

## 1. Fluxo real ponta a ponta

### 1.1 Diagrama textual

```
[Admin do painel]
   │  POST /admin/tenants (porta 5000)
   ▼
[Painel: rotas/tenant_provisioning_rotas.py::admin_tenants]
   │  valida tenant/domínio/porta/senha/logo
   │  create_request(...)  → INSERT/UPDATE tenant_provisioning_requests (status=pendente)
   ▼
[Banco do painel]  ← FOLHA_PONTO_DB de /etc/folha-ponto/provisioner.env
   ▲
   │  next_request() (status='pendente')
   │
[folha-ponto-provisioner.service]  (root, provision-agent.py)
   │  1. decifra admin_password_enc com FOLHA_PONTO_FIELD_KEY
   │  2. write_env()  → /etc/folha-ponto/<tenant>.env (0600, root:root)
   │  3. _copy_logo() → <data_root>/branding/<arquivo>
   │  4. _write_seed_file() → /etc/folha-ponto/<tenant>.seed.json (0600)
   │  5. subprocess: provision-tenant.sh <tenant> <domain> <port>
   ▼
[provision-tenant.sh]  (root, set -euo pipefail)
   │  - cria <data_root>/{dados/backup,runtime,branding,documentacao}
   │  - instala folha-ponto@.service, daemon-reload
   │  - gera nginx site 127.0.0.1:<port> e reload
   │  - roda seed-tenant.py (se segredos já preenchidos)
   │  - systemctl enable/restart folha-ponto@<tenant>
   ▼
[seed-tenant.py]  (root, mas grava no banco do tenant)
   │  init_db(); atualiza admin (must_change_password=1, sign_user); save_empresa(id=1)
   ▼
[folha-ponto@<tenant>.service]  (User=folhaponto, EnvironmentFile=/etc/folha-ponto/<tenant>.env)
   │  app.py → create_app() → init_db() + init_tablet_piloto_db()
   ▼
[Agente tenta certbot; se falhar, regrava env com COOKIE_SECURE=0/FORCE_HSTS=0,
 reinicia e marca status='concluido' com URL http]
```

### 1.2 Quem executa cada passo

| Passo | Quem executa | Onde está | Evidência |
|---|---|---|---|
| Cadastro da empresa/tenant/domínio/porta/senha/logo | Admin do painel (HTTP) | `rotas/tenant_provisioning_rotas.py::admin_tenants` (L106+) | formulário `templates/admin_tenants.html` |
| Validação e enfileiramento | Processo Flask do painel | `servicos/tenant_provisioning_service.py::create_request` (L45) | `_validate` (L24), `used_ports` (L156) |
| Consumo da fila | `folha-ponto-provisioner.service` (root) | `deploy/oracle/provision-agent.py::main` (L345) e `provision` (L253) | `next_request` (L107), `update_status` (L91) |
| Escrita do env do tenant | Agente root | `provision-agent.py::write_env` (L153) | `os.chmod(..., 0o600)` e `os.replace` |
| Cópia do logo | Agente root | `provision-agent.py::_copy_logo` (L~208) | `chown root:<grupo>`, `chmod 0640` |
| Seed JSON | Agente root | `provision-agent.py::_write_seed_file` (L~234) | `chmod 0600` |
| Diretórios, systemd, nginx, seed, restart | Script root | `deploy/oracle/provision-tenant.sh` | `install -d`, `systemctl`, `nginx -t`, `seed-tenant.py` |
| Criação do banco e do admin | Script root (lê env do tenant) | `deploy/oracle/seed-tenant.py::main` | `init_db()`, `sign_user`, `save_empresa` |
| Emissão de HTTPS | Agente root | `provision-agent.py` (certbot) | fallback para HTTP em falha |
| Backup por tenant | **Manual** | `deploy/oracle/backup-tenant.sh` | não há timer/cron no repositório |
| Saúde | Por instância | `/health`, `/ready` | `scripts/linux/folha_ponto_ctl.py` (single-instance) |

### 1.3 Estados da fila

- `pendente` → `processando` → `concluido` ou `erro`.
- `update_status` grava `started_at` na primeira transição e `finished_at` em
  `concluido`/`erro`.
- Ao reiniciar, o agente devolve `processando` para `pendente` (“Reprocessando apos
  reinicio do agente”) e apaga `*.seed.json` órfãos.
- **Não há rollback**: falha depois de criar env/nginx/systemd/diretórios deixa
  estado parcial. O status vira `erro`; a reexecução só é aceita se o status não for
  `pendente`/`processando`/`concluido` (ver `create_request`, L45+).

---

## 2. Como cada instância recebe seus recursos

| Recurso | Como é definido | Isolado por empresa? |
|---|---|---|
| Banco | `FOLHA_PONTO_DB=<data_root>/dados/folha_ponto.db` em `write_env` | **Sim** |
| Backup | `FOLHA_PONTO_BACKUP_DIR=<data_root>/dados/backup` | **Sim** |
| Raiz de caminhos | `FOLHA_PONTO_ALLOWED_PATH_ROOTS=<data_root>` | **Sim** |
| Porta | `FOLHA_PONTO_PORT=<port>` (5001–65535; 5000 reservada) | **Sim** |
| Domínio | `FOLHA_PONTO_TRUSTED_HOSTS=<domain>` + nginx `server_name` | **Sim** |
| `SECRET_KEY` | `FOLHA_PONTO_SECRET` (preserva existente ou gera 48 bytes) | **Sim** |
| `FIELD_KEY` | `FOLHA_PONTO_FIELD_KEY` (preserva ou gera) | **Sim** |
| `BACKUP_KEY` | `FOLHA_PONTO_BACKUP_KEY` (preserva ou gera) | **Sim** |
| `AUDIT_KEY` | `FOLHA_PONTO_AUDIT_KEY` (preserva ou gera) | **Sim** |
| Branding | `FOLHA_PONTO_BRANDING_DIR=<data_root>/branding` | **Sim** |
| Documentação | `FOLHA_PONTO_DOCUMENTACAO_DIR=<data_root>/documentacao` | **Sim** |
| Fotos de assinatura | `FOLHA_PONTO_SIGNATURE_PHOTO_DIR=<data_root>/assinaturas_espelho` | **Sim (diretório)** |
| HTTPS | certbot no agente; fallback HTTP | Por domínio |
| Log do serviço | `SyslogIdentifier=folha-ponto-%i` no unit | **Sim (journald)** |
| Redis | `REDIS_URL=redis://127.0.0.1:6379/0`, `RATELIMIT_STORAGE_URI=.../1` | **Não** (db compartilhado) |
| Log de auditoria | `FOLHA_PONTO_AUDIT_LOG_DIR` definido, **sem consumidor** | **Não aplicável** |

---

## 3. O que já está isolado (confirmado no código)

1. **Banco e backup por tenant** — `write_env` define `FOLHA_PONTO_DB` e
   `FOLHA_PONTO_BACKUP_DIR`; `nucleo/database.py` resolve `env > config.ini > default`
   (L92–104) e valida contra `FOLHA_PONTO_ALLOWED_PATH_ROOTS`
   (`nucleo/database_validation.py::validate_managed_path`, L20).
2. **Segredos por tenant** — `SECRET`, `FIELD_KEY`, `BACKUP_KEY`, `AUDIT_KEY` são
   gerados/preservados por `write_env`; não são reutilizados entre tenants.
3. **Porta e domínio por tenant** — `_find_free_port` (L42) reserva portas de pedidos
   ativos; `provision-tenant.sh` gera nginx `127.0.0.1:<port>`.
4. **Branding por tenant** — logo copiado para `<data_root>/branding` e servido por
   `/tenant-logo/<name>` (`rotas/branding_rotas.py`, L36), que exige
   `FOLHA_PONTO_BRANDING_DIR`.
5. **Documentação por tenant** — `nucleo/path_utils.py::documentacao_root` e
   `rotas/analytics_rotas.py` usam `FOLHA_PONTO_DOCUMENTACAO_DIR`.
6. **Fotos de assinatura (diretório)** — `signature_photo_storage_root()` usa
   `FOLHA_PONTO_SIGNATURE_PHOTO_DIR` (definido pelo provisioner).
7. **Kiosque por empresa (dados)** — `codigo_pareamento` e dispositivos ficam em
   `tablet_dispositivos` no banco do tenant; `tablet_db_path()` usa o banco principal
   por padrão (`servicos/tablet_piloto_db.py`, L17).
8. **Log do serviço por tenant** — `SyslogIdentifier=folha-ponto-%i`.
9. **Serviço systemd por tenant** — `folha-ponto@<tenant>.service` com
   `EnvironmentFile=/etc/folha-ponto/<tenant>.env`, `User=folhaponto`,
   `ProtectSystem=strict`, `ReadWritePaths` restrito.

---

## 4. O que é compartilhado indevidamente (achados)

Severidade: **CRÍTICO** = vaza dado sensível entre empresas; **ALTO** = quebra
isolamento ou impede operação segura; **MÉDIO** = risco operacional/consistência;
**BAIXO** = dívida/inconsistência.

| # | Item | Evidência | Severidade | Impacto |
|---|---|---|---|---|
| C-01 | **Keyring de criptografia do tablet** compartilhado | `nucleo/tablet_data_crypto.py`: `DEFAULT_KEYRING_PATH = BASE_DIR/config/segredos/tablet_dados.keys.json` (L28); provisioner **não** define `FOLHA_PONTO_TABLET_DATA_KEY_FILE` | **CRÍTICO** | Todas as instâncias usam a mesma chave para cifrar/decifrar dados sensíveis de tablet; comprometer uma compromete todas. |
| C-02 | **Keyring de fotos de assinatura** compartilhado | `nucleo/signature_photo_crypto.py`: `DEFAULT_KEYRING_PATH = BASE_DIR/config/segredos/fotos_faciais.keys.json` (L28); provisioner **não** define `FOLHA_PONTO_SIGNATURE_PHOTO_KEY_FILE` | **CRÍTICO** | Mesma chave para envelopes de foto de aceite de todas as empresas. |
| C-03 | **Fotos de biometria facial** em diretório único | `servicos/tablet_piloto_service.py`: `BIOMETRIA_DIR = BASE_DIR/dados/tablet_biometria` (L335), usado em `L5082` | **CRÍTICO** | Fotos faciais de funcionários de empresas diferentes no mesmo diretório; colisão de nomes por `funcionario_id` (que se repete por banco). |
| C-04 | **Fotos de funcionários** em diretório único | `modelos/funcionarios_model.py`: `FUNCIONARIO_FOTO_DIR = BASE_DIR/dados/funcionarios_fotos` (L26), usado em L383–385; **não há env de override** | **CRÍTICO** | Fotos de funcionários de tenants distintos no mesmo diretório; `funcionario_id` colide entre bancos. |
| C-05 | **Chaves VAPID de push** compartilhadas | `servicos/push_notification_service.py`: `_VAPID_PATH = BASE_DIR/dados/vapid_keys.json` (L22); só há env para as chaves, não para o caminho | **ALTO** | Push de empresas distintas assinado pela mesma identidade; inscrições cruzadas possíveis se o endpoint for compartilhado. |
| C-06 | **Redis db 0/1 sem prefixo por tenant** | `provisioner.env.example`: `redis://127.0.0.1:6379/0` e `/1`; `servicos/cache_service.py::cached` (L529) monta `f"{prefix}:{args}:{kwargs}"` sem tenant; `rotas/auth_rotas.py` cria `Limiter` (L104) sem `key_prefix` | **ALTO** | Cache e rate limit compartilhados; uma empresa pode ler/colidir chaves de outra e o rate limit é global. |
| C-07 | **`config.ini` único na árvore de código** | `nucleo/database.py`: `_CONFIG_PATH = BASE_DIR/config.ini` (L40), sem env de override | **ALTO** | Todos os tenants leem o mesmo `config.ini`; fallback de DB/backup pode apontar para caminho compartilhado se o env faltar. |
| C-08 | **Árvore de código única** | `/opt/folha-ponto` compartilhado por todos os `folha-ponto@<tenant>` | **MÉDIO** | Atualização de código afeta todas as empresas ao mesmo tempo; não há “piloto-first” real por tenant. |
| C-09 | **Catálogo de APK e assetlinks** compartilhado | `servicos/android_apk_service.py` usa `runtime/apk` e `config/android_assetlinks.json` (envs `FOLHA_PONTO_ANDROID_*`); provisioner não isola | **MÉDIO** | APK/assetlinks iguais para todas as empresas; pareamento TWA por domínio pode conflitar. |
| C-10 | **Upload de logo** em `runtime/tenant_uploads/<tenant>` na árvore de código | `rotas/tenant_provisioning_rotas.py`: `UPLOAD_ROOT = BASE_DIR/runtime/tenant_uploads` (L24) | **MÉDIO** | Depende de filesystem compartilhado entre painel e agente; não há limpeza; em multi-host quebra. |
| C-11 | **`FOLHA_PONTO_AUDIT_LOG_DIR` sem consumidor** | Definido em `.env.example`, `bootstrap-oracle.sh`, `env.production.example`, `provision-agent.py`; **nenhum** uso em `app.py`/`nucleo`/`servicos`/`rotas`/`modelos` | **BAIXO** | Falsa sensação de isolamento de log de auditoria. |
| C-12 | **`ASSINATURAS_FOTO_DIR` morto** | `modelos/assinatura_model.py` L24 define a constante, mas o código usa `signature_photo_storage_root()` (L168) | **BAIXO** | Constante enganosa; não afeta runtime, mas confunde auditoria. |
| C-13 | **Backup por tenant manual** | `deploy/oracle/backup-tenant.sh` existe, mas **não há timer/cron** no repositório | **ALTO** | Empresas podem ficar sem backup agendado; restauração por empresa não é operacionalizada. |
| C-14 | **Saúde não agregada** | `/health` e `/ready` por instância; `folha_ponto_ctl.py` é single-instance (`APP_URL` fixo) | **MÉDIO** | Não há visão consolidada de todas as empresas. |
| C-15 | **Provisionamento exposto em toda instância** | `rotas/__init__.py` L37 registra `init_tenant_provisioning_routes(app)` em **todas** as instâncias; o agente lê o DB do **painel** | **ALTO** | Admin de um tenant vê `/admin/tenants`; o pedido é gravado no banco **daquele tenant**, que o provisioner não lê → pedido órfão e confusão. |

---

## 5. O que ainda assume empresa única

| Área | Evidência | Efeito |
|---|---|---|
| Empresa `id=1` | `modelos/empresa_model.py::get_empresa` (`WHERE id=1`) e `save_empresa` (`VALUES (1,...)`) | Funciona porque há **um banco por empresa**; não suporta várias empresas no mesmo banco (o que é intencional). |
| Windows | `scripts/windows/windows_service.py`: `APP_PORT = 5001` (L29), DB padrão `BASE_DIR/dados/folha_ponto.db` (L265), Redis 6379 db 0/1 (L263–264) | Serviço **único**; não há provisionamento multiempresa no Windows. |
| Kubernetes | `k8s/deployment.yaml`: `replicas: 1`, DB `/app/dados/folha_ponto.db`, `secrets` e Redis compartilhados | Deployment **único**; não há um deployment por empresa. |
| Controlador Linux | `scripts/linux/folha_ponto_ctl.py`: `APP_URL` fixo, `SERVICE_NAME` único | Não enxerga `folha-ponto@<tenant>`. |
| Cache/rate limit | `cache_service.cached` e `Limiter` sem tenant | Ver C-06. |
| Logging | journald por unit (bom), mas `AUDIT_LOG_DIR` morto | Ver C-11. |
| `FOLHA_PONTO_TENANT` | **Não existe** consumo em `app.py`, `nucleo`, `servicos`, `rotas`, `modelos` | Boot não valida identidade. |

---

## 6. Ausência de marcador de identidade (risco central)

Não há, hoje, nenhum mecanismo que prove que a instância `X` está abrindo o banco,
a chave e os diretórios de `X`. O provisioner grava `FOLHA_PONTO_TENANT_SEED` apenas
para o seed; **não** grava `FOLHA_PONTO_TENANT=<tenant>` no env da instância. O boot
(`app.py::create_app`, L359; `init_db()` L571; `init_tablet_piloto_db()` L572) não
compara identidade.

Consequências:

- um env trocado (ou um symlink) faz a instância subir com o banco de outra empresa
  sem erro;
- não há como detectar em runtime que a `FIELD_KEY` não corresponde ao banco;
- não há teste de isolamento entre instâncias porque não há identidade declarada.

**Proposta (Etapa 1):** gravar `FOLHA_PONTO_TENANT=<tenant>` no env, gravar um
marcador de identidade no banco (tabela de metadados com o tenant e um hash da
`FIELD_KEY`) e **falhar fechado** no boot se não conferir.

---

## 7. Divergências encontradas

1. **`FOLHA_PONTO_AUDIT_LOG_DIR` não tem consumidor** — aparece em exemplos e no
   provisioner, mas nenhum código lê. Registrado como C-11; não foi “corrigido”.
2. **`ASSINATURAS_FOTO_DIR` é constante morta** — o modelo usa
   `signature_photo_storage_root()`. Registrado como C-12.
3. **`/admin/tenants` em toda instância** — o painel é um tenant (`painel`) na porta
   5000, mas a rota é registrada em todas as instâncias; o agente só lê o DB do
   painel. Registrado como C-15.
4. **Sem timer de backup** — `backup-tenant.sh` é manual; não há `*.timer`/cron no
   repositório. Registrado como C-13.
5. **`provision-tenant.sh` roda o seed como root** e só depois faz
   `chown -R folhaponto:folhaponto`; falha no meio deixa arquivos root no
   `data_root`. Não há rollback (ver §1.3).
6. **`provision-agent.py` usa `capture_output=True`** em `provision-tenant.sh` e
   certbot; em falha, o erro é resumido no status, mas o log completo fica no
   journald do provisioner.
7. **O agente não valida que `port` está livre no momento do provisionamento** —
   `_find_free_port` só verifica no cadastro; entre o cadastro e o consumo da fila a
   porta pode ser ocupada. O `provision-tenant.sh` não faz `ss`/`bind` check.

---

## 8. Limite de viabilidade do “processo por empresa”

**Viável** no Linux/Oracle, porque já existe:

- um banco e um backup por tenant;
- um env e um unit systemd por tenant;
- um site nginx por tenant;
- segredos principais por tenant.

**Limites que precisam ser aceitos ou resolvidos antes de escalar:**

1. **Um processo Python por empresa** implica custo de memória/CPU linear. Com
   Waitress `WAITRESS_THREADS=4` por instância, 20 empresas ≈ 80 threads + 20
   processos. O `create_app` custa ~4,4 s na primeira chamada (medição de
   performance em andamento) e cada processo paga esse boot.
2. **Atualização de código é global** (C-08). “Piloto-first” por empresa exige
   diretórios de código versionados por tenant ou um mecanismo de release
   separado — não existe hoje.
3. **Redis compartilhado** (C-06) precisa de prefixo por tenant ou um Redis por
   empresa. Sem isso, o modelo não é seguro.
4. **Diretórios sensíveis compartilhados** (C-01..C-04) inviabilizam o modelo
   enquanto não forem isolados; são o bloqueio mais forte.
5. **Sem marcador de identidade** (§6), o modelo não é verificável.
6. **Windows e k8s** não acompanham o modelo; se forem alvo, exigem trabalho
   separado (serviço/deployment por empresa ou um roteador multi-tenant).
7. **Backup/restauração por empresa** (C-13) precisa de agendamento e de um
   procedimento de restore testado por tenant.
8. **Saúde agregada** (C-14) precisa de um coletor que leia todos os tenants.

**Conclusão de viabilidade:** o modelo é adequado para **dezenas** de empresas em
um único host Linux, desde que os itens C-01..C-07 sejam resolvidos e o marcador de
identidade seja implementado. Para **centenas** ou multi-host, o custo por processo
e a atualização global tornam o modelo limitado; nesse caso, avaliar um roteador
multi-tenant ou containers por empresa.

---

## 9. Proposta por etapa (validada em 2026-12-03)

> Nenhuma etapa abaixo foi implementada nesta entrega. A tabela é o plano de
> execução, com o aceite de cada uma; o detalhamento tarefa a tarefa está em
> `docs/MULTIEMPRESA_TAREFAS_2026-12-03.md`.

| Etapa | Objetivo | Entregáveis | Aceite |
|---|---|---|---|
| **1 — Isolamento por empresa** | Fechar C-01..C-07 | Env por tenant para: `FOLHA_PONTO_TABLET_DATA_KEY_FILE`, `FOLHA_PONTO_SIGNATURE_PHOTO_KEY_FILE`, `BIOMETRIA_DIR` (novo env), `FUNCIONARIO_FOTO_DIR` (novo env), `FOLHA_PONTO_VAPID_PATH` (novo env), `FOLHA_PONTO_CONFIG` (novo env) e prefixo de cache/rate limit por tenant; gravar `FOLHA_PONTO_TENANT` no env; marcador de identidade no banco; boot falha fechado | Testes de isolamento entre duas instâncias sintéticas; nenhum teste removido/afrouxado; cobertura ≥ atual; Ruff/compileall limpos |
| **2 — Provisionamento idempotente com rollback** | Fechar C-15 e o estado parcial | Restringir `/admin/tenants` à instância de controle; rollback em falha (remover env/nginx/unit/diretórios criados); senhas/chaves cifradas; painel superadmin auditado na porta 5000 | Reexecução não duplica; falha simulada deixa estado limpo; auditoria do painel registrada |
| **3 — Backup/restauração e migrações por empresa** | Fechar C-13 | Timer systemd por tenant (`folha-ponto-backup@<tenant>.timer`); script de restore por tenant; migrações em sequência parando no primeiro erro; atualização piloto-first | Backup agendado e restore testado em banco sintético; migração interrompe no primeiro erro e não corrompe |
| **4 — Saúde agregada, remoção e kiosque** | Fechar C-14 e pareamento | Coletor de saúde de todos os tenants; remoção com confirmação forte, backup final e auditoria; pareamento de kiosque por empresa | Saúde consolidada; remoção irreversível só com confirmação; kiosque de uma empresa não pareia em outra |
| **5 — Paridade Windows/k8s** | Estender o modelo às plataformas hoje single-tenant | Serviço Windows por tenant (ou lançador), Deployment/StatefulSet + PVC + Secret por tenant no k8s, APK/assetlinks por tenant | Duas instâncias sintéticas por plataforma com bancos/dirs/chaves distintos; nenhum DB compartilhado |

**Fora de escopo até nova decisão:** containers por empresa como alternativa ao
processo-por-empresa; mudança de schema para `empresa_id` (proibida pelo aceite).

---

## 10. Aceite da Etapa 0

- [x] Fluxo real ponta a ponta descrito com evidência de código.
- [x] Quem executa o provisionamento identificado.
- [x] Como cada instância recebe DB/porta/domínio/segredos/logo/HTTPS.
- [x] Itens compartilhados indevidamente listados com severidade.
- [x] Suposições de empresa única listadas.
- [x] Divergências registradas (sem presumir correção).
- [x] Limite de viabilidade do processo-por-empresa.
- [x] Tabela por etapa com aceite.
- [x] Nenhum dado operacional, serviço ou infra tocado.
- [x] Nenhuma tabela de negócio ganhou `empresa_id`.
- [x] Nenhum teste removido/afrouxado.

**Validação recebida em 2026-12-03:**

1. Ordem 1→2→3→4 mantida; **Windows e k8s entram no escopo** (Etapa 5).
2. Redis **compartilhado com prefixo por tenant** (cache e rate limit).
3. “Piloto-first” decidido como **árvore de código única + marcador de release**,
   com rollout tenant a tenant e gate de saúde; sem cópia de código por tenant.
4. Limite aceito: **dezenas de empresas por host** (alvo 20–40; capacidade a medir).

O detalhamento em tarefas (A-01..A-18, B-01..B-04, C-01..C-12), com aceite,
dependências e marcos, está em `docs/MULTIEMPRESA_TAREFAS_2026-12-03.md`.
A próxima tarefa de implementação é **A-01** (isolamento de recursos sensíveis).
