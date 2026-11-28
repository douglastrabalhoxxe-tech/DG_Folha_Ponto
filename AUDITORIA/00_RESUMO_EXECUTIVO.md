# Resumo Executivo — Auditoria DG Folha Ponto (27/11/2026)

> **Status:** em elaboração; consolidação final na Fase 11.
> **Plano:** `docs/auditoria 27-11-26.md`.
> **Modelo efetivo:** `opencode/deepseek-v4.1-flash-free`, variant `high`.
> **Skills:** `audit-reporting`, `audit-architecture`, `code-review`.

## 1. Estado geral
_(pendente — preenchido após as fases 1–10)_

## 2. Principais problemas
_(pendente)_

## 3. Principais riscos
_(pendente)_

## 4. Pontos positivos
- Base de testes extensa (230 arquivos `test_*.py`) e cobertura global registrada
  em versões anteriores; valores exatos serão revalidados na Fase 9, não repetidos
  aqui sem medição.
- CI configurada com Ruff, suíte sintética e portão de cobertura
  (`.github/workflows/ci.yml`).
- Controles de segurança já existentes: CSRF, sessões persistidas, escopo por
  setor/vínculo, criptografia de campos sensíveis e integridade de usuário.
- Isolamento de testes documentado (`tests/conftest.py`, guard SQLite, pinagem
  VAPID/APK) e artefatos de auditorias anteriores preservados.

## 5. Recomendações prioritárias
_(pendente — consolidado no plano de correções)_

## 6. Limitações desta auditoria
- Ferramentas ausentes: Pyright, Bandit, pip-audit, Node/npm/ESLint, Java/Gradle,
  `pwsh`/PSScriptAnalyzer e CLI `sqlite3`. Alternativas e lacunas estão em
  `SKILLS_INVENTARIO.md`.
- Skills externas não foram instaladas; foram criadas skills locais específicas.
- Nenhum dado operacional, foto pessoal, segredo ou serviço de produção foi
  acessado.
- A matriz de modelos do plano foi substituída pelo modelo configurado free
  (`deepseek-v4.1-flash-free#high`), conforme instrução do usuário.
