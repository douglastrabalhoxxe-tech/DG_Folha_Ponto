---
name: audit-python
description: Audita código Python do DG Folha Ponto (Flask, SQLite, serviços) para bugs, segurança, tipagem, recursos e desempenho; use nas fases Python, segurança e correções.
---

# Auditoria Python — DG Folha Ponto

## Objetivo
Produzir achados verificáveis (`arquivo:linha`, impacto, evidência) sem alterar
regras de negócio nem usar dados operacionais.

## Escopo e pontos de entrada
- `app.py` — factory `create_app`, middlewares, CSP, métricas, workers.
- `nucleo/` — auth, database, migrations, cripto, integridade.
- `modelos/` — acesso SQLite e regras de persistência.
- `servicos/` — ponto, facial, tablet, analytics, backup, push.
- `rotas/` — HTTP, autorização, validação, CSRF.
- `tests/` — cobertura, isolamento e determinismo.

## Procedimento
1. Inventarie arquivos e tamanhos; priorize `app.py`, rotas e serviços grandes.
2. Rode `ruff check` no escopo e registre o baseline; não corrija durante a auditoria.
3. Procure padrões de risco: `except Exception` silencioso, `eval`/`exec`, `pickle`,
   `subprocess` com shell, SQL concatenado, `os.path` sem validação, `open()` sem
   contexto, threads sem join, caches globais e `datetime.now()` sem timezone.
4. Verifique contratos: payload não-dict, `None`, listas, números não finitos,
   campos ausentes, limites, canonicalização e mensagens de erro.
5. Verifique recursos: conexões SQLite fechadas, transações com rollback, arquivos
   temporários, locks, filas e workers em background.
6. Verifique concorrência: WAL, `busy_timeout`, idempotência, corrida de nonce,
   lease/heartbeat de jobs e sinalização de parada.
7. Confirme cada achado com leitura de código e, quando seguro, reprodução em
   teste sintético. Sem reprodução, marque como "inspecionado, não reproduzido".

## Comandos (Windows, raiz do projeto)
- `.venv\Scripts\ruff.exe check app.py nucleo modelos servicos rotas tests`
- `.venv\Scripts\python.exe -m compileall -q app.py nucleo modelos servicos rotas`
- `.venv\Scripts\python.exe -m pytest -q <recorte>` — somente via coordenador,
  com diretório, cache, log e `COVERAGE_FILE` exclusivos.

## Ferramentas ausentes
Pyright, Bandit e pip-audit não estão instalados. Registrar a limitação; não
instalar sem aprovação. Substituir por revisão manual e Ruff.

## Classificação
CRÍTICA (segurança/dados/parada), ALTA (falha funcional relevante), MÉDIA
(estabilidade/qualidade), BAIXA (melhoria). Cada achado: ID, arquivo:linha,
descrição, evidência, impacto, recomendação e esforço.

## Restrições
- Não editar código nesta fase; achados vão para `AUDITORIA/02_AUDITORIA_PYTHON.md`.
- Não usar `dados/`, `config.ini`, `.env`, chaveiros ou fotos reais.
- Não mascarar lacunas com skips, pragmas ou mocks da regra de negócio.
- Não declarar 100% de cobertura por recorte.
