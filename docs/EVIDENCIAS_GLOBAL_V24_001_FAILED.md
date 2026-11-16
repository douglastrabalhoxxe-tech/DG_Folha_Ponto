# GLOBAL v24 — primeira tentativa INVALIDADA (topologia do datafile)

**Não é verde, não é canônica, não subiu `docs/coverage.json`.**

- **2807 passed / 0 failed\errors\skipped**, duração **~1:13:10**, fontes
  CONGELADAS (`changed_sources=[]`).
- **1 INTERNALERROR** no final: o controlador SQLite (`tests/_sqlite_safety.py`)
  recusou a gravação do datafile `coverage.data` no fim da coleta:
  `Failed: SQLite fora das areas sinteticas da suite:
  /tmp/opencode/audit-global-v24-20261115-001/coverage.data.douglas-SVE14123CBB.pid2780121.XQ75Vnax`.
- Causa: `COVERAGE_FILE` apontava para pasta pai do `TMPDIR`
  sintético, então `_sqlite_safety._coverage_artifact` não  reconheceu o
  artifact como pertencente à área sintética (`base.parent` não é relativo ao
  `tempfile.gettempdir()` usado na suite).
- Correção: mover `COVERAGE_FILE` para dentro do `TMPDIR` (como v13/v14 fizeram).
  Guard **não** foi alterado.
- Preservação: cópia íntegra em `/tmp/opencode/audit-global-v24-20261115-001-failed-topology/`.
- Fontes inalteradas durante a execução (`changed_sources=[]`; ver
  `changed_sources.json` no diretório da tentativa).

**Próximo passo:** v24 segunda tentativa — `audit-global-v24-20261115-002`.
