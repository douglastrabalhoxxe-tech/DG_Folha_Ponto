# Procedimento — Modo quiosque do Terminal (Kiosque Fixo)

Atualizado em: 2026-08-14

## Objetivo

Preparar aparelho Android dedicado para o APK `Kiosque Fixo`, reduzindo saida
acidental do app, notificacoes e captura de tela.

**Nao confundir com o APK Portal do Funcionario:** o Kiosque e para batida no
posto (`/tablet/ponto`); o Portal e para o colaborador consultar mes, espelho e
avisos (`/app/funcionario`).

## Proteções aplicadas pelo APK

No projeto `android/folha-ponto-terminal-apk`:

- WebView nativa imersiva com tela, runtime ONNX e modelos YuNet/SFace
  empacotados no APK;
- abertura independente do Flask, da LAN e do Cloudflare;
- fila facial offline persistente, cifrada e assinada no armazenamento do
  aparelho, sem TTL de descarte;
- operacao local-first: a batida e confirmada no armazenamento seguro do
  aparelho e o envio pela LAN ou internet e agendado em poucos segundos, sem
  bloquear a tela de confirmacao;
- envio em lotes de ate dez batidas, com recibo individual e exclusao local
  somente depois de o servidor confirmar a aplicacao em `registros_ponto`, com
  ID e campo oficial;
- deteccao de troca de rede, prioridade para LAN, heartbeat adaptativo e
  suspensao temporaria de destinos com falhas repetidas;
- atualizacao do APK bloqueada enquanto a fila local tiver batidas pendentes;
- painel local com os cinco pontos mais recentes, exibindo nome, horario e
  status; essa lista e mantida cifrada no aparelho;
- campo de obra/local ausente no Kiosque Fixo e um unico acesso nativo as
  configuracoes, sem engrenagem duplicada na pagina;
- mapa do GPS fixo sem recarga quando a coordenada salva permanece igual; o
  WebView usa a politica HTTP padrao de cache para os recursos do Google Maps;
- `FLAG_SECURE` (dificulta captura/gravacao de tela);
- tela sempre ligada enquanto o app estiver ativo;
- `excludeFromRecents`;
- `lockTaskMode=if_whitelisted`: o APK chama `startLockTask()` somente quando a
  politica Android/DPC autoriza explicitamente o pacote. Em aparelho comum,
  permanece imersivo sem solicitar fixacao de tela.

## Estado desta alteracao

- **Implementado no codigo-fonte:** batida com uma unica foto cadastrada; envio
  automatico em poucos segundos apos a persistencia local e na
  reconexao; retentativas com backoff; sincronizacao manual; e painel local
  cifrado com os cinco registros mais recentes, incluindo nome, horario e
  status. Tambem esta implementado o comando remoto solicitado pelo painel
  `Ponto Facial`, consultado pelo APK a cada cinco minutos e respondido com o
  resultado do processamento.
- **Build de distribuição preparado:** Kiosque Fixo `1.0.0-interno.31`
  (`versionCode 31`), release assinado e certificado compatível com a v26. O
  caminho padrão do catálogo passa a apontar para a v31 após o reinício manual
  do servidor. A publicação no Portal e a validação em aparelho permanecem
  pendentes nesta sessão.
- **Homologação operacional anterior:** em 23/09/2026, o usuário confirmou
  homologação dos fluxos offline e facial da versão operacional anterior; essa
  evidência não valida o APK v31.
O histórico de homologações anteriores está no [changelog](../CHANGELOG.md).

## Conexoes de internet e rede local

O APK abre sempre a tela empacotada. A batida do quiosque fixo usa o
reconhecimento facial local ja provisionado, grava primeiro na fila cifrada e
mostra a confirmacao sem aguardar o servidor. Nas configuracoes, internet e rede
local podem ser ativadas de forma independente, com pelo menos um destino
ativo. Somente os destinos habilitados sao consultados. Se todos os destinos
habilitados falharem, a batida continua preservada no aparelho. Os valores
iniciais sao:

