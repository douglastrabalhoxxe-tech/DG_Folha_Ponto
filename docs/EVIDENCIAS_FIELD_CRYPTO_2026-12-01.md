# Revisão de `nucleo/field_crypto.py` — 2026-12-01

## Escopo e separação de evidências

- **Inspecionado:** implementação completa de `field_crypto.py`, modelos que gravam
  funcionários/empresa/vales e os consumidores diretos de `decrypt_text` /
  `decrypt_decimal`.
- **Testado:** propriedades reais de roundtrip, aleatoriedade do ciphertext,
  adulteração, chave errada e ausência de fallback para plaintext, usando somente
  strings e chaves sintéticas.
- **Não implementado neste sublote:** migração para um envelope com AAD. Ativá-la
  apenas nas escritas dos modelos quebraria os muitos consumidores legados que
  hoje chamam `decrypt_text(valor)` sem tabela/coluna/registro. Esse gap permanece
  aberto e não é apresentado como corrigido.
- **Não acessado:** banco operacional, backups, chaves ou dados pessoais reais.

## Matriz do checklist 6.7

| Ponto | Evidência inspecionada | Resultado |
|---|---|---|
| Modo | `cryptography.fernet.Fernet`: AES-CBC com HMAC-SHA256, *encrypt-then-MAC* sobre a estrutura Fernet. Não é ECB nem CBC sem MAC. | **Atende ao formato legado** |
| Nonce/IV | Fernet gera IV aleatório de 128 bits por cifragem; dois `encrypt_text` da mesma entrada produzem tokens diferentes. O requisito de 96 bits do relatório se aplica a GCM; CBC usa IV de bloco de 128 bits. | **Atende ao formato legado** |
| Vinculação (AAD) | `encrypt_text(value)` não recebe tabela, coluna nem id. O token pode ser apresentado a outro contexto sem que a criptografia, isoladamente, o diferencie. | **GAP ABERTO** |
| Chaves | Há `FOLHA_PONTO_FIELD_KEY` dedicada e não há fallback para `SECRET`/`BACKUP_KEY`. Porém a chave atual é reduzida por SHA-256, sem HKDF por finalidade; na ausência de `FOLHA_PONTO_HMAC_KEY`, o HMAC deriva do mesmo material de campo. | **PARCIAL / gap de separação** |
| Formato | Existe prefixo `enc:v1:`, mas não há identificador de chave (`kid`) nem keyring de versões anteriores. | **PARCIAL / rotação não suportada pelo envelope** |
| Falhas | `InvalidToken` vira `RuntimeError`; ciphertext adulterado ou lido com outra chave não retorna o valor original nem plaintext. | **Atende** |
| Comparações | Não há verificação manual de MAC com `==`; a autenticação é delegada ao Fernet. Blind indexes são valores de consulta, não comparação de autenticação de ciphertext. | **Atende no escopo** |
| Compatibilidade | Texto legado não cifrado continua sendo lido como texto; isso é compatibilidade de dados legados, não fallback após falha de autenticação de um token `enc:v1:`. | **Documentado** |

## Impacto e limite do achado

A falta de AAD permite que um ciphertext válido seja copiado entre campos/linhas
sem que a verificação Fernet detecte a mudança de contexto. A exploração pressupõe
capacidade de alterar valores no banco; esta revisão **não** demonstrou um caminho
HTTP para escrita arbitrária nem uma quebra de confidencialidade. Ainda assim, a
vinculação ao contexto é defesa de integridade necessária e fica como pendência.

## Plano obrigatório para o envelope v2 (não implementado)

1. Introduzir envelope versionado com `kid`, AES-256-GCM, nonce aleatório de 96 bits
   e AAD canônico contendo finalidade + tabela + coluna + id do registro.
2. Derivar subchaves por finalidade com HKDF; manter leitura estrita de `enc:v1:` e
   nunca reinterpretar um token que falhou como plaintext.
3. Inventariar e adaptar os consumidores diretos de `decrypt_text`/`decrypt_decimal`
   antes de habilitar v2 nas escritas. Não basta alterar apenas os três modelos de
   gravação: há leituras em rotas, analytics, portal e serviços sem contexto.
4. Suportar rotação com chaves anteriores explícitas e testar leitura após troca da
   chave ativa.
5. Testes obrigatórios: roundtrip, nonces distintos, cada adulteração rejeitada,
   troca de tabela/coluna/registro rejeitada, chave errada rejeitada, chave anterior
   aceita após rotação e migração transacional sem plaintext persistido.

## Evidência de execução

Arquivo novo: `tests/test_field_crypto_security_properties.py` (5 casos).

Combinado executado com `test_field_crypto_cobertura.py`,
`test_auditoria_10_unidades_20261126.py` e o arco de `field_crypto` do lote 20:
**39 passed / 0 failed / 0 errors / 0 skipped, em 8,83 s**. Ruff e compileall do
arquivo novo aprovados. Nenhum percentual de cobertura global é alegado por esta
revisão localizada.
