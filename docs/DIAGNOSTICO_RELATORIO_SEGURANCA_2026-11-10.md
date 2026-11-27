# Diagnóstico e correções — docs/RELATORIO_SEGURANCA_INTERNET_2026-11-10.md

Data: 10/11/2026
Método: inspeção do código atual por nome de função (as linhas do relatório
podem ter se deslocado).
Regra aplicada: **uma tarefa do backlog por vez**; nenhuma implantação, nenhum
reinício de serviço, nenhuma alteração de dado real, ACL ou infraestrutura.

> `docs/CENTRAL_CONFORMIDADE_E_DESENVOLVIMENTO.md` (seção "Backlog persistente
> de segurança") **não existe neste checkout**. O relatório de origem de
> 30/10/2026 foi localizado em
> `runtime/change-backups/tec01_2026-10-30/AUDITORIA_SISTEMA_2026-10-30_v1.md`.
> Os itens SEC-0xx listados ali continuam históricos e não foram alterados.

## Quadro final

| ID | Prioridade | Estado | Correção | Testes |
|---|---|---|---|---|
| R-01 | alta | **Corrigido** | `docs/CORRECAO_R01_ANEXO_JUSTIFICATIVA.md` | 7/7 PASS |
| R-02 | média a alta | **Corrigido** | `docs/CORRECOES_R02_R03_SESSAO_E_PROXY.md` | 7/7 PASS |
| R-03 | média | **Corrigido** | `docs/CORRECOES_R02_R03_SESSAO_E_PROXY.md` | 6/6 PASS |
| R-04 | média | **Corrigido** | `docs/CORRECAO_R04_LIMITE_PAREAMENTO.md` | 9/9 PASS |
| R-05 | média | **Corrigido** | `docs/CORRECOES_R05_R06_ANEXOS_E_LOGOUT.md` | 9/9 PASS |
| R-06 | baixa a média | **Corrigido** | `docs/CORRECOES_R05_R06_ANEXOS_E_LOGOUT.md` | 5/5 PASS |

**Suíte completa após as seis correções: 231/231 testes passando.**

## Arquivos criados

- `nucleo/documentos_vinculo.py` — vínculo servidor → anexo → justificativa →
  funcionário (R-01).
- `nucleo/limite_pareamento.py` — limite compartilhado, com expiração e
  limite de tamanho (R-04).
- `nucleo/anexos_seguranca.py` — nome único e validação de formato real
  (R-05).
- Migração `020_justificativa_anexos` (`nucleo/migrations.py`).
- `tests/test_r01_anexo_justificativa.py`, `tests/test_r02_sessao_login.py`,
  `tests/test_r03_cf_visitor.py`, `tests/test_r04_limite_pareamento.py`,
  `tests/test_r05_anexos_formatos.py`, `tests/test_r06_logout_csrf.py`.

## Arquivos alterados

- `rotas/analytics_rotas.py` — R-01 (caminho de anexo controlado pelo
  servidor; download conferido sobre o anexo real), R-05 (nome único e
  validação de formato).
- `rotas/api_v1_portal_rotas.py` — R-01 (download do Portal conferido sobre o
  arquivo real).
- `rotas/funcionarios_rotas.py` — R-01 (tolera o retorno em lista do serviço
  de justificativas), R-02 (login do Portal falha de forma segura), R-05
  (nome único e validação de formato).
- `rotas/auth_rotas.py` — R-02 (sessão criada antes de autenticar o cookie),
  R-06 (revogação por cookie exige CSRF).
- `nucleo/auth.py` — R-02 (cookie sem `sid` é recusado).
- `nucleo/security_headers.py` — R-03 (`CF-Visitor` só é consumido com origem
  validada).
- `app.py` — R-03 (`CF-Visitor` aciona a verificação de origem do proxy).
- `servicos/analytics_service.py` — R-01 (registra o vínculo do anexo).
- `servicos/tablet_piloto_service.py` — R-04 (delega ao limite compartilhado).
- `nucleo/database.py`, `nucleo/migrations.py` — robustez de lock do SQLite
  (parada dos serviços em background e retry de migração), sem alteração de
  comportamento do produto.

## Recomendações de borda (fora do código da aplicação)

Permanecem abertas e **não foram executadas**, por dependerem de infraestrutura
e de autorização operacional:

1. Verificar publicação, firewall e rotas realmente expostas.
2. Confirmar o endereço visto pela aplicação e o funcionamento dos limites de
   login (inclusive contra ataques distribuídos).
3. Avaliar MFA para contas administrativas.
4. Definir homologação isolada com dependências próprias.
5. Pentest externo autorizado e limitado, em janela combinada.

## Etapas operacionais pendentes (separadas por definição)

- Implantação da migração `020_justificativa_anexos` — ocorre no próximo
  boot da aplicação.
- Reinício do serviço para carregar as correções.
- Nenhuma mudança de ACL, firewall, Cloudflare ou rotação de segredos foi feita.
