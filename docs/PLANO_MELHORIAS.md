# Plano de melhorias — DG Folha Ponto

## Prioridade atual — somente aplicação

- **Pausa para reboot:** lote tablet com 149 novos casos, **214 passed/141,23s**
  no combinado, exit=0/JUnit/JSON conferidos. Cripto 171/171 linhas e 38/38
  branches no recorte. Corrigidos contadores JSON aceitos como zero e foto
  removida com UPDATE biométrico ignorado; backup integral de código/hashes.
  Ruff novos/compileall OK; global Ruff 770 antigos, nenhum novo. Evidências e
  runners duráveis em `EVIDENCIAS_TABLET_2026-11-12/`. Nenhum pytest ativo/v15
  iniciada. Canônica v14 anterior ao lote, sem novo percentual global.
  Primeiro gate ao retomar: pinagem APK sintética pré-coleta/por teste; defaults
  podem consultar catálogo/arquivos em runtime, só inspecionados em código.
  Conftest APK não alterado. Manter ressalvas e não abrir/limpar origens antigas.
  Usuário pediu encerrar para reiniciar; sem mais testes agora, IA/Git/produção.

- **v14 concluída/aprovada:** 1049 passed, zero falhas/erros/skips, 2267,15s;
  exit=0/JUnit/JSON/fontes inalteradas conferidos. Canônica atualizada:
  **88,0953% linhas (23.695/26.897), 77,0689% branches (6.016/7.806)**.
  Faltam 3.202 linhas/1.790 branches, 100% global segue aberto. 555 exclusões
  antigas mantidas. Nove módulos críticos 100% global, push 363/364 e 105/106.
  Próximos gaps: tablet rotas/service, relatórios, config/monitoring, por função.
  Nenhum pytest ativo neste checkpoint; estados em execução abaixo históricos.
  Guard/pinagens e ressalvas antigas mantidos. Sem agentes, IA, Git ou produção.

- **Global v14 em execução, 1049 coletados.** Wrapper PID inicial 1050708,
  pytest 1050715; `/tmp/opencode/audit-v14-20261112-001/`. Datafile dentro de
  TMPDIR, topologia aprovada; fontes congeladas. Não editar fontes/testes nem
  iniciar outro pytest. Conferir saída/JUnit/JSON/source-verification antes de
  atualizar canônica v12; v13 foi exit=3. Lote push de 137 combinados abaixo.

- **Lote push/caixa integrado:** 91 testes novos + 2 topologia; combinado
  **137 passed/92,47s, exit=0**. Bug de exclusão por prefixo 1/12/100 corrigido
  com backup integral/hashes; formatos legados mantidos. Recorte push:
  363/364 linhas e 105/106 branches, zero exclusões; defesa redundante de IP
  literal mantida. Ruff novos/compileall OK, Ruff global 770 antigos, nenhum novo.
  Próximo gate: global posterior (1049 esperados), topologia do runner validada.
  Canônica v12 preservada; v13 exit=3 inválida. Sem pytest ativo no checkpoint.

- **v13 encerrada, não aprovada:** 956 passed/2121,08s, porém exit=3/erro interno
  de coverage; JUnit 957 entradas/1 erro interno, sem falhas/skips. Datafile fora
  do TMPDIR próprio foi recusado pelo guard; fontes inalteradas. Canônica v12
  preservada. Runner novo mantém datafile sob TMPDIR: topologia + SQLite/VAPID,
  **10 passed/9,17s, exit=0**, JSON/JUnit válidos. Guard não alterado. Próximo:
  contratos push/caixa; global só após lote integrado/combinado. Nenhum pytest
  ativo neste checkpoint; os estados de v13 em execução abaixo são históricos.

- **2026-11-12: uma global v13 em andamento, 956 coletados.** Wrapper PID inicial
  867820, pytest 867826; log/metadados em
  `/tmp/opencode/audit-v13-20261112-001/`. Basetemp novo/ausente confirmado:
  `/tmp/opencode/pytest-full-synthetic-v13-20261112-001`. Fontes congeladas;
  não iniciar segunda global. Conferir `pytest.exit`, JUnit/JSON v13 e
  `source-verification.json` antes de atualizar canônica (continua v12:
  **87,17% linhas/75,75% branches**). Guard SQLite/pinagem VAPID e ressalvas
  antigas mantidos. Sem subagentes, Git, produção ou configuração IA. Ler
  `arquivo/2026-11/RETOMADA_2026-11-12.md`; a pausa e estados anteriores abaixo são históricos.

