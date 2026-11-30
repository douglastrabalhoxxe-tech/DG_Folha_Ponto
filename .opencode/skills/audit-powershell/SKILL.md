---
name: audit-powershell
description: Audita scripts PowerShell/Windows do DG Folha Ponto (serviço, instalação, backup, portas, permissões) de forma estática; use na fase Java/PowerShell.
---

# Auditoria PowerShell — DG Folha Ponto

## Objetivo
Revisar scripts de operação Windows quanto a segurança, confiabilidade,
idempotência e manipulação de arquivos/serviços, sem executá-los.

## Escopo
- `scripts/windows/**` (~25 `.ps1`), incluindo wrapper do serviço, configuração
  de servidor, reinício administrativo e rotinas de backup.
- `deploy/`, `.github/` e documentação operacional relacionada.

## Procedimento
1. Inventarie scripts, finalidade, parâmetros, dependências e ordem de execução.
2. Verifique tratamento de erro: `$ErrorActionPreference`, `try/catch/finally`,
   `-ErrorAction`, códigos de saída e rollback.
3. Verifique segurança: credenciais/segredos hardcoded, senhas em argumentos,
   `Invoke-Expression`, download sem hash, execução remota e permissões amplas.
4. Verifique operações destrutivas: `Remove-Item -Recurse`, `Stop-Service`,
   `Set-Service`, `sc.exe`, `netsh`, `New-Item -Force`, sobrescrita de config.
5. Verifique caminhos fixos, variáveis de ambiente, portas, quoting e espaços.
6. Verifique idempotência: reexecução segura, duplicação de serviço/regra e
   estado parcial.
7. Verifique logging, UAC/elevação, execution policy e recuperação de falha.
8. Confirme portas/config contra o código Python sem abrir `config.ini`/`.env`.

## Ferramentas
`pwsh` e PSScriptAnalyzer ausentes. Fazer revisão estática e registrar a
limitação; não executar scripts que afetem serviço, rede ou dados.

## Entregáveis
`AUDITORIA/06_AUDITORIA_JAVA_POWERSHELL.md`, seção PowerShell, com riscos,
falhas e recomendações priorizadas.

## Restrições
- Não executar scripts de instalação, serviço, firewall, backup ou deploy.
- Não ler/imprimir credenciais, `.env` ou `config.ini`.
- Não alterar scripts nesta fase.
