# Inventário de Skills — Auditoria 27/11/2026

> Fase 0 do plano `docs/auditoria 27-11-26.md`.
> Regra aplicada: nenhuma skill é considerada disponível apenas por existir no disco;
> todas as novas foram carregadas pelo mecanismo nativo (`skill`) nesta sessão.

## 1. Locais verificados

| Local | Resultado |
|---|---|
| `.opencode/skills/` (projeto) | 9 skills existentes + 11 criadas nesta fase |
| `~/.config/opencode/skills/` (global) | ausente/vazio |
| `.claude/skills/` | ausente |
| `.agents/skills/` | ausente |
| Catálogo nativo do OpenCode | 9 skills do projeto listadas no início da sessão; novas registradas via `system-update` |

Não foram encontradas skills globais, duplicadas ou incompatíveis. As 9 skills do
projeto já estavam validadas pelo catálogo nativo.

## 2. Modelo e variante efetivos

| Papel | Modelo | Variante | Origem |
|---|---|---|---|
| Coordenador | `opencode/deepseek-v4.1-flash-free` | `high` | `.opencode/opencode.json` |
| Especialistas | `opencode/deepseek-v4.1-flash-free` | `high` | `.opencode/opencode.json` (todos os agentes) |
| Validação cruzada | mesma sessão/agente independente, sem troca silenciosa | `high` | configuração da sessão |

**Decisão registrada:** a matriz de modelos do plano (Laguna XS 2.1, Nemotron
Lightning, Step 5 Preview, MiniMax M3.1, Nemotron Super VL, MiMo) **não foi
aplicada**. O usuário determinou usar o modelo configurado free autorizado com
variant `high`, e a configuração do projeto fixa todos os agentes em
`opencode/deepseek-v4.1-flash-free#high`. Nenhum fallback automático será
acionado; indisponibilidade/cota será registrada e a unidade será tratada pelo
coordenador ou por outro free autorizado, com registro.

Providers habilitados: `openai`, `opencode`, `nvidia`. Sem OAuth obrigatório.

## 3. Skills existentes (validadas pelo catálogo nativo)

| Skill | Uso na auditoria | Validação |
|---|---|---|
| `code-review` | Fases 1, 2, 4, 6, 9, 10, 11 e 12; revisão independente por hash | catálogo nativo |
| `facial-recognition-tests` | Fase 2/7/9 (domínio facial) | catálogo nativo |
| `flask-security-audit` | Fase 7 (auth, CSRF, sessões, escopo) | catálogo nativo |
| `folha-ponto-kiosk` | Fases 1, 3, 7 e 9 (tablet/offline) | catálogo nativo |
| `folha-ponto-testing` | Fase 9 (pytest, boot, DB, fixtures) | catálogo nativo |
| `handoff-documentation` | Fase 11/12 (continuidade e evidências) | catálogo nativo |
| `pytest-coverage-audit` | Fase 9 (cobertura de linhas/branches) | catálogo nativo |
| `sqlite-integrity` | Fase 3 (transações, migrações, integridade) | catálogo nativo |
| `test-performance` | Fase 8 (gargalos de teste) | catálogo nativo |

## 4. Skills criadas nesta fase

Todas em `.opencode/skills/<nome>/SKILL.md`, com frontmatter `name`/`description`,
procedimento específico do DG Folha Ponto e restrições de segurança.

| Skill | Fase principal | Instalada | Validada via `skill` | Observação |
|---|---|---|---|---|
| `audit-python` | 2, 7, 8, 12 | sim | sim | cobre bugs, contratos, recursos e concorrência |
| `audit-sqlite` | 3, 8, 12 | sim | sim | cópias sintéticas; CLI `sqlite3` ausente |
| `audit-javascript` | 4, 7 | sim | sim | XSS, listeners, fetch/SSE, CSP; sem Node/ESLint |
| `audit-frontend` | 5, 7 | sim | sim | HTML/CSS/Jinja, a11y, responsividade, CSP |
| `audit-security` | 7, 12 | sim | sim | auth, CSRF, tenant, segredos (sem valores), injeção |
| `audit-performance` | 8 | sim | sim | boot, latência, SQL, frontend, memória |
| `audit-architecture` | 1, 10 | sim | sim | mapa, imports, camadas, acoplamento |
| `audit-java` | 6 | sim | sim | Android/TWA estático; sem Java/Gradle |
| `audit-powershell` | 6 | sim | sim | scripts Windows estáticos; sem `pwsh` |
| `audit-ux-ui` | 5 | sim | sim | navegação, contraste, estados, mobile |
| `audit-reporting` | 11, 12 | sim | sim | consolidação, severidade, evidências |

## 5. Mapeamento plano → skills reais

