# Redis como cache do Folha Ponto — configuração local (2026-11-19)

## Objetivo
Ativa o Redis como camada de cache do DG Folha Ponto na instância local do usuário,
substituindo o fallback in-memory (256 entradas) por um cache compartilhado entre
threads Waitress.

## O que mudou
- `.env`: `FOLHA_PONTO_DISABLE_REDIS=0` (antes `1`) e
  `REDIS_URL=redis://127.0.0.1:6380/0` (Redis do sistema, ligado ao endereço
  loopback apenas — sem expor autenticação).
- `requirements.txt` já lista `redis==5.0.1` (sem mudança).
- Serviço `redis-server` em `127.0.0.1:6380` — já instalado no sistema,
  capacidade simples; nenhuma configuração do Redis foi alterada.

## Verificação
- `import servicos.cache_service; CacheManager()` resolve
  `redis://127.0.0.1:6380/0`, `connected=True`, set/get/delete OK.
- Boot do app loga `Redis conectado em redis://127.0.0.1:6380/0`.
- `/health` → 200.

## Riscos / ressalvas
- Redis local sem senha (bind 127.0.0.1 apenas) — aceitável para uma instância
  pessoal; em produção exposta, definir senha e `REDIS_URL=redis://:senha@...`.
- Valor em `.env` (segredo ou não) **não** está no repositório — `.env` é
  ignorado pelo git (`.gitignore`).
- Service worker e Web Push não são afetados por este recurso.
