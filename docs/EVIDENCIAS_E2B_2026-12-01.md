# Evidência — Lote E2b: perfil, configurações e funcionários acessíveis

**Data:** 2026-12-01  
**Achados:** UX-01/UX-02/UX-03 e parte de UX-04 (§9.3).  
**Escopo:** `perfil.html`, `configuracoes.html`, `funcionarios.html` e a catraca
`tests/test_form_labels.py`.

## 1. Implementado

A inspeção prévia revisou o rótulo anterior a cada um dos 53 campos. Foram
encontrados 50 rótulos visuais inequívocos e três campos que exigiam nome próprio
para não herdar o rótulo de outro grupo.

| Template | Correção | Resultado |
|---|---|---:|
| `perfil.html` | 19 labels associados por `for`; `perfil-vale-mes` e `perfil-vale-ano` com `aria-label` específicos | **21 → 0** |
| `configuracoes.html` | 17 labels associados por `for`; `feriado-ano` com `aria-label="Ano dos feriados cadastrados"` | **18 → 0** |
| `funcionarios.html` | 14 labels associados por `for` | **14 → 0** |

Não houve alteração de texto visível, valores, regras de negócio ou layout.
Os três casos com `aria-label` foram explicitamente excluídos da associação
automática para evitar nomes incorretos.

### UX-04 neste grupo

Cinco campos CPF/CNPJ receberam `inputmode="numeric" autocomplete="off"`:

- `cfg-cnpj`;
- `mf-cpf` e `mf-cnpj`;
- `ep-cpf` e `ep-cnpj`.

Uma asserção estática dedicada verifica os dois atributos nos cinco IDs.

## 2. Medição estática

| Estado | Ocorrências |
|---|---:|
| Depois do E2a | 103 |
| `perfil.html` | −21 |
| `configuracoes.html` | −18 |
| `funcionarios.html` | −14 |
| **Depois do E2b** | **50** |

A catraca exata por arquivo foi reduzida no mesmo commit: os três arquivos saíram
do orçamento e passaram a tolerar **zero** novas ocorrências. O total esperado
pelo teste passou de 103 para **50**, sem aumentar nenhum limite.

## 3. Evidência em Chromium real

Aplicação real, login admin e banco/funcionário sintéticos em tempdir. O
funcionário precisou de `banco_horas_ativo=1` para renderizar os cinco campos do
modal de banco de horas; sem isso o primeiro cenário estava incompleto. Com a
fixture corrigida:

| Tela | HTTP | Controles inspecionados | Sem nome acessível |
|---|---:|---:|---:|
| `/perfil/<fid sintético>` | 200 | 24 | **0** |
| `/configuracoes` | 200 | 26 | **0** |
| `/funcionarios` | 200 | 23 | **0** |

- Todos os **21 + 18 + 14 IDs** estavam presentes e nomeados.
- Os cinco campos UX-04 computaram `inputmode=numeric` e `autocomplete=off` no DOM.
- `get_by_label("Nome *")` em `/funcionarios` resolveu `mf-nome` pela computação
  de acessibilidade do navegador.
- `pageerrors: []`.

## 4. Testes e controle negativo

- `tests/test_form_labels.py`: **4 passed**.
- Controle negativo real: removido temporariamente
  `inputmode="numeric" autocomplete="off"` de `mf-cpf`; resultado
  **1 failed / 3 passed**, com falha exatamente no teste UX-04. O arquivo foi
  restaurado byte a byte.
- Combinado de formulários, funcionários/perfil, configurações e CSP:
  **154 passed em 321,45 s**.
- Ruff e compileall dos arquivos Python alterados: limpos.

## 5. Limites

- Restam **50 ocorrências em 17 templates**, mantidas na catraca; não são
  declaradas aceitáveis.
- A verificação em navegador cobre as três telas alteradas e não substitui a
  varredura axe-core de contraste/ordem de foco prevista para o Lote E.
- UX-04 foi aplicado aos cinco campos deste escopo; demais documentos numéricos
  serão revisados nos sublotes seguintes.
- Não houve suíte global nem acesso a dados/serviços operacionais.