- **Sessão pausada pelo usuário:** retomada em `arquivo/2026-11/RETOMADA_2026-11-12.md`; ao pedir
  “continue”, prosseguir sem exigir novo contexto. Pós-v12: **70 testes novos,
  97 passed/233,79s**, três módulos com 100% de linhas/branches no recorte.
  Corrigidos JSON inválido no portal (500→400) e acesso legado por homônimos
  (200→404). Pinagem VAPID antes da coleta/por teste acrescentada; ressalva
  retrospectiva sobre sua origem antiga, sem inspecionar conteúdo/existência.
  Ruff dos alterados/compilação OK; global Ruff 770 antigos, nenhum novo.
  Nenhum pytest/global ativo; próximo gate é global sob nova proteção,
  artefatos/basetemp novos, 956 esperados a confirmar. Canônica permanece v12;
  não afirmar 100% global. Sem mais testes hoje, IA, Git ou operações reais.

- **V12 concluída: 886 passed, zero falhas/erros/skips, 2405,76s.** Cobertura
  canônica confirmada: **87,17% linhas/75,75% branches**, faltam 3.448/1.892.
  Seis módulos críticos 100% na global; não é conclusão da auditoria inteira.
  555 exclusões antigas preservadas. Próximo lote: solicitações do portal e
  demais maiores lacunas v12, por cenários e efeitos persistidos. Nenhum pytest
  em execução no checkpoint; estados anteriores abaixo são históricos. Guard,
  basetemp novo e limites operacionais preservados; sem IA/Git/produção.

- **Global v12 em andamento: 886 coletados**, pytest PID inicial **3546537**
  (wrapper 3546536). Log `/tmp/opencode/audit-post-v11-v12-2026-11-11.log`,
  basetemp novo `pytest-full-synthetic-v12-20261111`; JSON/JUnit v12 finais em
  `docs/`. Resultado pendente, fontes congeladas; não iniciar outra global.
  Guard preservado, cobertura canônica ainda v11; conferir `.exit` e resultado
  antes de publicar novos percentuais. Sem IA, Git ou operações reais.

- **Pós-v11 implementado/testado em recortes:** 98 testes novos de fotos,
  contexto do portal e fronteiras/escopos do cadastro. Combinado **119 passed,
  150,49s** e contexto final **34 passed, 30,90s**. Migração de fotos e construtor
  do contexto atingiram 100% de linhas/branches nos recortes, não globalmente.
  Corrigidos bugs reproduzidos de delta visual de um centavo e valores não finitos
  aceitos pelo cadastro. Ruff mantém 770 diagnósticos antigos, nenhum novo;
  novos testes/compilação aprovados. Próximo gate: uma global v12 (886 esperados),
  com guard, basetemp novo e sem alterar fontes durante medição. Cobertura canônica
  permanece v11; detalhes/evidências no início da auditoria. Meta 100% aberta.

- **V11 finalizada sob isolamento reforçado: 788/788, zero falhas/erros/skips,
  1610,34s; 86,20% linhas / 73,73% branches.** Artefatos v11 e cobertura canônica
  atualizados. Não há global em andamento. Ainda faltam 3.710 linhas/2.049
  branches; missão global de 100% aberta.
- Próximo lote: estados do contexto/aceite de funcionário, tablet, migração de
  fotos com arquivos exclusivamente sintéticos, e maiores gaps listados na
  auditoria. Manter guard e basetemp novo; não retomar IA nem usar dados/artefatos
  antigos potencialmente mistos. Ruff histórico 770; alterados/compileall OK.

- Global mais recente em execução: **v11, 788 coletados, PID inicial 3252209**,
  guard otimizado e fixtures corrigidas. Log `audit-isolated-v11-2026-11-11`,
  basetemp novo exclusivo e finais JSON/JUnit v11 em `docs/`. Não alterar fonte
  nem iniciar outra global. IA pausada; manter ressalva das rodadas anteriores.

- V10 parcial encerrada: custo linear do guard foi identificado por medição e
  substituído por lookup equivalente de ancestrais em sets; proteção mantida.
  Fixture de snapshot de módulo registra só sua pasta nova. **30 testes
  combinados aprovados, 39,03s**, Ruff/compileall OK. Próxima global deve medir
  essa integração, com outro basetemp novo. Não interpretar v10 como concluída.

