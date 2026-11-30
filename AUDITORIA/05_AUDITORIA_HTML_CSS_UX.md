# 05 — Auditoria HTML, CSS e UX/UI

> **Status:** concluída (Fase 5).
> **Skills:** `audit-frontend`, `audit-ux-ui`.
> **Modelo:** `opencode/deepseek-v4.1-flash-free#high` (coordenador).
> **Método:** análise estática de `templates/**` (61 arquivos, ~12k linhas) e
> `static/css/**`; verificação de marcação, labels, `aria`, CSP/nonce e estados.
> **Sem navegador nesta fase** — Playwright disponível para execução posterior.
> axe-core/Lighthouse ausentes — limitação registrada.

## 1. Escopo e metodologia
Inventário de templates, verificação de `<img alt>`, `label for=`, `aria-*`,
`role`, `placeholder` (como substituto de label), atributos `autocomplete`,
hierarquia de cabeçalhos, CSP nonce e estrutura de formulários.

## 2. HTML semântico e formulários

### ACHADO UX-01 — Inputs sem `label` associado em vários formulários (MÉDIA)
- **Arquivos e linhas:**
  - `templates/analytics/gestao_avancada.html:208-209, 295, 333, 351-353`
    (`anomalia-responsavel`, `anomalia-comentario`, `alerta-lote-comentario`,
    `alerta-responsavel`, `alerta-proximo-passo`, `alerta-comentario` — **sem label,
    sem `aria-label`**, apenas `placeholder`)
  - `templates/analytics/gestao.html:267, 338, 342` (`esc-observacao`, `jus-descricao`, `jus-anexo`)
  - `templates/funcionarios.html:105, 109, 113` (`mf-departamento`, `mf-cpf`, `mf-cnpj`)
  - `templates/analytics/dashboard_executivo.html:90-93` (`meta-valor`, `meta-atencao`,
    `meta-critico`, `meta-responsavel`)
  - `templates/avisos_portal.html:19, 23` (`aviso-titulo`, `aviso-corpo`)
  - `templates/perfil.html:142, 162, 465, 469`
  - `templates/configuracoes.html:58, 64, 76, 85, 105, 110, 174, 324, 329`
  - `templates/logs.html:31`, `templates/auditoria.html:21`
- **Descrição:** ~25 campos usam `placeholder` como **único** identificador.
  `placeholder` desaparece no preenchimento, não é lido de forma confiável por
  leitores de tela e some no modo de alto contraste.
- **Impacto:** falha de acessibilidade (WCAG 1.3.1/3.3.2); usuário de leitor de tela
  ou com deficiência cognitiva não identifica o campo.
- **Recomendação:** adicionar `<label class="visually-hidden" for="...">` ou
  `aria-label` equivalente em todos os campos listados. Não altera layout visível.
- **Status:** inspecionado. **Esforço:** baixo (mecânico). **Risco:** mínimo.

### ACHADO UX-02 — `<label>` sem `for` em `analytics/gestao.html` (MÉDIA)
- **Arquivo:** `templates/analytics/gestao.html:162-202, 238-263, 311`
- **Descrição:** labels como `<label class="form-label">Meta</label>` (sem `for`)
  ou inputs com `id` mas label irmã sem associação explícita. Sem `for`, a
  associação depende de aninhamento (`<label><input></label>`) — nestes blocos
  **não há aninhamento**, logo a associação não existe.
- **Impacto:** mesmo de UX-01.
- **Recomendação:** adicionar `for` apontando para o `id` do input.

### ACHADO UX-03 — Inputs de tabela sem `aria-label` (MÉDIA)
- **Arquivo:** `templates/analytics/gestao_avancada.html:336, 340, 347`
- **Descrição:** `alerta-vencimento`, `alerta-sla`, `alerta-impacto` **têm**
  `aria-label` (bom). Porém `:311`, `:355` (checkboxes `alerta-check`, `alerta-tratado`)
  não têm `aria-label` nem `title`.
- **Recomendação:** adicionar `aria-label="Selecionar alerta"` / `"Marcar como tratado"`.

### ACHADO UX-04 — Placeholder com formato de máscara sem `inputmode`/`autocomplete` (BAIXA)
- **Arquivo:** `templates/funcionarios.html:109, 113` (`mf-cpf`, `mf-cnpj`)
- **Descrição:** há máscara via `data-app-action="formatarCPF"` (bom), mas falta
  `inputmode="numeric"` e `autocomplete="off"`/`cpf` — inconsistente com
  `vales.html:55` que **tem** `inputmode="numeric" autocomplete="off"`.
- **Recomendação:** padronizar.

## 3. Acessibilidade — pontos positivos
- **UX-05:** `<img>` em templates: **100% com `alt`**
  (`acesso_negado.html:14`, `aceites_eletronicos.html:182`, `login.html:9`,
  `layout.html:12`, `funcionarios.html:68`, `tablet_ponto.html:37,169,212`, etc.) —
  zerado achado de imagem sem descrição.
