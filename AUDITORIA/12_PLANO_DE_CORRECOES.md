# 12 — Plano de Correções

> **Status:** **AGUARDANDO APROVAÇÃO EXPLÍCITA DO USUÁRIO.**
> **Nenhuma correção foi executada nesta auditoria.**
> **Skills:** `audit-python`, `audit-sqlite`, `audit-security`, `folha-ponto-testing`,
> `code-review`, `audit-reporting`.
> **Modelo principal (matriz, para a fase 12):** `nvidia/poolside/laguna-xs-2.1`.

## 0. Regras de execução (do plano e do AGENTS.md)

- Correções **uma tarefa por vez**, iniciando pelas críticas.
- Cópia de segurança **somente de código/configuração, sem segredos**, em
  `.opencode/safety/<rodada>/`, com SHA-256 de origem e cópia.
- **Um editor por arquivo**; módulos compartilhados reservados ao coordenador.
- Nenhum teste removido, ignorado ou afrouxado para passar.
- **Não alterar regras de ponto** para obter cobertura.
- Dados sintéticos apenas; nenhum dado real, foto pessoal, credencial ou serviço
  operacional.
- Commit + PR a cada lote (regra de ouro 2026-11-27).

## 1. Preparação (a fazer antes de qualquer edição)

- [ ] Branch de trabalho dedicada a partir de `main` atualizada
- [ ] `git status --short` limpo (nada acumulado)
- [ ] Baseline de testes registrada (rodar a suíte e arquivar JUnit/cobertura)
- [ ] Reserva de arquivos por proprietário em `.opencode/ownership.json`
- [ ] `.opencode/safety/<rodada>/` criado, com hashes

## 2. Matriz de prioridade

| ID | Correção | Gravidade | Depende de | Risco | Esforço | Critério de aceite |
|---|---|---|---|---|---|---|
| **T-01** | Converter `!= 500` em código esperado + asserção de efeito (144 pontos, 25 arquivos) | ALTA | baseline de testes | médio (muitos arquivos) | alto | cada teste declara o código esperado do cenário; verde sem afrouxamento |
| **T-02** | Substituir 21 tautologias `in (True, False)` por valor com sessão real | MÉDIA | — | baixo | baixo | teste falha quando o guard nega e passa quando permite |
| **T-03** | `_chamar()` contabiliza exceções; afirmar ausência de `AssertionError`/`NameError`/`TypeError` | MÉDIA | — | baixo | baixo | varredura passa apenas com erros de negócio |
| **T-04** | `sid_real()` exige sid não-vazio em contexto protegido | MÉDIA | T-02 | baixo | baixo | `assert sid` antes de usar; fallback só documentado |
| **J-01/S-08** | `MIXED_CONTENT_COMPATIBILITY_MODE` + `networkSecurityConfig` no kiosque | ALTA | Fase 6 | médio | médio | HTTPS sem mixed content; modo local restrito à faixa documentada |
| **S-01** | Restringir `/apidocs` (autorização) ou aplicar nonce | MÉDIA | — | baixo | médio | `/apidocs` exige permissão **ou** CSP sem `unsafe-inline` |
| **P-05/S-06** | Unificar leitura de `last_seen_at` (naive/aware) | MÉDIA | — | baixo | baixo | sem `TypeError`; sem falso 503 em sessão válida |
| **A-04** | Unificar `get_conn`/`get_db` em uma API canônica | MÉDIA | — | médio | médio | uma API; testes de ciclo de vida das duas |
| **A-02** | Remover inversão `assinatura_model → ponto_service` | MÉDIA | A-04 | médio | médio | `modelos/` não importa `servicos` (grep = 0) |
| **DB-01** | Migração com `CHECK` em valores numéricos | MÉDIA | — | baixo | baixo | valor negativo recusado pelo banco |
| **T-06** | Relógio virtual nos `sleep` reais | BAIXA | — | baixo | médio | suíte mais rápida sem perder cenário |
| **P-07/S-07** | Redação fail-closed de params de slow-query | MÉDIA | — | baixo | baixo | param sem chave inferida é redigido |
| **DB-06/S-09** | Chave de backup: exigir Fernet válida ou KDF com salt | MÉDIA | — | médio | baixo | chave fraca recusada com aviso |
| **UX-01/02/03** | `label`/`aria-label` nos ~25 campos e labels sem `for` | MÉDIA | — | baixo | baixo | Lighthouse/axe sem violação 1.3.1/3.3.2 |
| **A-05/JS-01** | `escHtml` único em `static/js/escape.js` | MÉDIA | — | médio | médio | grep de declarações locais = 0; render preservado |
| **PE-02** | `SCAN`+`UNLINK` em lugar de `KEYS` | ALTA (latente) | — | baixo | baixo | invalidação sem bloqueio do Redis |
| **P-01** | Expor tolerância aplicada no cálculo do mensalista | MÉDIA | — | baixo | baixo | resultado informa abatimento; cálculo inalterado |
| **J-02** | `allowBackup="false"` no TWA do portal | MÉDIA | — | baixo | baixo | manifesto negado |
| **P-05(PS)** | Verificar SHA-256 dos downloads nos scripts PowerShell | MÉDIA | — | baixo | baixo | hash divergente aborta |
| **A-06/PE-05** | Unificar `tablet_ponto__context1.js` | MÉDIA | — | médio | médio | um arquivo versionado; template ajustado |
| **A-08/PE-01** | Extrair `create_app` em funções de registro | MÉDIA | — | médio | alto | comportamento preservado; testes verdes |
| **A-09/J-05** | Extrair classes do `LauncherActivity.java` | MÉDIA | — | médio | alto | compila; comportamento preservado |
| **DB-02** | FK em `ponto_marcacao_origens` | BAIXA | — | médio | médio | órfãos denominados |
| **A-07** | Mover DDL bootstrap para migração 001 | BAIXA | — | médio | alto | schema criado só por migração |
| **P-02** | Unificar resumo do dia (ponto_service) | BAIXA | — | baixo | médio | cálculo único, sem divergência |
| **P-08/P-09** | Ruff `--fix` em `tests/` (I001/F823/E731) | BAIXA | — | baixo | baixo | Ruff sem diagnósticos novos em `tests/` |
| **A-03** | Remover `from flask import Flask` de `security_monitor` | BAIXA | — | baixo | baixo | type hint via `TYPE_CHECKING` |

