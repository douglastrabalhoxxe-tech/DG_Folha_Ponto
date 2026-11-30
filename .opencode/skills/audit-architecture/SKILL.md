---
name: audit-architecture
description: Mapeia estrutura, camadas, dependências, acoplamento e manutenibilidade do DG Folha Ponto; use na fase de mapeamento e arquitetura.
---

# Auditoria de Arquitetura — DG Folha Ponto

## Objetivo
Produzir um mapa fiel do sistema e diagnosticar acoplamento, duplicação e pontos
de falha estrutural, sem refatorar durante a auditoria.

## Escopo
- `app.py` (factory, middlewares, workers, rotas registradas).
- `nucleo/` (infra: auth, DB, migrações, cripto, integridade).
- `modelos/` (persistência), `servicos/` (domínio), `rotas/` (HTTP).
- `templates/`, `static/`, `scripts/`, `android/`, `tests/`, `docs/`.
- `config/`, `deploy/`, `.github/` (apenas nomes e finalidade).

## Procedimento
1. Gere a árvore de diretórios e conte arquivos/linhas por camada (exclua
   `.venv`, `dados`, `build`, `dist`, caches e artefatos).
2. Identifique pontos de entrada: `app.py`, `create_app`, `run`, workers,
   CLI/scripts, service worker e app Android.
3. Monte o grafo de imports com `ast`/grep; detecte ciclos, dependências
   invertidas (modelo → rota), imports pesados no boot e módulos órfãos.
4. Mapeie responsabilidades por módulo e duplicações (ex.: validação de payload,
   conexão SQLite, autorização, formatação de datas).
5. Avalie camadas: rota não deve conter regra de negócio; serviço não deve
   depender de Flask; modelo não deve importar rota.
6. Identifique estado global mutável, singletons, caches e locks que dificultam
   testes e escalabilidade.
7. Avalie tratamento de falhas, configuração, segredos e observabilidade.
8. Registre pontos de falha única, acoplamento temporal e custo de mudança.

## Entregáveis
- `AUDITORIA/01_MAPEAMENTO.md` — tecnologias, árvore, módulos, dependências,
  APIs, bancos, fluxos, arquivos críticos.
- `AUDITORIA/10_AUDITORIA_ARQUITETURA.md` — diagnóstico, problemas estruturais,
  propostas e plano de evolução.

## Restrições
- Não mover/renomear arquivos nem alterar imports nesta fase.
- Não executar refatoração sem aprovação do relatório.
- Não usar dados operacionais para inferir arquitetura.
