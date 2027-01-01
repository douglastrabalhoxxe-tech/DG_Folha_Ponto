# Configuração

O sistema lê variáveis de ambiente, o arquivo `.env` na raiz e o `config.ini`. Uma variável já definida no sistema operacional vale mais que o `.env`. Nenhum desses arquivos vai para o Git.

Comece copiando [.env.example](../.env.example) e [config.ini.example](../config.ini.example). Para servidor, use [env.production.example](../deploy/env.production.example). Depois de mudar qualquer valor, reinicie o serviço.

## Chaves obrigatórias

Cada chave é independente. Gere um valor diferente para cada uma:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

| Variável | Protege |
|---|---|
| `FOLHA_PONTO_SECRET` | Sessões de login |
| `FOLHA_PONTO_FIELD_KEY` | Campos cifrados do banco. Mínimo de 32 caracteres |
| `FOLHA_PONTO_BACKUP_KEY` | Cópias automáticas do banco |
| `FOLHA_PONTO_AUDIT_KEY` | Registro de auditoria. Mínimo de 32 caracteres |
| `FOLHA_PONTO_PAIRING_KEY` | Códigos de pareamento dos aparelhos |
| `FOLHA_PONTO_FULL_BACKUP_KEY` | Pacote completo. Necessária para criar e abrir o pacote |
| `FOLHA_PONTO_HMAC_KEY` | Opcional. Índices de busca e integridade |
| `FOLHA_PONTO_SECRET_ANTERIOR` | Só durante uma troca de chaves. Retire após 30 dias |