- internet: `https://example.com`;
- rede local: `http://10.0.0.199:5000`.

Mantenha pressionado o icone de configuracao no canto superior direito e
confirme o bloqueio do aparelho para alterar, testar e salvar os enderecos. O
endereco de internet exige HTTPS. Um endereco HTTP so e
aceito no campo local quando usa IP privado (`10.x`, `172.16-31.x` ou
`192.168.x`). Depois de salvar, o APK testa novamente os dois servicos sem
recarregar a tela a partir deles.

A escolha do destino de rede pertence a conectividade. Ela nao confirma, por si
so, que os cadastros faciais foram consultados ou atualizados.

O mesmo dialogo mostra a versao instalada e o botao `Verificar atualizacao do
APK`. A verificacao manual informa quando a versao atual ja e a publicada; se
houver uma nova, inicia o download validado pelo mesmo fluxo automatico.

A verificacao e o download de versoes do APK usam sempre
`https://example.com`. Esse endereco fixo e independente dos
destinos LAN/internet selecionados para batidas e atualizacao das referencias
faciais.

Antes de verificar, baixar ou instalar uma atualizacao, o APK consulta a fila
local. Se houver batidas pendentes, a atualizacao e bloqueada e o operador deve
sincroniza-las primeiro. A verificacao e repetida imediatamente antes da
instalacao para impedir que uma nova batida fique presa durante a troca de
versao.

O shell interno mantem a origem HTTPS historica
`example.com`, mas seus arquivos sao lidos do APK. Isso preserva
o contexto seguro da camera e tambem o `IndexedDB`, as chaves e as batidas
pendentes de versoes anteriores. Somente as APIs passam pela ponte nativa.

Ao instalar esta versao sobre a anterior, nao desinstale nem limpe os dados do
app. A atualizacao preserva pareamento, chaves e fila. Se o IP do servidor
mudar, atualize o campo de rede local no icone de configuracao.

## Sincronizacao das batidas e painel recente

A fila e consultada primeiro no proprio aparelho. Quando existe pendencia, uma
nova batida agenda o envio em poucos segundos; a abertura do APK e a reconexao
da LAN ou internet tambem antecipam a tentativa. Falhas usam intervalos
progressivos com pequena variacao entre aparelhos, ate o limite de cinco
minutos. O ciclo de seguranca verifica a fila local a cada cinco minutos, mas nao
faz requisicao ao servidor quando ela esta vazia. O operador tambem pode usar
`Sincronizar pendentes` a qualquer momento.

Quando houver varias pendencias, o aparelho envia blocos de no maximo dez
batidas. Cada item conserva seu UUID e so sai da fila depois de um recibo
`aplicado` que inclua `registro_ponto_id` e `campo_ponto`. Nao existe expiracao
por idade ou TTL: falha de rede, fechamento do APK ou passagem do tempo nao
autoriza descarte. Se uma resposta de `POST` for perdida, o Android nao repete o mesmo
envio imediatamente em outro endereco; a proxima tentativa consulta o estado de
forma idempotente. Isso evita duplicidade sem descartar registros.

A fila usa AES-GCM v2 com chave persistente do armazenamento local. Ela nao
depende da validade temporal da credencial de rede. Quando o servidor emite uma
credencial atual, o app migra e rele todas as pendencias antes de confirmar a
troca; falha nessa conferencia preserva credencial e fila anteriores.

O painel do quiosque exibe somente os cinco pontos mais recentes, com nome do
funcionario, horario e status de cada registro. Essa lista operacional fica
cifrada no aparelho e permite confirmar visualmente a batida sem consultar o
servidor. O status diferencia, por exemplo, um registro ainda pendente de outro
ja confirmado pelo servidor.

### Solicitacao remota pelo painel Ponto Facial

