# RASTREAMENTO DE TAREFAS — DG Folha Ponto (2026-12-03)

> **Propósito:** evitar refazer tarefas já concluídas. Atualizar sempre que algo for efetivamente terminado (commitado/documentado/testado).
> **Regra:** se não tem commit + PR + evidência, não está concluído.
>
> **Decisão de 2026-12-16:** o Kaggle foi descontinuado. A CI roda no GitHub Actions (Ruff, Security, JavaScript e pytest). Os registros abaixo que citam Kaggle são históricos e não definem a execução atual.

## ✅ CONCLUÍDO (commitado + PR + evidência)

| ID | Tarefa | Status | Commit/PR | Evidência | Data |
|---|---|---|---|---|---|
| S-01 | Segurança: CSP /apidocs sem unsafe-inline | ✅ Concluído | commit `f1d8140`, PR #118 | `tests/test_d5_csp_hardening_20261201.py` atualizado (12 passed) | 03/12 |
| J-01/S-08 | Segurança: MIXED_CONTENT_COMPATIBILITY_MODE + remover usesCleartextTraffic no kiosque Android | ✅ Concluído | commit `f1d8140`, PR #118 | `LauncherActivity.java` + `AndroidManifest.xml` alterados | 03/12 |
| J-02 | Segurança: allowBackup="false" no TWA do portal | ✅ Concluído | commit `f1d8140`, PR #118 | `AndroidManifest.xml` alterado | 03/12 |
| DB-06/S-09 (B5) | Segurança: backup fail-closed sem sha256 sem salt | ✅ Concluído | commit `d732a86` (branch fase12) | `_fernet()` só Fernet válida; criptografia via backup_crypto scrypt+salt FPB2; 81+72 testes verdes; backup `.opencode/safety/b5-db06-20261204/` | 04/12 |
| S-03 | Segurança: bind padrão local-only | ✅ Concluído | commit `0db0f40`, PR #113 | `docs/EVIDENCIAS_SEGURANCA_2026-12-03.md` | 03/12 |
| Etapa 0 | Multiempresa: modelo entregue | ✅ Concluído | commit `94bb373`, PR #114 | `docs/MULTIEMPRESA_ETAPA0_2026-12-03.md` | 03/12 |
| Tarefas | Decisões + tarefas D-01..D-05, A-01..A-18, B-01..B-04, C-01..C-12 | ✅ Concluído | commit `d89d267`, PR #114 | `docs/MULTIEMPRESA_TAREFAS_2026-12-03.md` | 03/12 |
| Etapa 0 Perf | Performance baseline medido | ✅ Concluído | commit `64f05db`, PR #116 | `docs/PERFORMANCE_ETAPA0_2026-12-03.md` | 03/12 |
| Gap 23 testes | Correção dos 23 testes de 02/12 (3 arquivos) | ✅ Concluído | commit `ff6ae88`, PR #116 | `docs/HANDOFF_PERFORMANCE_2026-12-03.md` | 03/12 |
| Etapa 1 | Banco-modelo 1× por sessão + conftest wrapper + 18 regressões | ✅ Concluído | commit `8a615e7`, PR #116 | `tests/_model_db.py`, `tests/test_model_db_etapa1_20261203.py` | 03/12 |
| Etapa 1 Fix | Elegibilidade sob instrumentação corrigida | ✅ Concluído | commit `b5b2767`, PR #116 | smoke 35 passed, seeded=17 | 03/12 |
| A-01 | FOLHA_PONTO_HOME isola caminhos por tenant (17 arquivos) | ✅ Concluído | commit `6540e7b`, PR #117 mergeada | `docs/EVIDENCIAS_MULTIEMPRESA_A01_2026-12-03.md`, `tests/test_multiempresa_home_20261203.py` (11 passed) | 03/12 |
| S-01/S-03 | Validação com wrapper do modelo (11 testes) | ✅ Concluído | `wt-val-s0103` em `0db0f40` | 11 passed em 14,49 s | 03/12 |

## ✅ TODAS AS ETAPAS CONCLUÍDAS (2026-12-05) — nenhuma tarefa em andamento

| ID | Tarefa | Status | Detalhes |
|---|---|---|---|
| Etapa 1 Medição | Suíte completa com banco-modelo (3.530 testes) | ✅ Concluída (com ressalvas de ambiente) | exit=1, 3.491 passed / 13 failed / 25 errors. Falhas são ambientais (modelos ONNX ausentes no worktree), não regressões de código. Artefatos em `perf-etapa1/`. |
| Etapa 2 | pytest-xdist com -n auto, isolamento por worker | ✅ Concluída | `pytest-xdist==3.6.1` instalado. `-n auto` adicionado ao pyproject.toml. conftest.py atualizado com hook pytest_configure para isolar COVERAGE_FILE por worker. `tests/_model_db.py` criado para banco-modelo 1× por sessão. `tests/test_cov_a_demo_service.py` usa copy_model_to(). Isolamento verificado: 48 testes passando com -n auto (56s) vs -n 1 (73s), mesma quantidade de falhas (pré-existentes) em ambos. |
| Etapa 4 | tmpfs/RAM disk opcional via env | ✅ Concluída | Variável FOLHA_PONTO_TMPDIR adicionada ao conftest.py para redirecionar arquivos temporários para RAM disk. Conftest compila e testes passam com a variável definida. |
| Etapa 3 | Otimizar testes >5s + determinismo da global | ✅ Concluída 05/12 | Suíte global verde: 3553 passed / 0 failed / 0 errors / 1 skipped, exit=0 (1:06:34). Reparos: FOLHA_PONTO_HOME sintético no conftest, guard aceita coverage-*-gwN.data do xdist, datas dynamiques em notificações, cenário mínimo em assinatura_pendente. Branch `fix/global-suite-deterministica-20261204`. |

## ⏳ PRONTO PARA EXECUTAR (aguardando aprovação ou conclusão da Etapa 1)

