# Evidências — lote analytics_profitability (2026-11-12)

## Unidade

`servicos/analytics_profitability.py` — lacuna v16: 76 linhas/40 branches
(239→308 linhas após o lote). Módulo de contratos/receita/margem já existente;
**nenhuma** lógica de negócio alterada.

## Implementado

`tests/test_analytics_profitability_contracts.py` (37 casos):
ensure_schema sem tabelas (RuntimeError), `_bool`/`_money`/`_iso_date` (bordas,
strings inválidas, vazio obrigatório), payloads não-dict em cliente/contrato,
UNIQUE de `codigo` (cliente e contrato, case-insensitive), erros de banco
não-UNIQUE re-lançados via proxy de conexão, `desativar_cliente` bloqueado por
contrato ativo, validações completas de contrato (cliente_id inválido, vigência
consistente, modelo, receita mensal > 0, hora/valor/horas > 0, cliente inativo,
caminho UPDATE de cliente e contrato), filtros de itens de custo
(funcionario_id/departamento/turno via EXISTS em `fato_ponto_dia`), vales
criptografados e em texto plano, categorias CLT/Horista/PJ mensal, funções puras
`_vigency_factor`/`_contract_revenue` (vigência parcial/completa/zero), e o
painel `calcular_painel_lucratividade` ponta a ponta (alocação por departamento
e geral, filtros, sem contratos, modelo hora, ponto de equilíbrio em horas,
custos sem contrato).

Sessão admin sintética registrada antes de `add_vale` (escopo de permissão),
igual ao padrão da suíte.

## Testado (coordenador, sequencial; sem agentes)

Standalone (37 casos), exit=0, ~25–31s:

| Módulo | Linhas | Branches |
|---|---:|---:|
| `servicos/analytics_profitability.py` | **307/315** | **105/112** |

Combinado com `test_profitability_foto_migration.py`,
`test_cov_a_analytics_service_extras.py`, `test_cov_a_analytics_anomalias.py` e
`test_cov_a_analytics_rotas_errors.py`: **59 passed/66,28s, exit=0**.

| Módulo no combinado | Linhas | Branches |
|---|---:|---:|
| `servicos/analytics_profitability.py` | **307/315** | **108/112** |

Métricas de recorte/combinado, **não** globais. Canônica segue **v16**
(88,8501% linhas/78,3299% branches) até nova global.

Lacunas restantes (linhas 289, 448–449, 582–586, 640): 289 e 582–586 são
caminhos impossíveis com dados válidos (vigência já validada antes de chegar ao
guard; pesos de alocação só seriam zero se todos os contratos tivessem receita
zero, o que a validação impede; 640 idem), e 448–449 é fallback morto (float()
do valor plain nunca é necessário porque `decrypt_decimal` não levanta para
texto plano). **Mantidos no código, sem pragma/exclusão.**

## Isolamento e limites

- Banco SQLite sintético por teste via `set_db_path_for_testing` + `init_db()`;
  basetemps novos/ausentes; TMPDIR/COVERAGE_FILE/caches exclusivos;
  `PYTEST_ADDOPTS` vazio; `FOLHA_PONTO_DISABLE_REDIS=1`.
- Sem dados operacionais, fotos/biometria real ou serviços externos.
- Sem agentes, Git, deploy ou configuração de IA.
- Não certificar que `runtime/`/catálogo APK real foi lido — fora do escopo.