Um administrador autorizado pode usar `Solicitar sincronizacao` no dispositivo
correspondente do painel `Ponto Facial`. Esse acionamento nao abre uma conexao
direta com o Android: o servidor registra um comando pendente e o APK consulta
esse comando por uma requisicao leve a cada cinco minutos. Quando recebe o
comando, o APK antecipa a sincronizacao da fila cifrada e reporta o resultado ao
servidor; o painel apresenta os estados pendente, recebido, concluido ou erro,
com o horario conhecido.

A coluna e a acao de solicitacao remota aparecem somente em `Terminais fixos`,
junto com `APK` e `Ultimo sync`. Dispositivos de uso comum ficam em tabela
separada e nao oferecem essas tres operacoes de acompanhamento.

Esse comando complementa o envio automatico e o botao manual do proprio
quiosque. Ele nao restaura conectividade, nao acorda um APK
fechado e nao garante execucao imediata: o aparelho precisa estar aberto,
pareado, autenticado e com acesso a um dos servidores. Em condicoes normais, o
comando pode levar ate cinco minutos para ser consultado, alem do tempo de envio
das batidas. A consulta sem comando nao envia a fila e evita transformar cada
batida em uma requisicao ao servidor.

Enquanto a aba administrativa estiver visivel, o painel recebe eventos
autenticados em conexoes curtas e atualiza os dados com debounce. Ao ocultar a
aba, a conexao e fechada; um polling de contingencia a cada dois minutos e usado
somente quando os eventos nao estiverem disponiveis. Alertas distinguem fila
realmente reportada pelo aparelho de estado ainda desconhecido.

## Atualizacao manual de funcionarios e biometrias

Os modelos de execucao YuNet/SFace fazem parte do APK e mudam somente em uma
nova versao tecnica. As referencias dos funcionarios ficam gravadas de forma
persistente no aparelho e sao usadas localmente nas batidas. Enquanto o pacote
local estiver valido e pronto, o APK nao consulta cadastros faciais novamente a
cada batida, abertura ou reconexao.

O servidor e consultado no provisionamento inicial ou quando o pacote local
estiver ausente, invalido ou precisar ser recuperado. Fora dessas condicoes, a
consulta para buscar cadastros novos ou alterados depende da acao manual do
operador.

Quando RH cadastrar, remover ou alterar uma biometria, o operador deve abrir as
configuracoes nativas e usar `Atualizar faciais locais`. Essa acao:

- procura um dos servidores habilitados sem mostrar `Conectado pela rede local`
  ou `Conectado pela internet` como se isso fosse a atualizacao;
- consulta os funcionarios com biometria cadastrada e renova o pacote local;
- informa `OK` com a quantidade de cadastros faciais disponiveis no aparelho,
  inclusive zero quando a consulta valida nao retornar referencias;
- informa `ERRO` quando nao houver rede, nenhum destino habilitado responder ou
  o servidor nao confirmar a consulta;
- preserva os cadastros locais anteriores quando a consulta falhar.

Na v23, a atualizacao valida, grava e rele o pacote antes da mensagem de sucesso,
mas nao carrega ONNX/YuNet/SFace. O motor e inicializado somente quando houver
captura facial e e reutilizado pelo fingerprint dos modelos. Cada tentativa tem
um `operation_id`; o timeout so comeca depois da escolha do servidor, e resposta
tardia/cancelada nao pode concluir outra tentativa. Cliques repetidos usam a
mesma operacao em andamento.

Nunca limpe os dados do app enquanto houver batidas pendentes ou antes de
confirmar que as referencias locais podem ser reprovisionadas.

## Mapa e localizacao fixa

Depois de salvar uma localizacao fixa, o Kiosque Fixo reutiliza as mesmas
coordenadas sem solicitar o GPS novamente. A pagina so altera o `src` do iframe
do Google Maps quando latitude ou longitude mudarem; para a mesma coordenada, o
iframe existente permanece carregado. O WebView usa `LOAD_DEFAULT`, portanto os
recursos externos obedecem ao cache HTTP normal do Google Maps.

