# Estrutura técnica do Folha Ponto

Este documento descreve como o sistema está organizado, como uma requisição
percorre as camadas, onde ficam os dados e quais contratos devem ser preservados
em uma manutenção. Ele complementa o manual do usuário e a documentação
interativa disponível em `/api/docs`.

## Visão geral

O Folha Ponto é uma aplicação Flask executada pelo Waitress, com persistência
SQLite e quatro superfícies principais:

1. painel administrativo e RH;
2. portal individual do funcionário;
3. terminal ou APK Kiosque Fixo;
4. APIs v1 para navegador, dispositivos e integrações.

```text
Navegador admin ─┐
Portal funcionário ─┼─> Waitress/Flask ─> rotas ─> serviços ─> modelos ─> SQLite
Kiosque/APK ────────┤          │             │          │
Integrações v1 ─────┘          │             │          ├─> fotos/documentos
                               │             │          └─> APKs/modelos faciais
                               │             └─> templates + static
                               └─> cache, jobs, auditoria e telemetria
```

O acesso externo passa pelo `cloudflared`. O serviço Windows
`FolhaPontoService` mantém o servidor web ativo na porta local `5000`.

## Diretórios do repositório

| Caminho            | Conteúdo                                                        | Regra de manutenção                                                       |
| ------------------ | --------------------------------------------------------------- | ------------------------------------------------------------------------- |
| `app.py`           | fábrica Flask, middleware, CSRF, Swagger e inicialização        | manter pequeno; regras de negócio não devem ser adicionadas aqui          |
| `nucleo/`          | banco, autenticação, respostas HTTP, criptografia e integridade | código transversal, sem interface de usuário                              |
| `modelos/`         | consultas e gravações SQLite                                    | não retornar respostas Flask                                              |
| `servicos/`        | regras de negócio e composição de dados                         | camada preferida para lógica reutilizada pela API v1 e páginas            |
| `rotas/`           | páginas HTML e endpoints JSON                                   | valida entrada, autorização e serialização                                |
| `templates/`       | estrutura HTML/Jinja                                            | não contém blocos JavaScript nem eventos inline                           |
| `static/css/`      | estilo global, utilitários e estilos por página                 | arquivos por superfície em `static/css/pages/`                            |
| `static/js/`       | núcleo do navegador, eventos e módulos por página               | consumidores internos usam `/api/v1/`                                     |
| `tests/` e `scripts/dev/` | arquivados em `D:\\temp\\Folha_ponto\\desenvolvimento` | não fazem parte da instalação operacional local |
| `scripts/windows/` | instalação, serviços, backup e diagnóstico                      | caminho operacional oficial no Windows                                    |
| `android/`         | projetos TWA dos dois APKs                                      | artefatos de build e chaves não entram no Git                             |
| `config/`          | configuração do túnel e segredos locais                          | contém credenciais locais ignoradas; preservar com acesso restrito        |
| `tools/`           | Python, cloudflared, Redis e WinSW portáteis                     | necessários à operação local; não mover sem reconfigurar serviços       |
| `docs/`            | operação, API, manual, estrutura e pendências                   | remover relatos transitórios quando incorporados aos documentos canônicos |
| `dados/`           | banco, fotos, biometria e backups locais                        | dado operacional; sempre ignorado pelo Git                                |
| `runtime/`         | APKs publicados, chaves e logs ativos                           | dado operacional; sempre ignorado pelo Git                                |
| `documentação/`    | anexos organizados por funcionário                              | preservar em backup e transferência                                       |

## Painel de empresas

`servicos/empresas/` cria e mantém o painel e uma instância por empresa: `pedidos.py` (lista e fila), `instalacao.py` (pasta, chaves e ambiente), `preparo.py` (banco e primeiro acesso), `supervisor.py` (processos e endereços), `backup.py` (backup completo e restauração) e `configuracao.py`. `nucleo/identidade_empresa.py` impede abrir o banco de outra empresa. Uso e instalação em [EMPRESAS.md](EMPRESAS.md).

## Inicialização

1. `app.py` carrega `.env` sem sobrescrever variáveis já definidas.
2. `create_app()` configura sessão, CSRF, ProxyFix, Swagger e segurança HTTP.
3. `nucleo.database.init_db()` garante a base compatível e
   `nucleo.migrations.run_migrations()` aplica, em ordem e transação, as
   migrações ainda não registradas em `schema_migrations`.
4. `servicos.tablet_piloto_db.init_tablet_piloto_db()` garante as tabelas de
   dispositivos no mesmo banco principal.
