# Evidência — Lote E2a: nomes acessíveis nos formulários de analytics

**Data:** 2026-12-01  
**Achados:** UX-01, UX-02 e UX-03 (§9.3 do relatório consolidado).  
**Escopo:** `analytics/gestao.html`, `analytics/gestao_avancada.html`, detector e
catraca de regressão. UX-04 (`inputmode`/`autocomplete`) e os demais templates
ficam para os próximos sublotes.

## 1. Medição inicial e defeito do cenário de teste

O comando real `.venv\Scripts\python.exe tools\check_form_labels.py templates`
encontrou **157** campos sem nome acessível e **0** `label for` fantasmas. O
`tests/test_form_labels.py` histórico esperava `<= 25`, mas esse número era o
placeholder `ADAPTAR` do exemplo do relatório, não uma medição do código atual.
Além disso, o teste importava `tools.check_form_labels`, mas `tools/` estava
ignorado e o detector **não estava versionado**: um checkout limpo não tinha a
dependência do teste.

Não se elevou o limite para esconder as ocorrências. A asserção foi substituída
por uma **catraca exata por arquivo**: regressões falham, e cada melhoria exige
reduzir o orçamento no mesmo commit. Templates novos/não listados têm orçamento
zero.

## 2. Implementado

### Detector versionado e corrigido

- `tools/check_form_labels.py` passa a integrar o versionamento (com
  `tools/__init__.py`).
- O conjunto de destinos válidos para `label for` agora contém os IDs de **todos
  os elementos**, não apenas `input/select/textarea`; labels para `button`,
  `output` etc. não geram falso positivo.
- Destinos Jinja com `{{ ... }}` ou `{% ... %}` continuam fora da validação
  estática, pois o ID final só existe após renderização.
- Foram adicionados testes sintéticos positivos e negativos para label aninhado,
  `aria-label`, `aria-labelledby`, `title`, tipos não editáveis, placeholder sem
  rótulo, label visual sem associação e destino inexistente.

### `analytics/gestao.html`: 28 → 0

Foram associados **28 labels visíveis já existentes** aos seus campos com
`for="<id>"`: 12 controles de regras trabalhistas, 9 de escalas e 7 de
justificativas. Nenhum texto, valor, regra de negócio ou layout foi alterado.

### `analytics/gestao_avancada.html`: 26 → 0

- **17 labels visíveis** associados por `for`: 15 nos formulários de cliente e
  contrato de receita, 2 no tratamento de alertas em lote.
- **9 controles dinâmicos** receberam `aria-label` contextual:
  - responsável e parecer da anomalia, com tipo e funcionário;
  - seleção de todos os alertas e seleção do alerta da linha;
  - status, responsável, próximo passo, evidência e comentário do alerta, com o
    título do alerta no nome acessível.

O diff final ficou limitado a **28 linhas em `gestao.html`** e **26 linhas em
`gestao_avancada.html`**. Finais de linha originais foram preservados.

## 3. Resultado da medição estática

| Estado | Ocorrências |
|---|---:|
| Antes do E2a | 157 |
| `gestao.html` corrigido | −28 |
| `gestao_avancada.html` corrigido | −26 |
| **Depois do E2a** | **103** |

Os 103 casos restantes continuam enumerados pela catraca em 20 arquivos; não
foram reclassificados como aceitáveis nem excluídos.

## 4. Evidência em Chromium real

Script: `measure_e2a_labels.py` (artefatos temporários da sessão), executando a
aplicação real com `set_db_path_for_testing`, `init_db` e banco/funcionário
sintéticos em `tempfile.mkdtemp`. Login admin real em `/login`; a flag
`must_change_password` foi zerada e a integridade foi reassinada no banco
sintético.

A seed produziu dados de ponto que renderizaram **1 anomalia e 10 alertas** na
tela avançada.

| Medição | Resultado |
|---|---|
| `/analytics/gestao?mes=1&ano=2026` | HTTP **200**, **33** controles, **0 sem nome acessível** |
| `/analytics/gestao-avancada?mes=1&ano=2026` | HTTP **200**, **46** controles, **0 sem nome acessível** |
| 28 IDs de `gestao.html` | todos presentes e com label computado |
| 17 IDs associados em `gestao_avancada.html` | todos presentes e com label computado |
| Anomalias renderizadas | **1**; responsável e comentário com `aria-label` |
| Alertas renderizados | **10**; seleção/status/responsável/evidência/comentário nomeados |
| `get_by_label("Escala padrão")` | resolveu `reg-escala-padrao` pela computação de acessibilidade do navegador |
| `pageerrors` | **0** |

O DOM foi considerado inclusive nos painéis de abas ocultas; “oculto por aba”
não foi usado para excluir campo da verificação.

## 5. Testes e controle negativo

- `tests/test_form_labels.py`: **3 passed**.
- Controle negativo real: acrescentado temporariamente
  `<input id="e2a-controle-negativo">` a `gestao.html`; resultado
  **1 failed / 2 passed**, com falha exatamente em
  `test_campos_com_nome_acessivel`. O arquivo foi restaurado byte a byte.
- Combinado de regressão:
  `test_form_labels` + `test_cob_analytics_rotas` +
  `test_analytics_rotas_lote5` + `test_analytics_pequenos_pg2_lote6` +
  `test_d5_csp_hardening` + `test_e1_frontend_hardening`:
  **56 passed em 75,21 s** (execução final após preservação dos EOL; a primeira
  execução do mesmo combinado havia passado em 73,02 s).
- `ruff check tests/test_form_labels.py tools/check_form_labels.py`: limpo.
- `compileall` dos dois arquivos Python: limpo.

## 6. Limites e próximos passos

- O detector estático não vê campos criados exclusivamente por JS nem valida
  contraste/ordem de foco. A medição em navegador deste sublote cobre somente as
  duas telas alteradas; **não equivale a uma varredura axe-core de 20 telas**.
- Restam **103** ocorrências em outros templates, mantidas na catraca exata.
- UX-04 e os demais achados do Lote E não são declarados concluídos aqui.
- Não houve suíte global neste sublote, nem acesso a dados/serviços operacionais.
