# Evidência — Lote E7: tolerância informada sem mudar o cálculo (P-01)

**Data:** 2026-12-01  
**Achado:** P-01 (§9.7).  
**Escopo:** cálculo mensalista, `days`, PDF do espelho e especificação Swagger.

## 1. Implementado

### Helper puro, sem alteração da regra

`servicos/ponto_service.py::aplicar_tolerancia` preserva exatamente a regra
anterior `min(num_marcacoes * 5, 10)` e retorna duas informações:

```python
(valor_depois_da_tolerancia, minutos_abatidos)
```

`calcular_mensalista_dia` usa o helper para extras e faltas e passa a expor:

```json
"tolerancia_aplicada_min": {"extras": 0, "faltas": 0}
```

`build_ponto_days` propaga o mesmo objeto; funcionários não mensalistas e dias
sem abatimento mantêm zeros. Nenhum valor de `total`, `extras_50_min`,
`extras_100_min` ou `faltas_min` foi alterado.

### Apresentação e contrato

- O PDF do espelho acrescenta, somente quando existe abatimento, uma linha na
  observação: `Tolerância: extras 8 min; faltas 3 min`.
- `nucleo/swagger_specs.py` documenta `tolerancia_aplicada_min` como objeto
  aditivo com inteiros `extras` e `faltas`.

Não houve mudança em pagamento, banco de horas, regras trabalhistas, aceite ou
assinatura.

## 2. Evidência de comportamento

Casos do próprio plano, agora executados no módulo real:

| valor | marcações | resultado |
|---:|---:|---|
| 8 | 4 | `(0, 8)` |
| 11 | 4 | `(11, 0)` |
| 3 | 2 | `(0, 3)` |
| 0 | 4 | `(0, 0)` |
| 5 | 1 | `(0, 5)` |
| 6 | 1 | `(6, 0)` |

No cálculo de um dia com 8 minutos extras, o valor oficial continua **0** e o
campo informativo é `extras: 8`. Com 11 minutos, permanecem 11 e abatimento 0.
Com 3 minutos de falta, a falta oficial continua 0 e o campo informa 3.

`build_ponto_days` mostrou o abatimento apenas no dia correspondente; os outros
27 dias do cenário ficaram com zeros.

## 3. PDF real

O teste gera o PDF com ReportLab, sem compressão apenas para poder conferir o
conteúdo textual no artefato de teste:

- começa com `%PDF-`;
- contém `extras 8 min` e `faltas 3 min`;
- a observação sem tolerância retorna vazio e não cria linha artificial.

A opção de descompressão existe **somente no teste**, para inspecionar o stream;
o PDF de produção continua sendo gerado pelo mesmo código ReportLab.

## 4. Testes e controle negativo

- Novos contratos E7 + limites antigos + serviços de negócio:
  **33 passed em 5,95 s**.
- Combinado ampliado de ponto, banco de horas, jornada, relatórios, infra,
  OpenAPI e app: **185 passed em 147,18 s**.
- Controle negativo real: substituído o abatimento de extras propagado por zero →
  **2 failed / 8 passed**, exatamente nos testes de cálculo e `build_ponto_days`;
  serviço restaurado byte a byte.
- Ruff e compileall de `ponto_service.py`, `swagger_specs.py` e teste: limpos.

Backups de código: `.opencode/safety/e7-tolerancia-20261201/`.

## 5. Limites

- A informação foi adicionada ao modelo de `days` e ao PDF; não foi criada uma
  nova regra de exibição em outras telas ou um novo cálculo de totais.
- Não houve suíte global nem acesso a dados/serviços operacionais.