**Perder a `FIELD_KEY` torna os dados cifrados ilegíveis.** Não troque uma chave à mão: siga [Trocar as chaves](BACKUP_E_RESTAURACAO.md#trocar-as-chaves).

## Endereço e rede

| Variável | Padrão | Uso |
|---|---|---|
| `FOLHA_PONTO_HOST` | `127.0.0.1` | Só o próprio computador. Use `0.0.0.0` para atender a rede local |
| `FOLHA_PONTO_PORT` | `5000` | Porta do serviço |
| `FOLHA_PONTO_TRUSTED_HOSTS` | vazio | Nomes de site aceitos, separados por vírgula |
| `FOLHA_PONTO_TRUST_PROXY` | `0` | `1` quando houver proxy ou túnel HTTPS na frente |
| `FOLHA_PONTO_TRUSTED_PROXY_IPS` | `127.0.0.1,::1` | Endereços do proxy |
| `FOLHA_PONTO_COOKIE_SECURE` | conforme o ambiente | `auto`, `1` ou `0`. `auto` exige HTTPS só quando a conexão é HTTPS |
| `FOLHA_PONTO_FORCE_HTTPS` | `0` | Redireciona HTTP para HTTPS |
| `FOLHA_PONTO_FORCE_HSTS` | `0` | Navegador passa a usar só HTTPS |
| `FOLHA_PONTO_ENABLE_CSP` | `1` | Bloqueia scripts estranhos à página |
| `FOLHA_PONTO_ROOT_LANDING` | `portal` | `admin` abre o painel no endereço principal |
| `FOLHA_PONTO_USE_SSL` | `0` | HTTPS direto, com certificado em `config/ssl/`. Prefira um proxy |

## Pastas

| Variável | Conteúdo |
|---|---|
| `FOLHA_PONTO_HOME` | Raiz dos dados. Separa uma instalação de outra |
| `FOLHA_PONTO_DB` | Banco principal |
| `FOLHA_PONTO_BACKUP_DIR` | Cópias automáticas |
| `FOLHA_PONTO_DOCUMENTACAO_DIR` | Anexos e documentos dos funcionários |
| `FOLHA_PONTO_SIGNATURE_PHOTO_DIR` | Fotos cifradas dos aceites |
| `FOLHA_PONTO_BRANDING_DIR` | Logo e ícones |
| `FOLHA_PONTO_FACE_MODELS_DIR` | Modelos de reconhecimento facial |
| `FOLHA_PONTO_LOG_DIR` | Registros de erro |
| `FOLHA_PONTO_ALLOWED_PATH_ROOTS` | Pastas em que o sistema pode gravar banco e cópias |
| `FOLHA_PONTO_CONFIG_FILE`, `FOLHA_PONTO_VAPID_KEY_FILE`, `FOLHA_PONTO_SIGNATURE_PHOTO_KEY_FILE`, `FOLHA_PONTO_TABLET_DATA_KEY_FILE` | Arquivos de configuração e de chaves em outro lugar |

## Login e sessões

| Variável | Padrão |
|---|---|
| `FOLHA_PONTO_LOGIN_MAX_FAILURES` | 5 erros |
| `FOLHA_PONTO_LOGIN_FAIL_WINDOW_MIN` | 15 minutos para contar os erros |
| `FOLHA_PONTO_LOGIN_LOCK_MIN` | 30 minutos de bloqueio |
| `FOLHA_PONTO_LOGIN_RATE` e `FOLHA_PONTO_API_LOGIN_RATE` | 8 por minuto |
| `FOLHA_PONTO_API_REFRESH_RATE` | 20 por minuto |
| `FOLHA_PONTO_API_ACCESS_TTL` | 1.800 segundos |
| `FOLHA_PONTO_API_REFRESH_TTL` | 14 dias, em segundos |
| `FOLHA_PONTO_PORTAL_CONTEXTO_DIAS` | 30 dias de validade da autorização do navegador para bater ponto (1 a 90) |
| `FOLHA_PONTO_PORTAL_OFFLINE_FACIAL` | Desligado. Liga o rosto sem internet no portal |
| `FOLHA_PONTO_ACEITE_REQUIRE_FACE` | `1`. Exige rosto na ciência do espelho |

## Cópias, tarefas e cache

| Variável | Padrão |
|---|---|
| `FOLHA_PONTO_BACKUP_RETENTION_COUNT` e `_DAYS` | 3 cópias e 3 dias |
| `FOLHA_PONTO_BACKUP_MAX_AGE_HOURS` | Alerta depois de 24 horas sem cópia |
| `FOLHA_PONTO_RESTORE_UPLOAD_MAX_BYTES` | 2 GiB |
| `FOLHA_PONTO_ENABLE_JOBS` e `FOLHA_PONTO_ENABLE_SCHEDULER` | Ligam tarefas e rotinas agendadas |
| `FOLHA_PONTO_JOB_POLL_SECONDS`, `_MAX_IDLE_SECONDS`, `_TIMEOUT_SECONDS` | 5, 30 e 120 segundos |
| `FOLHA_PONTO_LOCAL_CACHE` e `_MAX_ENTRIES` | Ligado, 256 itens |
| `FOLHA_PONTO_DISABLE_REDIS` | `1` desliga o Redis, que é opcional |
| `FOLHA_PONTO_ALLOW_MEMORY_RATELIMIT` | `1` permite contar tentativas em memória, sem Redis |
| `REDIS_URL` e `RATELIMIT_STORAGE_URI` | Endereços do Redis, se usado |
| `WAITRESS_THREADS` | Atendimentos ao mesmo tempo |
| `FOLHA_PONTO_SLOW_QUERY_MS` | Registra consulta acima de 500 ms |
| `FOLHA_PONTO_TELEMETRY_SECONDS` | 300 segundos entre medições |
| `FOLHA_PONTO_SECURITY_SCAN_INTERVAL_SECONDS` | 120 segundos |

## Reconhecimento facial

`FOLHA_PONTO_FACE_MAX_CONCURRENT` (1) e `FOLHA_PONTO_FACE_QUEUE_TIMEOUT` (8 segundos) limitam o uso do processador. `FOLHA_PONTO_FACE_COSINE_THRESHOLD` e `FOLHA_PONTO_FACE_AMBIGUITY_MARGIN` mudam o rigor da comparação. Não altere sem testar com pessoas autorizadas: um valor frouxo confunde pessoas.

## Aplicativos, notificações e demonstração

| Grupo | Uso |
|---|---|
| `FOLHA_PONTO_ANDROID_APK_*` | Arquivo, versão e responsável do Portal. Com final `_PONTO`, do quiosque |
| `FOLHA_PONTO_VAPID_*` | Chaves e contato das notificações. Sem elas, o sistema gera as próprias |
| `FOLHA_PONTO_DEMO_MODE`, `_DEMO_ROOT`, `_DEMO_DB`, `_DEMO_PASSWORD` | Modo de demonstração, com banco e dados inventados, sempre separado do banco real |
| `FOLHA_PONTO_SEED_DIR` | Pasta com o banco inicial do container |
| `FOLHA_PONTO_EMPRESAS_*` | Painel de empresas. Ver [Empresas](EMPRESAS.md) |

## config.ini

| Seção | Chave | Padrão | Uso |
|---|---|---|---|
| `server` | `port` | 5000 | Porta |
| `server` | `backup_hora` | 12 | Hora da cópia diária |
| `server` | `session_timeout_minutes` | 10 | Inatividade no painel |
| `server` | `funcionario_app_session_days` | 7 | Duração do acesso no portal |
| `server` | `cookie_secure`, `force_https` | ver exemplo | Mesmo papel das variáveis |
| `jornada` | `adicional_noturno_percentual` | 20 | Nunca abaixo de 20 |
| `rep` | `inpi`, `desenvolvedor_*`, `responsavel_cpf` | vazio | Dados do AFD e do AEJ |
| `database` | `path` | vazio | Banco em outro lugar |
| `backup` | `path` | vazio | Pasta das cópias |

As chaves de segurança também podem ficar em `[server]`, mas a variável de ambiente tem preferência.
