# A-01 — `FOLHA_PONTO_HOME` (raiz do tenant) — 2026-12-03

Etapa de isolamento multiempresa do modelo **um SQLite/processo por empresa**.
Nenhuma tabela de negócio recebeu `empresa_id`; nenhum teste foi removido ou
afrouxado; nenhum dado operacional foi lido.

## Contrato implementado

- **Sem `FOLHA_PONTO_HOME`**: todos os defaults históricos permanecem idênticos
  (`<projeto>/dados`, `<projeto>/config`, `<projeto>/config.ini`).
- **Com `FOLHA_PONTO_HOME`**: banco, backup, `config.ini`, keyrings, fotos de
  assinatura, fotos de funcionários, VAPID, banco legado do tablet, biometria,
  modelos faciais e caminhos de configuração dos serviços derivam da raiz do
  tenant.
- **Overrides explícitos vencem o home**: `FOLHA_PONTO_CONFIG_FILE` e
  `FOLHA_PONTO_VAPID_KEY_FILE` são novos; os overrides já existentes
  (`FOLHA_PONTO_DB`, `FOLHA_PONTO_BACKUP_DIR`, `FOLHA_PONTO_SIGNATURE_PHOTO_*`,
  `FOLHA_PONTO_TABLET_DATA_KEY_FILE`, `FOLHA_PONTO_FACE_MODELS_DIR`,
  `FOLHA_PONTO_ALLOWED_PATH_ROOTS`) mantêm precedência.
- **Raízes aprovadas**: sem override explícito, `_approved_path_roots()` passa a
  ser `(home,)`; a raiz do projeto **não** é incluída junto do home (evita
  vazamento entre tenants). Com `FOLHA_PONTO_ALLOWED_PATH_ROOTS`, o override
  continua mandando.
- **Sem efeitos de arquivo no import**: importar os módulos cria somente
  `dados/` e `dados/backup` (comportamento pré-existente de `_load_db_path`),
  agora contidos no home; nenhum banco, keyring, VAPID, foto ou `config.ini` é
  criado.

## Implementação

- Novo módulo `nucleo/paths.py` com leitura em tempo de chamada:
  `tenant_home()`, `data_dir()`, `config_dir()`, `data_path()`,
  `config_path()`, `config_file()`, `vapid_key_file()`.
- Os módulos que calculam constantes no import passaram a usar `nucleo.paths`:
  `app.py`, `nucleo/database.py`, `nucleo/database_validation.py`,
  `nucleo/field_crypto.py`, `nucleo/signature_photo_crypto.py`,
  `nucleo/tablet_data_crypto.py`, `modelos/assinatura_model.py`,
  `modelos/funcionarios_model.py`, `rotas/config_rotas.py`,
  `servicos/backup_service.py`, `servicos/jobs_service.py`,
  `servicos/monitoring_service.py`, `servicos/ponto_import_service.py`,
  `servicos/push_notification_service.py`,
  `servicos/reconhecimento_facial_service.py`, `servicos/tablet_piloto_db.py`,
  `servicos/tablet_piloto_service.py`.
- `_DEFAULT_DEMO_ROOT` permanece `<projeto>/runtime/demo`: modo demonstração não
  deriva do home (fora do escopo desta etapa).

## Inspecionado

- Inventário completo de caminhos/defaults/overrides (17 arquivos) e backup
  integral de código anterior em
  `.opencode/safety/a01-multiempresa-20261203/` com `manifest_before.json` e
  SHA-256.
- `sys.addaudithook` sobre `os.mkdir` durante o import com home inexistente
  comprovou a única origem de criação: `nucleo/database.py:206`
  (`_load_db_path` → `_sync_paths` → `_ensure_parent_dir`/`_backup_dir`).
- Três subprocessos manuais (sem home, tenant-a, tenant-b) confirmaram defaults
  históricos intactos e derivação completa; sem home e sem overrides nada é
  criado.

## Testado

`tests/test_multiempresa_home_20261203.py` — 11 regressões:

1. sem home mantém defaults históricos;
2. home deriva dados/config/VAPID;
3. home com espaços é normalizado;
4. home vazio/só espaços é ignorado;
5. overrides vencem o home;
6. overrides sem home;
7. raízes aprovadas sem home;
8. home aceita banco/backup do tenant e recusa outro tenant;
9. override explícito de raízes vence o home;
10. dois subprocessos isolam banco, keyrings, fotos, VAPID, config e modelos
    (efeito de import contido em `dados`/`dados/backup`, zero arquivos);
11. subprocesso sem home reproduz defaults e respeita overrides.

Resultado: **11 passed em 15,16 s** (venv do projeto, Windows). Ruff e
compileall dos 19 arquivos alterados/novos: limpos.

## Limites

- A validação é de caminhos e isolamento de instância; não cobre provisionamento,
  porta, domínio, serviço Windows nem backup por tenant (etapas seguintes).
- Nenhum dado real, `.env`, serviço, firewall ou chave operacional foi tocado.
