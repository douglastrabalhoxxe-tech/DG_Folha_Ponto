# FASE 12 — PREPARAÇÃO (evidências de backups e reservas) — 2026-12-03

> **Status:** Preparação concluída. Correções **AGUARDANDO APROVAÇÃO EXPLÍCITA DO USUÁRIO**.
> Nenhuma edição de aplicação/teste foi feita nesta fase ainda.

## 1. Branch e estado do repositório

| Item | Valor |
|---|---|
| Branch | `fase12/correcoes-auditoria-20261203` |
| Base | `main` (commit `0db0f40`, atualizado via `git pull`) |
| Working tree | Limpo (mudanças prévias commitadas em `temp/limpeza-worktree-20261203`) |
| Último commit da base | `0db0f40` seguranca: CSP de docs sem unsafe-inline, pip-audit/bandit no CI e bind padrao local-only |

## 2. Backups de safety (`.opencode/safety/fase12-correcoes-20261203/`)

Manifesto: `manifest_before.json` com SHA-256 de cada arquivo antes da edição.

| Lote | Arquivo | SHA-256 | Tamanho |
|---|---|---|---|
| A | `tests/test_cob_app_auth.py` | 8e1837364f674fb0eb3b2d0c945a26c0b4fc6513e6b6ba472e97ca3d4cd906b6 | — |
| A | `tests/test_cob_monitoring_auth.py` | d7b1ace9ed56134d94c2cb915e0b684f3c35a0022f791621084355c8569dcd81 | — |
| A | `tests/test_cob_ponto_notif_jobs.py` | 62565907c21cee03b20b073e13b2c833782ab949319dc9571343f375294ee585 | — |
| A | `tests/test_cob_push_timeline_cache.py` | 2ca761c8497fef7806045f9210ace817c5f79567f40aee3c3f7ed50b370b484f | — |
| A | `tests/test_cob_servicos_auxiliares.py` | 8b74813c9b97bb9f629877580247f76d7bfd85ff1e3a5ad38dad9458935fea0d | — |
| A | `tests/test_dominio.py` | 2b68453cd2031f3ec760aae932e4d45655b5610f5a4957ee63ae512b06669d | — |
| A | `tests/test_tablet_piloto_unitario.py` | eba0f88367b8a01a5ad299d0afd25651ee6adccc5c2ef849f8dcb698d4493fcb | — |
| A | `tests/_cob_helpers.py` | d4a550724f7f8641aa1ba2eab1340f2dfe79f90d457ab12a516fdd2b5f888125 | — |
| A | `tests/test_cob_bastao_modulos.py` | 7737ebaa2f30c31399ec9867cad288d48d7a11a3917001ceab938ee3897abbc7 | — |
| B | `nucleo/security_headers.py` | bdd912da70d148c7d4c79629d3b174d9859c81c877f1fef19ec25bcc0c70c7e0 | — |
| B | `nucleo/auth.py` | 3f6d6cfd5089375c6dfff47a0888d711360425a4eee17a7cd838c311379c9095 | — |
| C | `nucleo/database.py` | 65ee20ad161d96d3626b88b2c5da2fdb0edea549b76c6fa7e5ae934c5d522cb7 | — |
| C | `modelos/sessoes_model.py` | a06e063d6d0d5dd5e6fd7e5e9d8b1c2d2dcf5624f08d3bf6e421a72e3e0a6609 | — |
| C | `servicos/backup_service.py` | 1c9fa1a788ccec5d256be00dc8968073db7a27d4fbae8769c6691682d27fe5d1 | — |

## 3. Plano de execução (fase 12, `12_PLANO_DE_CORRECOES.md`)

### Lote A — Testes (fundamento, primeiro)
| ID | Correção | Gravidade | Esforço | Arquivos |
|---|---|---|---|---|
| T-01 | Converter `!= 500` em código esperado + asserção de efeito | ALTA | Alto (144 pontos, ~25 arquivos) | `tests/test_cob_*.py` |
| T-02 | Substituir tautologias `in (True, False)` por valor com sessão real | MÉDIA | Baixo | `tests/test_cob_app_auth.py`, `tests/test_cob_monitoring_auth.py`, `tests/test_cob_ponto_notif_jobs.py`, `tests/test_cob_push_timeline_cache.py`, `tests/test_cob_servicos_auxiliares.py`, `tests/test_dominio.py`, `tests/test_tablet_piloto_unitario.py` |
| T-03 | `_chamar()` registra exceções, afirma ausência de AssertionError/NameError/TypeError | MÉDIA | Baixo | `tests/test_cob_bastao_modulos.py` |
| T-04 | `sid_real()` exige sid não-vazio em contexto protegido | MÉDIA | Baixo | `tests/_cob_helpers.py` + chamadas |
| P-08/P-09 | Ruff `--fix` em `tests/` (I001/F823/E731) | BAIXA | Baixo | 4 arquivos de teste |

### Lote B — Segurança de deploy
| ID | Correção | Gravidade | Esforço | Arquivos |
|---|---|---|---|---|
| J-01/S-08 | `MIXED_CONTENT_COMPATIBILITY_MODE` + `networkSecurityConfig` no kiosque | ALTA | Médio | Android `LauncherActivity.java` + manifest |
| S-01 | Restringir `/apidocs` (autorização) ou aplicar nonce | MÉDIA | Médio | `nucleo/security_headers.py`, `app.py` |
| P-05(PS) | Verificar SHA-256 dos downloads nos scripts PowerShell | MÉDIA | Baixo | `scripts/windows/*.ps1` |
| J-02 | `allowBackup="false"` no TWA do portal | MÉDIA | Baixo | Android `AndroidManifest.xml` |
| DB-06/S-09 | Chave de backup: exigir Fernet válida ou KDF com salt | MÉDIA | Baixo | `servicos/backup_service.py` |