- Global v10 em andamento com isolamento reforçado: **786 coletados**, PID
  inicial 3160594, log `audit-isolated-v10-2026-11-11`, basetemp novo exclusivo.
  Guard SQLite e fixtures de origem/backup legados ativos. Finais v10 em `docs/`.
  Não alterar fonte, iniciar global concorrente ou afrouxar guard durante essa
  confirmação. IA pausada. Ressalva retrospectiva v9 descrita abaixo.

- Prioridade de segurança: isolamento de origem legada reforçado depois de v9.
  V9 foi 781/781, 86,06%/73,53%, mas há ressalva retrospectiva sobre o uso de
  default de origem em `dados/`; não certificar inputs sintéticos dessas rodadas.
- Guard SQLite pré-abertura + pinagem de defaults em temporários implementados;
  5 regressões e combinado de 17 aprovados. Próximo gate: global integral sob
  essa proteção, com basetemp novo/ausente e sem tocar artefatos anteriores.
- Não acessar/remover dados de origem ou cópias antigas potencialmente mistas
  sem autorização. Ver auditoria para a limitação e evidências. Sem trabalho IA.

- Pós-v8: corrigidos três bugs reproduzidos de cache/calendário de feriados e
  auditoria GPS cifrada. **58 testes combinados aprovados**; offline no recorte
  atualizado **518/518 linhas e 200/200 branches**. Sem alteração de regras
  trabalhistas/autorizações ou operação real. Detalhes no início da auditoria.
- Validação global posterior em andamento: **781 coletados**, PID inicial
  2994769; log `audit-bugs-pos-v8-2026-11-11`, JSON/JUnit v9 em `docs/` ao fim.
  Não declarar global verde pós-v8 antes de encerrar. Ruff global: 770 antigos,
  nenhum novo; compilação e testes/modelo alterado aprovados.

- **Global v8 aprovada: 778/778, zero falhas/erros/ignorados, 1812,20s;
  86,00% linhas / 73,42% branches.** JSON/JUnit v8 duráveis em `docs/` e
  `docs/coverage.json` atualizado. Status de execução em andamento abaixo são
  históricos. Meta global ainda não atingida.
- Próximo trabalho seguro: reproduzir calendário/contexto de funcionário e
  recuperação offline de GPS em auditoria cifrada; depois atacar maiores gaps
  atualizados do v8. Não retomar agentes/skills/configurações de IA.

- Lote mais recente concluído em recortes: contexto de navegador do portal
  **98/98 linhas e 32/32 branches**, 25 testes aprovados; facial offline
  **514/514 linhas e 198/198 branches**, 30 testes combinados aprovados.
- Uma global de **778 testes** está em andamento, PID inicial 2816227,
  artefatos `audit-app-pos701-2026-11-11` e JSON/JUnit v8 em `docs/` após término.
  Fontes congeladas; resultado ainda não declarado. Ruff global atual: 771
  diagnósticos; alterados e compilação aprovados.
- Próxima investigação: maior gap do contexto portal e hipótese de feriados
  ainda não reproduzida. Não retomar configuração de IA.

- Configuração de agentes/skills/pilotos/preflights pausada por ordem do usuário.
- **701 encerrados: 700 passed / 1 failed / 0 errors/skipped, 1558,05s;
  84,68% linhas / 70,93% branches.**
- Falha de varredura corrigida no cenário, com reprodução e 4 testes combinados
  aprovados; bug de import da fachada forecast corrigido e 2 testes aprovados.
- 10 novos cenários de ponto verificam escopo/atomicidade/versão/integridade e
  Bearer. Validação global posterior ainda pendente; não declarar global verde.
- Próximo lote: portal/ponto e sincronização offline usando lacunas reais do JSON.
- Evidências atualizadas no início de `AUDITORIA_TESTES_2026-11-11.md`.

## Continuidade prioritária — infraestrutura de testes