5. `rotas.init_app_routes()` registra páginas, implementações internas e v1.
6. `nucleo.api_retirement` remove do mapa público todos os URLs antigos.
7. Waitress começa a atender; jobs e rotinas agendadas sobem apenas fora dos
   testes.

O modo demonstração é isolado por `FOLHA_PONTO_DEMO_MODE=1`,
`FOLHA_PONTO_DEMO_ROOT` e `FOLHA_PONTO_DEMO_DB`. A base deve permanecer dentro
da raiz demo autorizada e separada da base operacional. Ele cria somente dados fictícios e é obrigatório para
capturas do manual e testes reais de navegador.

## Camadas

### Onde fica cada parte

Cinco arquivos grandes viraram pontos de entrada. Quem os importa não muda; o
código fica em um pacote com um arquivo por assunto:

| Ponto de entrada | Partes | Assuntos |
| --- | --- | --- |
| `servicos/analytics_service.py` | `servicos/analytics/` | painéis, previsões, jornada, documentos, justificativas, alertas, rankings, inteligência, estratégico, comercial, receitas, dossiê, exportações |
| `rotas/analytics_rotas.py` | `rotas/analytics/` | páginas, dados, alertas, comercial, documentos, exportações |
| `rotas/funcionarios_rotas.py` | `rotas/funcionarios/` | cadastro, perfil, páginas, API e avisos do portal |
| `rotas/config_rotas.py` | `rotas/config/` | empresa, backup, sistema |
| `servicos/tablet_piloto_service.py` | `servicos/tablet/` | dispositivos, acesso, autorizações, batidas, conferência, aplicação no ponto, consultas, revisão, biometria |

Em cada pacote, `comum.py`, `base.py` e `tipos.py` guardam o que as partes
compartilham. As partes não importam o ponto de entrada; a exceção é
`servicos/tablet/sync.py`, que o consulta em tempo de execução.

Nos testes, para trocar um nome usado pelas partes, use `trocar_nas_partes`, de
`tests/_partes.py`: trocar só no ponto de entrada não tem efeito.

A folha de pagamento CLT fica em pacotes próprios: `servicos/folha/` (cadastro,
tabelas legais, uma conta por arquivo, registro e documentos), `rotas/folha/` e
`templates/folha/`. Tabelas `folha_*`, da migração 37. O módulo nasce desligado.

O estilo geral e a tela do ponto são editados em `telas/style/` e
`telas/tablet_ponto/`. Depois de editar, rode `python scripts/montar_telas.py`,
que junta as partes em `static/style.css` e
`static/js/pages/tablet_ponto__context1_v26.js`. O navegador, o modo offline e o
aplicativo Android continuam usando esses arquivos únicos; não os edite à mão.

### Núcleo

- `database.py`: caminho ativo, conexões, bootstrap compatível e contexto da sessão;
- `migrations.py`: evolução formal, versionada e interrompida em caso de falha;
- `domain_outbox.py`: eventos derivados persistidos na transação do domínio;
- `auth.py`: login, permissões e proteção de rotas;
- `access_scope.py`: isolamento de funcionário e setor independente da permissão funcional;
- `api_response.py`: envelope estável `{ok, data, meta}` da API v1;
- `application_handlers.py`: registro imutável dos casos HTTP compartilhados;
- `api_contract.py`: publicação desses handlers no envelope v1, sem procurar
  endpoint antigo durante a requisição;
- `api_retirement.py`: garante que somente `/api/v1/` e `/api/docs` permaneçam públicos;
- `openapi_inventory.py`: cobertura Swagger automática do mapa de rotas v1;
- `openapi_schemas.py`: envelopes, schemas e exemplos reutilizáveis da API v1;
- `field_crypto.py`: criptografia de campos sensíveis;
- `money.py`: conversão autoritativa entre `Decimal` e centavos inteiros;
- `time_utils.py`: UTC no armazenamento e conversão explícita para
  `America/Sao_Paulo` na apresentação;
- `ponto_integrity.py` e `security_integrity.py`: integridade e invariantes;
- `structured_logger.py`: eventos operacionais estruturados.

### Modelos

Os modelos representam persistência, não domínio HTTP. Os grupos principais são:

