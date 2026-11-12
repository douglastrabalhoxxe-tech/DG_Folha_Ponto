---
name: handoff-documentation
description: Atualiza continuidade e evidências da auditoria DG Folha Ponto; use ao integrar um lote, registrar bloqueio ou encerrar uma sessão.
---
# Handoff verificável
## Objetivo
Permitir retomada exata sem repetir investigação nem inventar resultados.
## Quando utilizar
Após lote validado, falha global, limite de contexto ou bloqueio de ferramenta/modelo.
## Procedimento
Atualize plano, handoff e relatório com autores, arquivos, comandos, logs, JSON,
JUnit, tempos e próximos passos. Identifique processo por comando e início antes
de usar PID. Registre configuração de modelo e variante, e se foi só preparada.
## Segurança
Não incluir tokens, chaves, dados pessoais ou conteúdo de bases reais. Sem Git.
## Critérios de aceite
Implementado, inspecionado e testado separados; pendências reproduzíveis.
## Validações obrigatórias
Números conferidos com artefatos. Não declarar global verde por recortes, 100% sem
medição ou execução multiagente quando houve apenas configuração/preflight.