| Nome no plano | Alternativa usada | Motivo |
|---|---|---|
| `audit-code-review` | `code-review` (existente) | já cobre revisão por cópia/hash, regressão e segurança; evitou duplicação |
| `audit-testing` | `folha-ponto-testing` + `pytest-coverage-audit` + `test-performance` | cobrem pytest, cobertura, fixtures e desempenho de teste |
| `pytest` | `pytest-coverage-audit` | skill nativa do projeto para pytest/cobertura |
| `python-security` | `audit-security` + `flask-security-audit` | cobertura de segurança Python/Flask |
| `python-performance` | `audit-performance` | medição e priorização |
| `database-design` / `sql-optimization` | `audit-sqlite` + `sqlite-integrity` | schema, índices, EXPLAIN e transações |
| `frontend-testing` | `audit-frontend` + Playwright | sem Node/ESLint; browser via Python |
| `accessibility` / `responsive-design` | `audit-ux-ui` + `audit-frontend` | a11y e responsividade |
| `secrets-detection` | `audit-security` | varredura por caminho/padrão, sem imprimir valores |
| `dependency-audit` | `audit-security` + `pip check` | `pip-audit` ausente; limitação registrada |
| `profiling` | `audit-performance` + `test-performance` | cProfile e `--durations` |
| `clean-architecture` / `refactoring` | `audit-architecture` + `code-review` | diagnóstico e revisão |
| `technical-documentation` | `audit-reporting` + `handoff-documentation` | relatórios e continuidade |

## 6. Pesquisa de skills externas

Não foram instaladas skills de terceiros. Justificativa:

1. O plano proíbe instalar sem inspecionar origem/conteúdo e exige aprovação.
2. Não há catálogo oficial de skills de auditoria para este projeto; fontes
   genéricas de terceiros aumentariam o risco de supply chain.
3. As necessidades foram atendidas por skills existentes do projeto + skills
   locais criadas com procedimento específico e restrições verificáveis.

Nenhuma skill criada contém scripts executáveis, dependências externas ou
permissões adicionais; são apenas instruções em Markdown.

## 7. Limitações de ferramentas (registradas, não ocultadas)

| Ferramenta | Status | Impacto | Alternativa |
|---|---|---|---|
| Pyright | ausente | tipagem estática limitada | revisão manual + Ruff |
| Bandit | ausente | SAST Python limitado | revisão manual + `audit-security` |
| pip-audit | ausente | vulnerabilidades de dependências | `pip check` + inspeção de versões |
| Node/npm/ESLint | ausentes | lint JS e `npm audit` | revisão estática + Playwright Python |
| Java/Gradle | ausentes | build/compilação Android | revisão estática |
| `pwsh`/PSScriptAnalyzer | ausentes | lint PowerShell | revisão estática |
| `sqlite3` CLI | ausente | consultas ad hoc | módulo `sqlite3` do `.venv` em cópias |

## 8. Registro de validação

| Data | Skill | Mecanismo | Resultado |
|---|---|---|---|
| 2026-11-27 | `audit-python` | `skill` nativo | carregada; conteúdo incorporado; registrada pelo `system-update` |
| 2026-11-27 | `audit-sqlite` | `skill` nativo | carregada |
| 2026-11-27 | `audit-javascript` | `skill` nativo | carregada |
| 2026-11-27 | `audit-frontend` | `skill` nativo | carregada |
| 2026-11-27 | `audit-security` | `skill` nativo | carregada |
| 2026-11-27 | `audit-performance` | `skill` nativo | carregada |
| 2026-11-27 | `audit-architecture` | `skill` nativo | carregada |
| 2026-11-27 | `audit-java` | `skill` nativo | carregada |
| 2026-11-27 | `audit-powershell` | `skill` nativo | carregada |
| 2026-11-27 | `audit-ux-ui` | `skill` nativo | carregada |
| 2026-11-27 | `audit-reporting` | `skill` nativo | carregada |

### 8.1 Bloqueio de quota e substituição de modelo

Em **2026-11-27 22:30:36**, dois especialistas (`folha-ponto-banco`, `folha-qualidade-seguranca`)
falharam com a mensagem:

> "Free usage limit reached. Connect a provider or subscribe to OpenCode Go to keep going, or switch models."

**Ação registrada (sem troca silenciosa):**
- Modelo substituto: `nvidia/poolside/laguna-xs-2.1` (Laguna XS 2.1)
- Fonte: configuração `nvidia` habilitada em `.opencode/opencode.json`
- A mesma sessão/coordinador assumiu a continuidade do trabalho
- Nenhum fallback automático foi acionado; a quota foi registrada em `.opencode/ownership.json`

**Modelos free autorizados verificados em execução separada:**
- `nvidia/poolside/laguna-xs-2.1` (sem variantes)
- `nvidia/nvidia/nemotron-3.5-lightning-30b-a3b` (sem variantes/thinking)
- `nvidia/minimaxai/minimax-m3.1-flash` (sem variantes/thinking)
- `opencode/nemotron-3.5-super-vl-free` (variantes: none, minimal, low, medium, high, xhigh)
- `opencode/mimo-v2.6-flash-free` (sem variantes)

**Conclusão da Fase 0:** skills essenciais disponíveis e validadas; limitações de
ferramentas documentadas; modelo substituto registrado para suportar próximas etapas. A Fase 1 continua com o modelo configurado do coordenador (`opencode/deepseek-v4.1-flash-free#high`) ou pode usar `nvidia/poolside/laguna-xs-2.1` quando a quota esgotar novamente.
