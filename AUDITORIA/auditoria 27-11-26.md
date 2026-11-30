AUDITORIA COMPLETA DO SISTEMA
Plano profissional de auditoria com IA, Skills, segurança, desempenho, arquitetura e UX/UI

Objetivo: realizar uma auditoria completa do sistema, identificar falhas, bugs, vulnerabilidades, gargalos e oportunidades de melhoria, utilizando modelos gratuitos do OpenCode e NVIDIA, juntamente com Skills especializadas.

1. INFORMAÇÕES DO PROJETO
Tecnologias identificadas
Tecnologia	Participação
Python	66,1%
JavaScript	16,7%
HTML	9%
CSS	5,5%
Java	1,4%
PowerShell	0,9%
SQL	Presente
Banco de dados	SQLite
Modelos selecionados
Modelo	Responsabilidade
Laguna XS 2.1	Auditoria principal e programação
Nemotron 3.5 Lightning 30B A3B	Segunda auditoria e validação
Step 5 Preview	Raciocínio e arquitetura
MiniMax M3.1 Flash	Revisão e correções
Nemotron 3.5 Super VL Free	Análise visual de interfaces
MiMo-V2.6-Flash Free	Revisão complementar

Importante: verificar a disponibilidade gratuita, os limites de utilização e a compatibilidade com ferramentas do OpenCode antes de iniciar.

2. SISTEMA OBRIGATÓRIO DE SKILLS

Modelo responsável pela gestão de Skills: Laguna XS 2.1

Modelo de validação: Step 5 Preview

Esta etapa é obrigatória e deve ser executada antes de iniciar as fases da auditoria.

O objetivo é garantir que os agentes tenham acesso às instruções especializadas necessárias para cada atividade.

2.1 Descoberta de Skills

Antes de executar qualquer fase:

Identificar todas as Skills já instaladas.
Examinar as Skills disponíveis globalmente.
Examinar as Skills instaladas no projeto.
Identificar Skills compatíveis com OpenCode.
Pesquisar Skills especializadas para cada tecnologia.
Verificar quais Skills podem melhorar a qualidade da auditoria.
Identificar Skills duplicadas ou incompatíveis.
Identificar Skills desatualizadas.

Não instalar uma Skill se já existir uma versão adequada e validada.

2.2 Onde procurar Skills

Verificar os diretórios:

Projeto:

text
.opencode/skills/


Instalação global:

text
~/.config/opencode/skills/


Também verificar os diretórios compatíveis:

text
.claude/skills/
.agents/skills/


O OpenCode pode descobrir Skills nesses locais, além de suas configurações próprias.

2.3 Pesquisa e instalação de Skills ausentes

Se uma Skill necessária não estiver instalada:

Pesquisar em repositórios confiáveis.
Priorizar fontes oficiais dos fornecedores e projetos.
Verificar o repositório de origem.
Examinar o arquivo SKILL.md.
Verificar instruções e dependências.
Identificar scripts executáveis.
Avaliar permissões necessárias.
Verificar riscos de segurança.
Instalar no diretório apropriado.
Configurar para utilização pelo OpenCode.
Reiniciar ou iniciar uma nova sessão, conforme necessário.
Confirmar que a Skill foi descoberta e pode ser carregada.

Não baixar ou executar Skills automaticamente sem inspecionar sua origem e seu conteúdo.

Nunca instalar Skills que solicitem:

Exposição de senhas.
Envio desnecessário de código privado.
Execução de comandos desconhecidos.
Alterações destrutivas.
Desativação de mecanismos de segurança.
Acesso desnecessário a arquivos pessoais.

Se uma Skill depender de scripts, examinar esses scripts antes de executá-los.

2.4 Se a Skill não existir

Caso não seja encontrada uma Skill adequada:

Pesquisar outras fontes confiáveis.
Procurar alternativas equivalentes.
Verificar se outra Skill já instalada atende à necessidade.
Se não existir alternativa, criar uma Skill especializada.
Escrever seu arquivo SKILL.md.
Definir nome e descrição.
Adicionar instruções específicas.
Configurar sua descoberta pelo OpenCode.
Testar o carregamento.
Registrar sua criação no inventário de Skills.

