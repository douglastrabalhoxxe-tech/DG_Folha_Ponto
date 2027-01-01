# Operação e arquitetura

Este documento contém somente informações duráveis para manter o Folha Ponto.
Detalhes implementados das APIs ficam na documentação interativa `/api/docs`.
O inventário real fica em [API_CATALOGO_ATUAL.md](../../API_CATALOGO_ATUAL.md).
As minutas jurídicas ficam em [juridico/](../../juridico/README.md).
A decomposição completa das camadas, diretórios e fluxos está em
[ESTRUTURA_SISTEMA.md](../../ESTRUTURA_SISTEMA.md). O manual operacional ilustrado
está em [MANUAL_USUARIO_FOLHA_PONTO.html](../../manual/GESTAO.md),
edição vigente do manual. O PDF antigo foi retirado para evitar instruções
desatualizadas.

## Componentes

| Componente              | Responsabilidade                                                |
| ----------------------- | --------------------------------------------------------------- |
| `app.py`                | criação e inicialização da aplicação Flask                      |
| `nucleo/`               | banco, autenticação, integridade, criptografia e infraestrutura |
| `modelos/`              | leitura e gravação no SQLite                                    |
| `servicos/`             | regras de ponto, folha, portal, analytics, backup e facial      |
| `rotas/`                | páginas HTML e endpoints JSON                                   |
| `templates/`, `static/` | interface administrativa, portal e terminal                     |
| `scripts/windows/`      | instalação, serviços e diagnóstico no Windows                   |

Produção usa Waitress na porta `5000`, supervisionado pelo serviço
`FolhaPontoService`. O acesso externo passa pelo serviço `cloudflared`.

## Dados que devem ser preservados

- `dados/folha_ponto.db`;
- `.env` e `config.ini`;
- `dados/funcionarios_fotos/` e `dados/tablet_biometria/`, quando existentes;
- `documentação/` com anexos dos funcionários;
- `runtime/keys/` para continuidade dos APKs;
- APKs publicados em `runtime/apk/`;
- pelo menos um backup criptografado validado em `dados/backup/`.

Não são dados permanentes: caches Python, `.pytest_cache`, `htmlcov`, arquivos
`.coverage`, relatórios de teste, bancos demo, logs antigos e pastas
`runtime/backup-*`.

## Perfis e superfícies

- **Administrador/RH:** painel principal, cadastros, ponto, fechamento,
  relatórios, analytics, auditoria e configurações.
- **Operadores especializados:** home por perfil e Central de Trabalho; o
  conjunto de permissões define o que pode ser feito e o escopo define os
  setores/funcionários alcançáveis. A fila começa em 01/07/2026; registros
  anteriores e funcionários inativos ficam finalizados no histórico.
- **Funcionário:** portal individual para mês, espelho, ponto, perfil, avisos,
  contestação e ciência.
- **Quiosque fixo:** terminal dedicado para reconhecimento facial e batida no
  posto, sem obra/local e com um unico acesso nativo as configuracoes.
- **Ponto móvel:** batida autorizada com identificação de aparelho e obra/local.

Permissões são verificadas no servidor. Ocultar um item de menu não substitui
controle de acesso na rota.

## Regras de origem do ponto

Cada horário possui origem própria (`entrada1`, `saida1`, `entrada2`,
`saida2`, `entrada3`, `saida3`) e histórico independente.

| Origem            | Exibição na justificativa/relatório            |
| ----------------- | ---------------------------------------------- |
| Quiosque fixo     | não aparece; consultável pelo ícone do horário |
| Ponto móvel       | campo, dispositivo e obra/local                |
| Portal funcionário | origem `portal`, funcionário identificado pela face |
| Relógio importado | identificação do relógio                       |
| Ajuste manual     | horário anterior/novo, usuário e justificativa |

Na tela de ponto, a inclusão ou alteração manual de horário solicita a
justificativa uma única vez na confirmação, sem exigir observação prévia do
turno incompleto. Isso inclui o primeiro horário lançado no dia por
RH/administrador. O motivo fica associado ao horário no histórico e na auditoria.
Implementação revisada estaticamente em 09/09/2026; testes funcionais desta
alteração ainda não executados.

Uma batida que não puder ser associada com segurança a um campo oficial entra
na fila de divergências em `Ponto Facial > Batidas`. Casos futuros devem ser
resolvidos sem deslocar horários entre turnos.