### Lote C — Integridade de sessão/dados
| ID | Correção | Gravidade | Esforço | Arquivos |
|---|---|---|---|---|
| P-05/S-06 | Unificar leitura de `last_seen_at` (naive/aware) | MÉDIA | Baixo | `nucleo/auth.py`, `modelos/sessoes_model.py` |
| DB-01 | Migração com `CHECK` em valores numéricos | MÉDIA | Baixo | `nucleo/database.py` + migração |
| DB-02 | FK em `ponto_marcacao_origens` | BAIXA | Médio | `nucleo/database.py` |

### Lote D — Arquitetura
| ID | Correção | Gravidade | Esforço | Arquivos |
|---|---|---|---|---|
| A-04 | Unificar `get_conn`/`get_db` em uma API canônica | MÉDIA | Médio | `nucleo/database.py`, `modelos/` |
| A-02 | Remover inversão `assinatura_model → ponto_service` | MÉDIA | Médio | `modelos/assinatura_model.py`, `servicos/ponto_service.py` |
| A-03 | Remover `from flask import Flask` de `security_monitor` | BAIXA | Baixo | `servicos/security_monitor.py` |
| P-07/S-07 | Redação fail-closed de params de slow-query | MÉDIA | Baixo | `nucleo/database.py` |

### Lote E — Frontend/UX
| ID | Correção | Gravidade | Esforço | Arquivos |
|---|---|---|---|---|
| UX-01/02/03 | `label`/`aria-label` nos ~25 campos | MÉDIA | Baixo | `templates/**` |
| A-05/JS-01 | `escHtml` único em `static/js/escape.js` | MÉDIA | Médio | `static/js/` |
| A-06/PE-05 | Unificar `tablet_ponto__context1.js` | MÉDIA | Médio | `static/js/pages/` |
| P-01 | Expor tolerância aplicada no cálculo do mensalista | MÉDIA | Baixo | `servicos/ponto_service.py` |
| P-02 | Unificar resumo do dia | BAIXA | Médio | `servicos/ponto_service.py` |

### Lote F — Desempenho e escalabilidade
| ID | Correção | Gravidade | Esforço | Arquivos |
|---|---|---|---|---|
| PE-02 | `SCAN`+`UNLINK` em lugar de `KEYS` | ALTA (latente) | Baixo | `servicos/cache_service.py` |
| T-06 | Relógio virtual nos `sleep` reais | BAIXA | Médio | `tests/test_lote14_residuais.py`, etc. |

### Lote G — Manutenibilidade pesada
| ID | Correção | Gravidade | Esforço | Arquivos |
|---|---|---|---|---|
| A-08/PE-01 | Extrair `create_app` em funções de registro | MÉDIA | Alto | `app.py` |
| A-09/J-05 | Extrair classes do `LauncherActivity.java` | MÉDIA | Alto | Android |
| A-07 | Mover DDL bootstrap para migração 001 | BAIXA | Alto | `nucleo/database.py`, `nucleo/migrations.py` |

## 4. Validação por lote (obrigatória)

- [ ] Teste de regressão específico da correção (vermelho antes, verde depois)
- [ ] Ruff e `compileall` do arquivo alterado
- [ ] Recorte combinado dos testes afetados (diretório/cache/`COVERAGE_FILE` exclusivos)
- [ ] Revisão independente por hash (`code-review`)
- [ ] Commit + push + PR

## 5. Validação final (somente coordenador, após todos os lotes)

- [ ] Suíte global **única**, após integração de todos os lotes
- [ ] JUnit + cobertura de linhas **e** branches arquivados
- [ ] Comparativo antes/depois com métricas reais
- [ ] Nenhum teste removido/ignorado/afrouxado
- [ ] `git status` limpo; PR aberto

## 6. Regras de execução (do plano e do AGENTS.md)

- Correções **uma tarefa por vez**, iniciando pelas críticas.
- Cópia de segurança **somente de código/configuração, sem segredos**, em `.opencode/safety/<rodada>/`, com SHA-256 de origem e cópia.
- **Um editor por arquivo**; módulos compartilhados reservados ao coordenador.
- Nenhum teste removido, ignorado ou afrouxado para passar.
- **Não alterar regras de ponto** para obter cobertura.
- Dados sintéticos apenas; nenhum dado real, foto pessoal, credencial ou serviço operacional.
- Commit + PR a cada lote (regra de ouro 2026-11-27).
- Sem deploy, serviços operacionais, dados reais, fotos pessoais, credenciais.

## 7. Riscos e rollback

| Risco | Mitigação |
|---|---|
| T-01 expõe muitos testes vermelhos de uma vez | tratar por arquivo/diretório; cada conversão é um commit |
| A-04 quebra caminhos que dependem do contrato de `get_db` | alias deprecated + testes dos dois contratos antes de remover |
| A-05 muda render com escapamento divergente | regressão de render em todas as páginas com `<`, `&`, `"`, `'` |
| A-06 ativa comportamento da cópia errada | inspecionar `templates/tablet_ponto.html` antes; diff das duas cópias |
| DB-01 recusa dado legado inválido | migração com limpeza/validação prévia e teste em cópia sintética |
| J-01 quebra modo local do quiosque | `networkSecurityConfig` com exceção documentada para a faixa local |

**Rollback:** cada lote é um commit/PR independente; reverter pelo PR, não por `git reset --hard` (proibido).

## 8. Fora de escopo (não corrigir)

- Déficit Ruff histórico em código de aplicação (documentar; não reformatar em massa).
- Mudanças de regra de negócio de ponto.
- Refatorações que não enderecem um achado deste relatório.
- Deploy, serviços operacionais, dados reais, fotos pessoais, credenciais.