Não considerar uma Skill criada como validada antes de testar seu funcionamento.

2.5 Estrutura recomendada das Skills
text
.opencode/
│
└── skills/
    │
    ├── audit-python/
    │   └── SKILL.md
    │
    ├── audit-sqlite/
    │   └── SKILL.md
    │
    ├── audit-javascript/
    │   └── SKILL.md
    │
    ├── audit-frontend/
    │   └── SKILL.md
    │
    ├── audit-security/
    │   └── SKILL.md
    │
    ├── audit-performance/
    │   └── SKILL.md
    │
    ├── audit-architecture/
    │   └── SKILL.md
    │
    ├── audit-testing/
    │   └── SKILL.md
    │
    ├── audit-java/
    │   └── SKILL.md
    │
    ├── audit-powershell/
    │   └── SKILL.md
    │
    ├── audit-ux-ui/
    │   └── SKILL.md
    │
    ├── audit-code-review/
    │   └── SKILL.md
    │
    └── audit-reporting/
        └── SKILL.md


Essa é a estrutura desejada, não uma lista de Skills que necessariamente já existem. Antes de criar cada uma, verificar se há uma versão confiável disponível.

2.6 Formato das Skills

Cada Skill deverá utilizar o formato:

yaml
---
name: audit-python
description: Realiza auditorias de código Python, identificando bugs, problemas de segurança, arquitetura e desempenho.
---

# Instruções da Skill

Descrever o procedimento de auditoria, ferramentas,
critérios de avaliação, restrições e formato dos resultados.


Os nomes devem ser únicos e compatíveis com o padrão de identificação de Skills do OpenCode.

2.7 Configuração de permissões
Permitir descoberta e leitura das Skills necessárias.
Solicitar aprovação para instalação de novas Skills.
Solicitar aprovação para executar scripts desconhecidos.
Não permitir alterações destrutivas durante auditorias.
Não permitir acesso desnecessário a credenciais.
Não conceder permissões globais desnecessárias.
2.8 Validação obrigatória

Depois de instalar ou criar uma Skill:

Confirmar que o diretório está correto.
Confirmar que existe um SKILL.md válido.
Verificar o nome e a descrição.
Iniciar uma nova sessão quando necessário.
Confirmar que o OpenCode identifica a Skill.
Carregar a Skill utilizando o mecanismo nativo de Skills.
Verificar se as instruções foram efetivamente incorporadas ao contexto do agente.
Registrar o resultado.

Regra: nunca afirmar que uma Skill está sendo utilizada apenas porque seu arquivo existe no disco.

3. FASE 1 — MAPEAMENTO COMPLETO DO PROJETO

Modelo principal: Laguna XS 2.1
Modelo de validação: Nemotron 3.5 Lightning 30B A3B

Skills obrigatórias:

audit-architecture
audit-code-review

Skills adicionais: documentação técnica e análise de dependências.

Objetivos

Conhecer profundamente a estrutura e o funcionamento do sistema.

Atividades
Examinar toda a estrutura de diretórios.
Identificar módulos e suas responsabilidades.
Identificar arquivos principais e pontos de entrada.
Identificar dependências e bibliotecas.
Identificar APIs e integrações.
Identificar configurações e variáveis de ambiente.
Localizar todos os bancos SQLite.
Identificar arquivos de inicialização.
Mapear comunicação entre frontend, backend e banco de dados.
Identificar funcionalidades e fluxos principais.
Entregáveis
Mapa completo da arquitetura.
Inventário de tecnologias.
Inventário de dependências.
Diagrama de comunicação entre módulos.
Lista dos arquivos críticos.
4. FASE 2 — AUDITORIA PYTHON

Modelo principal: Laguna XS 2.1
Modelo de validação: Nemotron 3.5 Lightning 30B A3B

Skills obrigatórias:

audit-python
audit-code-review

Skills adicionais:

