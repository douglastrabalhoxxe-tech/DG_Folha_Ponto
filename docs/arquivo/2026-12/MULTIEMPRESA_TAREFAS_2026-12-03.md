# Multiempresa — registro de tarefas e decisões (2026-12-03)

> **Atualização de 2026-12-31:** a criação de empresas foi refeita, igual no Windows e no Linux, e está em [EMPRESAS.md](../../EMPRESAS.md). Ela atende A-01, A-03 a A-08 e A-15 e dispensa o Redis (A-02), porque cada empresa tem processo próprio. Continuam abertas: restauração e cópia externa automática por empresa (A-09), atualização por etapas (A-10 e A-11), remoção pela tela (A-13), APK por empresa (A-17) e k8s (A-16). O agente de `deploy/oracle` citado abaixo foi removido.

**Origem:** validação da entrega da Etapa 0
(`docs/MULTIEMPRESA_ETAPA0_2026-12-03.md`, PR #114).
**Natureza:** planejamento. Nenhuma tarefa abaixo foi implementada nesta
atualização, exceto a C-01, já concluída (ver §5).
**Regra:** uma tarefa por vez; implementado ≠ inspecionado ≠ testado; nenhuma
tabela de negócio ganha `empresa_id`; nenhum teste é removido ou afrouxado.

Legenda de status: `[ ]` pendente · `[~]` em andamento · `[x]` concluída.

---

## 0. Decisões validadas

| ID | Decisão | Resposta | Efeito no plano |
|---|---|---|---|
| D-01 | Ordem das etapas e escopo Windows/k8s | **Sim** — ordem 1→2→3→4 mantida; **Windows e k8s entram no escopo** | Acrescentada a **Etapa 5** (paridade Windows/k8s), depois das Etapas 1–4 |
| D-02 | Redis | **Prefixo por tenant** (Redis compartilhado) | A-02 usa prefixo em cache e rate limit; não haverá Redis por empresa |
| D-03 | “Piloto-first” de atualização | **Decisão do engenheiro** (ver abaixo) | A-11 define o procedimento; sem cópia de código por tenant |
| D-04 | Limite operacional | **Dezenas de empresas** por host | Capacidade alvo 20–40 instâncias; medir RSS/portas/backups (§4) |
| D-05 | Invariantes | Mantidas | Sem `empresa_id`; sem afrouxar testes; dados sintéticos; nada operacional sem autorização escrita |

### D-03 — decisão sobre “piloto-first”

**Decisão:** árvore de código **única** + **marcador de release** por instância.
Não haverá cópia de código por tenant (inviável em dezenas de empresas e
contrária ao modelo de um processo por empresa com atualização controlada).

Procedimento de atualização:

1. publicar o release no diretório de código único e gravar o identificador
   (`FOLHA_PONTO_RELEASE` + arquivo `RELEASE`);
2. parar, atualizar e subir **apenas** o tenant piloto;
3. aguardar `/health` e `/ready`, executar smoke (login, ponto, espelho,
   relatório) e conferir o log do unit;
4. se o piloto falhar: reverter o código para o release anterior e subir o
   piloto de volta, sem tocar nos demais tenants;
5. se o piloto passar: repetir tenant a tenant, **parando no primeiro erro**;
6. registrar o resultado por tenant (release, horário, saúde, responsável).

O “piloto” é um tenant designado por configuração
(`FOLHA_PONTO_PILOT=1` ou lista no painel), não uma cópia de código.

---

## 1. Regras de execução

1. Uma tarefa por vez; não abrir duas frentes de implementação simultâneas.
2. Evidência separada: **implementado**, **inspecionado**, **testado**.
3. Nenhum teste removido, pulado ou afrouxado; cobertura igual ou maior.
4. Dados sintéticos (`set_db_path_for_testing`, `init_db`, `create_app({"TESTING": True})`);
   nunca banco, backup, foto ou segredo operacional.
5. `pytest` → cobertura → `ruff` → `compileall` antes de fechar a tarefa.
6. Commit em branch + PR ao final de cada pedido; nunca acumular trabalho sem commit.
7. Se o comportamento real divergir do descrito, **parar e relatar** em vez de supor.
8. Windows/k8s só entram em implementação na Etapa 5, após as Etapas 1–4 verdes.

---

## 2. Trilha A — Multiempresa

### 2.1 Etapa 1 — isolamento por empresa

| ID | Tarefa | Entregável | Aceite | Depende | Status |
|---|---|---|---|---|---|
| A-01 | Isolar recursos sensíveis por tenant | Env por tenant para: `FOLHA_PONTO_TABLET_DATA_KEY_FILE`, `FOLHA_PONTO_SIGNATURE_PHOTO_KEY_FILE`, `FOLHA_PONTO_BIOMETRIA_DIR` (novo), `FOLHA_PONTO_FUNCIONARIO_FOTO_DIR` (novo), `FOLHA_PONTO_VAPID_PATH` (novo), `FOLHA_PONTO_CONFIG` (novo, usado por `nucleo/database.py` e `nucleo/field_crypto.py`) e `FOLHA_PONTO_TENANT_UPLOAD_ROOT` (novo) | Duas instâncias sintéticas com diretórios/chaves distintos não leem nem escrevem dados uma da outra; sem env, o comportamento single-tenant atual é preservado; testes direcionados verdes; Ruff/compileall limpos | — | `[ ]` |
| A-02 | Prefixo de Redis por tenant | `servicos/cache_service.py::cached` e `rotas/auth_rotas.py` (`Limiter`) usando prefixo derivado de `FOLHA_PONTO_TENANT`; fallback explícito para instância single-tenant | Chaves de cache e contadores de rate limit de tenants distintos não colidem; teste com dois prefixos e o mesmo `key_prefix` de função | A-01 (tenant definido) | `[ ]` |
| A-03 | Marcador de identidade e boot fail-closed | Migração 25 com tabela `tenant_identity` (tenant, hash do caminho do DB, fingerprint da `FIELD_KEY`, versão de schema, timestamps); seed grava; `create_app`/`init_db` valida `FOLHA_PONTO_TENANT` + fingerprint e **falha fechado**; caminho de adoção para bancos existentes | Instância com tenant errado, banco errado ou chave errada não sobe; banco legado sem marcador tem adoção explícita e auditada; testes de boot negativo e positivo | A-01 | `[ ]` |
| A-04 | Testes de isolamento entre instâncias | Novo `tests/test_multiempresa_isolamento.py`: dois bancos, duas chaves, dois diretórios, mesmo processo de teste; leitura/escrita cruzada deve falhar ou não enxergar | Nenhum dado cruza; boot com identidade trocada levanta erro; suíte existente sem regressão | A-01..A-03 | `[ ]` |
| A-05 | Provisioner grava os novos envs | `deploy/oracle/provision-agent.py::write_env`, `provision-tenant.sh`, `env.production.example` e `provisioner.env.example` com os caminhos sob `<data_root>`; `FOLHA_PONTO_TENANT` e `FOLHA_PONTO_CONTROL_PANEL` no env | Teste unitário de `write_env` com raiz sintética confere cada variável e permissões 0600; nenhum caminho compartilhado sobra | A-01..A-03 | `[ ]` |

**Ordem interna:** A-01 → A-02 → A-03 → A-04 → A-05.

### 2.2 Etapa 2 — provisionamento seguro

| ID | Tarefa | Entregável | Aceite | Depende | Status |
|---|---|---|---|---|---|
| A-06 | Restringir `/admin/tenants` à instância de controle | Flag `FOLHA_PONTO_CONTROL_PANEL=1` (padrão do painel na porta 5000); demais instâncias respondem 404 e não registram a rota; pedido criado fora do painel é recusado | Teste com duas apps: painel vê/opera; tenant comum recebe 404; nenhum pedido órfão | A-05 | `[ ]` |
| A-07 | Rollback do provisionamento | Agente registra artefatos criados (env, seed, unit, site nginx, diretórios) e, em falha, desfaz na ordem inversa; status `erro` com motivo; retry idempotente | Falha simulada em cada passo deixa estado limpo; reexecução não duplica; banco/arquivos sintéticos | A-05 | `[ ]` |
| A-08 | Painel superadmin auditado e segredos | Auditoria de criar/aprovar/reprovar/remover tenant; senha admin só cifrada (`FIELD_KEY`); nenhum segredo em log ou resposta; permissão de superadmin separada de admin de tenant | Testes de autorização e de ausência de plaintext; trilha de auditoria legível | A-06 | `[ ]` |

### 2.3 Etapa 3 — backup, migrações e atualização

| ID | Tarefa | Entregável | Aceite | Depende | Status |
|---|---|---|---|---|---|
| A-09 | Backup agendado e restore por tenant | `folha-ponto-backup@.service` + `.timer`, retenção configurável, script de restore por tenant e verificação de integridade | Backup roda por tenant em teste sintético; restore reconstrói o banco e falha se o arquivo estiver corrompido; retenção não apaga o último backup | A-05 | `[ ]` |
| A-10 | Migrações em sequência parando no primeiro erro | Confirmar `run_migrations` (já para no primeiro erro) e fazer o fluxo de atualização abortar o tenant, marcando schema incompatível na saúde; nenhum tenant seguinte é atualizado | Teste com migração que falha: banco anterior íntegro, status de erro, rollout interrompido | A-09 | `[ ]` |
| A-11 | Atualização piloto-first | `scripts/linux/release_rollout.py` (runner injetável) + `RELEASE`/`FOLHA_PONTO_RELEASE` + gate de `/health` e `/ready` + rollback do piloto | Teste com runner falso: piloto falha → demais intocados; piloto passa → rollout sequencial para no primeiro erro; mesma contagem de testes | A-10 | `[ ]` |

### 2.4 Etapa 4 — operação

| ID | Tarefa | Entregável | Aceite | Depende | Status |
|---|---|---|---|---|---|
| A-12 | Saúde agregada | Coletor no painel lendo `/health`/`/ready` de cada tenant (porta local) + página `/admin/saude` + estado por tenant | Teste com três instâncias sintéticas (ok, degradada, fora) mostra o agregado correto e não derruba o painel | A-06 | `[ ]` |
| A-13 | Remoção de tenant | Confirmação forte (nome + frase), backup final obrigatório, auditoria, parada e remoção de unit/nginx/env/diretórios; backup preservado | Remoção sem confirmação/backup é recusada; remoção válida deixa apenas o backup final e o registro de auditoria | A-09, A-12 | `[ ]` |
| A-14 | Pareamento de kiosque por empresa | Provar que `codigo_pareamento`/dispositivos são do banco do tenant; código de uma empresa não pareia em outra; APK/assetlinks por tenant via env | Teste com dois bancos: código de A recusado em B; catálogo/assetlinks isolados | A-01, A-04 | `[ ]` |

### 2.5 Etapa 5 — paridade Windows/k8s (escopo confirmado)

| ID | Tarefa | Entregável | Aceite | Depende | Status |
|---|---|---|---|---|---|
| A-15 | Windows multiempresa | Serviço por tenant (ou lançador que instancia N serviços) com env/DB/dirs/chaves próprios; script de instalação/remoção; sem DB compartilhado | Duas instâncias Windows sintéticas com bancos distintos; serviço de A não enxerga B; testes de configuração e de isolamento | Etapas 1–4 | `[ ]` |
| A-16 | k8s multiempresa | Um Deployment/StatefulSet + PVC + Secret por tenant (ou namespace por tenant); probes; `replicas: 1` por tenant; sem Redis sem prefixo | Manifestos válidos (parse YAML em teste), sem chaves duplicadas, sem DB compartilhado; documentação de rollout | Etapas 1–4 | `[ ]` |
| A-17 | APK/assetlinks por tenant | Env por tenant para catálogo e `assetlinks.json`; validação de domínio por tenant | Dois tenants com catálogos distintos não se misturam; assetlinks do domínio correto | A-01 | `[ ]` |

### 2.6 Documentação

| ID | Tarefa | Entregável | Aceite | Depende | Status |
|---|---|---|---|---|---|
| A-18 | Documentação final | Atualizar `docs/ESTRUTURA_SISTEMA.md`, `README.md`, `CHANGELOG.md`, runbooks de provisionamento/backup/rollout/remoção e diagrama do modelo | Documentação coerente com o código; comandos reproduzíveis; sem dados operacionais | Etapas 1–5 | `[ ]` |

---

## 3. Trilha B — qualidade e performance

| ID | Tarefa | Entregável | Aceite | Depende | Status |
|---|---|---|---|---|---|
| B-01 | Reconciliação da suíte baseline | Concluir a execução sem cobertura iniciada em 2026-12-03, parsear `junit_after.xml` e comparar com o baseline de 28/11 (3120 testes, 13 falhas, 3439,4 s) | Lista de falhas classificada (pré-existente × regressão); nenhuma falha atribuída aos ajustes S-01..S-03 sem evidência; regressões corrigidas | — | `[~]` |
| B-02 | Tabela de performance da Etapa 0 | Consolidar JUnit + plugin instrumentado: setup/call/teardown, custo por teste, top 30, custo de `create_app`/migrações | Tabela reproduzível com a mesma instrumentação antes/depois; nenhuma métrica de recorte apresentada como global | B-01 | `[ ]` |
| B-03 | Meta < 10 min | Otimizar os maiores custos (compilação de URL rules/Flasgger, `create_app`, sessões, migrações) sem remover/afrouxar testes | Mesma contagem de testes coletados/aprovados; cobertura igual ou maior; tempo < 10 min na mesma máquina/instrumentação | B-02 | `[ ]` |
| B-04 | Plugin de contagem | Estabilizar e documentar `perf_count_plugin.py` (uso, limites, comparação) | Plugin reproduzível em subconjunto; documentação no repositório | B-02 | `[ ]` |

---

## 4. Trilha C — auditoria independente

| ID | Tarefa | Entregável | Aceite | Status |
|---|---|---|---|---|
| C-01 | Commitar o mapeamento da fase 1 | `961bc2a:AUDITORIA/2026-12-03/01_MAPEAMENTO.md` na branch `audit/2026-12-03-auditoria-100` | Commit `6caf9a0`, push e PR #115 | `[x]` |
| C-02 | Fase 2 — Python | Achados de backend (Flask, serviços, tipagem, recursos) com evidência | Relatório da fase com arquivo→linha→cenário | `[ ]` |
| C-03 | Fase 3 — SQLite/dados | Schema, índices, transações, WAL, backup e integridade | Relatório da fase | `[ ]` |
| C-04 | Fase 4 — Segurança | AuthN/AuthZ, CSRF, sessões, multi-tenant, segredos, uploads, XSS/SQLi/path traversal | Relatório da fase | `[ ]` |
| C-05 | Fase 5 — JavaScript | XSS, listeners duplicados, estado, fetch/SSE, CSP | Relatório da fase | `[ ]` |
| C-06 | Fase 6 — Frontend/HTML/CSS | Templates, acessibilidade, responsividade, CSP, estados de UI | Relatório da fase | `[ ]` |
| C-07 | Fase 7 — UX/UI | Navegação, hierarquia, contraste, legibilidade, evidências visuais | Relatório da fase | `[ ]` |
| C-08 | Fase 8 — Performance | Inicialização, latência, CPU/memória, consultas, N+1, caches | Relatório da fase | `[ ]` |
| C-09 | Fase 9 — Java/Android | Manifest, Gradle, permissões, WebView, asset links | Relatório da fase | `[ ]` |
| C-10 | Fase 10 — PowerShell/Windows | Serviço, instalação, backup, portas, permissões | Relatório da fase | `[ ]` |
| C-11 | Fase 11 — Arquitetura | Camadas, dependências, acoplamento, manutenibilidade | Relatório da fase | `[ ]` |
| C-12 | Fase 12 — Consolidação | Relatório consolidado, severidade, evidências, validação por segundo modelo e plano de correção | Relatório final + PR | `[ ]` |

> A numeração das fases segue o plano da auditoria em
> `AUDITORIA/2026-12-03/00_MODELO_ESCOLHIDO.md`; se o plano oficial divergir,
> prevalece o plano e esta tabela é ajustada com registro da divergência.

---

## 5. Marcos e sequência recomendada

| Marco | Conteúdo | Critério de saída |
|---|---|---|
| M1 — Etapa 1 | A-01..A-05 | Duas instâncias sintéticas isoladas; boot fail-closed; provisioner grava envs; testes verdes |
| M2 — Etapa 2 | A-06..A-08 | Painel restrito; rollback comprovado; auditoria do painel |
| M3 — Etapa 3 | A-09..A-11 | Backup/restore por tenant; migração para no primeiro erro; rollout piloto-first |
| M4 — Etapa 4 | A-12..A-14 | Saúde agregada; remoção segura; kiosque isolado |
| M5 — Etapa 5 | A-15..A-17 | Windows e k8s com instância por tenant; APK/assetlinks isolados |
| M6 — Documentação | A-18 | Docs e runbooks coerentes; PR final |
| Q1 — Qualidade | B-01..B-04 | Suíte reconciliada; tabela de performance; meta < 10 min |
| Q2 — Auditoria | C-02..C-12 | Relatório final validado por segundo modelo |

**Regra de sequência:** A-01 é a próxima tarefa de implementação. B-01/B-02
avançam quando a execução em background terminar. C-02..C-12 são sequenciais e
não bloqueiam as Etapas 1–5, mas o relatório final (C-12) depende de todas.

---

## 6. Capacidade para “dezenas” (D-04)

Premissas a medir antes de declarar suporte:

- **Processos:** 20–40 instâncias `folha-ponto@<tenant>` no mesmo host; medir RSS
  por instância com Waitress `WAITRESS_THREADS=4` (estimativa inicial de
  80–150 MB por processo; validar com medição real).
- **Portas:** 5001–65535; `used_ports()` já reserva portas de pedidos ativos;
  revalidar no provisionamento (A-07).
- **Systemd/nginx:** um unit e um site por tenant; validar limites de
  `DefaultTasksMax`/file descriptors do host.
- **Backups:** espaço em disco cresce linearmente; retenção por tenant (A-09).
- **Redis:** um único Redis com prefixo por tenant (D-02); monitorar memória e
  chaves órfãs na remoção (A-13).
- **Atualização:** rollout sequencial com gate de saúde (A-11); janela cresce
  linearmente com o número de tenants.
- **Limite:** se a medição indicar que 40 instâncias não cabem com folga, o
  modelo “processo por empresa” fica limitado a menos de 40 e a alternativa
  (roteador multi-tenant/containers) volta à mesa — decisão registrada em A-18.

---

## 7. Rastreabilidade

- Entrega da Etapa 0: `docs/MULTIEMPRESA_ETAPA0_2026-12-03.md` (PR #114).
- Auditoria fase 1: `961bc2a:AUDITORIA/2026-12-03/01_MAPEAMENTO.md` (PR #115, commit `6caf9a0`).
- Baseline de performance: execução de 28/11 (3120 testes, 13 falhas, 3439,4 s)
  e execução de 2026-12-03 em andamento (`%TEMP%\perf_suite_20261203`).
- Ajustes de segurança já entregues: commit `0db0f40` (PR #113).

---

## 8. Critérios de aceite globais (todas as tarefas)

- [ ] Nenhuma tabela de negócio ganhou `empresa_id`.
- [ ] Nenhum teste removido, pulado ou afrouxado.
- [ ] Cobertura igual ou maior que a canônica vigente.
- [ ] `pytest`, cobertura, `ruff` e `compileall` limpos no escopo alterado.
- [ ] Evidência separando implementado, inspecionado e testado.
- [ ] Commit em branch + PR ao final de cada pedido.
- [ ] Nenhum dado operacional, serviço, firewall, Cloudflare ou Oracle tocado
      sem autorização explícita por escrito.