Batidas em aparelho móvel sempre nascem pendentes. A aprovação exige confirmação
administrativa e registra `revisado_por`, `revisado_em`, tipo de decisão,
aparelho, funcionário e obra/local. Esses dados aparecem na grade de Batidas e
na Auditoria como `REVISAO_PONTO_MOVEL`. Somente o quiosque fixo cadastrado com
modo terminal pode aplicar automaticamente, identificado como
`sistema:kiosque_fixo`.

No Portal do Funcionário, a origem não vem do payload: o servidor a deriva da
sessão e grava `portal` tanto no envio online quanto na retomada offline. As
rotas unitária, em lote e de recibo consultam a permissão atual de bater ponto.
O funcionário registrado pode ser diferente do titular da sessão: a identidade
da batida facial é validada pelo reconhecimento vinculado ao dispositivo, UUID
e horário da captura. Uma permissão antiga presente no cookie não substitui a
autorização persistida atual.

A batida facial do portal recebe token de reconhecimento v2 vinculado ao
funcionário, dispositivo, UUID e `data_hora_local`. O mesmo UUID e horário podem
ser entregues depois de uma falha de rede, mas não podem ser trocados por outro
evento. A validade é conferida contra a captura e o horário originais, não contra
o instante posterior em que a rede permitiu o envio. A interface só confirma a
conclusão depois de o servidor aplicar a
marcação em `registros_ponto` e devolver o recibo oficial; sem recibo aplicado,
o registro permanece pendente e consultável pelo mesmo UUID.

## Ponto facial

O quiosque fixo usa reconhecimento facial local provisionado e pacote assinado,
grava primeiro em fila cifrada e sincroniza em segundo plano pela LAN ou pela
internet. O envio ocorre em lotes idempotentes de até dez itens e cada batida só
sai do aparelho depois de um recibo oficial que confirme
`status_aplicacao=aplicado`, `registro_ponto_id` e `campo_ponto`. A fila é
persistente, não possui TTL de descarte e usa UUID idempotente. O fluxo atual
usa somente a foto facial cadastrada; relógio, armazenamento e cache do aparelho
não devem ser alterados para forçar estados offline.

As referencias faciais permanecem gravadas no Kiosque Fixo. Enquanto o pacote
local estiver valido e pronto, nao ha consulta repetitiva a cada abertura,
reconexao ou batida. O servidor e consultado no provisionamento inicial, na
recuperacao de pacote ausente ou invalido e quando o operador usa `Atualizar
faciais locais` para buscar cadastros novos ou alterados. A mensagem da acao
manual informa a quantidade disponivel ou o erro; a escolha silenciosa entre
LAN e internet nao e apresentada como atualizacao concluida. Internet e rede
local podem ser habilitadas separadamente, com pelo menos um destino ativo.
Na v23, atualizar o pacote não inicializa o ONNX/YuNet/SFace: primeiro baixa,
valida, grava e relê as referências, e o motor facial continua carregado sob
demanda na captura. O cache de sessão usa o fingerprint dos modelos, não o ID
do pacote. A integração nativa usa um `operation_id` por atualização, inicia o
timeout somente depois de escolher o servidor e ignora callback tardio ou
cancelado.

A seleção entre LAN e internet continua valendo para ponto e referências
faciais. A descoberta e o download de novas versões do próprio APK não usam essa
seleção: consultam sempre `https://example.com`.

Para GPS fixo, a pagina mantem o mesmo iframe do Google Maps enquanto as
coordenadas nao mudarem. O WebView respeita o cache HTTP padrao dos recursos
externos; isso reduz recargas, mas nao transforma o Google Maps em mapa offline.

Procedimento de instalação e bloqueio do aparelho:
[PROCEDIMENTO_MODO_QUIOSQUE_TERMINAL.md](../../PROCEDIMENTO_MODO_QUIOSQUE_TERMINAL.md).

## APKs

Existem dois pacotes independentes:

- Portal do Funcionário: `com.example.folhaponto`;
- Kiosque Fixo: `com.example.folhaponto.ponto`.

A versão publicada e o SHA-256 devem ser obtidos do painel e dos arquivos de
release, não copiados para documentação permanente. A chave de assinatura em
`runtime/keys/` é crítica e precisa de cópia externa segura.

Em 03/11/2026, a fonte declara Kiosque Fixo `1.0.0-interno.31`
(`versionCode 31`) e Portal `1.0.0-interno.8` (`versionCode 8`). Os dois APKs
correspondentes estão em `runtime/apk/`; seus SHA-256 e o estado de publicação
constam no [procedimento de atualização](../../PROCEDIMENTO_ATUALIZACAO_ROLLBACK_APK.md).
O catálogo do código aponta para esses arquivos, mas a publicação HTTP e a
versão instalada em aparelho real não foram conferidas nesta rodada.
Em 23/09/2026, o usuário confirmou a homologação da versão operacional anterior;
isso não homologa o APK v31.

