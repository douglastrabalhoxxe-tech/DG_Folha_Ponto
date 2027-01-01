# Evidência — Lote E8: axe-core em 20 telas, zero violações A/AA

**Data:** 2026-12-01  
**Escopo:** verificação axe-core prevista em §9.3, cobrindo contraste, nomes
acessíveis e estrutura dos controles em 20 telas reais.

## 1. Método

- `axe-core@4.14.1`, pinado em `package.json`/lockfile.
- Aplicação real, login admin e banco/funcionário exclusivamente sintéticos.
- Chromium 1440×1000, regras `wcag2a`, `wcag2aa`, `wcag21a`, `wcag21aa`.
- A CSP bloqueou corretamente a injeção inline inicial. O script passou a ser
  servido por uma rota same-origin **somente no processo de medição**; a CSP de
  produção não foi afrouxada.
- `/saude` respondeu 404 e foi substituída pela rota válida `/sistema/saude`;
  nenhuma tela foi descartada para melhorar o resultado.

Telas: dashboard, ponto, pendências, funcionários, vales, relatórios,
fechamento, quatro telas analytics, tablet/piloto, batidas, configurações,
auditoria, logs, sistema/saúde, suporte, trabalho e contingência.

## 2. Medição inicial: 56 violações

| Regra | Nós |
|---|---:|
| `label-content-name-mismatch` | 36 |
| `color-contrast` | 9 |
| `link-name` | 8 |
| `button-name` | 3 |
| **Total** | **56** |

## 3. Correções implementadas

### Nomes acessíveis

- KPIs de dashboard e analytics deixaram de substituir todo o texto visível por
  `aria-label` resumido; o conteúdo visível agora fornece o nome completo.
- O botão de notificações passa a ter `Abrir notificações, N não lidas`, inclusive
  na atualização periódica de `carregarNotificacoes`.
- Controles só-ícone ganharam nomes contextuais: editar funcionário, abrir etapa
  do fechamento, buscar CNPJ e buscar CEP.

Depois dessas correções, 20 violações ainda restavam no botão de notificações,
porque o contador `0` não constava no nome. A inclusão dinâmica do contador
eliminou essa última ocorrência em todas as telas.

### Contraste

Foram usados os tokens do design system, sem alterar dimensões ou layout:

- `--success`: `#146c2e`;
- `--warning`: `#6b4f00`;
- outline primary/success/danger passam a usar accent/success/danger do tema;
- valores dos KPIs usam os mesmos tokens semânticos.

Razões calculadas antes da aplicação:

| Cor/Fundo | Razão |
|---|---:|
| `#0f62fe` em `#f8f8f8` | 4,710:1 |
| `#da1e28` em `#f8f8f8` | 4,711:1 |
| `#146c2e` em `#e3f3e9` | 5,682:1 |
| `#146c2e` em `#def2e6` | 5,584:1 |
| `#6b4f00` em `#fcf4d6` | 6,944:1 |

O tema escuro mantém seus próprios tokens/regras.

## 4. Resultado final

| Medição | Resultado |
|---|---|
| Telas | **20/20 HTTP 200** |
| Violações A/AA | **0** |
| `pageerrors` | **0** |
| Contraste restante | **0** |
| `button-name` / `link-name` | **0** |
| `label-content-name-mismatch` | **0** |

Trajetória medida: **56 → 20 → 0**.

## 5. Testes e controle negativo

- Contratos E8 + labels + ESLint: **11 passed**.
- O primeiro combinado teve **273 passed / 1 failed**. A falha era de cenário na
  virada do mês: o turno parcial era criado há 10 dias em novembro, mas a
  consulta usava dezembro. A consulta passou a usar mês/ano do próprio registro,
  sem afrouxar a exigência de alerta.
- Repetição do **mesmo** combinado: **274 passed em 374,10 s**.
- Controle negativo real: reintroduzido `aria-label` resumido no KPI →
  **1 failed / 3 passed**, com restauração byte a byte.
- ESLint completo: **0 erros / 107 warnings**, inalterados em quantidade.
- Ruff, compileall e `node --check` dos JS alterados: limpos.

Backups de código: `.opencode/safety/e8-axe-20261201/`.

## 6. Limites

- A medição cobre as 20 telas e o estado sintético indicado; não é uma prova de
  todos os estados/modais possíveis nem certificação manual completa de foco.
- JS-10 (`{ passive: true }`) permanece como INFO aceitável, sem alteração.
- Os 107 warnings do ESLint continuam como dívida separada, não foram
  convertidos em erros nem escondidos.
- Não houve suíte global Python nem acesso a dados/serviços operacionais.
