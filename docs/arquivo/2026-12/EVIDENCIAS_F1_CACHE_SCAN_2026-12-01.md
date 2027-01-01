# Evidência — Lote F1: invalidação Redis com SCAN + UNLINK (PE-02)

**Data:** 2026-12-01  
**Achado:** PE-02 (§10.1).  
**Escopo:** `servicos/cache_service.py` e contratos de cache com cliente
sintético. Nenhum Redis operacional foi acessado.

## 1. Implementado

A invalidação por padrão deixou `client.keys(pattern)` e passou a:

1. iterar `client.scan_iter(match=pattern, count=500)`;
2. acumular no máximo 500 chaves por lote;
3. remover com `UNLINK`;
4. usar `DELETE` apenas quando o servidor/cliente antigo não oferece `UNLINK`.

Os contratos anteriores foram preservados:

- retorno inteiro com o total removido;
- `TypeError` para resposta inválida de busca ou exclusão;
- fallback para cache local em `redis.RedisError`;
- métricas `invalidate_operations` e `last_success_at` apenas quando há remoção;
- nenhuma chave fora do padrão é apagada.

## 2. Evidência com 1.200 chaves

Dois testes novos em `tests/test_f1_cache_scan_20261201.py` usam um Redis falso
com 1.200 chaves `analytics:t1:*` e uma chave externa `outro:x`.

| Cenário | Resultado |
|---|---|
| Servidor com UNLINK | **1.200 removidas**, lotes **500 + 500 + 200** |
| Servidor sem UNLINK | **1.200 removidas** por DELETE, mesmos lotes |
| `KEYS` chamado | **nunca** |
| Chave externa preservada | `outro:x` permanece |
| `scan_iter` | `match="analytics:t1:*"`, `count=500` |

Os fakes das suítes existentes foram atualizados para o novo protocolo sem
remover asserções de tipo, erro ou fallback.

## 3. Testes e controle negativo

- Família de cache (`test_f1_cache_scan`, `test_cache_service_cobertura`,
  `test_cob_cache_service`): **52 passed em 16,19 s**.
- Controle negativo real: substituído `scan_iter` por `keys` no helper →
  **2 failed**, com o serviço restaurado byte a byte.
- Ruff e compileall dos quatro arquivos Python: limpos.

Backups de código: `.opencode/safety/f1-cache-scan-20261201/`.

## 4. Limites

- `SCAN MATCH` continua percorrendo o keyspace, porém em fatias, sem a chamada
  bloqueante `KEYS`. O padrão com prefixo de tenant permanece necessário.
- A validação usa cliente sintético; não houve teste contra Redis operacional.
- Não houve suíte global nem acesso a dados/serviços reais.