O histórico de homologação das versões anteriores está no
[changelog](../../../CHANGELOG.md), separado da versão atual.

## Portal do Funcionário

O portal mantém cinco destinos principais e concentra informação complementar
sem criar novos menus. A home oculta cartões sem conteúdo e prioriza ações
reais. No espelho, um dia incompleto abre justificativa já preenchida e mostra o
protocolo e o estado do tratamento no próprio dia.

O perfil reúne documentos, comprovantes e a linha do tempo das solicitações.
Telefone, e-mail, endereço, PIX e contato de emergência continuam sem edição
direta: o funcionário abre uma solicitação cadastral, e RH decide na Central de
Trabalho com auditoria. O tratamento apresenta funcionário, campo, valor atual,
valor solicitado, justificativa e protocolo antes da decisão. O valor solicitado
só é revelado a operador dentro do escopo; a aprovação aplica o cadastro oficial
na mesma transação da auditoria.
CPF, PIX e valores sensíveis ficam mascarados até uma
reautenticação curta por senha. A caixa de entrada unifica avisos, decisões,
espelhos e pendências. Sem rede, o service worker entrega somente uma tela
neutra, sem armazenar dados pessoais em cache.

Ponto, contestação e justificativa podem gerar comprovante de protocolo com
token opaco. A página pública confirma apenas o mínimo necessário e não expõe
CPF, salário, marcações ou conteúdo de anexos. Downloads privados continuam
exigindo a sessão do próprio funcionário.

### Painel de dispositivos

A lista operacional mostra somente dispositivos ativos e os separa em
`Terminais fixos` e `Dispositivos de uso comum`. APK, último sync e solicitação
remota de sincronização pertencem apenas à tabela dos terminais fixos; aparelhos
comuns não exibem essas colunas nem essa ação. Revogar remove o aparelho da lista
e dos indicadores operacionais, mas preserva o registro e as batidas para
auditoria. Cadastrar novamente o mesmo identificador reativa o mesmo ID e emite
novo pareamento, sem duplicar nem apagar o histórico.

O schema 14 do domínio de dispositivos mantém um snapshot biométrico histórico
e imutável para cada provisionamento offline. Revogar um aparelho invalida sua
credencial para novas operações, mas não apaga batidas, provisionamentos ou
provas anteriores. A exclusão física é recusada quando existe qualquer desses
históricos protegidos; a ação operacional correta é revogar.

Procedimento completo:
[PROCEDIMENTO_ATUALIZACAO_ROLLBACK_APK.md](../../PROCEDIMENTO_ATUALIZACAO_ROLLBACK_APK.md).

## Backup

`servicos/backup_service.py` cria cópia consistente do SQLite e criptografa o
arquivo quando a chave está configurada. O diretório padrão é
`dados/backup/`.

Na restauração pelo painel, o sistema pausa o worker, abre uma janela de
manutenção, valida descriptografia, `integrity_check` e chaves estrangeiras,
cria um backup anterior, substitui a base, aplica migrações e valida novamente.
Falha posterior provoca rollback automático. Em recuperação manual, com o
painel indisponível, pare o serviço antes de manipular o arquivo.

O envio automático por Google Drive foi cancelado pelo usuário em 03/11/2026.
O pacote completo manual de `scripts/windows/backup_sistema.ps1` usa
AES-256-GCM, requer chave independente e pode ser restaurado em diretório
isolado. O responsável informou ter conferido manualmente a proteção e a
recuperação operacionais; esta sessão só executou teste sintético, sem observar
pacote real, custódia da chave ou restauração isolada.

Registro histórico: restauração formal documentada em 16/07/2026 a partir de
um download do serviço então utilizado:

- 447 arquivos conferidos, sem diferenças;
- backup `backup_folha_20260716_113952.db.enc` descriptografado;
- `PRAGMA integrity_check`: `ok`;
- `PRAGMA foreign_key_check`: nenhuma divergência;
- 58 tabelas restauradas;
- aplicação inicializada com healthcheck e login HTTP 200;
- cofre da chave Android presente na cópia restaurada.

Resultado técnico em
`dados/backup/validacao_restauracao_20260716.json`. O arquivo citado não foi
localizado neste checkout em 03/11/2026. A previsão antiga de teste em
16/10/2026 não comprova que ele ocorreu.