pytest
python-security
python-performance
python-typing
Atividades
Qualidade do código
Identificar código duplicado.
Identificar funções excessivamente complexas.
Identificar classes desnecessárias.
Verificar organização dos módulos.
Identificar imports não utilizados.
Avaliar tipagem e legibilidade.
Bugs e estabilidade
Identificar erros de lógica.
Identificar exceções não tratadas.
Verificar tratamento de erros.
Identificar operações que podem falhar.
Verificar gerenciamento de recursos.
Identificar problemas de concorrência.
Verificar operações assíncronas.
Segurança
Verificar validação de entradas.
Identificar exposição de informações sensíveis.
Examinar autenticação e autorização.
Verificar gerenciamento de sessões.
Identificar configurações inseguras.
Examinar dependências vulneráveis.
Desempenho
Identificar funções lentas.
Verificar consumo de memória.
Identificar processamento desnecessário.
Avaliar operações repetitivas.
Identificar gargalos.
Ferramentas
Ruff.
Pyright.
Bandit.
Pytest.
Coverage.py.
pip-audit.
Entregáveis
Relatório de bugs Python.
Relatório de segurança.
Relatório de qualidade.
Relatório de desempenho.
5. FASE 3 — AUDITORIA SQLITE E SQL

Modelo principal: Nemotron 3.5 Lightning 30B A3B
Modelo de validação: Laguna XS 2.1
Modelo complementar: Step 5 Preview

Skills obrigatórias:

audit-sqlite
audit-python
audit-security
audit-performance

Skills adicionais:

database-design
sql-optimization
database-testing
Estrutura do banco
Identificar todas as tabelas.
Examinar colunas e tipos de dados.
Verificar chaves primárias.
Verificar chaves estrangeiras.
Examinar relacionamentos.
Identificar tabelas redundantes.
Avaliar normalização.
Identificar campos desnecessários.
Verificar restrições e valores padrão.
Desempenho SQL
Identificar consultas lentas.
Examinar EXPLAIN QUERY PLAN.
Identificar índices ausentes.
Identificar índices redundantes.
Verificar consultas repetitivas.
Identificar problemas N+1.
Avaliar operações de leitura e escrita.
Verificar gerenciamento de conexões.
Avaliar utilização de transações.
Segurança SQL
Identificar possíveis SQL Injections.
Verificar consultas parametrizadas.
Examinar permissões do arquivo .db.
Verificar exposição de informações sensíveis.
Examinar comandos SQL dinâmicos.
Integridade e confiabilidade

Verificar:

PRAGMA integrity_check.
PRAGMA foreign_key_check.
Habilitação de foreign_keys em cada conexão.
Consistência dos relacionamentos.
Transações.
Possíveis bloqueios.
Concorrência.
Recuperação após falhas.
Procedimentos de backup.
Riscos de perda de dados.
Configurações SQLite

Avaliar:

Journal Mode.
WAL, quando apropriado.
Busy Timeout.
Cache.
Índices.
Sincronização.
Gerenciamento de conexões.
Comportamento em operações simultâneas.
Ferramentas
SQLite CLI.
DB Browser for SQLite.
EXPLAIN QUERY PLAN.
SQLFluff.
Pytest.
Alembic, caso SQLAlchemy seja utilizado.

Restrição: utilizar cópias do banco para testes que possam modificar dados.

Entregáveis
Relatório estrutural do SQLite.
Relatório de desempenho SQL.
Relatório de integridade.
Relatório de segurança.
Recomendações de otimização.
6. FASE 4 — AUDITORIA JAVASCRIPT

Modelo principal: MiniMax M3.1 Flash
Modelo de validação: Nemotron 3.5 Lightning

Skills obrigatórias:

audit-javascript
audit-code-review
audit-security

Skills adicionais: frontend-testing e javascript-performance.

Atividades
Identificar erros de execução.
Verificar operações assíncronas.
Identificar event listeners duplicados.
Identificar requisições desnecessárias.
Examinar gerenciamento de estado.
Verificar validação de formulários.
Identificar possíveis vulnerabilidades XSS.
Examinar gerenciamento de memória.
Identificar código duplicado.
Verificar tratamento de erros.
Avaliar organização dos módulos.
Examinar comunicação com APIs.
Ferramentas
ESLint.
npm audit.
Playwright.
axe-core.
Entregáveis
Relatório de bugs JavaScript.
Relatório de segurança frontend.
Relatório de desempenho.
Recomendações de refatoração.
7. FASE 5 — AUDITORIA HTML, CSS E UX/UI

Modelo principal: Nemotron 3.5 Super VL Free
Modelo de validação: Step 5 Preview