Essa reutilizacao reduz recargas, mas nao e um mapa offline permanente: o
Google Maps ainda pode acessar a rede quando o cache expirar ou o proprio
provedor exigir revalidacao.

## Atualizacao automatica

O APK consulta a publicacao do `Kiosque Fixo` depois do pareamento e a cada seis
horas, sempre por `https://example.com`. Quando encontra uma versao
diferente, baixa o APK pela mesma origem publica, confere o SHA-256 publicado e
entrega o pacote ao instalador do Android. Nao ha fallback para o endereco LAN
na atualizacao do APK; a LAN continua disponivel para ponto e referencias
faciais conforme a configuracao operacional.

- Em aparelho configurado como Device Owner, a atualizacao pode ser instalada
  silenciosamente pela politica corporativa.
- Em aparelho comum, download e validacao sao automaticos, mas o Android exige
  confirmacao final do usuario para instalar aplicativos internos.
- O pacote novo deve estar assinado pela mesma chave do APK instalado; o Android
  rejeita automaticamente uma assinatura diferente.

O Portal do Funcionario usa TWA e recebe automaticamente as telas e regras web
publicadas. Uma alteracao no proprio invólucro Android ainda depende da
confirmacao de instalacao do sistema, salvo quando o aparelho tambem for
gerenciado por MDM/Device Owner. No Portal, a tela `Preferencias` compara a
versao instalada com a publicada e disponibiliza o APK Android autenticado
quando houver atualizacao. Navegador e PWA continuam recebendo a interface web
sem baixar APK.

## Homologacao minima em aparelho real

As homologações anteriores estão no [changelog](../CHANGELOG.md). Os itens
abaixo formam a homologacao minima recorrente para cada versão publicada.

1. Instalar o APK `Kiosque-Fixo` assinado com a chave interna.
2. Parear o dispositivo no painel `Ponto Facial`.
3. Ativar `Terminal exclusivo` no painel para o dispositivo.
4. Abrir o app e validar:
   - abre em tela cheia com os dois servidores desligados;
   - com a internet desligada e o Wi-Fi local ativo, usa o IP local;
   - com LAN e internet desligadas, reconhece e salva a batida no aparelho;
   - o botao `Testar` confirma internet e rede local separadamente;
   - apenas um acesso nativo as configuracoes e nenhum campo de obra/local;
   - batida facial local-first com GPS fixo (fluxo principal);
   - acionar `Atualizar faciais locais`, confirmar que o servidor e consultado e
     que a mensagem final apresenta a quantidade ou um erro, sem confundir a
     conexao LAN/internet com o resultado;
   - repetir a exibicao da mesma coordenada e confirmar que o iframe do mapa nao
     e recarregado; mudar a coordenada e confirmar a atualizacao do mapa;
   - fila offline com contador visivel e sem opcao publica para apaga-la;
   - painel local limitado aos cinco pontos mais recentes, com nome, horario e
     status, inclusive depois de fechar e reabrir o APK;
   - envio automatico em poucos segundos depois da batida quando houver acesso
     por LAN ou internet;
   - retomada automatica ao abrir o APK ou recuperar a conexao, com backoff em
     falhas e sem requisicoes de sincronizacao quando a fila estiver vazia;
   - ciclo local de seguranca a cada cinco minutos e comando manual
     `Sincronizar pendentes`;
   - no painel `Ponto Facial`, solicitar a sincronizacao do dispositivo e
     confirmar a transicao de pendente para recebido e concluido, ou erro com
     indicacao operacional, em ate cinco minutos com o APK aberto e online;
   - confirmar que uma consulta remota sem comando pendente nao envia a fila;
   - botao Home/Recentes limitado (com Device Owner) ou pin de tela.
