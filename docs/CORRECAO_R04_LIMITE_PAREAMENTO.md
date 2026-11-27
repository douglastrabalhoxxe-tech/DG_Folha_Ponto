# Correção R-04 — Limite de pareamento compartilhado e com expiração

Data: 10/11/2026
Origem: `docs/RELATORIO_SEGURANCA_INTERNET_2026-11-10.md` (R-04)
Status: **corrigido e testado** (217/217 testes da suíte completa).

## Problema

`servicos/tablet_piloto_service.py` mantinha `_PAIRING_ATTEMPTS` como dicionário
por processo. Cada instância do servidor contava as falhas separadamente e uma
distribuição de requisições entre instâncias contornava a proteção. As chaves
também guardavam o identificador inteiro, sem limite de tamanho.

## Correção

**Novo módulo `nucleo/limite_pareamento.py`:**

- **Armazenamento compartilhado**: Redis (via `REDIS_URL`) com `INCR` +
  `EXPIRE` atômicos e TTL de 60 s. Quando o Redis não está configurado, o
  contador local é usado.
- **Degradação segura**: se o armazenamento compartilhado falhar, o contador
  local assume — o pareamento legítimo **não** é bloqueado por
  indisponibilidade do mecanismo de limite, e o limite não desaparece.
- **Expiração**: janela de 60 s aplic��vel tanto no Redis (TTL) quanto no
  contador local (filtragem por tempo).
- **Limite de tamanho**: identificador normalizado e truncado em
  `MAX_IDENTIFICADOR_LENGTH` (200) e digest SHA-256 de 32 caracteres nas
  chaves — o estado não cresce com identificadores arbitrariamente longos e
  o valor original não é exposto no armazenamento compartilhado.
- **Controles preservados**: por IP, por dispositivo e pelo par.

`servicos/tablet_piloto_service.py` passou a delegar
`_pairing_rate_check` / `_pairing_rate_failure` / `_pairing_rate_success` ao
novo módulo. A fila e as credenciais do Kiosque não dependem deste módulo.

## Testes sintéticos (`tests/test_r04_limite_pareamento.py`) — 9/9 PASS

| Teste | Resultado |
|---|---|
| Limite local bloqueia na sexta tentativa | PASS |
| Limite compartilhado entre instâncias (2ª instância não reinicia) | PASS |
| Controle por IP vale para outro dispositivo | PASS |
| Sucesso limpa o contador | PASS |
| Expiração da janela | PASS |
| Limite de tamanho do identificador | PASS |
| Identificadores distintos geram chaves distintas | PASS |
| Falha do armazenamento compartilhado não bloqueia o pareamento | PASS |
| Pareamento legítimo preservado | PASS |

## Limitações

- O compartilhamento real depende de `REDIS_URL` estar configurado no
  ambiente; sem ele o comportamento é o contador local (o que já existia).
  **Nenhuma configuração de Redis foi alterada.**
- O limite continua por IP/dispositivo/par; o controle proporcional na borda
  (Cloudflare) permanece como recomendação de borda do relatório, fora do
  código da aplicação.
