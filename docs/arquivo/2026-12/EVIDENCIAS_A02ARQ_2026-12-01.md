# A-02arq — inversão `modelos → servicos` e teste de camadas

## O que o relatório afirmava

`modelos/assinatura_model.py:22` fazia `from servicos import ponto_service` no
topo do módulo, e o item 8.2 pedia instalar `tests/test_arquitetura_camadas.py`
como trava. O relatório marcava o item como "✅ teste".

## Achado real: o teste de camadas era um no-op

O arquivo existia, mas com `ROOT = Path(__file__).resolve().parent`, isto é,
`tests/`. Como `tests/modelos`, `tests/nucleo` e `tests/servicos` não existem,
`rglob` não encontrava nada, `violacoes` era sempre vazio e
`DIVIDA_CONHECIDA` também: o teste passava sem inspecionar o projeto.

Uma varredura com a raiz correta revelou **10 pares (arquivo, pacote)** de
inversão de camada, todos fora da lista de dívida:

| Arquivo | Pacote importado | Situação |
|---|---|---|
| `nucleo/auth.py` | `modelos` | topo do módulo (constantes de permissão) + 6 imports adiados |
| `nucleo/database.py` | `servicos` | adiados em `_stop_background_services` |
| `nucleo/migrations.py` | `modelos`, `servicos` | adiados na migração 004 |
| `modelos/assinatura_model.py` | `servicos` | **topo do módulo** (alvo do relatório) + 4 adiados |
| `modelos/avisos_rh_model.py` | `servicos` | adiado (push) |
| `modelos/contestacao_model.py` | `servicos` | adiado (recibo) |
| `modelos/funcionarios_model.py` | `servicos` | adiados (fila de limpeza facial, jobs) |
| `modelos/ponto_model.py` | `servicos` | adiado (`assert_periodo_editavel`) |
| `modelos/vales_model.py` | `servicos` | adiados (fechamento, push) |

## Implementado

1. **`modelos/assinatura_model.py`**: removido o import de topo
   (`from servicos import ponto_service`). O único uso —
   `ponto_service.build_ponto_days` em `calcular_hash_espelho` — passou a fazer
   import adiado dentro da função. Comportamento idêntico; o módulo de modelo
   deixa de carregar `servicos` no momento do import.
2. **`tests/test_arquitetura_camadas.py` reescrito**:
   - `ROOT` agora é a raiz do repositório;
   - `test_raiz_varrida_e_a_do_projeto` impede que o bug de caminho volte;
   - `test_divida_conhecida_aponta_para_arquivos_existentes` impede dívida órfã
     após renomear/mover arquivo;
   - `DIVIDA_CONHECIDA` passa a conter os **10 pares reais**, com a regra de que
     só pode encolher (dívida resolvida e não removida reprova);
   - dois testes do próprio detector em árvore sintética provam que import no
     topo **e** import adiado são marcados, e que fluxo permitido/relativo não é.

`build_ponto_days` não foi movido para `nucleo/`: ele consulta
`get_funcionario`, `get_registros_mes`, `is_feriado` e origens — mover criaria
uma inversão `nucleo → modelos` pior que a atual. Por isso a extração proposta
no passo 2 do relatório foi descartada com esse motivo.

## Evidência de execução

| Verificação | Resultado |
|---|---|
| Ruff + compileall dos arquivos alterados | limpos |
| `test_arquitetura_camadas.py` + `test_cob_assinatura_cripto.py` + `test_lote16_v25_residual.py` | **23 passed / 0 failed / 0 errors / 0 skipped**, 36,79 s |
| Controle negativo real: `modelos/_audit_violation_probe.py` com `from servicos import ponto_service` | `test_camadas` **FALHOU** com `[('modelos/_audit_violation_probe.py', 'servicos')]`; probe removido em seguida |
| Controle negativo do detector em árvore sintética | import no topo e import adiado marcados; permitidos ignorados |

Dívida remanescente é de imports adiados para evitar ciclo de importação, mais
`nucleo/auth.py:19` (constantes de permissão). Nenhuma foi declarada corrigida.