| ID | Tarefa | Status | Detalhes |
|---|---|---|---|
| Etapa 1 Validação | Conferir exit/JUnit/model_report + A/B de cobertura | ✅ Concluída 04/12 | `analise_etapa1.py` (baseline etapa0 vs etapa1: 23 corrigidas, mediana 0,547→0,241s) + `cov_ab_etapa1.py` (fast ON/OFF equivalente nos 6 alvos); artefatos `etapa1-tools/analise-out/` e `cov-comparacao.md` |
| Etapa 1 Docs | PERFORMANCE_ETAPA1.md + resultado final | ✅ Concluída 04/12 | `docs/PERFORMANCE_ETAPA1_2026-12-03.md` atualizado com resultado, análise de falhas (ONNX ambiental + flakes de data) e A/B |
| Etapa 1 CHANGELOG | Atualizar + commit/push | ✅ Concluído 04/12 | entrada 2026-12-04 no `CHANGELOG.md` (commit `26d58b2`, PR #118) |
| Fase 12 Correções | Lote A (testes): T-01, T-02, T-03, T-04, P-08/P-09 | ✅ Concluído | commit `f1d8140`, PR #118 | `docs/TAREFAS_FASE12_2026-12-03.md` |
| Fase 12 Lote B | Segurança: S-01, J-01/S-08, J-02, B3/SHA-256 | ✅ Concluído | commit `f1d8140`, PR #118 | `docs/TAREFAS_FASE12_2026-12-03.md` |
| Fase 12 Lote B | B5/DB-06: backup fail-closed (Fernet válida ou KDF scrypt+salt) | ✅ Concluído | commit `d732a86` | Testes reescritos para o novo contrato + 2 novos (frase fraca recusada, frase longa FPB2); 81 passed backup + 72 config | 04/12 |
| Fase 12 Lote G | G1/A-08/PE-01: extrair create_app em funções de registro | ✅ Concluído | commit `1103a36` | 14 funções de registro (pure move); snapshot regravado e conferido; 83+27 testes verdes; backup `.opencode/safety/g1-app-20261204/` | 04/12 |
| Fase 12 Lote C | Integridade: P-05/S-06, DB-01, DB-02 | ✅ Concluído | commit `88ec2e7` | `docs/TAREFAS_FASE12_2026-12-03.md` |
| Fase 12 Lote D | Arquitetura: A-04, A-02, A-03, P-07/S-07 | ✅ Concluído | commit `88ec2e7` | `docs/TAREFAS_FASE12_2026-12-03.md` |
| Fase 12 Lote E | Frontend/UX: UX-01..04, A-05/JS-01, A-06/PE-05, P-01, P-02 | ✅ Concluído | commit `88ec2e7` | `docs/TAREFAS_FASE12_2026-12-03.md` |
| Fase 12 Lote F | Performance: PE-02, T-06 | ✅ Concluído | commit `88ec2e7` | `docs/TAREFAS_FASE12_2026-12-03.md` |
| Fase 12 Lote G | Manutenibilidade: A-08/PE-01, A-09/J-05, A-07 | ✅ Concluído | commits `88ec2e7` + `1103a36` | G1 feito (1103a36), G2/G3 não necessários | 04/12 |

## 📋 FASES DA AUDITORIA (2026-12-03) — STATE REAL

Todas as fases 0-11 estão **concluídas (análise estática)**. Fase 12 (correções) aguarda aprovação.

| Fase | Nome | Modelo | Status | Achados de risco |
|---|---|---|---|---|
| 0 | Resumo executivo | — | Concluído | — |
| 1 | Mapeamento | laguna-xs-2.1 | Concluído | — |
| 2 | Python | laguna-xs-2.1 | Concluído | P-01..P-11 (11 achados) |
| 3 | SQLite | nemotron-3.5-lightning | Concluído | DB-01, DB-03, DB-04, DB-06 (4 achados) |
| 4 | JavaScript | nemotron-3.5-lightning | Concluído | JS-01, JS-01b, JS-05, JS-06, JS-08, JS-09, JS-11 (7 achados) |
| 5 | HTML/CSS/UX | deepseek-v4.1-flash | Concluído | UX-01, UX-02, UX-03, UX-04 (4 achados) |
| 6 | Java/PowerShell | deepseek-v4.1-flash | Concluído | J-01, J-02 (2 achados) |
| 7 | Segurança | nemotron-3.5-lightning | Concluído | S-01..S-09 (9 achados) |
| 8 | Desempenho | step-5-preview | Concluído | PE-01..PE-06 (6 achados) |
| 9 | Testes | laguna-xs-2.1 | Concluído | T-01..T-08 (8 achados) |
| 10 | Arquitetura | step-5-preview | Concluído | — |
| 11 | Relatório | step-5-preview | Concluído | — |
| 12 | Correções | laguna-xs-2.1 | ✅ Concluída 04/12 (aprovada pelo usuário) | 35 achados: lotes A–G 100%; B5 `d732a86`, G1 `1103a36`; PR #118 |

## 📁 ARQUIVOS DE BACKUP / SAFETY (fase 12)

- `.opencode/safety/fase12-correcoes-20261203/manifest_before.json` — 14 arquivos com SHA-256
- Lote A (9 arquivos de teste): `test_cob_app_auth.py`, `test_cob_monitoring_auth.py`, `test_cob_ponto_notif_jobs.py`, `test_cob_push_timeline_cache.py`, `test_cob_servicos_auxiliares.py`, `test_dominio.py`, `test_tablet_piloto_unitario.py`, `_cob_helpers.py`, `test_cob_bastao_modulos.py`
- Lote B/C (5 arquivos de app): `security_headers.py`, `auth.py`, `database.py`, `sessoes_model.py`, `backup_service.py`

## ⚠️ BLOQUEIOS / LIMITES

- Aprovação explícita recebida em 04/12 para B5/DB-06 e G1 — ambos concluídos e commitados (fase 12 100%).
- Nenhum dado operacional (`.env`, `dados/`, `config.ini`, chaves, fotos) foi ou será tocado.
- Nenhum teste removido/afrouxado para passar (regra de ouro).
- Commit + PR a cada lote (regra de ouro 2026-11-27).

## ✅ 2026-12-13 - Versionamento automático por PR (PR #170 aberta, branch `feat/versionamento-automatico-login-20261213`)

| ID | Tarefa | Status | Commit/PR | Evidência | Data |
|---|---|---|---|---|---|
| VER-01 | Diagnóstico: PR 169 aberta e NÃO mergeada (main==teste==02609ab); 5002 (container Kiri `kiri_folha-ponto-tenants`) NÃO continha a PR 169 — prova por sha1 dos arquivos da PR dentro do container | ✅ Verificado | — | hashes divergem de `c85dbb1` e `02609ab`; login das 2 portas mostrava só `v3.3.1` (sem `.git` na imagem) | 13/12 |
| VER-02 | `nucleo/build_info.py` (versão/commit/branch; checkout, worktree `.git` arquivo + commondir, `.build_info.json` da imagem); login mostra `vX.Y.Z · branch · commit`; `/api/v1/system/health` expõe `version/commit/branch` | ✅ Concluído | commits `0400e77`, `db6c4e1`, PR #170 | `tests/test_build_info_versionamento.py` 45 passed; build_info 100% linhas/branches; recorte 89 passed; ruff/compileall OK | 13/12 |
| VER-03 | Bump automático por PR em `main`/`teste`: `scripts/bump_version.py` + `.github/workflows/version-bump.yml` (idempotente por nº da PR); bump inicial 3.3.1→3.3.2 (PR #170) em VERSION/CHANGELOG/README | ✅ Concluído | commit `2c44011`, PR #170 | CHANGELOG topo `## 3.3.2 - 2026-12-13 (PR #170)` | 13/12 |
| VER-04 | Build info na imagem (Docker/Kiri/k8s): `Dockerfile` ARG APP_VERSION/GIT_COMMIT/APP_BRANCH + LABEL OCI + `.build_info.json`; `docker-compose.yml` build args; `k8s/deployment.yaml` imagem `folha-ponto:v3.3.2` | ✅ Concluído | commits `0400e77`, PR #170 | `docs/VERSIONAMENTO_AUTOMATICO_2026-12-13.md` com comandos de build/compare 5001 vs 5002 | 13/12 |

Backups SHA-256 dos arquivos alterados em `.opencode/safety/versionamento-login-20261213/` (local; `.opencode/safety/` é gitignored). Sem deploy, sem rebuild dos containers, sem dados reais.

## ✅ 2026-12-07 - GAP2-CI: gate de cobertura 100% no CI (PR #125 mergeada)

| ID | Tarefa | Status | Commit/PR | Evidência | Data |
|---|---|---|---|---|---|
| GAP2-CI | Fechar 51 linhas / 42 branches do run 47706462429 (23 arquivos) | ✅ Concluído | commit `a058aa1`, PR #125 mergeada em `main` (`155e177c`) | CI run 47856592005: **3644 passed**, portão `linhas 28648/28648 (faltam 0); branches 8234/8234 (faltam 0)`; local: `tests/test_gap2_20261206.py` 34/34 + recorte `--cov` conferindo todos os gaps cobertos + combinado 57 passed; issues #123/#124 fechadas; produção local em `main@155e177c`, serviço reiniciado, `/health` 200 e `/vales` 302→`/login` | 07/12 |


## 2026-12-14 — PR #174 para teste (a6e7001)

- python -B scripts/contrato_5002/local.py verificou HTTP 200, JSON e cinco cabeçalhos em /health e /live na 5002. A instância local tinha mudanças fora do PR.
- python scripts/contrato_5002/contract.py passou em 14/14 casos locais e no Kaggle privado (dg-contract-5002-20261214, v1, result.json). Ruff passou. O Kaggle testou somente o verificador. Sem acesso ao banco ou à produção.

## Revisão defensiva da empresa Teste — PR #174, commit 04703d7

Em 14/12/2026, python -B scripts/contrato_5002/local.py consultou somente 127.0.0.1 na porta 5002, sem proxy ou redirecionamento. O serviço ativo usa uma cópia com alterações locais. O resultado descreve essa execução.

| Rotas | HTTP | JSON | Cabeçalhos por rota |
|---|---|---|---|
| /health, /live, /api/v1/system/live | 200 | {"status":"ok"} | 6/6 |
| /ready, /api/v1/system/ready | 200 | {"status":"ready"} | 6/6 |

O contrato verifica tipo de conteúdo, política de referência, enquadramento, isolamento de origem (COOP e CORP), permissões e bloqueio de detecção automática de MIME. A prontidão usa SELECT 1 e o inventário de migrações com cache (servicos/monitoring_service.py, função build_database_readiness_snapshot). Isso não comprova a integridade dos registros.

O comando python scripts/contrato_5002/contract.py passou em 20/20 casos sintéticos, localmente e no Kaggle privado v2. O Kaggle recebeu somente o verificador sintético e seus metadados. Ruff passou nos dois scripts.

Por leitura, tests/test_r06_logout_csrf.py verifica o estado da sessão após logout e tests/test_field_crypto_security_properties.py verifica cifragem e rejeição de conteúdo adulterado. Esses testes não foram executados neste lote. A revisão não equivale à auditoria completa da Cloudflare.

### Regressão defensiva e versão 3.3.4

O commit b9f1bb2 ajusta instantes dos testes para UTC explícito. O formato sem fuso era interpretado como horário de São Paulo mesmo quando a máquina usava UTC. Isso afetava as expectativas de expiração de sessão e de bloqueio. Nenhuma regra de autenticação foi modificada.

- A primeira tentativa parou após 115 aprovações por falta de escrita na cópia de teste. Com a cópia em memória, 546 testes passaram e dois falharam por horário. Após o ajuste, os 548 passaram em 294,07 s, inclusive os testes de logout e de criptografia citados acima.
- Recorte de 43 arquivos test_*.py em tests cujo nome corresponde a auth|csrf|permiss|security|crypto|rbac|sess|csp|tenant|isol|privac|cookie. Pytest 9.2.0, dois workers, Linux, Python 3.12, sem rede, bancos temporários. Esse recorte não mede a cobertura global.
- O Codex Security 0.13.0 reconheceu SECURITY.md na raiz, nucleo, rotas e tests. Validação de política e diagnóstico MCP, sem varredura de vulnerabilidades.
- Commit 7ef8268 do PR #174 aplica o patch de versão pelo script oficial local. O GitHub bloqueou o início do job hospedado. Ruff passou nos arquivos Python alterados.

## Organização do projeto — PR #175

- 70c82e7 e 907cc4e retiraram resultados antigos e uma cópia duplicada. A decisão posterior de preservar históricos em 2239cad levou 38 textos de novembro para docs/arquivo/2026-11. O saldo final de 108 arquivos removidos soma 12.707.057 bytes, recuperáveis na revisão 961bc2a.
- e08f190 e 46bb340 simplificaram AGENTS.md e README.md, atualizaram referências e registraram as regras de versão e Kaggle.

- PR #178 (15/12): Kaggle privado v6 confirmou 157 casos na referência e 150 após retirar sete redundâncias, com conjuntos idênticos de linhas e ramos executados no recorte. Os 54 testes com preparação compartilhada passaram. Python 3.13 no recorte, sem validação global.

### Revisão do pacote pré-CI V3 do Copilot

O ZIP local aceita 80% de cobertura, configura acesso à internet e não remove os recursos remotos. A revisão da branch do PR #177 eleva o portão para 100% de linhas e ramos e valida o resultado por commit, nonce e hash. Ainda pressupõe a visibilidade do dataset existente, usa downloads durante a execução e deixa notebook e dataset no Kaggle. O pacote permanece fora de teste até validar preparação offline, privacidade e limpeza automática. O recorte validado no PR #178 foi executado em recursos privados separados, removidos após a coleta do resultado.

- PR #180 (e71d78d): gestão do GitHub pelo Codex e aprovação específica para main.

## PR #181 - pre-CI do Kaggle removido, login unico e portao de cobertura 100%

Escopo: branch `feat/kaggle-preci-v3-root-20261214`, base `teste`.

- `4a47660`: remove a integracao pre-CI do Kaggle e unifica o login em `/login`
  (`/app/funcionario/login` deixa de existir; golden `tests/_app_snapshot.json`
  com as 3 chaves novas do Flask 3.1; manifest/SW do funcionario ajustados).
- `4c8929e`: 47 testes sinteticos novos em `tests/test_cobertura_ci_portal_20261216.py`
  (9) e `tests/test_cobertura_ci_seguranca_20261216.py` (38). Faltavam 98 linhas e
  41 branches no portao, em 15 arquivos.
- `a58cee6`: fecha o ramo inalcancavel do Origin/Referer check em `app.py`
  (precedencia de Origin preservada, um unico parse) e corrige o teste da migracao
  F-04 de `servicos/tablet_piloto_db.py`, que monta agora um banco legado fiel.
- Rodadas CI desta branch: 49788123484 pytest verde e portao em
  29155/29157 linhas e 8401/8404 branches; 49847885623 repetiu o resultado.
  O residual era o ramo morto do origin check e a migracao F-04.
- Merge de `teste` (3.3.7) resolvido por merge commit, sem rebase nem force push:
  AGENTS.md, README.md, VERSION, k8s/deployment.yaml e CHANGELOG.md ficam com o
  conteudo da base; conflitos de teste resolvidos sem afrouxar assercoes.
- Versao 3.3.8 gerada pelo script oficial (`scripts/bump_version.py --part patch
  --pr 181`) na branch sincronizada.
- Validacao: recortes locais pontuais (171 testes de app/auth/csr/csp + os 47 novos,
  todos aprovados) e Ruff/compileall limpos nos arquivos alterados. A suíte global
  nao roda mais em CPU local (regra do AGENTS); a validacao integral fica no CI.

## 2026-12-25 - Adicional noturno, comprovante, AFD/AEJ e justificativas (branch `feat/noturno-afd-comprovante`)

Entregue:

- Adicional noturno CLT (22h-5h, hora de 52min30s, prorrogação após as 5h, mínimo de 20%,
  extra noturna em cascata) e turno que vira o dia. PJ não recebe. Meses fechados não mudam.
- Tolerância de 5 min por marcação e 10 no dia (CLT art. 58, par. 1).
- Batidas preenchem os campos em ordem; depois da meia-noite ficam no dia em que a jornada começou.
- Avisos de jornada (terminal, portal, pendências do gestor) e aceite do ajuste com rosto e GPS.
- Justificativas no portal (atestado para CLT; ajuste de horário para CLT e PJ).
- Comprovante por batida, AFD (004) e AEJ (002) somente para CLT.

Configuração opcional no `config.ini`: `[jornada] adicional_noturno_percentual` e
`[rep] inpi, desenvolvedor_documento, desenvolvedor_nome, desenvolvedor_email, responsavel_cpf`.

Pendente, depende de fora do código:

- Certificado ICP-Brasil (assinatura `.p7s` do AFD/AEJ e PAdES do comprovante).
- Registro do programa no INPI e Atestado Técnico e Termo de Responsabilidade (art. 89).
- Sincronismo do relógio com a Hora Legal Brasileira.
- Conferir AFD e AEJ em um validador antes de entregar à fiscalização.
- Revisão jurídica do uso de biometria e localização (LGPD).

Não coberto:

- A importação de relógio não foi alterada para batidas depois da meia-noite (resolvido em 2026-12-31, ver abaixo).
- O SQL de custo de hora extra dos analytics não inclui o adicional noturno.
- A permissão existente `portal/ponto self adjust` edita o ponto sem aprovação: não conceder.

## 2026-12-25 — Módulos de RH (PR #195)

PR #194 (commits 57accd7 e c92bcd5) integrado à `teste`.

PR #195: férias (CLT), cerca de localização (só avisa), atrasos e saídas antecipadas, pedido de documentos, equipamentos e EPI. Migração 31.

Não coberto: férias coletivas e antecipadas; cancelamento de pedido de documento; ciência de EPI com câmera e GPS reais; layout do PDF. O saldo de férias depende da data de admissão e do histórico lançado pelo RH.

## 2026-12-25 — Ir direto ao dia incompleto (PR #196)

"Corrigir agora" abre o dia no celular; dias com turno incompleto ficam em vermelho. Testado no navegador com dados sintéticos.

## 2026-12-26 — Chave das fotos ausente (PR #197)

Pedido de ajuste dava erro 500 na Empresa Teste por falta do keyring das fotos; chave criada no tenant teste com autorização. A resposta agora é um aviso claro. Conferir o keyring da produção antes de promover.

## 2026-12-26 — Pedidos na tela inicial

Quadro no topo da tela do admin com os pedidos pendentes (Aprovar/Recusar) e atalhos para férias e documentos. Testado no navegador com dados sintéticos.

## 2026-12-26 — Adicional noturno só para CLT mensalista (PR #198)

Por decisão do usuário, PJ e horista não recebem adicional nem hora reduzida. Um horista CLT, se houver, exigirá identificação no cadastro (a lei manda pagar).

## 2026-12-26 — Promoção para produção (PRs #199 e #200)

PR #200 trouxe o histórico da `main` para a `teste`, sem mudar código. PR #199 (`b621175`) levou os PRs #194–#198 para a produção (3.3.24), com autorização e após teste na 5002. Backup em `<disco>\Backups\producao-pre-20261226`; saúde, login e integridade do banco conferidos.

## 2026-12-27 — Alerta do Pillow (GHSA-rr9w-vmjp-9cg9, moderado)

Sem versão corrigida publicada (13.0.0 é a mais recente). A falha está no `ImageMath`, que nem o sistema nem as dependências instaladas usam. Atualizar o pin quando sair a correção.

## 2026-12-29 — Ícone da DG Projetos (PRs #203, #204 e #205)

Direto para a `main`, por decisão do usuário. O HyperOS recorta o ícone maskable em círculo e põe moldura preta; tirar o maskable não evitou isso (o corte vale para todos os apps, conforme print de 2026-12-29), então o desenho foi reduzido para caber no círculo, que mostra ~89% da imagem. O nome do app passou a "DG Projetos". Versão final: logo original sem alteração, com abertura branca, aprovada pelo usuário no celular; a logo não deve ser redesenhada. O `base.html` passou a trazer o manifest, porque o login e o painel instalavam o app com o logo cru. Produção na 3.3.27. O PR #202 foi fechado sem merge: apontava para arquivos que a rota `/branding` não entrega. Limitação: trocar o logo nas Configurações refaz os ícones e perde este desenho (resolvida em 2026-12-31, abaixo).

## 2026-12-29 — CI pula a suíte em PR só de imagem

Decisão do usuário. Regra em `scripts/ci_so_imagem.py`, conferida nos PRs #203 (pula), #204 e #201 (rodam tudo). O mesmo PR iguala a `teste` à `main`.

## 2026-12-31 — Turno noturno na importação do relógio (PR #212)

Commit `2cda1ff`. A importação passou a usar a regra do terminal (`slot_jornada_anterior` e `_proximo_slot`): a saída depois da meia-noite fica no dia em que o turno começou. Vale para turnos que começam a partir das 18h ou que terminam depois da meia-noite. Registro que já existia por importação ou ajuste manual, ou de mês fechado, não é alterado: o resultado avisa para conferir à mão. Testado com dados sintéticos, comparando a importação com o terminal batida a batida.

Não coberto: turno diurno que começa à tarde e termina no mesmo dia continua no 2º turno na importação e no 1º no terminal; registros antigos já separados em dois dias não foram corrigidos.

## 2026-12-31 — Troca de logo preserva o ícone aprovado (PR #211, commit `a60d056`)

`static/branding/manifest.json` marca o desenho como aprovado (`"approved": true`). Com a marca, `servicos/branding_service.py` não sobrescreve os ícones quando o logo muda; só gera de novo um arquivo que sumiu. Imagens inalteradas. Empresas com `FOLHA_PONTO_BRANDING_DIR` próprio, sem a marca, continuam com o ícone gerado do seu logo. Testes em `tests/test_branding_icone_aprovado_20261231.py`. Para aprovar outro desenho, troque as imagens e mantenha a marca.

## 2026-12-31 — Adicional noturno no custo do painel executivo (PR #213, `ba4ef19`)

O custo do período, o histórico mensal e o ranking por funcionário agora somam o adicional noturno, calculado das marcações pela regra do fechamento (`servicos/analytics_adicional_noturno.py`): só CLT mensalista; PJ e horista não entram. Testes comparam o painel com o fechamento por pessoa e no total, com dados sintéticos. Atenção: a regra existente zera o adicional quando o mês é finalizado no fechamento guiado, tanto no pacote quanto no painel; falta o usuário decidir se isso deve continuar para meses com trabalho noturno.

## 2026-12-31 — Finalizar o mês mantém o adicional noturno (PR #214, `2edee6d`)

Decisão do usuário. O fechamento guiado passa a gravar com qual regra o mês foi finalizado (`regra_calculo`, migração 32). Mês finalizado a partir desta versão conserva turno que vira o dia, hora reduzida e adicional; mês que já estava fechado continua com os valores de então, e só muda se for reaberto e finalizado de novo. PJ e horista seguem sem adicional: o resumo da tela inicial, a lucratividade e a projeção de pagamento agora ignoram valor antigo que tenha ficado gravado para eles. Testado com dados sintéticos.

## 2026-12-31 — Pentest ARTEX na Empresa Teste + reparos no login (PR #215, branch `fix/login-footer-info-disclosure-20261231`)

ARTEX (pentest autônomo por LLM) autoinstalado em Docker/WSL2 e executado contra a Empresa Teste (5002, alvo `<endereço interno>:5002`), com modelos NVIDIA Nemotron. Produção (5001) não foi tocada. A task fechou os 5 objetivos: 1 achado **baixo** verificado (`/login` expunha versão + link do repositório GitHub a anônimos); a "fixação de sessão" (médio) foi confirmada **falso-positivo** na revisão de código (login faz `session.clear()` + cria `sid` novo; cookie sem `sid` é rejeitado); injeção e controle de acesso vieram limpos. Relatório completo em `docs/PENTEST_ARTEX_EMPRESA_TESTE_2026-12-31.md`.

Auditoria `/ponytail-audit` do repo: saudável, sem "must fix"; único reparo o `last_activity` ingênuo no login.

Reparos (PR #215): (1) o link do GitHub em `templates/login.html` só aparece para admin autenticado (condição `app_commit_short`/`detalhe_build`, política PT-01); anônimo vê só o texto `vX.Y.Z`. (2) `rotas/auth_rotas.py` grava `last_activity` com `utc_now_iso()` em vez de `datetime.now()` ingênuo. Testes: PT-01 reforçado em `tests/test_build_info_versionamento.py` e novo `test_login_grava_last_activity_em_utc` em `tests/test_auth_rotas_cobertura.py`; ruff OK. Pendente: CI e validação na 5002.

## 2026-12-31 — Correções da auditoria do repositório (PR #217, `e9ef782`, branch `claude/project-thread-uk9qq3`)

Pedido do usuário: corrigir todos os achados da auditoria e remover código sem uso.

- **Batidas simultâneas:** aplicar, rejeitar e resolver batida, e a importação do relógio, passam a conferir a versão do registro (`expected_integrity_hash`). O terminal relê o dia e decide de novo; a importação devolve erro no item. A conferência e a gravação de `upsert_registro` e `delete_registro_data` agora ficam na mesma transação (`BEGIN IMMEDIATE`).
- **Batida repetida (decisão do usuário):** o bloqueio passou de 2 para 3 minutos e vale entre aparelhos, do quiosque para o portal e do portal para o quiosque. A mensagem mostra o horário já registrado e orienta a aguardar 3 minutos ou procurar o RH. A conferência e a gravação ficam na mesma trava, então duas batidas no mesmo instante também não passam.
- **Saída logo depois da entrada (decisão do usuário):** entre 3 minutos e 1 hora após a entrada, o aparelho pergunta se a pessoa quer registrar a saída. Sem resposta em 30 segundos, nada é gravado. Volta de intervalo não pergunta. Fila offline e APK antigo do quiosque seguem sem a pergunta; o APK só a recebe em uma nova versão.
- **Fechamento:** falha ao contar contestações deixa de virar "nenhuma contestação" e impede o fechamento.
- **Container:** `TZ=America/Sao_Paulo` no Dockerfile, no compose e no Kubernetes, e variáveis repetidas retiradas do `deployment.yaml`.
- **Consultas:** regra do mês e percentual noturno são lidos uma vez por requisição; os PRAGMAs de segurança são regravados sem leitura prévia.
- **Limpeza:** 20 métodos privados do `AnalyticsService` que só repassavam a chamada, `_is_clt_row`, a cópia `,cover`, `_verify_logo.py`, `scripts/verify_logo.py` e sete índices que nunca eram criados. Os do tablet e o de origens não foram recriados: já há índices equivalentes, ou nenhuma consulta os usaria.
- **Horas:** horário inválido resulta em 0, nunca em total negativo.

Testes em `tests/test_auditoria_correcoes_20261231.py`, com dados sintéticos. Pendente: validação na 5002.

### Notificações e troca de telas do Portal (mesmo PR)

Relato do usuário: erro ao ativar notificações no Android e telas mais lentas na 3.3.35.

- **Causa comum:** o Portal registrava o service worker com `?v=` e a tela Bater ponto sem. No mesmo escopo, cada ida e volta reinstalava tudo (13 MB) e recarregava a página, também no meio da ativação das notificações. Agora o endereço é um só e a página não se recarrega sozinha.
- **Ativação:** o botão disparava duas ativações por toque. Agora há uma por vez, com até três tentativas quando o serviço de push falha, troca da inscrição presa a outra chave e orientação própria quando o aparelho bloqueia. O erro real do navegador vai para `logs_auditoria` (coluna `error` legível). O erro exato do aparelho em 31/12 não tinha sido gravado; falta confirmar no celular.
- **Service worker v18:** instalação leve; o reconhecimento facial offline é baixado depois da tela pronta; arquivos com `?v=` saem do cache; a navegação é pedida enquanto o SW acorda.
- **Por tela:** a inscrição de push é reenviada no máximo a cada 12 horas e o diagnóstico uma vez por dia.
- **Servidor:** o horário esperado do `config.ini` é lido uma vez por requisição (era por dia calculado).
- **Link:** `/app/funcionario/`, usado em avisos, respondia 404.

Medido com dados sintéticos, da 3.3.35 para esta versão: Home 41 → 19 ms, Perfil 234 → 91 ms no servidor; em 9 trocas de tela, 224 → 95 pedidos e 10 → 1 download do arquivo de 13 MB. Testes em `tests/test_portal_pwa_fluidez.py`.

O PR #217 entrou na `teste` em 31/12 (merge `5a9be17`, 3.3.36). O PR #218 leva o mesmo código para a `main`, com autorização do usuário para atualizar a 5002 e a 5001 no mesmo dia; o robô sobe a versão para 3.3.37 sem mudança de código.

Na 5002, com a 3.3.36, a ativação no celular do usuário começou duas vezes, com permissão concedida e service worker ativo, e a tela foi trocada antes do resultado. O botão agora mostra que está ativando, cada etapa tem prazo, sair da tela registra onde parou (`interrompido:<etapa>`) e a tela seguinte retoma. Aviso de batida repetida mostra "2 min 30 s" e a hora da batida.

O ajuste entra antes na `teste` pelo PR #221 e segue para a `main` pelo #218, no mesmo commit.

Na 5002, com a versão seguinte, o celular do usuário respondeu `AbortError: Registration failed - push service error`: o Chrome não conseguiu se registrar no serviço de push do Google, com permissão, service worker e chave corretos. A causa no aparelho não está provada. Para não depender disso, sem inscrição de push o portal mostra os avisos novos como notificação ao ser aberto ou retomado (e pelo `periodicsync`, onde o Chrome permitir), cada um uma vez. A nova tentativa automática ocorre no máximo a cada 15 minutos. Com o app fechado e sem push, o aviso na hora não é garantido. O usuário decidiu em 31/12 que a produção espera essa mudança, que entra na `teste` pelo PR #224 e segue para a `main` pelo #218.

Em 31/12, às 18:55, uma página isolada na 5002 mostrou que o celular do usuário também falha com uma chave nova, em 0,2 s: a chave e o código do portal não são a causa. Outro aparelho registrou normalmente. Para o próximo diagnóstico, cada envio de push grava em `logs_auditoria` (`portal_push`, ação `envio`) o tipo do aviso e quantos aparelhos o aceitaram, sem texto nem endpoint. Sozinho, o app tenta ativar uma vez por abertura, com espera crescente entre falhas (15 min, 1 h, 4 h, 16 h, 24 h); o toque em Ativar tenta na hora. O usuário decidiu fazer um único merge na `main`, com toda a fila, pelo #218.

## Verificação automática mais rápida (2026-12-31, PR #220)

Pedido do usuário. Medido antes: a suíte levava de 12 a 17 min na CI, cerca de 95% do tempo total, em um processo só.

- **Paralelo:** a CI usa um processo por núcleo (`-n auto --dist worksteal`) e mantém o portão de 100% de linhas e ramos.
- **Preparação:** `tests/_route_cache.py` reaproveita a compilação das regras de URL entre os apps de teste. O sistema não muda.
- **Cobertura fixa:** linhas que só eram cobertas com internet, com IPv6 na máquina ou conforme a ordem ganharam testes próprios (feriados, rede local, cache, contingência e painel).
- **Documentação:** PR só de documentação pula a suíte, como já ocorria com imagens.

Nenhum teste foi removido.

## Empresas criadas só pelo nome (2026-12-31, PR #227)

Pedido do usuário: informar apenas o nome e o sistema configurar tudo, com banco e endereço próprios, pronto para ir à nuvem depois.

- **Antes:** a tela pedia nove dados, e o agente que atendia o pedido só rodava em Linux, como root. No Windows nada era criado.
- **Agora:** um supervisor único, para Windows e Linux, cria a pasta, as chaves, o banco e o primeiro acesso. Detalhes em [EMPRESAS.md](EMPRESAS.md).
- **Decisões do usuário:** site próprio com uma parte para cada empresa, a ser registrado; o primeiro acesso é entregue a ele, com senha provisória mostrada uma vez.
- **Falta:** instalar o serviço no servidor e publicar os endereços, com autorização. O instalador do Windows foi conferido só na sintaxe.
- **Limites fechados em seguida:** só o usuário `admin` cria empresas; suspender e reativar pela tela; pedidos antigos esperam confirmação; backup completo diário, com as chaves em arquivo separado que só abre com o código de recuperação. A restauração em outra pasta e outro painel, com processos reais, é um teste automático.
- **Painel separado (PR #232):** a pedido do usuário, a tela saiu do sistema principal e virou um sistema próprio, com endereço, banco, chaves e login dele. O sistema principal só tem o atalho.

## 2026-12-31 — Turno marcado como FALTA passa a ser descontado (PR #219, branch `claude/project-thread-xin6tk`)

Decisão do usuário, só para CLT mensalista. Em dia útil, o turno com FALTA contava como cumprido quando o outro turno era trabalhado: com carga de 8h, trabalhar 4h dava 0 de falta, 5h dava 1h de extra, e os dois turnos com FALTA davam 0. Agora a falta é a carga do dia menos o total trabalhado, e só há extra quando o total passa da carga: 4h trabalhadas dão 4h de falta e 5h dão 3h. O usuário escolheu contar a falta do turno e a extra em separado (4h de falta e 1h de extra); como cada funcionário tem o seu horário, isso vem em outro PR, com os turnos no cadastro, e até lá vale o total do dia. PJ mensal não tem o desconto do turno: só o que faltar do turno trabalhado conta como falta.

Mês já finalizado no fechamento guiado não muda. `regra_calculo` passa a gravar 2 (`REGRA_CALCULO_ATUAL`); 0 e 1 conservam o resultado de então e só mudam se o mês for reaberto e finalizado de novo. Mês nunca finalizado usa a regra nova. Horas de falta e extra já gravadas em dias de meses abertos, usadas em alguns painéis, só se atualizam quando o dia é salvo de novo; espelho, pacote e folha calculam na hora.

Testes em `tests/test_ponto_calculo_limites.py` e `tests/test_adicional_noturno_painel.py`, com dados sintéticos. Pendente: validação na 5002.

## Remoção do que não está em uso (2026-12-31, PR #222)

Aprovado pelo usuário. Nada do que saiu era chamado pelo sistema.

- **Código:** funções sem chamador, `nucleo/swagger_specs.py`, `servicos/analytics_forecast_service.py`, três telas antigas do portal e scripts avulsos, com os testes que só existiam para eles. Saiu também a dependência `python-json-logger`.
- **Nuvem:** `k8s/`, `deploy/oracle/`, Docker e os guias ficam. O usuário vai criar empresas pelo nome e levar o sistema para a nuvem; o destino desses arquivos é decidido naquele trabalho.
- **Mantidos de propósito:** migrações de fotos e de dados do tablet, jornada 5x2, prova de vida e funções que os testes usam como apoio.
- **Pendente:** sobras em `analytics_service.py`, `funcionarios_rotas.py`, `tablet_piloto_service.py` e `app.py`, depois da divisão em módulos.

## Sistema dividido em módulos (2026-12-31, PR #223)

Pedido do usuário: voltar à ideia modular, com cada funcionalidade em seu lugar. Só reorganização; nenhuma regra, endereço, tela ou tabela muda.

- **Divididos:** analytics (serviço e rotas), funcionários e portal, configuração, quiosque, estilo geral e tela do ponto. O mapa está em `docs/ESTRUTURA_SISTEMA.md`, seção "Onde fica cada parte".
- **Conferência:** cada função movida foi comparada com a original. Mudaram só o caminho até a pasta do projeto, nos seis pontos que o calculam pela posição do arquivo, e os espaços de um SQL. Os 340 endereços do sistema são os mesmos.
- **Testes:** as trocas de nomes passaram a valer em todas as partes (`tests/_partes.py`).
- **Não divididos:** `app.py` (inicialização), `nucleo/database.py`, `nucleo/migrations.py`, `nucleo/auth.py`, `servicos/kiosk_offline_facial_service.py`, `servicos/monitoring_service.py`, `servicos/assinatura_foto_migration_service.py`, `servicos/kpi_service.py`, `servicos/funcionario_timeline_service.py`, `modelos/analytics_model.py` e as rotas de ponto, relatórios, acesso e tablet: tratam de um assunto só ou são sensíveis demais para mover sem necessidade.
- **Sobras removidas (PR #228):** quatro funções que nada chamava, que estavam nos arquivos divididos, e a variável `FOLHA_PONTO_PORTAL_LOGIN_RATE`.

## 2026-12-31 — Privacidade e proteção de dados (PR #225)

Pedido do usuário: adequar o sistema à LGPD.

- **Aviso de privacidade:** página `/privacidade`, com link no login, no Perfil do Portal e no quiosque. O funcionário confirma a leitura no Portal (migração 33, `privacidade_ciencias`). Mudou o texto, aumente `AVISO_VERSAO` em `servicos/privacidade_service.py`.
- **Meus dados:** o funcionário baixa uma cópia dos próprios dados e abre um pedido sobre eles. A cópia exige o modo privacidade desbloqueado com senha.
- **Atestados:** o anexo da justificativa é cifrado ao ser enviado, e o download pela gestão fica na auditoria. Os antigos continuam abrindo; para cifrá-los, rode `python scripts/ops/cifrar_anexos_antigos.py`.
- **Exclusão definitiva:** recusada quando há ponto ou vale dos últimos 5 anos; o caminho é inativar. Quando permitida, apaga também o cadastro facial.
- **Pacote facial sem internet:** a cópia do rosto sai 30 dias depois que o pacote do aparelho vence ou é substituído.
- **Mapa:** as coordenadas só vão ao Google se a pessoa tocar no link. No quiosque instalado, vale a partir do próximo APK.
- **Notificações:** a tela bloqueada não mostra valor de vale nem o texto da resposta.
- **Troca de chaves:** `scripts/ops/trocar_chaves.py` ensaia, aplica e volta atrás. `FOLHA_PONTO_SECRET_ANTERIOR` mantém os aparelhos autorizados durante a troca; retire-a depois de 30 dias.

Depende da empresa: base legal da biometria, encarregado, prazos de guarda e aprovação dos textos. Testes em `tests/test_lgpd_privacidade.py` e `tests/test_trocar_chaves.py`, com dados sintéticos. Pendente: validação na 5002.

## Hora da CLT pelas 42 horas e banco de horas sem contar em dobro (2026-12-31)

Decisões do usuário. PR #226.

- **Valor da hora:** para CLT mensalista, desde 16/12/2026, o salário é dividido por no máximo 210 (EC 141/2026 e Decreto 13.173/2026); desde 16/12/2027, por no máximo 200. Carga menor no cadastro continua valendo. Cada dia usa o divisor da sua data, então dezembro/2026 tem os dois. PJ mensal e horista não mudam.
- **Banco ativo, desde 12/2026:** a extra só entra no banco e a falta só sai dele; nenhuma das duas mexe no salário. Crédito que vence sem uso é pago como extra na folha do mês do vencimento, em linha própria. O uso consome primeiro as horas de 50%.
- **Domingo e feriado:** ficam fora do banco e são pagos em dobro no mês. Configurações > Banco de horas tem a opção de guardá-los, que só pode ser ligada com acordo coletivo.
- **Meses anteriores a 12/2026:** ficam como estavam. A extra já foi paga na época; o crédito pode virar folga, mas não é pago de novo ao vencer.
- **Mês finalizado não muda:** `REGRA_CALCULO_ATUAL` passa a 3 e a tabela `banco_horas_fechamento` (migração 34) guarda quem tinha banco e o prazo. Ajuste de banco em mês fechado é recusado.
- **Uma conta só:** `servicos/folha_valores_service.py` atende o espelho, o pacote e o resumo do mês. Os custos dos painéis usam o mesmo divisor e deixam de fora a extra guardada.
- **Exportação contábil:** duas colunas novas no fim, `extras_e_faltas_no_banco` e `valor_banco_vencido`.
- **Fora desta entrega:** pagamento do saldo na saída do funcionário (próxima entrega), desconto de saldo devedor, troca automática do domingo pago por folga na mesma semana e prazo do acordo, que continua o configurado.
- **Limite:** os painéis usam o cadastro atual, inclusive em mês fechado; o valor oficial é o do espelho e do pacote.

Testes em `tests/test_folha_valores_banco_42h.py`, com dados sintéticos. Pendente: validação na 5002.

## 2026-12-31 — Turnos de cada funcionário e falta separada da hora extra (PR #229)

Decisão do usuário: o CLT que falta em um turno e passa do horário no outro tem a falta descontada e a extra paga, sem uma abater a outra. Com turnos de 4h, 5h trabalhadas dão 4h de falta e 1h de extra. Como cada um tem o seu horário, os turnos ficam no cadastro.

- **Dados:** `escalas_funcionarios` ganhou `saida1`, `entrada2` e `inicio` (migração 35). Cada conjunto vale a partir de `inicio`; o anterior continua guardado. Uma data que alcance mês fechado é recusada.
- **Cálculo:** regra 4 em `REGRA_CALCULO_ATUAL`. Só muda o dia útil com um turno marcado FALTA e o outro trabalhado, para quem tem turnos cadastrados. Sem turnos, segue o total do dia. Atraso compensado não mudou.
- **Tela Funcionários:** aviso e etiqueta "Sem turnos", conferência em lote com horários sugeridos pelas batidas completas dos últimos 60 dias e edição por pessoa, com horário diferente por dia da semana. Nada é gravado sem confirmação.
- **Privacidade:** os horários entram na cópia que o funcionário baixa em Meus dados.
- **Atrasos e painéis:** passam a usar o horário que valia na data. A tela de escalas do Analytics não altera quem já tem turnos.
- **Caixas de marcar:** o estilo geral apagava a marca em todas as telas; agora ela aparece nos temas claro e escuro.

Testes em `tests/test_turnos_funcionario.py`, com dados sintéticos. Pendente: validação na 5002.

## 2026-12-31 — Salários e textos de justificativa cifrados (PR #231)

Continuação do pedido de adequação à LGPD. Nenhum cálculo muda.

- **Salário e valor da hora:** passam a ficar cifrados em `funcionarios`. Em SQL, leia com `abrir_valor(coluna)`; em Python, `get_funcionario` já devolve o número. As colunas `*_centavos` ficam em zero no banco.
- **Justificativas e ajustes de ponto:** o texto e a localização ficam cifrados. Os campos estão em `CAMPOS_TEXTO` (`nucleo/field_crypto.py`); leia com `abrir_textos`.
- **Migração 36:** converte o que já existe. Depois dela, uma versão antiga do sistema não lê esses campos: para voltar, restaure o backup.
- **Continuam sem cifra:** os totais já calculados (fechamentos e resumos do analytics), porque são somados em SQL.

## 2026-12-31 — Projeção de pagamento pela jornada cadastrada

Decisão do usuário: a projeção deixa de usar a média dos meses anteriores e passa a mostrar quanto falta receber no mês em andamento.

- **Por hora:** horas já trabalhadas, mais a jornada diária do cadastro nos dias úteis que faltam (sem feriados cadastrados), vezes o valor da hora.
- **Mensal:** salário, mais extras e menos faltas já registradas. Turno noturno cadastrado soma o adicional dos dias que faltam, só para CLT.
- **Para todos:** desconta os vales do mês e soma ou abate os ajustes. O dia de hoje vale a jornada prevista até ela ser completada. Dia já marcado como férias, folga ou falta segue a marcação.
- **Jornada:** quem tem turnos cadastrados segue os dias e horários deles; os demais, a jornada diária de segunda a sexta. O campo Jornada Diária aparece também no cadastro de quem recebe por hora.
- **Uma conta só:** usa `servicos/folha_valores_service.py`; no fim do mês o valor é o mesmo do fechamento.
- **Telas:** Perfil do portal, Perfil do cadastro e painéis Financeiro e Executivo, que passam a projetar o mês escolhido. O Perfil mostra também o mês seguinte e avisa quando os feriados do ano não foram cadastrados. Valores no formato "R$ 0,00" pelo filtro `brl`.
- **Folha CLT ligada:** o Perfil avisa que o valor do CLT é uma estimativa sem INSS e imposto de renda.

Testes em `tests/test_projecao_pagamento.py`, com dados sintéticos. Pendente: validação na 5002.

## Folha de pagamento CLT, em conferência (2026-12-31)

Pedido do usuário: folha CLT com INSS, imposto de renda, 13º, férias e rescisão. Decisões dele: o sistema calcula e gera o holerite; o contador confere e envia ao governo. PR #233.

- **Desligada por padrão:** Folha de pagamento > Configuração. Ligada, tudo aparece "em conferência" até o contador aprovar cada tipo de cálculo. Sem aprovação, nada vai para o Portal. Mudar uma regra derruba as aprovações; mudou uma conta no código, some 1 em `VERSAO_CALCULO` (`servicos/folha/configuracao.py`).
- **Tabelas legais com vigência, fonte e conferência:** INSS, salário-família e salário mínimo de 2026, imposto de renda de 2026 em diante e salário mínimo de 2027. Mês sem tabela válida não é calculado: o INSS de 2027 precisa ser cadastrado na tela quando for publicado.
- **Contas:** folha mensal a partir do ponto, vales e lançamentos; 13º em duas parcelas e diferença; férias com 1/3 e abono; rescisão por cinco motivos, com aviso, projeção, férias, 13º, saldo do banco de horas e estimativa da multa do FGTS. INSS segue o mês trabalhado; imposto de renda segue a data do pagamento e soma os pagamentos do mesmo mês.
- **Regras sem resposta viraram opções:** falta de dia inteiro, descanso perdido por falta, descanso sobre extras, sábado, mês de entrada ou saída, média das extras e dia de pagamento.
- **Caso sem conta segura fica bloqueado com o motivo:** férias fora do prazo (dobro), mais de 15 dias de atestado em 60 dias, vale sem tipo, desconto maior que o valor a receber e reajuste no meio do mês.
- **Retrato por versão:** cada cálculo gravado guarda linhas, regras e tabelas usadas. Correção cria outra versão. Se o ponto ou a ficha mudar, a tela avisa e impede a liberação.
- **Privacidade:** salário, dependentes, lançamentos e resultados cifrados; consultas e downloads na auditoria, sem valores; permissões próprias `folha.manage` e `folha.approve`; dados na cópia do funcionário; exclusão definitiva recusada com folha dos últimos 5 anos; aviso de privacidade 1.1, que pede nova ciência.
- **Também muda:** com a folha ligada, o total do relatório do CLT passa a se chamar "Estimativa sem INSS e imposto de renda".
- **Não faz:** transmissão ao eSocial, DCTFWeb ou FGTS Digital, pagamento, afastamento pelo INSS, pensão calculada por percentual e rescisão antecipada de contrato por prazo.

Testes em `tests/test_folha_pagamento_calculo.py` e `tests/test_folha_pagamento_telas.py`, com dados sintéticos. Pendente: respostas e casos do contador, dois meses em paralelo e validação na 5002.

## 2027-01-01 — Documentação refeita (PR #235)

Pedido do usuário: refazer toda a documentação, clara e detalhada, sem citar aplicativos usados como referência. Conferida no código da 3.3.52. Nenhum código muda.

- **Entrada:** `README.md` e [índice](README.md), com visão geral e glossário.
- **Uso:** manuais da gestão, do funcionário e do terminal, com telas do modo de demonstração e pessoas inventadas.
- **Regras:** ponto, fechamento, banco de horas, férias, atrasos, avisos e folha CLT.
- **Técnica:** instalação, configuração, cópias, segurança, privacidade, banco de dados, API, aplicativos, estrutura e publicação.
- **Antigos:** relatórios com data foram para [arquivo](arquivo/README.md). Evidências soltas e o manual em HTML ficam só no histórico do Git. Os caminhos `docs/...` citados acima podem estar agora em `docs/arquivo/`.
- **Limpeza:** endereços de servidor, caminhos de computador e nomes de usuário saíram dos textos.
- **O que falta no sistema:** [Pendências](PENDENCIAS.md).

Falta a aprovação do usuário. O PR não deve ser juntado antes do aviso do merge único.

## 2027-01-01 — Ordem alfabética das listas e anexos no pacote completo (PR #236)

- **Listas:** várias telas, relatórios e avisos ordenavam pelo nome cifrado, então a ordem não era alfabética e mudava a cada troca de chave. Agora ordenam pelo nome aberto, sem diferenciar acento nem maiúscula (`ordem_nome`, em `nucleo/field_crypto.py`, também disponível nas consultas). Os valores calculados não mudam.
- **Pacote completo:** passa a levar e a devolver os anexos dos funcionários e a logo própria, mesmo quando ficam fora da pasta do sistema. Na restauração, arquivos mais novos que o pacote não são apagados. Se o banco cita anexos e a pasta sumiu, o pacote é recusado em vez de sair incompleto.

Testes em `tests/test_ordem_dos_nomes.py` e `tests/test_backup_retencao_e_upload.py`, com dados sintéticos. Só entra na `teste` depois do merge único.