Backup de fechamento da versão 3.3.0 gerado em 17/07/2026:

- arquivo `backup_folha_20260717_124404.db.enc`;
- SHA-256 `3b538e01da772c4d2d383a7d71be21db0dd11a02251b6f273c0a6dcd7883a759`;
- 59 tabelas, `PRAGMA integrity_check=ok` e nenhuma divergência de chave
  estrangeira.

Backup final após a retirada das APIs antigas e o fechamento técnico de
20/07/2026:

- arquivo `backup_folha_20260720_124528.db.enc`;
- SHA-256 `817fa5f6736b720c97d6aa5374fe36fee0650698f826a5fa984b0f1ce070a1ab`;
- 65 tabelas, `PRAGMA integrity_check=ok` e nenhuma divergência de chave
  estrangeira;
- arquivo temporário de validação removido após a conferência.

## Segurança

- sessões, CSRF e permissões são aplicados no servidor;
- dados sensíveis e observações de ponto usam os mecanismos de criptografia e
  integridade do projeto;
- nunca registre segredos em Markdown, logs ou commits;
- não exponha banco, fotos, biometria, anexos ou chaves em pasta pública;
- termos jurídicos em `docs/juridico/` são minutas até aprovação formal.

## Analytics e organização das telas

Os menus administrativos e Analytics usam cartões compactos no desktop e uma
grade de duas colunas no celular, sem rolagem lateral. Telas densas são divididas
em seções, mas continuam carregando os mesmos dados e ações. KPIs Analytics podem
ser abertos por clique, Enter ou Espaço e preservam os filtros presentes na URL.

O Ponto Facial usa o mesmo componente de áreas. Tabelas do portal viram cards
no celular, e a busca global aceita setas, Enter e Escape. Toast, confirmação e
coleta de observação são componentes acessíveis compartilhados entre painel,
portal e terminal.

Anomalias são sinais para conferência humana. Além de jornada, repetição e
concentração, o painel pode apontar distância GPS quando a precisão for de até
250 metros e excesso de ajustes manuais. A resposta informa regra e evidência;
ela não reprova ponto nem conclui fraude automaticamente.

Cada anomalia possui uma chave estável no período e pode ser classificada como
`confirmada`, `falso_positivo` ou `inconclusiva`. A decisão registra responsável,
parecer, usuário revisor e data/hora. Confirmação e falso positivo encerram o
item como tratado; inconclusiva mantém o caso em análise. Toda alteração também
gera evento em `auditoria_log`, sem modificar automaticamente o registro de
ponto, o cadastro ou a folha.

As regras automáticas de assiduidade, absenteísmo e horas extras usam a meta
vigente de `analytics_metas`; uma configuração específica do departamento tem
precedência sobre a regra geral. Gestores recebem apenas alertas, auditorias e
itens da Central de Trabalho pertencentes aos seus setores. Um ID direto de
outro setor também é negado no servidor.

## Saúde técnica e telemetria

`/sistema/saude` concentra o acompanhamento técnico em três seções. Além de
banco, backup e checklist operacional, a tela apresenta:

- chamadas, erros 4xx/5xx, taxa de erro e P95 das rotas `/api/v1/` na janela
  recente configurável (15 minutos por padrão); uma rota só gera alerta após
  cinco amostras, evitando que aquecimento ou uma chamada isolada seja tratado
  como gargalo;
- rotas v1 com maior latência observada;
- estado e contadores da fila de jobs;
- hits, misses e eficiência do cache;
- quantidade, caminho, método e última ocorrência de tentativas feitas contra
  APIs já removidas.

Os acumuladores do processo reiniciam com o servidor, mas snapshots operacionais
ficam em `telemetria_snapshots`. Falhas atuais, resolvidas e históricas são
separadas; um erro antigo não mantém sozinho a instância degradada. O endpoint protegido
`/api/v1/system/telemetry` consulta o histórico ou força nova captura. A Saúde
Técnica mantém essas informações dentro do próprio sistema, sem depender de
serviço externo de alertas. O histórico de uso das rotas antigas permanece em
`api_legacy_usage`; novas tentativas após a retirada também aparecem em
`/api/v1/system/metrics`.

`/live` comprova vida do processo e `/ready` valida banco e migrações. Login e
health exibem versão, commit curto, estado da árvore, PID e boot, impedindo que
instâncias diferentes sejam confundidas sob o mesmo número de versão.

