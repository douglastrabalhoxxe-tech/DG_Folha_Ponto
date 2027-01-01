# Evidência — Lote E2c: zero campos sem nome acessível nos templates

**Data:** 2026-12-01  
**Achados:** UX-01/UX-02/UX-03 (§9.3).  
**Escopo:** os 17 templates que ainda tinham 50 ocorrências após E2b, o detector
e sua catraca.

## 1. Implementado

### 33 labels visuais associados

Foram associados por `for` os campos de:

- `analytics/_filtros_avancados.html` (4) e `analytics/impactos.html` (1);
- `auditoria.html` (4), `avisos_portal.html` (6) e `logs.html` (4);
- `ponto_pendencias.html` (2) e `relatorios.html` (3);
- `tablet_piloto_admin.html` (5) e `usuarios.html` (4).

Cada associação foi revisada antes da edição; nenhum texto visível, valor ou
regra de negócio mudou.

### 16 controles restantes nomeados

- `dashboard_executivo.html`: meta, atenção, crítico e responsável passam a
  incluir o indicador no `aria-label` (4).
- `onboarding.html`: status e comentário incluem o título da etapa (2).
- `contingencia.html`: filtro por status e novo status da ocorrência (2).
- `dashboard_clima_mes.html`: IDs `clima-mes`/`clima-ano` associados aos labels
  visuais já existentes (2).
- `fechamento_guiado.html`: mês e ano do fechamento (2).
- `ponto.html`: os três `div.filter-label` viraram `label.filter-label`
  associados a funcionário, mês e ano, mantendo a classe visual (3).
- `vales.html`: ano do desconto do vale (1).

### Um falso positivo removido do detector

`funcionario_app_perfil.html` contém um username técnico para gerenciadores de
senha com `aria-hidden="true"`, `tabindex="-1"` e `readonly`. Ele está
intencionalmente fora da árvore de acessibilidade e da ordem de foco.

O detector agora ignora **somente** a combinação `aria-hidden=true` +
`tabindex=-1`. Um campo apenas `aria-hidden`, mas ainda focável, continua sendo
reportado; há teste negativo específico para essa distinção. O template não foi
alterado.

## 2. Medição estática final

```text
.venv\Scripts\python.exe tools\check_form_labels.py templates
OK: nenhum problema
TOTAL: 0
```

Trajetória medida nos três sublotes: **157 → 103 → 50 → 0**.

`BASELINE_POR_ARQUIVO` ficou propositalmente vazio. Qualquer novo campo sem nome
em qualquer template falha `test_campos_com_nome_acessivel`; não existe mais
orçamento de dívida.

## 3. Evidência em Chromium real

Aplicação real, login admin e banco/funcionário/contingência exclusivamente
sintéticos. Foram percorridas 16 rotas que renderizam os templates alterados
(o parcial `_filtros_avancados.html` é incluído nas telas de analytics).

| Rota | HTTP | Controles | Sem nome |
|---|---:|---:|---:|
| `/analytics/principal` | 200 | 5 | 0 |
| `/analytics/executivo` | 200 | 21 | 0 |
| `/analytics/impactos` | 200 | 6 | 0 |
| `/analytics/onboarding` | 200 | 23 | 0 |
| `/auditoria` | 200 | 5 | 0 |
| `/avisos-portal` | 200 | 7 | 0 |
| `/contingencia` | 200 | 11 | 0 |
| `/dashboard/clima-mes` | 200 | 3 | 0 |
| `/relatorios/fechamento` | 200 | 11 | 0 |
| `/logs` | 200 | 5 | 0 |
| `/ponto` | 200 | 5 | 0 |
| `/ponto/pendencias` | 200 | 3 | 0 |
| `/relatorios` | 200 | 5 | 0 |
| `/tablet/piloto` | 200 | 12 | 0 |
| `/usuarios` | 200 | 7 | 0 |
| `/vales` | 200 | 16 | 0 |
| **Total** | **16×200** | **160** | **0** |

A seed comprovou os controles dinâmicos: **4 metas**, **9 etapas de onboarding**
e **1 revisão de contingência**, todas nomeadas. `get_by_label("Funcionário")`
resolveu o select de `/relatorios`; `pageerrors: []`.

## 4. Testes e controle negativo

- `tests/test_form_labels.py`: **4 passed**, incluindo o caso que diferencia
  username técnico não focável de campo `aria-hidden` ainda focável.
- Controle negativo com a catraca já zerada: inserido um novo `<input>` sem
  rótulo em `gestao.html` → **1 failed / 3 passed**, com restauração byte a byte.
- Combinado de formulários, páginas HTML, sistema, relatórios, fechamento,
  vales, contingência, tablet, auth e analytics:
  **181 passed em 400,02 s**.
- Ruff e compileall de `tests/test_form_labels.py` e
  `tools/check_form_labels.py`: limpos.

## 5. Limites

- UX-01/02/03 estão zeradas **no detector e nas telas medidas**. Isso não é uma
  certificação axe-core de contraste, ordem de foco ou campos criados só por JS
  em todas as páginas; essa varredura permanece como trabalho separado.
- UX-04 foi tratado nos cinco campos do E2b; qualquer novo caso deve ser medido
  em seu próprio escopo.
- Não houve suíte global nem acesso a dados/serviços operacionais.