Skills obrigatórias:

audit-frontend
audit-ux-ui

Skills adicionais:

frontend-design
accessibility
responsive-design
web-performance
HTML
Examinar estrutura semântica.
Verificar hierarquia de elementos.
Identificar elementos desnecessários.
Avaliar acessibilidade.
Verificar formulários.
Examinar compatibilidade.
CSS
Identificar estilos duplicados.
Identificar regras conflitantes.
Verificar problemas de layout.
Avaliar responsividade.
Identificar estilos desnecessários.
Avaliar consistência visual.
UX/UI
Avaliar navegação.
Examinar hierarquia visual.
Avaliar legibilidade.
Verificar contraste.
Avaliar experiência em dispositivos móveis.
Identificar dificuldades de utilização.
Examinar feedback visual das operações.
Avaliar estados de carregamento e erro.
Análise visual

Utilizar capturas de tela reais do sistema.

Examinar:

Página inicial.
Menus.
Formulários.
Painéis.
Tabelas.
Modais.
Telas de configuração.
Páginas de erro.
Versões móveis.
Entregáveis
Relatório UX/UI.
Lista de inconsistências visuais.
Problemas de acessibilidade.
Recomendações de modernização.
Sugestões de melhorias responsivas.
8. FASE 6 — AUDITORIA JAVA E POWERSHELL

Modelo principal: Laguna XS 2.1
Modelo de validação: MiMo-V2.6-Flash Free

Skills obrigatórias:

audit-java
audit-powershell
audit-code-review

Skills adicionais: security-review e dependency-audit.

Java
Bugs.
Exceções.
Dependências.
Segurança.
Desempenho.
Organização do código.
Integrações.
Compatibilidade.
PowerShell
Tratamento de erros.
Permissões.
Scripts redundantes.
Segurança dos comandos.
Manipulação de arquivos.
Automação.
Confiabilidade das rotinas.
Entregáveis
Relatório Java.
Relatório PowerShell.
Problemas de integração.
Recomendações.
9. FASE 7 — AUDITORIA DE SEGURANÇA GERAL

Modelo principal: Nemotron 3.5 Lightning 30B A3B
Modelo de validação: Step 5 Preview

Skills obrigatórias:

audit-security
audit-python
audit-sqlite
audit-javascript

Skills adicionais:

secure-code-review
dependency-audit
secrets-detection
application-security
Atividades
Autenticação e autorização
Verificar autenticação.
Examinar permissões.
Verificar controle de acesso.
Avaliar gerenciamento de sessões.
Identificar falhas de autorização.
Segurança de dados
Identificar exposição de informações sensíveis.
Verificar armazenamento de credenciais.
Examinar arquivos de configuração.
Verificar proteção de dados.
Avaliar permissões de arquivos.
Vulnerabilidades
SQL Injection.
XSS.
CSRF.
Path Traversal.
Falhas de validação.
Configurações inseguras.
Dependências vulneráveis.
Exposição de informações em logs.
Segurança operacional
Verificar logs.
Examinar tratamento de erros.
Avaliar procedimentos de backup.
Examinar configurações de produção.
Verificar permissões de execução.
Entregáveis
Relatório de segurança.
Classificação de vulnerabilidades.
Evidências.
Recomendações de correção.

Restrição: realizar avaliações defensivas e não executar ataques destrutivos.

10. FASE 8 — AUDITORIA DE DESEMPENHO E ESCALABILIDADE

Modelo principal: Step 5 Preview
Modelo de validação: Nemotron 3.5 Lightning

Skills obrigatórias:

audit-performance
audit-python
audit-sqlite

Skills adicionais:

profiling
sql-optimization
web-performance
Atividades
Avaliar tempo de inicialização.
Examinar consumo de CPU.
Examinar consumo de memória.
Avaliar tempo de resposta.
Identificar consultas SQL lentas.
Examinar operações repetitivas.
Avaliar carregamento do frontend.
Identificar processamento desnecessário.
Examinar comunicação entre módulos.
Avaliar escalabilidade.
Identificar gargalos arquiteturais.
Entregáveis
Relatório de desempenho.
Gargalos identificados.
Métricas disponíveis.
Recomendações priorizadas.
Plano de otimização.
11. FASE 9 — AUDITORIA DE TESTES E QUALIDADE

