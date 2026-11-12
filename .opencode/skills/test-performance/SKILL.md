---
name: test-performance
description: Mede gargalos pytest, fixtures, create_app, migrações, sessões e SSE do DG Folha Ponto; use antes de otimizar testes lentos.
---
# Desempenho dos testes
## Objetivo
Reduzir trabalho redundante sem remover controles ou compartilhar estado inseguro.
## Quando utilizar
Em regressão de tempo, lock, ordem de execução ou setup repetitivo.
## Procedimento
Use `--durations=30`, JUnit e profiler em recorte. Separe setup/call/teardown;
conte app/DB/migrações/sessões. Compare antes/depois com mesma instrumentação.
Relógios virtuais são locais ao módulo e percorrem todo o tempo lógico exigido.
## Segurança
Não desabilitar guards, integridade ou asserts. Fixture compartilhada exige cópia
de trabalho por teste e regressão de isolamento. Sem medir em serviços reais.
## Critérios de aceite
Ganho medido e mesmas chamadas relevantes; isolado e combinado aprovados.
## Validações obrigatórias
Ruff/compileall e regressões. Monitorar progresso real pelo log verbose, não só PID;
se estagnar, investigar CPU/I/O/threads, sem loops de espera apresentados como trabalho.