Assets estáticos textuais negociam gzip diretamente com clientes compatíveis;
fontes compactadas, binários, PDFs e respostas operacionais não entram nessa
regra. No fechamento de 20/07/2026, o Lighthouse mobile autenticado reduziu a
transferência inicial de aproximadamente 1.007 KiB para 330 KiB e registrou 89
em desempenho, 100 em acessibilidade, 100 em boas práticas e 100 em SEO.

## Manutenção

Validação mínima após mudança:

```powershell
& <pasta do sistema>\.venv\Scripts\python.exe -m py_compile app.py
& <pasta do sistema>\.venv\Scripts\python.exe -m pytest -q
git diff --check
```

O teste Playwright em `tests/test_browser_smoke.py` inicia um banco
demonstrativo isolado, abre um Chromium real e valida Registro de Ponto, Ponto
Facial, Configurações, Analytics e portal do funcionário. Nenhuma captura ou
teste de navegador usa o banco de produção.

O histórico da validação de 14/08/2026 está no [changelog](../../../CHANGELOG.md).
Os testes de versões anteriores não validam automaticamente a v31.

Estado histórico da revisão de 13/08/2026:

- suíte completa aprovada: 890/890 — 888 testes principais em 128,52 s, 1 teste
  demo em 4,40 s e 1 teste em navegador real em 14,87 s;
- incluídos no total: 8 contratos direcionados do portal/dispositivos e 7 testes
  direcionados do painel;
- frontend: JavaScript, CSS e CSP aprovados;
- dependências verificadas: `cryptography==50.0.0`, `pip check` sem
  inconsistências e `pip-audit` sem vulnerabilidades conhecidas;
- segurança estática: Bandit sem achados de severidade alta;
- Android verificado: `assembleDebug` aprovado nos APKs Portal do Funcionário e
  Kiosque Fixo;
- ferramenta de validação: Node.js portátil `22.23.2`, sem dependência de
  execução para o backend Flask;
- pendente: builds assinados, publicação e homologação em aparelho real.

### Reconstrução do manual ilustrado

```powershell
& .\scripts\dev\iniciar_demo_manual.ps1
& .\.venv\Scripts\python.exe .\scripts\dev\gerar_manual_usuario_pdf.py
& .\scripts\dev\parar_demo_manual.ps1
```

O inicializador recria `runtime/manual-demo/folha_ponto_demo.db`, sem acessar o
banco ativo. Durante a captura, o gerador autoriza `Marina Costa`, cria um
pareamento de uso único para o Kiosque demonstrativo, captura o Portal do
Funcionário e confirma a exclusão ou revogação do dispositivo no bloco `finally`.
O resultado esperado é 41 PNGs, o HTML e o PDF. A geração deve falhar se o
servidor não exibir o banner de dados fictícios.

## API v1

O catálogo executável contém todas as rotas reais. A interface Swagger recebe
automaticamente toda rota e operação v1 registrada no Flask; contratos manuais
complementam parâmetros, schemas e exemplos específicos. Os schemas centrais
documentam envelope, erro, funcionário, ponto, anomalia, dispositivo,
configuração e saúde, inclusive exemplos e o header `X-API-Version`. A consistência pode ser
verificada sem alterar arquivos por:

```powershell
& .\.venv\Scripts\python.exe scripts\auditar_apis.py --check
```

Consulte `API_CATALOGO_ATUAL.md` para o inventário completo e `/api/docs` para
os contratos interativos.

Todos os consumidores mantidos no repositório usam `/api/v1/`. As rotas antigas
foram retiradas do mapa público em 20/07/2026; `/api/docs` permanece como a
interface de documentação. O adapter de implementações antigas foi removido;
handlers compartilhados são congelados no bootstrap e publicados pelo contrato
v1. A tabela `api_legacy_usage` foi preservada apenas como evidência histórica
da janela de migração.

Diagnóstico dos serviços:

```powershell
Get-Service FolhaPontoService, cloudflared
Invoke-WebRequest http://127.0.0.1:5000/health -UseBasicParsing
Invoke-WebRequest https://example.com/login -UseBasicParsing
```

Após validar, remova relatórios, caches, bancos demo e backups manuais usados
durante a manutenção.

## Transferência para outro computador

Copie o projeto com os dados permanentes listados acima. No computador novo:

1. confira `.env`, `config.ini` e caminhos absolutos;
2. execute `scripts/windows/instalar_dependencias.ps1`;
3. instale os serviços Windows como Administrador;
4. valide e opere somente por `dist/FolhaPontoTray.exe`;
5. valide banco, fotos, biometria, APKs e acesso externo;
6. somente depois desative a máquina anterior.
