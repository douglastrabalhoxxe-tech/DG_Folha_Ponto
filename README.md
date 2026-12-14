# Folha Ponto

Sistema interno de jornada, funcionários, fechamento, vales, auditoria,
analytics e ponto facial. A aplicação usa Flask, Waitress e SQLite e atende o
painel administrativo, o portal do funcionário e os terminais de ponto.

## Estado operacional (2026-12-07)

O aplicativo separado de folha de pagamento foi cancelado em 30/10/2026 e
retirado do código ativo. Código e planos foram arquivados reversivelmente;
banco, chave e backups próprios permanecem preservados. O sistema de jornada,
o Portal do Funcionário e o Kiosque Fixo continuam sendo o escopo ativo.
 
Esta instância é **somente local**. Não há URL pública funcional; referências
a `example.com` neste arquivo e no código-fonte são **placeholders** do domínio
original, substituídos por um marcador público não utilizado no acesso.
 
- URL pública: `https://example.com` (placeholder — não há exposição externa)
- URL no servidor: `http://127.0.0.1:5001` (porta 5001 desde a correção do 502 em 2026-11-27)
- Serviço web: `FolhaPontoService`
- Banco ativo: `dados/folha_ponto.db`
- Backup criptografado: `dados/backup_dg_projetos/` (ou caminho em `config.ini`)
- Versão: arquivo `VERSION` (3.3.3)

### Estado da Cobertura (portão do CI, 2026-12-07; canônica local v30 de 2026-11-17) ✅

- **Cobertura no portão do CI (2026-12-07)**: **100,00% linhas (28.648/28.648, faltam 0)** e
  **100,00% branches (8.234/8.234, faltam 0)** — o job pytest exige 0 faltando nas duas
  métricas e está verde em `main` (run de push 47873272680, head `e00b4c5`)