- Evidência detalhada: `AUDITORIA_TESTES_2026-11-11.md`.
- Identificado estado posterior ao handoff: v5, **629 passed / 4 failed**, 83,64% de linhas, sem branches.
- Implementado e testado em recortes: correção de contexto/conexão herdados, proteção de destinos sintéticos, preservação de streaming e relógio SSE virtual, snapshot analítico com cópias independentes e regressão de isolamento.
- Recortes medidos: SSE 27,65s → 2,58s; analytics 26,40s/10 testes → 10,79s/11 testes (profiler nos dois lados).
- Suíte de 640 encerrada: **639 passed / 1 failed / 0 errors/skipped, 1532,77s, 84,17% linhas e 70,02% branches**. Falha de caminho fixo reproduzida/corrigida no cenário; 17 testes combinados aprovados. Resultado completo durável: `coverage_full_2026-11-11_v6.json`.
- Implementado/testado depois: facial **388/388 linhas e 120/120 branches** (52 testes no recorte); ponto service **204/204 linhas e 56/56 branches**. Cobertura global nova ainda não medida. Relatórios `coverage_recorte_{facial,ponto}_2026-11-11.json`.
- Otimização adicional da varredura: **110,22s → 67,41s**, mantendo 1460 preparações de sessão e 1435 passagens pelo guard; criações de sessão 1460→11. Regressões de reuso/revogação/troca de base: 2 aprovadas.
- Em andamento: execução global significativa de **701 testes**, verbose, JUnit, branches e durações. Artefatos `/tmp/opencode/audit-final-etapa-2026-11-11.*`; fontes congeladas. Confirmar resultado antes de alegar aprovação.
- Ruff dos arquivos de teste alterados e compilação aprovados; Ruff global: **774 diagnósticos/171 arquivos**. Sem exclusões artificiais novas. Próxima fila: ponto_model/portal/offline/Bearer, e F821 `PY` da fachada forecast ainda só inspecionado. A missão de 100% permanece aberta.

Status: T1–T2 implementados e testados. T3–T7 concluídos. R-01..R-06 corrigidos e testados (docs/arquivo/2026-11/DIAGNOSTICO_RELATORIO_SEGURANCA_2026-11-10.md). **Cobertura completa v3: 83,63% (22.475/26.873; 4.398 faltando; 625 passed, 5 failed) — meta: 100%. As 5 falhas foram corrigidas nos recortes locais dos módulos afetados, mas a suíte completa ainda não foi repetida.** **Handoff atual: `docs/arquivo/2026-11/HANDOFF_SESSAO_2026-11-11.md`**.

## Tarefas

- T1 — Baseline de validação: implementado. Comandos documentados em AGENTS.md; ruff configurado em pyproject.toml.
- T2 — Testes críticos: implementado. 30 arquivos em tests/ (boot, migrations, auth_portal, ponto_recibo, seguranca_extra, backup_extra, cobertura_extra, rotas_abrangentes, sistema_completo, rotas_parametros, permissoes, unitarios, dominio, nucleo_contratos, servicos_negocio, servicos_import_push, servicos_analytics_tablet, analytics_detalhe, analytics_cobertura_massa, nucleo_cobertura, profitabilidade_foto_migration, tablet_piloto_unitario, tablet_dispositivos_fluxo, api_v1_payloads, funcionarios_crud_http, analytics_config_http, painel_html_completo, portal_funcionario_http, tablet_relatorios_http, r01..r06). Histórico até T2: 16 → 21 → 231. Sessão atual 2026-11-10: 467 passed + 4 = ~471; cobertura 75,9%.
- T3 — Segurança: implementado/inspecionado. Relatório em docs/T3_SEGURANCA.md. Concluído.
- T4 — Banco de dados: implementado/inspecionado. Migração 019 (índices), transações revisadas, backup/restore inspecionado e testado (controlado, OK). Relatório em docs/T4_AUDITORIA_BANCO.md. Testes: 5/5 + backup/restore passaram. Concluído.
- T5 — Refatoração backend: implementado/inspecionado. Extraído nucleo/security_headers.py (apply_security_headers, request_is_secure). Testes: 8/8 passaram. Configuração, middleware e serviços em background mantidos em app.py (refatoração adicional de baixo prioridade, sem impacto funcional). Concluído.
- T6 — Frontend: implementado/inspecionado. Relatório em docs/T6_AUDITORIA_FRONTEND.md. Concluído.
- T7 — Documentação: implementado/inspecionado. README atualizado com comandos de validação. Relatório em docs/T7_DOCUMENTACAO.md. Concluído.