- **UX-06:** `role="alert"` em alertas (`configuracoes.html:52,215,281,319,392`,
  `conta_seguranca.html:8`, `admin_tenants.html:11`) e `aria-live="polite"` no aviso
  do ponto facial (`app_funcionario_ponto.html:17`) — bom padrão para feedback.
- **UX-07:** botões de íone sem texto têm `aria-label`
  (`avisos_portal.html:59`) e `<i ... aria-hidden="true">` (`configuracoes.html:17,22,27`).
- **UX-08:** navegação por seções com `aria-label` e `aria-pressed`
  (`configuracoes.html:15-37`) — tab acessível.
- **UX-09:** `autocomplete` correto em credenciais
  (`app_funcionario_login.html:39,46`; `conta_seguranca.html:16-18`:
  `current-password`/`new-password`) — facilita gerenciadores de senha.

## 4. CSP e injeção de scripts
**Positivo (UX-10)** — `nucleo/security_headers.py`:
- Nonce **por requisição** (`csp_nonce()` `:38-54`), vivo em `g`, não persistido em
  `session` (preserva CSRF). Token URL-safe, escapado via `_html_attr` (`:57-64`)
  antes de ir para atributo HTML.
- `script-src 'self' 'nonce-...'` **sem** `'unsafe-inline'` (`:175`), com
  `style-src 'nonce-...'` e shim de **Trusted Types** (`:67-90`).
- Teste de contrato existe: `tests/test_unidade7_csp_headers.py:26-30` exige
  ausência de `style-src 'unsafe-inline'`, presença de `'nonce-'`, `script-src 'self'`
  e `style-src-attr`.
- Context processor + Jinja global (`app.py:864-876`) garantem `csp_nonce()`
  disponível em todos os templates.

### ACHADO UX-11 — `templates/tablet_ponto.html` é a maior superfície offline (INFORMATIVO)
- **Arquivo:** `templates/tablet_ponto.html`
- **Descrição:** template crítico do quiosque (câmera, facial, fila offline).
  Contém `<img>` com `alt` e `hidden`. Requer teste em navegador real (Fase 5
  complementar) com dados sintéticos.
- **Recomendação:** executar Playwright em 20 páginas com sessão sintética e
  registrar console/pageerror/4xx-5xx (roteiro já definido em `audit-ux-ui`).

## 5. CSS, layout e responsividade
- **Ressalva:** não houve inspeção de arquivos CSS individuais nem verificação de
  contraste computada. O projeto usa Bootstrap 5 + CSS próprio (`static/css/`).
- **Recomendação:** medição de contraste (WCAG AA 4.5:1) nas 20 telas principais
  com ferramenta externa; ausência de axe/Lighthouse limita esta fase.

## 6. Estados de loading/vazio/erro
- **Positivo:** `static/js/pages/dashboard.js:66,286` usa `appEmptyState` com ícone e
  texto explicativo ("Nenhum dado neste período / Ajuste o mês...") — não apenas
  "vazio". `:108` trata erro com `escHtml(error.message)` + classe `text-danger`.
- **Positivo:** `aceites_eletronicos.js:69,103,135` mostra "Carregando..."/"Nenhum
  funcionário neste filtro." — estados explícitos.
- **Positivo:** `funcionarios.js:33`, `conta_sessoes.js:24`, `contingencia__context1.js:21`
  têm estado vazio dedicado.

## 7. Achados consolidados
| ID | Gravidade | Arquivo:linha | Descrição | Status |
|---|---|---|---|---|
| UX-01 | MÉDIA | ~25 campos em 9 templates (ver §2) | input sem label/aria-label | inspecionado |
| UX-02 | MÉDIA | templates/analytics/gestao.html:162-202,238-263 | `<label>` sem `for` | inspecionado |
| UX-03 | MÉDIA | templates/analytics/gestao_avancada.html:311,355 | checkbox sem aria-label | inspecionado |
| UX-04 | BAIXA | templates/funcionarios.html:109,113 | falta `inputmode`/`autocomplete` | inspecionado |
| UX-11 | INFORMATIVO | templates/tablet_ponto.html | requer teste em navegador real | pendente |

## 8. Limitações
- Sem execução de navegador nesta fase (Playwright disponível; execução registrada
  como etapa pendente).
- Sem axe-core/Lighthouse: contraste e ordem de foco não medidos.
- Sem leitura integral dos 30 arquivos CSS.
- Nenhum dado real ou foto pessoal utilizado.

## 9. Evidências
- grep `input` em `templates/**` (60+ ocorrências analisadas).
- grep `img` em `templates/**` → 13 ocorrências, todas com `alt`.
- grep `aria-*|role=|for=` em `templates/**`.
- grep `csp_nonce|Content-Security-Policy` → `nucleo/security_headers.py` + `app.py`.
- Leitura de `nucleo/security_headers.py:1-175`.