Modelo principal: Laguna XS 2.1
Modelo de validação: MiniMax M3.1 Flash

Skills obrigatórias:

audit-testing
pytest
audit-code-review

Skills adicionais:

integration-testing
regression-testing
frontend-testing
test-coverage
Atividades
Examinar testes existentes.
Identificar funcionalidades sem cobertura.
Avaliar testes unitários.
Avaliar testes de integração.
Identificar cenários não testados.
Examinar testes de banco de dados.
Avaliar testes de APIs.
Examinar testes de frontend.
Verificar tratamento de falhas.
Testes recomendados
Testes de funções críticas.
Testes de autenticação.
Testes CRUD.
Testes de integração SQLite.
Testes de integridade de dados.
Testes de APIs.
Testes de formulários.
Testes de navegação.
Testes de regressão.
Entregáveis
Relatório de cobertura.
Lista de testes ausentes.
Plano de testes.
Recomendações de qualidade.
12. FASE 10 — AUDITORIA DE ARQUITETURA E MANUTENIBILIDADE

Modelo principal: Step 5 Preview
Modelo de validação: Laguna XS 2.1

Skills obrigatórias:

audit-architecture
audit-code-review

Skills adicionais:

clean-architecture
software-design
refactoring
dependency-analysis
Atividades
Avaliar separação de responsabilidades.
Identificar acoplamento excessivo.
Examinar dependências entre módulos.
Identificar duplicação de responsabilidades.
Avaliar organização das camadas.
Examinar integrações.
Avaliar facilidade de manutenção.
Identificar pontos de falha.
Examinar escalabilidade.
Avaliar compatibilidade entre componentes.
Entregáveis
Diagnóstico arquitetural.
Mapa de dependências.
Problemas estruturais.
Propostas de melhorias.
Plano de evolução.
13. FASE 11 — RELATÓRIO FINAL CONSOLIDADO

Modelo principal: Step 5 Preview
Modelo de revisão: Nemotron 3.5 Lightning

Skills obrigatórias:

audit-reporting
audit-architecture
audit-code-review

Skill adicional: technical-documentation.

Objetivos

Consolidar todas as descobertas.

Estrutura obrigatória
1. Resumo executivo
Estado geral do sistema.
Principais problemas.
Principais riscos.
Pontos positivos.
Recomendações prioritárias.
2. Inventário
Tecnologias.
Dependências.
Arquitetura.
Banco de dados.
Integrações.
3. Relatório de problemas

Para cada problema:

Identificador.
Categoria.
Arquivo afetado.
Linha ou localização.
Descrição.
Evidência.
Gravidade.
Impacto.
Recomendação.
Esforço estimado.
4. Classificação
Gravidade	Significado
CRÍTICA	Risco grave à segurança, dados ou funcionamento
ALTA	Falha importante
MÉDIA	Problema que prejudica estabilidade ou qualidade
BAIXA	Melhoria ou otimização menor
5. Diagnóstico do SQLite
Integridade.
Desempenho.
Segurança.
Índices.
Relacionamentos.
Consultas.
Backup.
6. Diagnóstico de segurança
Vulnerabilidades.
Riscos.
Configurações.
Dependências.
Recomendações.
7. Diagnóstico de desempenho
Gargalos.
Métricas.
Consultas.
Memória.
CPU.
Frontend.
8. Diagnóstico UX/UI
Interface.
Responsividade.
Acessibilidade.
Navegação.
Recomendações visuais.
9. Plano de correção

Organizar por prioridade, dependências e risco.

14. FASE 12 — CORREÇÕES E MODERNIZAÇÃO DO SISTEMA

Modelo principal: Laguna XS 2.1
Modelo de revisão: Nemotron 3.5 Lightning
Modelo complementar: MiniMax M3.1 Flash

Skills obrigatórias:

audit-python
audit-sqlite
audit-security
audit-testing
audit-code-review

Skills adicionais: refactoring, frontend-design e regression-testing.

Esta fase somente poderá começar depois da conclusão e aprovação do relatório de auditoria.

