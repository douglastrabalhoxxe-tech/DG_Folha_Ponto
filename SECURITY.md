# Security Policy

## Escopo

Este repositório contém o código-fonte do DG Folha Ponto (Flask + SQLite).
Dados operacionais, segredos, backups e chaves **não** fazem parte do sistema
no GitHub.

## Como reportar

Abra uma Issue privada no repositório ou contate o responsável. Vulnerabilidades
e flautas são tratadas como P1: revertidas, documentadas e registradas no
`CHANGELOG.md`.

## Política de segredos

Nenhum segredo (`.env`, `config.ini`, `runtime/keys/`, tokens) entra no Git.
O `.gitignore` é parte da política; qualquer commit que viole isso é revertido
e registrado como incidente em `docs/`.