- identidade: `usuarios_model.py`, `sessoes_model.py`;
- pessoas e empresa: `funcionarios_model.py`, `empresa_model.py`;
- jornada: `ponto_model.py`, `feriados_model.py`, `contestacao_model.py`;
- financeiro: `vales_model.py`, `financeiro_model.py`, `backup_model.py`;
- aceite: `assinatura_model.py`, `ciencia_vales_model.py`;
- comunicação: `avisos_rh_model.py`, `portal_onboarding_model.py`;
- análise: `analytics_model.py`, `auditoria_model.py`.

### Serviços

As regras centrais ficam em serviços:

- ponto e jornada: `ponto_service.py`, `ponto_import_service.py`,
  `ponto_origem_service.py`, `jornada_service.py`, `banco_horas_service.py`;
- fechamento e RH: `fechamento_guiado_service.py`,
  `fechamento_pacote_service.py`, `folha_valores_service.py` (valores do mensalista), `pacote_rh_service.py`;
- analytics: `analytics_service.py` como fachada e módulos `analytics_*`
  especializados; `analytics_anomalias_service.py` coleta as fontes e
  `analytics_anomalias.py` mantém somente regras explicáveis; decisões usam
  chave estável e o workflow persistido em `alerta_decisoes`; `alerts_service.py`
  resolve os limites a partir das metas vigentes, com precedência por setor;
- dispositivos: `tablet_piloto_service.py`, `kiosk_offline_facial_service.py`,
  `reconhecimento_facial_service.py`, `facial_cleanup_service.py`; a remoção
  facial usa outbox persistida, retry e reconciliação;
- Android: `android_apk_service.py`, `apk_release_service.py`;
- operação: `backup_service.py`, `monitoring_service.py`, `telemetry_service.py`,
  `jobs_service.py`, `central_trabalho_service.py`, `cache_service.py`,
  `system_events_service.py`;
- portal: `push_notification_service.py`, `termo_ciencia_service.py`,
  `funcionario_timeline_service.py`, `portal_solicitacoes_service.py`.

`RuntimeMonitor` coleta contagem, classes de erro e amostras de latência por
rota. `TelemetryService` transforma essa amostra em histórico no banco, retém
os snapshots recentes para consulta na Saúde Técnica. O recorte `/api/v1/`
calcula taxa de erro e P95 em janela
móvel de 15 minutos. Alertas de rota exigem ao menos cinco amostras e incluem o
caminho, P95 e tamanho da amostra, enquanto métricas expiradas deixam de afetar
a saúde atual;
tentativas em URLs retiradas permanecem separadas por método e caminho. Esses
dados alimentam `/api/v1/system/metrics`, `/api/v1/system/telemetry`,
`/sistema/saude` e a exportação técnica.

O `after_request` de `app.py` negocia gzip somente para arquivos textuais em
`/static/` maiores que 1 KiB. A resposta mantém `Vary: Accept-Encoding`; conteúdo
já codificado, ranges, fontes, PDFs e demais binários permanecem intactos. No
dashboard, Chart.js continua sob demanda e só é baixado quando o card do gráfico
se aproxima do viewport.

Os contratos v1 recebem handlers congelados no bootstrap. Não há lookup em
`app.view_functions` durante a requisição nem módulo adapter das rotas antigas.
URLs antigas continuam fisicamente ausentes do mapa público. Regras novas devem
nascer em serviços e ser chamadas diretamente pela fachada v1.

As estruturas de fatos, forecast, lucratividade e workflow do Analytics são
criadas pela migração formal `analytics_schema`. Os serviços apenas verificam
se o schema esperado existe; requisições não executam o DDL desses domínios.

Mutações de funcionário, vale e ponto gravam uma invalidação na
`dominio_outbox` antes do commit. O worker transfere os eventos para
`job_queue` de forma atômica e deduplica por funcionário e período.

Alterações críticas de acesso, funcionários, vales, contingências e fechamento
gravam a mutação e a entrada HMAC encadeada de auditoria na mesma transação. Se
a auditoria falhar, a alteração também falha.

Na eliminação biométrica, a foto é movida primeiro para uma quarentena privada.
Banco do tablet e auditoria geral são atualizados na mesma transação, inclusive
quando o tablet usa arquivo SQLite separado. A foto só é destruída após o commit
e retorna ao caminho original em caso de rollback.

Na restauração, a evolução do schema, o evento em `backup_eventos` e a entrada
HMAC `RESTORE_DATABASE` são confirmados juntos no banco restaurado. Qualquer
falha nesse bloco repõe automaticamente a cópia anterior.

### Rotas e API v1

Os arquivos `api_v1_*_rotas.py` concentram contratos versionados:

| Arquivo                        | Domínio                                       |
| ------------------------------ | --------------------------------------------- |
| `api_v1_cadastros_rotas.py`    | usuários, permissões, funcionários e fotos    |
| `api_v1_ponto_rotas.py`        | registros, histórico, importação e pendências |
| `api_v1_relatorios_rotas.py`   | relatórios, fechamento e aceites              |
| `api_v1_portal_rotas.py`       | experiência individual do funcionário         |
| `api_v1_dispositivos_rotas.py` | tablet, facial, offline, sync e APK           |
| `api_v1_ui_rotas.py`           | fachadas v1 restantes do painel               |

Analytics, Configuração, Sistema, Logs e Auditoria possuem contratos v1 nos
respectivos arquivos de rota históricos. O catálogo executável completo é
gerado por `scripts/auditar_apis.py`.

### Frontend

Os templates contêm somente estrutura, acessibilidade e valores iniciais do
Jinja. A execução fica em:

- `static/js/app-core.js`: fetch global, toast e comportamento comum;
- `static/js/app-events.js`: eventos declarativos `data-app-*`;
- `static/js/pages/section_nav.js`: alternância acessível de seções densas;
- `static/js/pages/analytics_drilldown.js`: navegação dos KPIs ao detalhe;
- `static/js/pages/`: um módulo por página ou contexto;
- `static/css/utilities.css`: utilitários compartilhados;
- `static/css/pages/`: estilo específico de cada página.

Contextos Jinja são serializados como JSON em elementos ocultos. Cada módulo usa
identificadores exclusivos para não colidir com o contexto base. Os testes de
arquitetura impedem scripts inline, eventos inline, contexto duplicado e consumo
de API antiga pelos módulos de página.

## Fluxos importantes

### Consulta e ajuste do ponto

```text
GET /ponto
  -> template ponto.html
  -> static/js/pages/ponto__context1.js
  -> GET /api/v1/ponto
  -> ponto_service + ponto_model
  -> SQLite
```

Ajustes manuais exigem motivo. Cada campo mantém origem e histórico próprios;
uma batida ausente nunca autoriza deslocar a marcação do turno seguinte.

### Ponto facial

```text
Terminal pareado
  -> reconhecimento facial
  -> /api/v1/dispositivos/reconhecimento
  -> tablet_piloto_service
  -> aplicação segura no ponto oficial
  -> origem estruturada e auditoria
```

O offline recebe provisionamento assinado, guarda fila local e sincroniza depois.
A fila do Kiosque Fixo é persistente e não tem TTL de descarte. Os itens usam
UUID estável, AES-GCM v2 com chave local não vinculada à rotação da credencial
do servidor e permanecem no aparelho até um recibo oficial aplicado identificar
o registro e o campo em `registros_ponto`. A atualização de credencial migra,
relê e confere toda a fila antes de substituir a credencial anterior.
No Kiosque Fixo, as referencias faciais persistem no aparelho e o fluxo normal
de batida nao consulta o servidor para renova-las enquanto o pacote local
estiver valido e pronto. O servidor e consultado no provisionamento inicial, na
recuperacao de pacote ausente ou invalido e pela acao manual que busca cadastros
novos ou alterados. Nessa acao, o APK seleciona silenciosamente um destino
habilitado, consulta os funcionarios com biometria cadastrada e apresenta
quantidade ou erro. Uma mensagem de conexao LAN/internet nao representa o
resultado dessa consulta. Credenciais de dispositivo nao usam cookie; sessao
administrativa continua protegida por login, permissao e CSRF.

Na v23, `provision()` valida, persiste e relê o pacote sem chamar
`loadSessions()`. ONNX/YuNet/SFace só é inicializado na análise facial e a
sessão é reutilizada pelo fingerprint dos modelos. A ponte Android separa esse
trabalho em executor próprio, atribui `operation_id`, arma o timeout depois da
seleção de endpoint e ignora resultado tardio ou pertencente a operação
cancelada. Cliques repetidos compartilham a atualização em andamento.

O Kiosque Fixo tambem omite obra/local e o botao web de configuracoes, mantendo
somente o acesso nativo. Internet e LAN sao habilitaveis separadamente. Para a
localizacao fixa, o frontend so altera o `src` do iframe do Google Maps quando a
coordenada muda; o WebView usa `LOAD_DEFAULT` e respeita o cache HTTP normal dos
recursos externos.

No Kiosque Fixo atual, os controles nativos usam uma faixa superior reservada e o WebView começa
abaixo dela. A origem de atualização do APK é fixa em
`https://example.com`; essa decisão não altera a seleção de LAN ou
internet usada pelas APIs de ponto e referências faciais.