Etapa 1 — Preparação
Criar backup completo.
Criar backup do SQLite.
Criar branch de trabalho.
Registrar estado inicial.
Verificar testes existentes.
Etapa 2 — Correções críticas
Corrigir vulnerabilidades confirmadas.
Corrigir problemas de integridade.
Corrigir falhas críticas.
Preservar dados existentes.
Etapa 3 — Correções funcionais
Corrigir bugs.
Corrigir exceções.
Corrigir problemas de integração.
Corrigir operações SQL.
Corrigir problemas de frontend.
Etapa 4 — Otimização
Otimizar consultas SQL.
Melhorar índices quando necessário.
Reduzir processamento desnecessário.
Otimizar carregamento.
Melhorar gerenciamento de recursos.
Etapa 5 — Modernização
Melhorar UX/UI.
Melhorar responsividade.
Melhorar acessibilidade.
Melhorar organização do código.
Refatorar somente quando houver justificativa.
Etapa 6 — Validação
Executar testes.
Comparar resultados anteriores e posteriores.
Verificar integridade SQLite.
Verificar funcionalidades críticas.
Verificar regressões.
Validar desempenho.
Revisar todas as modificações.
Entregáveis
Código corrigido.
Relatório de alterações.
Testes executados.
Resultados de validação.
Problemas restantes.
Comparativo antes/depois.
15. MATRIZ GERAL DE MODELOS E SKILLS
Fase	Modelo principal	Skills prioritárias
1. Mapeamento	Laguna XS 2.1	Arquitetura e code review
2. Python	Laguna XS 2.1	Python, segurança e testes
3. SQLite	Nemotron Lightning	SQLite, SQL e banco de dados
4. JavaScript	MiniMax M3.1	JavaScript e frontend
5. HTML/CSS	Nemotron Super VL	Frontend, UX/UI e acessibilidade
6. Java/PowerShell	Laguna XS 2.1	Java e PowerShell
7. Segurança	Nemotron Lightning	Security e dependency audit
8. Desempenho	Step 5 Preview	Profiling e SQL optimization
9. Testes	Laguna XS 2.1	Pytest e regression testing
10. Arquitetura	Step 5 Preview	Clean architecture e refactoring
11. Relatório	Step 5 Preview	Reporting e documentação
12. Correções	Laguna XS 2.1	Code review, testing e security

Os nomes das Skills nesta matriz representam capacidades desejadas. É obrigatório pesquisar os nomes e as alternativas reais antes de instalar. Não presumir que todos existem em um catálogo.

16. INVENTÁRIO DE SKILLS

Manter um arquivo separado chamado:

AUDITORIA/SKILLS_INVENTARIO.md

Registrar cada Skill utilizada:

Skill	Fase	Origem	Instalada	Validada
audit-python	Python	A preencher	Não	Não
audit-sqlite	SQLite	A preencher	Não	Não
audit-security	Segurança	A preencher	Não	Não
audit-frontend	Frontend	A preencher	Não	Não
audit-testing	Testes	A preencher	Não	Não
audit-architecture	Arquitetura	A preencher	Não	Não
audit-performance	Desempenho	A preencher	Não	Não
audit-ux-ui	UX/UI	A preencher	Não	Não
audit-reporting	Relatórios	A preencher	Não	Não

Registrar também:

URL de origem.
Autor ou mantenedor.
Versão.
Data de instalação.
Dependências.
Scripts incluídos.
Permissões necessárias.
Resultado da validação.
17. ESTRUTURA DOS RELATÓRIOS

Criar a seguinte estrutura:

text
AUDITORIA/
│
├── 00_RESUMO_EXECUTIVO.md
├── 01_MAPEAMENTO.md
├── 02_AUDITORIA_PYTHON.md
├── 03_AUDITORIA_SQLITE.md
├── 04_AUDITORIA_JAVASCRIPT.md
├── 05_AUDITORIA_HTML_CSS_UX.md
├── 06_AUDITORIA_JAVA_POWERSHELL.md
├── 07_AUDITORIA_SEGURANCA.md
├── 08_AUDITORIA_DESEMPENHO.md
├── 09_AUDITORIA_TESTES.md
├── 10_AUDITORIA_ARQUITETURA.md
├── 11_RELATORIO_FINAL.md
├── 12_PLANO_DE_CORRECOES.md
├── SKILLS_INVENTARIO.md
│
└── evidencias/
    ├── imagens/
    ├── consultas_sql/
    ├── resultados_testes/
    └── metricas/