- **Testes no CI**: **3.644 passed / 0 failed / 0 errors / 0 skipped**
  (run 47856592005, PR #125, head `a058aa1`)
- Canônica local v30 (2026-11-17): 26.798/26.798 linhas, 7.690/7.690 branches, 2.985 testes
- Artefatos: `docs/coverage.json`, `docs/coverage_full_2026-11-17_v30.json`, `docs/pytest_full_2026-11-17_v30.xml`
  (canônica local); CI e portão de cobertura em `.github/workflows/ci.yml`

### Correções de Performance Concluídas ✅

1. **Redis Desabilitado** (`servicos/cache_service.py`) - `FOLHA_PONTO_DISABLE_REDIS=True` por padrão
2. **Queries SQL Otimizadas** (`servicos/kpi_service.py`) - NOT EXISTS → LEFT JOIN
3. **Cache de Feriados** (`servicos/kpi_service.py`, `nucleo/database.py`)
4. **Connection Pool Simplificado** (`nucleo/database.py`) - thread-local simples
5. **Transações Corrigidas** (`nucleo/database.py`) - commit/rollback corretos
6. **Monitoramento Otimizado** (`servicos/monitoring_service.py`) - O(n) em vez de O(n²)
7. **SIGSEGV Resolvido** (`nucleo/database.py`) - Thread-safe connection tracking

Repositório e governança (2026-11-24):

- repositório privado `DG_Folha_Ponto` no GitHub
- `git` inicializado localmente; `.gitignore` protege dados pessoais, segredos,
  backups, chaves e artefatos de build;
- o domínio original de produção foi substituído por `example.com` nos
  arquivos desta cópia;
- correções de performance aplicadas com sucesso;
- CI configurada em `.github/workflows/ci.yml` e **verde em `main`**: jobs ESLint, Ruff,
  Security (pip-audit + bandit) e pytest (suíte sintética sequencial em runner self-hosted
  com Python 3.12 portátil verificado por SHA-256), com portão de cobertura que exige
  0 linhas e 0 branches faltando.

Histórico anterior (2026-11-12):

- v20 aprovada: 1.596 passed, 88,81% linhas, 81,84% branches
- v18 aprovada: 1.574 passed, 90,65% linhas, 81,54% branches
- evidências por lote na revisao 961bc2a em `docs/EVIDENCIAS_*_2026-11-12/` e globais em `docs/coverage_full_2026-11-12_v17.json`

O SQLite é suficiente para o porte atual. O banco principal também contém as
tabelas do piloto facial, portanto não deve ser substituído por cópias antigas
do antigo banco de tablet. para o porte atual. O banco principal também contém as
tabelas do piloto facial, portanto não deve ser substituído por cópias antigas
do antigo banco de tablet.

## Funcionalidades principais

- funcionários, usuários, permissões, escalas e banco de horas;
- registro, importação, cálculo, correção e fechamento mensal do ponto;
- origem estruturada por marcação: quiosque, móvel, relógio ou ajuste manual;
- batidas online e offline iniciadas no Portal do Funcionário mantêm a origem
  confiável `portal`; a conta conectada e sua permissão atual autorizam o
  telefone, e a foto facial identifica o funcionário que bate o ponto;
- histórico por horário com usuário e justificativa;
- APK do quiosque com shell/modelos de execução embutidos, batida local-first em
  fila cifrada e failover LAN/Cloudflare; depois da confirmação local, o envio é
  tentado em poucos segundos e retomado automaticamente na reconexão, com
  backoff e sem consultar o servidor quando a fila está vazia. A fila
  persistente não possui TTL de descarte e cada UUID só é removido após recibo
  oficial aplicado em `registros_ponto`;
- Kiosque Fixo sem obra/local e com um único acesso nativo às configurações;
  internet e LAN podem ser habilitadas separadamente, mantendo ao menos um
  destino ativo. A consulta e o download de futuras versões do próprio APK são
  independentes dessa seleção e usam sempre
  `https://example.com`;
- referências faciais persistidas no aparelho: enquanto o pacote local estiver
  válido, não há nova consulta a cada abertura, reconexão ou batida; o servidor
  é consultado no provisionamento inicial, na recuperação de pacote
  ausente/inválido e pela ação manual `Atualizar faciais locais` para buscar
  cadastros novos ou alterados. A ação manual informa a quantidade disponível
  ou um erro e não apresenta a simples escolha de LAN/internet como resultado.
  Essa consulta não inicializa o ONNX: persiste e confere o pacote, enquanto o
  motor facial é carregado sob demanda na captura e reutilizado pelo fingerprint
  dos modelos. Um `operation_id` isola timeout, cancelamento e respostas tardias;
- no GPS fixo, o mapa mantém o mesmo iframe enquanto as coordenadas não mudarem,
  e o WebView respeita o cache HTTP normal dos recursos do Google Maps;
- painel `Ponto Facial` com solicitação remota de sincronização: o servidor
  registra o comando, o APK o consulta por uma chamada leve a cada cinco minutos,
  antecipa o envio da fila e devolve o resultado ao painel;
- painel de dispositivos separado entre terminais fixos e aparelhos de uso
  comum: somente terminais exibem APK, último sync e solicitação remota;
  revogados saem da lista operacional sem perder o histórico, e cadastrar de
  novo o mesmo identificador reativa o registro existente;
- quiosque baseado somente na foto facial cadastrada e painel local cifrado dos
  cinco pontos mais recentes, com nome, horário e status;
- fila do quiosque cifrada por AES-GCM v2 com chave estável do armazenamento
  local; uma troca de credencial só é confirmada depois da migração e releitura
  das pendências;
- token facial v2 do portal vinculado a UUID e horário original. A entrega
  posterior da mesma batida continua idempotente e a confirmação ao usuário
  exige recibo oficial com registro e campo aplicados em `registros_ponto`;
- schema 14 do domínio de dispositivos com snapshot biométrico histórico e
  imutável por provisionamento; revogação bloqueia novos usos sem apagar
  batidas anteriores, e a exclusão de dispositivo com histórico protegido é
  recusada;
- batidas do quiosque fixo não recebem a classificação de horário suspeito;
  essa verificação fica restrita à origem autenticada do Portal do Funcionário;
- no Portal do Funcionário, uma captura de GPS pode ser reutilizada no mesmo
  navegador/aparelho por até 10 minutos para a sequência de batidas de um grupo
  na obra, preservando origem, captura e expiração para auditoria;
- ponto móvel com dispositivo e obra/local identificados;
- portal do funcionário com espelho, ciência, correção contextual, documentos,
  solicitações cadastrais, caixa unificada, modo privacidade, avisos e vales;
- relatórios PDF/XLSX, analytics, auditoria e logs;
- backup criptografado, healthcheck, jobs e monitoramento operacional;
- Saúde Técnica com erros/latência da API v1, cache, jobs e tentativas em rotas
  removidas;
- anomalias explicáveis com classificação humana e trilha de auditoria.

Batidas no quiosque fixo não preenchem a justificativa. A origem permanece
consultável pelo ícone do horário. Ponto móvel aparece com dispositivo e
obra/local; ajustes manuais registram campos alterados e motivo.

As correções acima estão implementadas no código-fonte. Em 03/11/2026, a fonte
do Kiosque Fixo declara `1.0.0-interno.31` (`versionCode 31`), e a fonte do
Portal declara `1.0.0-interno.8` (`versionCode 8`). A versão instalada em cada
aparelho não foi conferida nesta rodada. O histórico de homologações anteriores
está no [changelog](CHANGELOG.md); ele não comprova a instalação da v31.

Arquivos de distribuição presentes neste checkout em 03/11/2026:
`runtime/apk/Kiosque-Fixo-1.0.0-interno.31.apk` (SHA-256
`13e0a959763fb911672abc41350d617eaa0618394d8eb54990d7d7f00ba24b0b`)
e `runtime/apk/Portal-do-Funcionario-1.0.0-interno.8.apk` (SHA-256
`812c1b7db6b4d8ee971042eefb6d9ca7a5db9493c0059490131f5e7f2a14a154`).
O catálogo do código aponta para esses arquivos. Após o reinício informado pelo
responsável, `/health`, `/ready`, `/api/v1/system/health` e `/tablet/ponto`
responderam HTTP 200; a página do quiosque referenciou a v31. O download
autenticado do APK e a versão instalada nos aparelhos não foram conferidos.

O Portal do Funcionário pode ser baixado diretamente em
<https://example.com/apk>. O endereço seleciona a maior versão
do APK do Portal em `runtime/apk/` e devolve o arquivo com versão e SHA-256 nos
cabeçalhos. Após o reinício de 03/11/2026, a rota pública respondeu HTTP 200 e
o SHA-256 do download integral coincidiu com o arquivo publicado (v8).

O modo demonstração permanece disponível e usa banco isolado com dados
fictícios; ele não deve apontar para a base operacional.

## Desempenho e memória

- No Windows, o Redis local fica habilitado com teto padrão de 128 MB e política
  `allkeys-lru`; no Linux/Oracle o padrão é Redis desabilitado com
  `FOLHA_PONTO_ALLOW_MEMORY_RATELIMIT=1`. O formulário `/admin/tenants` permite
  habilitar Redis por tenant; sem a opção, o tenant usa rate limit em memória.
  O cache Python de contingência usa LRU de no máximo 256 itens;
- conexões SQLite abertas em contexto fecham de forma determinística, e cada
  contexto Flask reutiliza uma única conexão até o teardown;
- jobs ociosos aumentam gradualmente o intervalo de consulta até 30 segundos;
- Waitress usa quatro threads por padrão; reconhecimento facial e OpenCV usam
  uma execução/thread, com ajustes disponíveis pelas variáveis de ambiente do `.env`/`config.ini`;
- `/health` é liveness barato; `/ready` valida SQLite e usa cache curto para as
  migrações; o diagnóstico completo permanece em `/api/v1/system/health`.

## Estrutura

```text
app.py                  entrada Flask
nucleo/                 banco, autenticação, segurança e utilitários
modelos/                persistência e consultas
servicos/               regras de negócio
rotas/                  páginas e APIs
templates/              interface HTML
static/                 CSS, JavaScript e assets
scripts/windows/        instalação, serviços, backup e diagnóstico operacional
scripts/linux/          unidade systemd, CLI de sistema e tray opcional
android/                projetos dos APKs Portal e Terminal (example.com como placeholder)
config/                 configuração operacional local
tools/                  toolchain portátil local (~716 MB; Python e PyInstaller) — local apenas
docs/                   operação, pendências, auditoria e minutas jurídicas
dados/                  banco e achados (não versionado)
runtime/                APKs, chaves e logs ativos (não versionado)
```

O repositório local contém o histórico de desenvolvimento, não o estado
operacional instalado em `C:\Folha_ponto\`. `dados/`, `runtime/`, `config/` e
`tools/` permanecem apenas no host operacional, fora de versionamento.
O repositório remoto privado existe, mas não recebeu nenhum commit; nada foi
enviado ainda. Os dados operacionais de `dados/` jamais devem ser enviados a
nenhum destino, inclusive a este repositório.

## Instalação e execução

No Windows, depois de copiar a pasta completa operacional (incluindo `dados/`,
`config.ini`, `.env`, fotos, biometria e `runtime/keys/`), execute **como
Administrador** o instalador de serviço:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\windows\instalar_servico_windows.ps1
```

O modo padrão reaproveita o Python portátil copiado em `tools/python` quando
disponível, recria um ambiente virtual incompatível sem apagá-lo, instala apenas
os requisitos necessários à execução e prepara os modelos faciais/ONNX Runtime.
Ele não exige Git, `winget`, Cloudflare Tunnel, compiladores, Android SDK ou
ferramentas de testes. O processo não inicia servidor, serviço Windows ou túnel
automaticamente.

Para configurar os serviços de boot e o painel de servidores, use
`scripts\windows\configurar_servicos_boot.ps1`.

As dependências de produção são fixadas em `requirements.txt`; a versão atual de
`cryptography` é `50.0.0`. O Node.js portátil `22.23.2` foi usado somente na
validação desta revisão e não integra o backend nem é requisito de execução do
servidor Flask.

As dependências podem ser reinstaladas com
`scripts\windows\instalar_dependencias.ps1`. Os servidores de produção são os
serviços automáticos `FolhaPontoService` e `FluxoCaixaService`, executados como
`LocalSystem` antes de qualquer login. O serviço `cloudflared` depende dos dois.

O painel administrativo exclusivo dos dois sistemas fica em
`dist\FolhaPontoTray.exe`. Ele controla iniciar, parar e reiniciar tanto o Folha
Ponto quanto o sistema `C:\Fluxo de Caixa`, além de manter uma única sessão do
Cloudflare Tunnel.

O único painel operacional manual é `dist\FolhaPontoTray.exe`, também disponível
pelo atalho **Folha Ponto - Painel dos Servidores** na Área de Trabalho.

Configurações locais ficam em `.env` e `config.ini`. Arquivos de referência no
projeto: `config.ini.example` e `deploy/oracle/provisioner.env.example`. Use-os
como ponto de partida e nunca publique segredos, banco, fotos, biometria ou
chaves.

## Testes

Comandos oficiais de validação (executar a partir da raiz do projeto):

```powershell
# Windows (PowerShell), a partir da raiz do projeto:
$env:FOLHA_PONTO_DISABLE_REDIS="1"
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\ruff.exe check app.py nucleo modelos servicos rotas tests
.venv\Scripts\python.exe -m compileall -q app.py nucleo modelos servicos rotas tests
.venv\Scripts\python.exe -m pip check
```
```bash
# Linux: mesma sequencia com .venv/bin/ (ex.: FOLHA_PONTO_DISABLE_REDIS=1 .venv/bin/python -m pytest -q)
```

O repositório contém a suíte de testes (`tests/`) e histórico de cobertura.
Há CI configurada e verde em `main` (`.github/workflows/ci.yml`, portão de cobertura 100%). O número de testes do checkout atual é dado por
`pytest --collect-only -q` — na v18 foram **3.644 testes** no CI (2026-12-07; na v18 eram 1.574). O histórico de
validações está no [changelog](CHANGELOG.md) e nas evidências por versão em `docs/`.

Baseline atual (CI em `main`, 2026-12-07, PR #125): **3.644 passed**, portão de cobertura
**28.648/28.648 linhas** e **8.234/8.234 branches** (faltam 0).
Histórico: v18 (2026-11-12) tinha **1.574 passed**, 90,65% linhas / 81,54% branches;
canônica local v30 (2026-11-17): 2.985 testes, 100% linhas/branches medidas localmente.

Arquivos de cobertura, caches e relatórios de teste são descartáveis e não
devem permanecer no projeto após a validação.

O build assinado e os testes automatizados não substituem a homologação em
aparelho real.

## Linux (e desenvolvimento local)

No Linux a aplicação roda como serviço **systemd de usuário** por padrão — é o
caso da estação de trabalho, onde `systemctl --user` funciona sem `sudo` e o
serviço sobe no boot via `loginctl enable-linger`. A unit template fica em
`scripts/linux/folha-ponto.user.service.template` e o instalador:

```bash
bash scripts/linux/install_service.sh                       # unit de usuário (padrão)
systemctl --user enable --now folha-ponto.service
systemctl --user status folha-ponto.service
journalctl --user -u folha-ponto.service -n 50 --no-pager
```

Em **servidor dedicado** (multi-usuário, sem sessão de login, ou gerenciado por
root), use a unit de sistema `scripts/linux/folha-ponto.service.template`:

```bash
sudo bash scripts/linux/install_service.sh --system
sudo systemctl status folha-ponto.service
```

Não misture os escopos: se a unit está em `~/.config/systemd/user/`, comandos
com `sudo systemctl` não a encontram (e vice-versa). O CLI abaixo detecta o
escopo sozinho e aceita `--scope auto|user|system` para forçar.

Para desenvolvimento: `scripts/linux/setup_developer.sh` cria virtualenv,
instala dependências, copia `.env.example`/`config.ini.example` para arquivos
locais (gitignored) e valida o boot sintético.


Para o provisionamento completo do servidor (Nginx, Certbot, tenants
multi-tenants/Oracle), o script existente `scripts/linux/configurar_servidor_local.sh`
já cobre essa etapa e não deve ser substituído.

O controle do dia a dia é pelo CLI (sem PyInstaller, sem dependência extra):

```bash
.venv/bin/python scripts/linux/folha_ponto_ctl.py status     # estado do serviço e porta
.venv/bin/python scripts/linux/folha_ponto_ctl.py start|stop|restart
.venv/bin/python scripts/linux/folha_ponto_ctl.py open       # abre no navegador
.venv/bin/python scripts/linux/folha_ponto_ctl.py logs 20    # journalctl do escopo detectado
.venv/bin/python scripts/linux/folha_ponto_ctl.py health     # /health e /ready
.venv/bin/python scripts/linux/folha_ponto_ctl.py cloudflared status|start|stop|restart
.venv/bin/python scripts/linux/folha_ponto_ctl.py --scope user status   # força o escopo
```

O CLI detecta o escopo da unit (`systemctl --user` ou `systemctl`) pelo
`LoadState`; `--scope auto|user|system` força quando houver ambiguidade.

O controle também funciona por tray (Pystray + Pillow, only com ambiente gráfico):

```bash
.venv/bin/pip install pystray Pillow
python scripts/linux/folha_ponto_tray.py
```

Sem ambiente gráfico, o tray exibe mensagem e encerra; o CLI cobre toda a
operação. A unit usa o `.venv` do projeto e `FOLHA_PONTO_USE_WAITRESS=1`.
Dados operacionais (`dados/`, `runtime/keys/`, `config.ini`) ficam no host,
fora do repositório — ver `.gitignore` e `docs/SEGURANCA_SEGREDOS.md`.

## Backup e recuperação

O backup automático usa `servicos/backup_service.py`, gera `.db.enc` e depende
da chave configurada no ambiente ou em `config.ini`.

O backup completo manual usa `scripts/windows/backup_sistema.ps1` e produz
somente um arquivo `.tar.gz.aesgcm`. Exige `FOLHA_PONTO_FULL_BACKUP_KEY` com
32 bytes aleatórios em base64 URL-safe, guardada fora do projeto e do pacote.
O pacote reúne snapshots SQLite, configuração, dados necessários e fonte da
aplicação, incluindo templates, arquivos estáticos e fonte Android; caches e
artefatos transitórios de build não entram.
Para recuperar em diretório novo e isolado, use
`tools/python/python.exe scripts/full_backup_package.py restore --package ARQUIVO --destination DIRETORIO`
com a mesma chave no ambiente. A restauração não substitui o banco ativo.

Regras operacionais:

1. mantenha ao menos um backup criptografado atual e validado;
2. guarde o pacote completo cifrado e a chave em locais separados, definidos
   pelo responsável; a cópia local por si só não protege contra perda do host;
3. teste restauração em ambiente isolado;
4. prefira a restauração pelo painel, que pausa jobs, bloqueia novas requisições,
   valida a cópia e executa rollback automático; em recuperação manual, pare o
   serviço antes de substituir o arquivo;
5. não guarde pacotes de teste e backups manuais antigos no repositório.

O espelho por Google Drive foi cancelado em 03/11/2026. Não há tarefa de envio
externo ativa no código deste checkout. O responsável informou ter realizado
manualmente as provas operacionais de proteção e recuperação do pacote e que
estão corretas; esta sessão executou apenas testes com dados sintéticos e não
inspecionou pacote, chave ou restauração operacionais. O backup externo atual
é feito pelo aplicativo escolhido pelo usuário.

## Saúde e identidade da instância

- `/live`: confirma que o processo responde;
- `/health`: liveness compatível e barato, sem consultar dependências;
- `/ready`: confirma SQLite e migrações para receber tráfego;
- `/api/v1/system/health`: diagnóstico completo com cache curto.

As respostas e a tela de login exibem versao, commit curto, estado limpo/sujo
da arvore local, PID e hora de inicializacao. Uma tag publicada nunca deve ser
movida para representar outro codigo; correcoes posteriores usam nova versao.

## Documentação

- [Operação e arquitetura](docs/DOCUMENTACAO_GERAL.md)
- [Migração Windows → Linux (systemd + venv)](docs/MIGRACAO_LINUX.md)
- [Implantação futura em Linux/Oracle](docs/DEPLOY_ORACLE.md)
- [Estrutura técnica detalhada](docs/ESTRUTURA_SISTEMA.md)
- [Manual completo do usuário](docs/MANUAL_USUARIO_FOLHA_PONTO.html)
- [Atualização e rollback dos APKs](docs/PROCEDIMENTO_ATUALIZACAO_ROLLBACK_APK.md)
- [Modo quiosque](docs/PROCEDIMENTO_MODO_QUIOSQUE_TERMINAL.md)
- [Minutas jurídicas](docs/juridico/README.md)
- API interativa: `/api/docs`
- inventário atual da API v1: `docs/API_CATALOGO_ATUAL.md`
- histórico de versões: `CHANGELOG.md`

`documentação/` já não existe neste checkout: era uma pasta de anexos
individuais de pessoas (223 PDFs) e foi removida em 2026-11-12 por ser dados
pessoais desnecessários ao código. Anexos de funcionários são dados operacionais
e não entram no repositório; permanência e backups pertencem ao operador.
# CI trigger

## Organização das evidências

- Consulte o [rastreamento](docs/RASTREAMENTO_TAREFAS_2026-12-03.md) para resultados recentes e o [resumo de desempenho](docs/CORRECOES_PERFORMANCE.md) para as correções aplicadas.
- A referência histórica v30 está em [coverage.json](docs/coverage.json) e no [JUnit v30](docs/pytest_full_2026-11-17_v30.xml).
- Relatórios removidos e arquivos citados por documentos históricos podem ser consultados na revisão Git 961bc2a. Guarde novas saídas temporárias em diretório externo ao repositório.