Em 03/11/2026, a fonte declara Kiosque Fixo `1.0.0-interno.31`
(`versionCode 31`) e Portal `1.0.0-interno.8` (`versionCode 8`). Os APKs estão
presentes em `runtime/apk/` e o catálogo de código aponta para eles. A
publicação HTTP e a versão instalada em aparelho real não foram conferidas;
a homologação confirmada em 23/09/2026 refere-se à versão anterior.

As validações de versões anteriores constam no [changelog](../CHANGELOG.md).

`listar_dispositivos()` entrega somente registros com status ativo. A revogação
é lógica: preserva o ID e os relacionamentos históricos. `criar_dispositivo()`
usa o identificador único como conflito; um novo cadastro do mesmo aparelho
reativa o registro existente e renova suas credenciais. No frontend, a lista é
separada por `modo_kiosk`: APK, último sync e comando remoto pertencem apenas aos
terminais fixos.

O schema 14 inclui `tablet_offline_referencias_snapshot`, uma fotografia
imutável das referências efetivamente usadas em cada provisionamento. Triggers
impedem alteração e exclusão dessas provas. `revogar_dispositivo()` bloqueia
novas autenticações sem apagar o histórico; `excluir_dispositivo()` recusa a
exclusão quando há batida, provisionamento ou snapshot protegido.

### Portal do funcionário

O portal usa sessão individual vinculada ao funcionário. Toda consulta filtra o
próprio `funcionario_id` no servidor. O frontend não recebe autoridade para
escolher outro colaborador. Espelho, ciência, contestação, aviso e vale possuem
registro auditável.

O mesmo limite vale para a batida de ponto. Registro unitário, lote offline e
consulta de recibo exigem a permissão persistida atual de bater ponto; o servidor
fixa o funcionário a partir da sessão e rejeita tentativa de usar outro ID. A
origem confiável é derivada como `portal` nos dois modos, inclusive quando a fila
offline é reenviada.

O reconhecimento facial do portal emite token v2 vinculado ao identificador do
aparelho, funcionário, UUID e `data_hora_local`. O servidor aceita a entrega
só valida a captura contra o horário original; uma demora de rede posterior não
troca o evento nem cria prazo de descarte da fila. O servidor aceita a entrega
posterior somente desses mesmos dados, aplica a marcação em `registros_ponto` e
só então devolve recibo oficial. Sem `status_aplicacao=aplicado`,
`registro_ponto_id` e `campo_ponto`, o cliente não trata a batida como concluída.

O hub do portal combina documentos, comprovantes e linha do tempo. Solicitações
cadastrais não alteram o cadastro diretamente: entram na Central de Trabalho e
exigem decisão de RH. Operadores veem o valor somente após checagem de escopo, e
a aprovação atualiza o dado oficial dentro da transação auditada. Dados
sensíveis ficam mascarados até reautenticação curta,
e a tela offline não armazena informação pessoal. Tokens de comprovante são
opacos e a consulta pública retorna apenas situação, protocolo e data.

### Operadores, perfis e Central de Trabalho

Permissão define a operação; `usuario_escopos` define sobre quais setores ou
funcionários ela pode ocorrer. `gestor_setor` falha fechado quando não há setor
configurado. RH, gestor, financeiro, suporte e auditoria entram em uma home
coerente com o perfil, alimentada pela Central de Trabalho. A central reúne
ponto incompleto, justificativas, contestações, alertas, falhas de jobs,
pendências faciais e backup, mantendo prioridade, responsável, SLA e histórico.
O corte operacional padrão é `2026-07-01`: ocorrências anteriores e itens de
funcionários inativos são finalizados automaticamente e permanecem somente no
histórico. A data pode ser alterada por `FOLHA_PONTO_CENTRAL_START_DATE`.

### Backup

`backup_service.backup_db()` usa a API de backup do SQLite, fecha a cópia,
descriptografa uma cópia temporária, executa `integrity_check` e
`foreign_key_check`, calcula SHA-256 e só então publica o arquivo com manifesto.
Restauração sem manifesto/checksum é recusada, salvo override explícito para
legado. O envio automático por Google Drive foi cancelado em 03/11/2026;
o pacote completo cifrado exige custódia da chave e teste de recuperação
em ambiente isolado.

