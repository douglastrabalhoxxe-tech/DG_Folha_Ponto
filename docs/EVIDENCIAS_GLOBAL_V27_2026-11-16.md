# Global v27 — canônica publicada (2026-11-16)

**2902 passed / 0 failed / 0 errors / 0 skipped · ~1:16:56 · exit=0 · JUnit 2902/0/0/0.**

- **Linhas: 26.827/26.906 = 99%; faltam 79.**
- **Branches: 7.684/7.808 = 98%; faltam 124.**
- 555 exclusões preservadas; fontes inalteradas.

Vs **v26** (2863 passed; 26.786/26.906; 7.650/7.808): **+41 linhas, +34 branches, +39 testes**.

## Composição deste ciclo pós-v26

1. PR #29 — lote 16 (+21 linhas recorte);
2. PR #30 — pré-condição fila vazia (flake `jobs_service`, determinístico);
3. PR #31 — pré-condição em irmão (claim_sem_fila);
4. **PR #32 — publicar canônica v26** (já mesclada);
5. PR #33 — Werkzeug 3.1.9 (Dependabot: safe_join Windows devices);
6. **PR #34 — lote 17** (11 casos; dashboard/funcionarios direto);
7. **PR #35 — lote 18** (28 casos; tablet_piloto_service);
8. **(este PR) — publicação da canônica v27.**

## Medição

```
D=/tmp/opencode/audit-global-v27-20261116-001
TMPDIR=$D TMP=$D COVERAGE_FILE=$D/coverage.data XDG_CACHE_HOME=$D/xdg \
  FOLHA_PONTO_DISABLE_REDIS=1 \
  .venv/bin/python -m pytest -q --durations=30 --basetemp $D/basetemp \
  -o cache_dir=$D/pytest-cache \
  --cov=app --cov=nucleo --cov=servicos --cov=modelos --cov=rotas \
  --cov-branch --cov-report=json:docs/coverage_full_2026-11-16_v27.json \
  --junitxml=docs/pytest_full_2026-11-16_v27.xml
```

## Conferência canônica

`coverage.json` regenerado do datafile v27 (`coverage json -o`) e **conferido integralmente**: totais (percent_covered, covered/num/missing lines+branches, excluded) e **summaries de todos os arquivos idênticos** (0 divergências).

## Lacunas remanescentes (79 linhas / 124 branches) — resumo por módulo

| Módulo | Linhas | Branches | Bloqueio |
|---|---:|---:|---|
| `app.py` | 16 | 7 | `if __name__ == "__main__"` entry point |
| `rotas/analytics_rotas.py` | 15 | 5 | inalcançáveis por HTTP |
| `rotas/funcionarios_rotas.py` | 7 | 12 | lote 17 fechou 7 linhas; restantes defensivas |
| `servicos/tablet_piloto_service.py` | 7 | 15 | documentadas no lote 18 |
| `rotas/api_v1_cadastros_rotas.py` | 4 | 2 | guards de erro do cadastros |
| `rotas/ponto_rotas.py` | 4 | 4 | guards defensivos |
| `rotas/vales_rotas.py` | 3 | 3 | defensivos |
| outros (~20 módulos) | ~23 | ~76 | 1–2 linhas e arestas defensivas cada |

**100% requer remoção de código defensivo morto (especialmente `app.py` entry e 8 dependências cascata). A decisão é sua — fora do escopo "corrigir tudo" sem PR específico com sua revisão.**

## Não declarado verde

- canônica continua **v27** até conferência final pós-merge; primeiro boot da v27 mediu uma falha (flake pre-merge) já corrigida globalmente no ciclo v26 (PRs #30/#31). v27 é a primeira medida totalmente verde com os novos lotes integrados.
- CI continua bloqueada por escopo `workflow` no token.