## 3. Ordem de execução recomendada

1. **Lote A — testes (fundamento):** T-01, T-02, T-03, T-04, P-08/P-09.
   *Primeiro porque é a rede que valida todo o resto.*
2. **Lote B — segurança de deploy:** J-01/S-08, S-01, P-05(PS), J-02, DB-06/S-09.
3. **Lote C — integridade de sessão/dados:** P-05/S-06, DB-01, DB-02.
4. **Lote D — arquitetura:** A-04, A-02, A-03, P-07/S-07.
5. **Lote E — frontend/UX:** UX-01/02/03, A-05/JS-01, A-06/PE-05, P-01, P-02.
6. **Lote F — desempenho e escalabilidade:** PE-02, T-06, PE-06.
7. **Lote G — manutenibilidade pesada:** A-08/PE-01, A-09/J-05, A-07.

## 4. Validação por lote

- [ ] Teste de regressão específico da correção (vermelho antes, verde depois)
- [ ] Ruff e `compileall` do arquivo alterado
- [ ] Recorte combinado dos testes afetados (diretório/cache/`COVERAGE_FILE` exclusivos)
- [ ] Revisão independente por hash (`code-review`)
- [ ] Commit + push + PR

## 5. Validação final (somente coordenador)

- [ ] Suíte global **única**, após integração de todos os lotes
- [ ] JUnit + cobertura de linhas **e** branches arquivados
- [ ] Comparativo antes/depois com métricas reais
- [ ] Nenhum teste removido/ignorado/afrouxado
- [ ] `git status` limpo; PR aberto

## 6. Riscos e rollback

| Risco | Mitigação |
|---|---|
| T-01 expõe muitos testes vermelhos de uma vez | tratar por arquivo/diretório; cada conversão é um commit |
| A-04 (unificar conexão) quebra caminhos que dependem do contrato de `get_db` | alias deprecated + testes dos dois contratos antes de remover |
| A-05 (escHtml único) muda render com escapamento divergente | regressão de render em todas as páginas com `<`, `&`, `"`, `'` |
| A-06 (unificar JS do quiosque) ativa comportamento da cópia errada | inspecionar `templates/tablet_ponto.html` **antes**; diff das duas cópias |
| DB-01 (CHECK) recusa dado legado inválido | migração com limpeza/validação prévia e teste em cópia sintética |
| J-01 (mixed content) quebra modo local do quiosque | `networkSecurityConfig` com exceção documentada para a faixa local |

**Rollback:** cada lote é um commit/PR independente; reverter pelo PR, não por
`git reset --hard` (proibido).

## 7. Fora de escopo (não corrigir)

- Déficit Ruff histórico em código de aplicação (documentar; não reformatar em massa).
- Mudanças de regra de negócio de ponto.
- Refatorações que não enderecem um achado deste relatório.
- Deploy, serviços operacionais, dados reais, fotos pessoais, credenciais.