A restauração pelo painel valida integridade e chaves estrangeiras antes de
substituir o banco, cria um backup pré-restauração, pausa o worker, esvazia
requisições concorrentes, aplica migrações formais e registra a restauração na
auditoria do banco restaurado. Se a validação posterior falhar, o banco anterior
é reposto antes da janela de manutenção terminar.

## Dados e segurança

Dados que formam uma instalação recuperável:

- `dados/folha_ponto.db`;
- `.env` e `config.ini`;
- fotos, biometria e `documentação/`;
- `runtime/keys/android/` e APKs publicados;
- backup criptografado validado.

As tabelas novas armazenam timestamps ISO em UTC. Valores legados sem offset são
interpretados como `America/Sao_Paulo`, sem uma conversão destrutiva em massa.
Valores monetários novos de funcionário, ajustes e fechamento têm centavos
inteiros como representação autoritativa; colunas `REAL` permanecem somente
para compatibilidade durante a migração.

Nunca registrar valores secretos em documentação, saída de teste, commit ou
captura. As minutas jurídicas continuam pendentes até aprovação formal.

## Testes

| Categoria            | Evidência                                                                |
| -------------------- | ------------------------------------------------------------------------ |
| unidade/serviço      | cálculo e regras isoladas                                                |
| integração Flask     | autorização, contratos, banco e compatibilidade                          |
| arquitetura          | ausência de JS inline, CSS inline e consumo legado                       |
| navegador Playwright | login, Registro de Ponto, Ponto Facial, Analytics, Configuração e portal |
| manual               | capturas reais em banco demonstrativo, incluindo pareamento temporário   |

Comandos de fechamento registrados na fonte de desenvolvimento anterior
(não executáveis integralmente nesta cópia sem a suíte e o Git):

```powershell
& .\.venv\Scripts\python.exe -m pytest -q
git diff --check
& .\.venv\Scripts\python.exe scripts\auditar_apis.py --check
```

O workflow anteriormente documentado era `.github/workflows/ci-cd.yml`, mas
esse arquivo, `.git` e `tests/` não estão neste checkout em 03/11/2026. Assim,
os gates históricos de Black, Pylint, mypy, segurança, cobertura, JavaScript,
CSS, Windows, Docker e APKs não são reproduzíveis aqui. Não repetir seus
resultados como validação atual. O verificador
`scripts/dev/check_release_identity.py` também não está nesta cópia.

O histórico de homologação anterior está no [changelog](../CHANGELOG.md).

Evidência histórica da revisão de 13/08/2026: suíte completa 890/890 — 888
testes principais em 128,52 s, 1 teste demo em 4,40 s e 1 teste em navegador
real em 14,87 s. O total inclui 8 contratos direcionados do portal/dispositivos
e 7 testes direcionados do painel. JavaScript, CSS e CSP foram aprovados;
`pip check` não apontou inconsistências; `pip-audit` não encontrou
vulnerabilidades conhecidas; Bandit não registrou achados de severidade alta; e
`assembleDebug` passou nos dois APKs. A validação usou Node.js portátil
`22.23.2`, e a dependência de produção `cryptography` está fixada em `50.0.0`.
Assinatura, publicação e homologação em aparelho real continuam pendentes.

Para reconstruir o manual, use `scripts/dev/iniciar_demo_manual.ps1`, execute
`scripts/dev/gerar_manual_usuario_pdf.py` e finalize com
`scripts/dev/parar_demo_manual.ps1`. O banco demo é recriado em cada execução e
o dispositivo temporário precisa terminar ausente ou revogado.

## Como ampliar sem quebrar contratos

1. implemente a regra em `servicos/`;
2. mantenha persistência em `modelos/`;
3. exponha contrato novo em `/api/v1/` com envelope padronizado;
4. adicione teste de autorização, sucesso e erro;
5. consuma a v1 no módulo JavaScript da página;
6. atualize o catálogo com `scripts/auditar_apis.py`, enriqueça `/api/docs`
   quando houver schema específico e revise o documento operacional aplicável;
7. execute teste focado, navegador e suíte completa;
8. somente então publique.

## Documentos relacionados

- [Operação e continuidade](DOCUMENTACAO_GERAL.md)
- [Manual do usuário](MANUAL_USUARIO_FOLHA_PONTO.html)
- [Catálogo atual da API](API_CATALOGO_ATUAL.md)
- [Atualização dos APKs](PROCEDIMENTO_ATUALIZACAO_ROLLBACK_APK.md)
- [Modo quiosque](PROCEDIMENTO_MODO_QUIOSQUE_TERMINAL.md)
