# Correção R-01 — Vínculo servidor → anexo → justificativa → funcionário

Data: 10/11/2026
Origem: `docs/RELATORIO_SEGURANCA_INTERNET_2026-11-10.md` (R-01)
Backlog de origem: `runtime/change-backups/tec01_2026-10-30/AUDITORIA_SISTEMA_2026-10-30_v1.md`
Status: **corrigido e testado** (195/195 testes da suíte completos passando).

> Observação: `docs/CENTRAL_CONFORMIDADE_E_DESENVOLVIMENTO.md` (seção "Backlog
> persistente de segurança") não existe neste checkout. O relatório de origem de
> 30/10/2026 foi localizado em `runtime/change-backups/tec01_2026-10-30/`. Os
> itens SEC-0xx ali listados continuam históricos e não foram alterados.

## Problema

`rotas/analytics_rotas.py` aceitava `anexo_path` no corpo JSON da criação e da
edição de justificativas. `servicos/analytics_service.py` persistia esse
caminho sem verificar a titularidade do arquivo, e o download conferia apenas o
funcionário da justificativa — não o anexo real. Um usuário autenticado com
acesso ao Analytics podia vincular e baixar documento de terceiro.

## Correção

1. **`nucleo/documentos_vinculo.py` (novo)** — módulo de vínculo controlado pelo
   servidor:
   - `registrar_vinculo()` grava (justificativa_id, funcionario_id, caminho);
   - `vinculo_registrado()` confere o vínculo;
   - `anexo_pertenece_ao_funcionario()` autoriza a leitura pelo vínculo
     registrado; para registros legados sem vínculo, aceita somente quando a
     propriedade ainda é demonstrável (pasta exclusiva do Portal
     `<slug>_<id>` ou pasta de documento do Analytics sem colisão de nome).
2. **Migração `020_justificativa_anexos`** (`nucleo/migrations.py`) — tabela
   `justificativa_anexos` com FK para `justificativas_ponto` e índices.
3. **`servicos/analytics_service.py`** — `criar_justificativa` e
   `atualizar_justificativa` registram/atualizam o vínculo junto com o
   caminho gravado.
4. **`rotas/analytics_rotas.py`**:
   - criação JSON: `anexo_path` do cliente é removido do payload;
   - edição: aceita upload multipart (caminho gerado pelo servidor) ou
     remoção; caminho arbitrário no JSON é descartado;
   - download: a autorização passa a ser conferida sobre o **anexo real**,
     não apenas sobre o funcionário da justificativa.
5. **`rotas/api_v1_portal_rotas.py`** — download do Portal aplica a mesma
   conferência sobre o arquivo real.
6. **`rotas/funcionarios_rotas.py`** — o chamador do Portal aceita o retorno
   em lista ou em dict (o `criar_justificativa` do Analytics devolve a lista do
   período), removendo um 500 no envio de justificativa pelo Portal.

## Testes sintéticos (`tests/test_r01_anexo_justificativa.py`)

| Teste | Resultado |
|---|---|
| Criação com upload registra o vínculo | PASS |
| JSON não consegue injetar caminho de anexo | PASS |
| Edição não consegue injetar caminho de anexo | PASS |
| Download do próprio anexo permitido | PASS |
| Download de anexo de outro funcionário bloqueado (403/404) | PASS |
| Vínculo do servidor autoriza a leitura | PASS |
| Portal envia e lê o próprio anexo (fluxo legítimo preservado) | PASS |

## Limitações e riscos de compatibilidade

- Registros legados criados pelo Analytics **antes** da correção podem ter o
  caminho gravado em pasta de documento compartilhada por nome. Nesses casos o
  download fica bloqueado até que o vínculo seja demonstrado; **nenhum
  documento é apagado** e a tabela original permanece intacta.
- O nome do arquivo continua sendo derivado do instante + nome original; a
  colisão de nomes (R-05) permanece aberta e é tratada em tarefa própria.
- Nenhuma implantação, reinício de serviço, alteração de ACL ou dado real foi
  realizada. A migração 020 será aplicada no próximo boot da aplicação.

## Próximo item do backlog

R-02 (login continua quando a sessão persistida não é criada) — ainda não
tratado nesta sessão.
