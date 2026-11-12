---
name: sqlite-integrity
description: Verifica transações, migrações, concorrência e integridade SQLite do DG Folha Ponto; use para ponto, outbox, rollback e cópias sintéticas.
---
# SQLite e integridade
## Objetivo
Demonstrar atomicidade entre registro, auditoria e outbox sem acessar a operação.
## Quando utilizar
Em mudanças de modelo, migração, conexões, sincronização ou restauração sintética.
## Procedimento
Confirme caminho temporário; helper de DB → init_db → app TESTING. Verifique
versão obsoleta, integridade adulterada, commit/rollback e propriedade da conexão.
Migrações devem ser idempotentes. Snapshots de teste usam SQLite backup(), não
cópia isolada do arquivo principal ignorando WAL; banco de trabalho por teste.
## Segurança
Jamais usar DB ou backup operacional. Sem migração, limpeza ou restore em dados
reais. Identifique conexões/threads antes de atribuir locks a flakiness.
## Critérios de aceite
Falha não deixa registro parcial nem eventos extras; isolamento comprovado.
## Validações obrigatórias
Testes de rollback/versão/escopo, recorte combinado, Ruff e compileall. Não reduzir
scrypt, assinaturas, WAL ou durabilidade para ganhar velocidade.
