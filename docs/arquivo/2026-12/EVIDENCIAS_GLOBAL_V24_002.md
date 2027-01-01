# GLOBAL v24 — segunda tentativa (002) — NÃO APROVADA

**Não é verde, não é canônica, não subiu `docs/coverage.json`.**

- **2807 passed / 1 failed / 0 errors / 0 skipped**, duração **~1:13:26**,
  fontes CONGELADAS (`changed_sources=[]`).
- Falha única: `tests/test_lote14_residuais.py::test_database_config_sem_path`
  — `-- pytest -q ...` captura `DID NOT RAISE ValueError` — **ambiente
  dependente**. Causa: o comportamento de `_resolve_default_db_path` dependia
  indiretamente do conteúdo do arquivo `config.ini` do repositório e da
  configuração das raízes aprovadas do ambiente; um único recorte aceitava
  ambos comportamentos, o global não.
- Correção aplicada somente em `tests/test_lote14_residuais.py` (fonte da
  aplicação permaneceu inalterada; aplicativo congelado durante a medição):
  `monkeypatch.setattr(database, "_approved_path_roots", lambda: ())` para
  garantir comportamento determinístico independente do hosts.
- Artefatos preservados em `/tmp/opencode/audit-global-v24-20261115-001-failed-topology/`
  (v24-001, 2807 passed/1 internalerror) e `/tmp/opencode/audit-global-v24-20261115-002/`
  (v24-002, 2807 passed/1 failed).
- A canônica continua **v23** até conferência da v24 tentativa 3.