Não armazenar senhas, tokens, chaves ou dados pessoais nos relatórios.

18. FLUXO OBRIGATÓRIO DE EXECUÇÃO
text
INÍCIO
   |
   v
DESCOBRIR SKILLS INSTALADAS
   |
   v
IDENTIFICAR SKILLS NECESSÁRIAS
   |
   v
PESQUISAR SKILLS AUSENTES
   |
   v
INSPECIONAR ORIGEM E CONTEÚDO
   |
   v
INSTALAR OU CRIAR SKILLS
   |
   v
CONFIGURAR NO OPENCODE
   |
   v
VALIDAR CARREGAMENTO
   |
   v
EXECUTAR FASE DA AUDITORIA
   |
   v
CARREGAR SKILLS DA FASE
   |
   v
ANALISAR COM MODELO PRINCIPAL
   |
   v
VALIDAR COM SEGUNDO MODELO
   |
   v
REGISTRAR EVIDÊNCIAS
   |
   v
GERAR RELATÓRIO
   |
   v
PRÓXIMA FASE
   |
   v
RELATÓRIO CONSOLIDADO
   |
   v
APROVAÇÃO DAS CORREÇÕES
   |
   v
CORREÇÕES GRADUAIS
   |
   v
TESTES DE REGRESSÃO
   |
   v
VALIDAÇÃO FINAL


Se uma Skill não puder ser instalada ou validada, registrar a limitação e utilizar uma alternativa segura. Não fingir que ela foi carregada.

19. CRITÉRIOS DE CONCLUSÃO

A auditoria somente será considerada concluída quando:

Todas as áreas tiverem sido examinadas.
Os arquivos relevantes tiverem sido analisados.
O SQLite tiver sido avaliado.
As vulnerabilidades encontradas tiverem sido documentadas.
Os problemas tiverem sido classificados.
As Skills necessárias tiverem sido identificadas.
As Skills utilizadas tiverem sido validadas.
As limitações estiverem documentadas.
Os relatórios estiverem consolidados.
As descobertas tiverem sido revisadas por outro modelo.

A correção do sistema será considerada concluída separadamente, após a execução e aprovação dos testes.

20. INSTRUÇÃO FINAL PARA O OPENCODE

Antes de executar qualquer fase, siga obrigatoriamente este procedimento:

Leia este documento integralmente.
Descubra as Skills disponíveis.
Identifique quais Skills são necessárias para a fase atual.
Pesquise as Skills ausentes em fontes confiáveis.
Inspecione cada Skill antes da instalação.
Instale e configure as Skills aprovadas.
Se não existir uma Skill adequada, crie uma especializada.
Valide o carregamento das Skills.
Selecione o modelo indicado para a fase.
Execute a auditoria respeitando todas as restrições.
Utilize outro modelo para validar as descobertas.
Registre evidências e gere o relatório.

Não pule etapas para economizar tokens ou acelerar o processo.

Não comece uma fase se as Skills essenciais não estiverem disponíveis ou se suas limitações não estiverem documentadas.

Não permita que a instalação de Skills modifique o código-fonte ou o banco de dados da aplicação.

OBJETIVO FINAL

Entregar um sistema:

Mais seguro.
Mais estável.
Mais rápido.
Mais organizado.
Mais confiável.
Mais responsivo.
Mais fácil de manter.
Preparado para evoluir.

PRINCÍPIO FUNDAMENTAL: primeiro preparar os agentes e suas Skills, depois entender o sistema, diagnosticar, validar as descobertas e somente então modificar.

Uma recomendação adicional
Eu manteria as Skills específicas do projeto em .opencode/skills/, para que o OpenCode encontre as instruções no próprio repositório. A documentação explica que as Skills são carregadas sob demanda pelo agente, e não precisam ser todas inseridas no contexto de uma só vez. Documentação de Skills do OpenCode .

Isso também evita gastar contexto carregando Skills de Python, SQL e UX/UI quando o agente estiver trabalhando em uma tarefa que não precisa delas.