5. Registrar data, IMEI/patrimonio, local e responsavel no inventario.

## Operacao local-first e contingencia de rede

O quiosque deve permanecer conectado sempre que possivel, mas a resposta da
batida nao depende da latencia da rede. Uma unica foto e usada para reconhecer
o funcionario no aparelho. Depois da persistencia cifrada e da releitura da
fila, a tela informa `salvo no aparelho`; a aplicacao no ponto oficial ocorre na
sincronizacao em segundo plano e exige recibo do servidor.

O reconhecimento usa somente a foto facial cadastrada do funcionario. A foto da
batida e mantida apenas pelo tempo necessario para a confirmacao e para compor o
registro cifrado pendente; a interface deve limpa-la ao retornar para a tela
inicial.

O horario informado pelo quiosque fixo nao recebe a classificacao de horario
suspeito. Essa classificacao e calculada somente quando a origem autenticada da
requisicao e o Portal do Funcionario. A origem e definida pelo servidor a partir
da sessao; o navegador nao pode se autodeclarar como portal ou quiosque.

### GPS temporario para grupo no Portal do Funcionario

No Portal do Funcionario, a primeira captura valida de GPS cria uma janela de
ate 10 minutos no mesmo navegador/aparelho. Durante essa janela, as proximas
batidas podem reutilizar somente as coordenadas, a precisao e o horario original
da captura. Nome, login, foto e identidade do funcionario nao fazem parte dessa
janela; cada batida continua identificada separadamente.

O navegador guarda a janela apenas em `sessionStorage`. O servidor aceita o
reuso somente quando a origem autenticada e `portal`, a captura nao esta no
futuro e a expiracao nao ultrapassa 10 minutos. O registro recebe justificativa
auditavel indicando captura inicial ou localizacao compartilhada. O quiosque e
o APK nao usam essa janela e continuam com a politica de GPS fixo.

Tanto a batida imediata quanto o reenvio da fila do Portal do Funcionario
preservam a origem `portal`, definida pela sessao. Antes de registrar lote,
batida ou consultar recibo, o servidor confirma a permissao atual de bater ponto.
O funcionario reconhecido pode ser diferente do titular da sessao; a batida
facial continua vinculada ao funcionario, dispositivo, UUID e horario da captura.

O token de reconhecimento v2 liga o funcionario e o aparelho ao UUID e ao
horario original. A mesma batida pode chegar depois de uma interrupcao de rede,
porque a validade e conferida no instante original da captura, e nao no horario
posterior da entrega. Alteracao de UUID ou horario invalida o token. O portal so mostra conclusao
quando a marcacao foi aplicada em `registros_ponto` e o recibo oficial informa
`status_aplicacao=aplicado`, `registro_ponto_id` e `campo_ponto`.

## Revogacao e recadastro de dispositivos

Ao revogar um aparelho, confirme que ele desapareceu da lista operacional. O
registro, as batidas e os demais historicos permanecem preservados para
auditoria. Para voltar a usar o mesmo aparelho, cadastre novamente exatamente o
mesmo identificador unico: o sistema reativa o mesmo ID e emite novo pareamento,
sem criar outro registro. Depois, repita provisionamento e homologacao antes de
retornar o terminal ao uso.

O schema 14 preserva snapshot biometrico historico e imutavel de cada
provisionamento. Revogacao bloqueia novos usos e mantem batidas/provas antigas.
Se existir batida, provisionamento ou snapshot protegido, a exclusao fisica do
dispositivo e recusada; use revogacao.

Preparacao obrigatoria:

1. Instalar os modelos/runtime com
   `scripts/windows/instalar_modelos_reconhecimento_facial.ps1` no servidor.
2. No painel `Ponto Facial`, deixar o aparelho como `Terminal exclusivo`, com
   `GPS fixo` e coordenadas salvas.
