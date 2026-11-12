---
name: pytest-coverage-audit
description: Audita pytest e JSON de cobertura de linhas e branches do DG Folha Ponto; use para selecionar cenários, parametrizar testes e validar regressões.
---
# Pytest e cobertura
## Objetivo
Cobertura legítima com resultados verificáveis, não somente execução de linhas.
## Quando utilizar
Ao interpretar JSON global, criar regressões ou ampliar branches de um recorte.
## Procedimento
Leia o JSON mais recente e o handoff; mapeie arquivo/função/aresta/cenário.
Use parametrização com assertions de valores e ausência de efeitos indevidos.
Rode recortes via coordenador, JUnit e `--cov-branch`; registre fonte e timestamp.
## Segurança
Siga `folha-ponto-testing` e `.opencode/WORKFLOW_AUDITORIA.md`; apenas dados e
pastas sintéticos. Sem Git, skips, xfail ou novas exclusões para elevar métricas.
## Critérios de aceite
Cenário reproduzido, testes afetados e combinados aprovados; lacunas identificadas.
## Validações obrigatórias
Ruff, compileall e coverage do recorte. Global somente pelo coordenador após lote
significativo; distinguir percentuais de linhas, branches e métrica combinada.
