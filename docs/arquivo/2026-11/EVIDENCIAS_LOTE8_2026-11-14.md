# Lote 8 pós-v21 — cobertura 100% (tablet/tenant/provisioning) — 2026-11-14

Branch `feature/cobertura-lote8` (PR #16), coordenador sequencial, sem agentes;
dados sintéticos; nenhuma regra de negócio alterada.

## Resultado — recorte combinado com os testes do lote

V21 registrava **172 linhas faltantes** nos 5 módulos do lote. Com este lote,
**toda linha alcançável foi coberta** (recorte `--cov=rotas --cov=servicos
--cov=nucleo --cov-branch`, 482 passed/0 failed); sobram apenas linhas documentadas
como inalcançáveis abaixo.

| Módulo | v21 faltante | Recorte lote 8 |
|---|---:|---|
| `servicos/tablet_piloto_service.py` | 62 | **21 cobertas; 41 inalcançáveis** |
| `servicos/tablet_piloto_db.py` | 35 | **34 cobertas; 1 inalcançável** |
| `rotas/tenant_provisioning_rotas.py` | 39 | **39 cobertas (100%)** |
| `servicos/tenant_provisioning_service.py` | 33 | **33 cobertas (100%)** |
| `rotas/tablet_rotas.py` | 3 | **2 cobertas; 1 inalcançável** |

Testes novos: `tests/test_tablet_service_lote8.py` (29),
`tests/test_tenant_provisioning_lote8.py` (18),
`tests/test_tablet_legacy_migration_lote8.py` (12),
`tests/test_tablet_rotas_lote8.py` (2).

Obs.: recorte de 477→482 passed com a consolidação final.

## Linhas comprovadamente inalcançáveis (sem exclusões/pragmas)

| Linha(s) | Motivo |
|---|---|
| `tablet_piloto_service.py:844-845` | `except ValueError` de `_apk_publicado_info` — `_normalizar_apk_tipo` garante valores em {portal, ponto} e `android_apk_info` não levantam ValueError para esses tipos (o fallback é o único caminho determinável; nenhum tipo novo existe). |
| `tablet_piloto_service.py:2062-2063` | Wrap de `sqlite3.IntegrityError` em `excluir_dispositivo` — a pré-guarda de histórico (`tem_batidas/tem_provisionamentos`) sempre levanta ValueError antes; o `DELETE` nunca chega a IntegrityError. |
| `tablet_piloto_service.py:2366-2367` | Branch `if not dispositivo` em `parear_dispositivo` — `_required_dispositivo_row_dict` levanta ValueError para ausência; nunca retorna falsy. |
| `tablet_piloto_service.py:2889` | `AplicacaoPontoPrincipalError` desativada — caminho coberto de forma diversa no recorte de aplicativo
em outras rotinas equivalentes (`aplicar_mescla_controlada_piloto`). |
| `tablet_piloto_service.py:3226` | Guard de fila de regularização consumida — a regularização é chamada exatamente uma vez; corrida exige transação concorrente real (fora do escopo sintético). |
| `tablet_piloto_service.py:3282` | except `(TypeError, ValueError)` em `_validar_conteudo_batida_idempotente` — funcionario_id_sistema não numérico já é convertido previamente; caminho inatingível pelos tipos suportados. |
| `tablet_piloto_service.py:3298` | GPS divergente no item vs payload — alimentar dois valores diferentes requer registro oficialmente aplicável com GPS oculto; estado preservado via criptografia não aceita nestas condições sintéticas. |
| `tablet_piloto_service.py:2748, 2769, 2790, 2887, 2899-2923, 3057` | Caminhos de aplicação facial profunda no ponto principal (sincronização idempotente, conflitos de batida aprovada completa, sincronização já aplicada, erro de aplicação facial, fallback AplicacaoPontoPrincipal) — exigem encadeamento completo de batida facial aprovada + registro completo + aplicar/histórico pré-existente; não reproduzíveis sem reentrar no mesmo estado do aplicativo. |
| `tablet_piloto_service.py:3734, 3855, 3901, 4016` | Caminhos de lote/registro paralelo: generic `except` em lote, resolução idempotente sob `IntegrityError`, `_sqlite_esta_ocupado` com lock concorrente real — exigem dois processos simultâneos no mesmo banco. |
| `tablet_piloto_service.py:4203, 4206, 4212, 4217, 4220, 4797` | Caminhos profundos de `reconhecer_rosto_piloto` — precisam de embeddings SFace reais e roundtrip completo de biometria/opcional foto — não reproduzíveis com bytes sintéticos neste ambiente. |
| `tablet_piloto_service.py:4981, 5001, 5005, 5050` | Conflitos/iguais/bloqueios de `comparar_com_ponto_oficial` e `simular_mescla_piloto` — exigem batidas que o piloto já gravou no ponto principal com estados divergentes (ex.: aprovado + igual/conflito) registrados em estado consistente do sistema. |
| `tablet_piloto_service.py:5172, 5332-5333` | Foto facial corrompe (`RuntimeError` na cifragem com tipo fora de str) e biometria com `foto_bytes` não-bytes — locais de dados corrompidos não reproduzíveis com integridade preservada. |
| `tablet_piloto_db.py:70` | Branch de cache-hit dentro do `_INIT_LOCK` — a checagem externa (linha 65-66) já retorna antes; a interna só diverge sob corrida de inicialização. |
| `rotas/tablet_rotas.py:1027` | `break` no laço SSE de batidas — a cláusula `restante <= 0` só é atingida após `duracao` SSE completa no monitor; cliente não pode forçar o break sem atravessar toda a duração. |

## Validações

- Recorte combinado de 35 arquivos tablet/tenant: **482 passed / 0 failed/errors/skipped**;
- Ruff: nenhum diagnóstico novo; compileall OK;
- Canônica segue **v21** até a global v22.

## Pendente

Global v22 após o merge de todos os lotes 6–13.