3. Regenerar o PIN se o terminal ainda usar um pareamento antigo. O PIN e usado
   uma vez; o navegador recebe uma credencial forte e o servidor guarda apenas o
   hash.
4. Nas configuracoes nativas, usar `Atualizar faciais locais` e aguardar a
   mensagem `OK` com a quantidade disponibilizada no aparelho.
5. Conferir que os funcionarios autorizados possuem referencia SFace ativa.
   Quem nao estiver no pacote local deve ter a biometria conferida pelo RH e a
   atualizacao manual repetida.

Teste controlado, sem alterar o relogio do aparelho:

1. Fazer uma batida conectada e confirmar imediatamente a mensagem de registro
   salvo no aparelho.
2. Desligar apenas Wi-Fi/dados do quiosque e iniciar nova captura.
3. Capturar uma unica foto e conferir a identificacao e a foto temporaria na
   tela de confirmacao.
4. Conferir a mensagem de batida salva na fila segura; nao limpar dados/cache do
   app durante a contingencia.
5. Restaurar LAN ou internet e confirmar que a reconexao inicia o envio
   automaticamente em poucos segundos. Usar `Sincronizar pendentes` para validar
   tambem o fluxo manual; em um teste separado, validar a retentativa com
   backoff. Para validar o terceiro
   acionamento, deixar uma batida pendente, usar `Solicitar sincronizacao` no
   painel `Ponto Facial` e acompanhar o comando ate o resultado reportado pelo
   APK.
6. No painel e no ponto oficial, validar uma unica batida aplicada com o horario
   original. A evidencia permanece auditavel e sinaliza que o horario nasceu
   offline. Repetir o mesmo UUID deve reutilizar o registro existente. Confira
   explicitamente `status_aplicacao=aplicado`, `registro_ponto_id`, `campo_ponto`
   e o horario em `registros_ponto`; contador local zerado, isoladamente, nao e
   criterio de aceite.

Se o provisionamento estiver ausente/expirado, a chave local for perdida, o GPS
fixo mudar ou a fila nao sincronizar, mantenha o aparelho online e acione o RH.
Nao apague armazenamento nem regenere o pareamento enquanto houver batidas
pendentes; a regeneracao revoga o pacote offline anterior.

## Device Owner / MDM (recomendado para quiosque real)

1. Reset de fabrica do aparelho corporativo.
2. Provisionar como Device Owner (Android Enterprise / MDM da empresa).
3. Incluir o pacote `com.example.folhaponto.ponto` na whitelist de
   Lock Task Mode.
4. Bloquear instalacao de apps de terceiros e captura de tela pela politica.
5. Definir saida administrativa (PIN do MDM / desprovisionamento).

## Saida administrativa

Sem Device Owner, encerre a fixacao de tela pelo gesto/PIN configurado no
Android. Se o aparelho continuar preso ao fluxo, a recuperacao pode ser feita
por:

1. desinstalar/reinstalar APK via ADB autenticado; ou
2. limpar dados do app e revogar o dispositivo no painel.

Com Device Owner, usar o fluxo do MDM para sair do Lock Task Mode.

## Criterio de conclusao

- APK autonomo assinado; resposta local-first validada; fila cifrada preservada
  durante queda de rede; envio automatico em poucos segundos e na reconexao,
  retentativa com backoff e sincronizacao manual confirmados no ponto oficial; solicitacao
  remota confirmada de ponta a ponta, com estado e resultado no painel; consulta
  vazia confirmada sem envio da fila; painel dos cinco pontos recentes validado;
  consulta facial manual confirmada com quantidade e erro; mapa fixo confirmado
  sem recarga para coordenada igual; foto temporaria removida ao voltar;
  procedimento documentado; aparelho real homologado e inventariado.

O aceite de versões anteriores não substitui a verificação da versão atual em
aparelho real. Registre o resultado de cada critério para a versão publicada.
