---
name: code-review
description: Revisa mudanças DG Folha Ponto sem Git, comparando cópias locais e hashes para regressões, segurança, testes e consistência.
---
# Revisão sem Git
## Objetivo
Revisão independente e rastreável dos arquivos explicitamente reservados.
## Quando utilizar
Antes de integrar testes ou correções e antes da validação global.
## Procedimento
Leia escopo, baseline, cópia de código e hash. Compare mudanças cirúrgicas e
invariantes. Examine permissões, transações, fixtures, caches e assertions.
Registre achados com arquivo/linha, impacto, reprodução e grau de confiança.
## Segurança
Sem Git/GitHub/worktrees, leitura de segredos ou mudanças em arquivos de outro
autor. Não reformatar o sistema inteiro para limpar dívida Ruff histórica.
## Critérios de aceite
Nenhum conflito de proprietário; comportamento preservado; riscos documentados.
## Validações obrigatórias
Evidências dos testes afetados/combinados, Ruff e compilação; solicitar global
apenas ao coordenador. Ausência de achado não equivale a garantia de segurança.
