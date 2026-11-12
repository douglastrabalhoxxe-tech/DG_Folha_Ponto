# Procedimento de atualizacao e rollback dos APKs internos

Este procedimento vale para os APKs internos distintos `Portal do Funcionario`
(consulta e ciencia no celular do colaborador) e
`Kiosque Fixo`, distribuidos somente pelo painel autenticado do sistema.

## Estado verificado em 03/11/2026

- **Fonte:** Kiosque Fixo `1.0.0-interno.31` (`versionCode 31`) e Portal do
  Funcionário `1.0.0-interno.8` (`versionCode 8`) nos respectivos Gradle.
- **Artefatos em disco:** `runtime/apk/Kiosque-Fixo-1.0.0-interno.31.apk`
  (SHA-256 `13e0a959763fb911672abc41350d617eaa0618394d8eb54990d7d7f00ba24b0b`)
  e `runtime/apk/Portal-do-Funcionario-1.0.0-interno.8.apk`
  (SHA-256 `812c1b7db6b4d8ee971042eefb6d9ca7a5db9493c0059490131f5e7f2a14a154`).
  O catálogo do código usa esses arquivos como padrão. O release v31 foi
  previamente registrado com assinaturas v1/v2/v3 e certificado igual ao da v26.
- **Publicação HTTP:** não conferida nesta rodada; arquivo no disco e caminho
  padrão no código não comprovam resposta do servidor após reinício.
- **Serviço após reinício:** `/health`, `/ready` e `/api/v1/system/health`
  responderam HTTP 200; `/tablet/ponto` respondeu HTTP 200 com a referência
  `1.0.0-interno.31`. Isso não verifica o download autenticado do APK.
- **Instalação e aceite por aparelho:** não conferidos para v31 nem para o
  Portal v8 nesta rodada. Registrar versão, aparelho e responsável na etapa
  de implantação, sem dados pessoais no documento compartilhado.
- **Homologação operacional anterior:** em 23/09/2026, o usuário confirmou a
  homologação das versões anteriores; essa evidência não valida o APK v31.

## Estado da revisao de 13/08/2026

- **Implementado:** Kiosque Fixo `1.0.0-interno.19` no projeto Android.
- **Validado:** suite completa 890/890 — 888 testes principais em 128,52 s, 1
  teste demo em 4,40 s e 1 teste em navegador real em 14,87 s. O total inclui 8
  contratos direcionados do portal/dispositivos e 7 testes do painel.
  JavaScript, CSS e CSP foram aprovados; `pip check` terminou sem
  inconsistencias; `pip-audit`, sem vulnerabilidades conhecidas; Bandit, sem
  achados de severidade alta; e `assembleDebug` passou nos dois APKs. A
  validacao usou Node.js portatil `22.23.2`, e `cryptography` esta fixada em
  `50.0.0`.
- **Pendente:** builds assinados, publicacao no servidor e homologacao em
  aparelho real.

Um APK debug comprova compilacao, mas nao esta autorizado para distribuicao
operacional. A versao efetivamente publicada continua sendo a exibida no painel,
acompanhada de hash e registro de aceite.

## 1. Antes de atualizar

1. Gere ou confirme um backup recente em `/configuracoes`.
2. Confira `/sistema/saude` e exporte o resumo tecnico em
   `/api/v1/system/health/export`.
3. Confirme que a chave interna esta em
   `runtime/keys/android/folha-ponto-internal.jks`.
4. Copie os APKs atualmente publicados para um arquivo externo criptografado,
   identificado com versao, data e SHA-256. Em `runtime/apk/`, mantenha apenas
   a versão atual e a versão reservada para rollback imediato: Kiosque Fixo
   v31 e v30, além do Portal v8.
5. Confira os hashes SHA-256 mostrados em `/tablet/piloto`.
6. Confirme que o artefato candidato e release assinado; nao publique o APK
   debug usado na validacao tecnica.

## 2. Distribuicao interna

O download direto do Portal do Funcionário fica em
<https://example.com/apk>, sem login. A rota escolhe a maior
versão `Portal-do-Funcionario-*.apk` em `runtime/apk/` e informa versão e
SHA-256 nos cabeçalhos. Para publicar uma nova versão, coloque somente o APK
release assinado e validado nesse diretório; a próxima requisição usará a
versão mais alta. Se houver um caminho de APK configurado fora desse diretório,
ele também entra na comparação quando segue o padrão de nome do Portal.
Em 03/11/2026, a rota pública respondeu HTTP 200 sem login; o download integral
da v8 teve SHA-256 idêntico ao arquivo publicado. Essa conferência prova o
endereço atual, sem antecipar a versão instalada nos aparelhos.

O download manual no painel deve ser feito apenas por usuario administrador:

- Portal: `/tablet/apk/android/download?apk=portal`;
- Kiosque Fixo: `/tablet/apk/android/download?apk=ponto`.

O endpoint retorna `X-APK-SHA256`. O hash baixado deve bater com o hash exibido
no painel.

No Kiosque Fixo atual, a consulta e o download automatico de uma nova versao usam
sempre a origem publica `https://example.com`, inclusive quando a
LAN estiver habilitada para as APIs operacionais. A autenticacao do dispositivo,
a validacao do SHA-256 e a assinatura continuam obrigatorias. A escolha LAN/
internet permanece independente e vale para ponto e referencias faciais.

Para gerar a versao assinada do Kiosque Fixo, incluindo o shell e os modelos
faciais de execucao:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/windows/gerar_apk_kiosque_offline.ps1
```

O script usa um cache Gradle isolado em `runtime/gradle-cache`, publica o APK em
`runtime/apk/` e grava o arquivo `.sha256` correspondente. As referencias
faciais dos funcionarios nao sao empacotadas; depois do provisionamento elas
permanecem no aparelho. O servidor e consultado no provisionamento inicial e na
recuperacao quando o pacote local estiver ausente ou invalido; com um pacote
valido e pronto, nao ha consulta repetitiva a cada abertura, reconexao ou batida.
Novos cadastros e alteracoes sao buscados pela acao `Atualizar faciais locais`
nas configuracoes nativas. O resultado deve informar quantidade ou erro; a
selecao de LAN/internet nao equivale a uma atualizacao concluida.
Na v23, essa acao nao inicializa ONNX/YuNet/SFace: ela baixa, valida, persiste e
rele o pacote, usando `operation_id` para separar timeout, cancelamento e
callback tardio. O motor e carregado apenas na captura facial.

## 3. Atualizacao em aparelho autorizado

Com ADB disponivel:

```powershell
D:\Android\sdk\platform-tools\adb.exe devices
D:\Android\sdk\platform-tools\adb.exe install -r <apk-portal-atual>
D:\Android\sdk\platform-tools\adb.exe install -r <apk-kiosque-atual>
```

Depois da instalacao:

1. abra o app;
2. nao limpe os dados ao atualizar uma instalacao existente;
3. execute pareamento/sync apenas se o aparelho ainda nao estiver pareado;
4. confira que a fila anterior continua visivel;
   a fila nao possui TTL de descarte e nao pode ser apagada por tempo decorrido;
5. use `Atualizar faciais locais` e aguarde a confirmacao com quantidade; em
   caso de erro, preserve os dados do app e corrija a conectividade antes de
   tentar novamente;
6. confira em `/tablet/piloto` se o aparelho informou a versao esperada;
7. registre a simulacao de atualizacao no bloco `Atualizacao e rollback dos APKs`.

Antes de considerar a atualizacao concluida, faca uma batida com rede e outra
sem rede. A batida offline deve continuar presente depois de fechar e reabrir o
app. Ao restaurar a rede ou usar `Sincronizar pendentes`, confirme que o mesmo
UUID recebeu recibo oficial com `status_aplicacao=aplicado`,
`registro_ponto_id` e `campo_ponto`, e que o horario entrou em
`registros_ponto`. Nao aceite apenas `POST 200` ou contador zerado como prova.

Se houver rotacao de credencial, a fila AES-GCM v2 deve ser migrada e relida
antes de a nova credencial ser salva. Qualquer falha preserva a credencial e as
pendencias anteriores.

## 4. Rollback

Se a nova versao falhar, recupere do arquivo externo os APKs que estavam
publicados antes da atualizacao e valide seus hashes:

```powershell
D:\Android\sdk\platform-tools\adb.exe install -r <apk-portal-anterior-validado>
D:\Android\sdk\platform-tools\adb.exe install -r <apk-kiosque-anterior-validado>
```

Depois:

1. abra o app antigo;
2. execute sync;
3. confirme no painel que a versao informada mudou;
4. registre a simulacao de rollback no bloco `Atualizacao e rollback dos APKs`;
5. mantenha a versao anterior no arquivo externo ate a nova versao ficar aceita.

Nao tente rollback enquanto houver batidas pendentes. A troca de pacote e
bloqueada pelo aplicativo para impedir que a fila fique inacessivel; primeiro
obtenha e confira os recibos oficiais.

## 5. Recuperacao da chave

Sem a chave `folha-ponto-internal.jks`, o Android nao permite atualizar os APKs
assinados ja instalados sem desinstalar o app. A recuperacao deve conferir:

- arquivo `.jks`;
- arquivo `.properties` local com alias e senhas;
- fingerprint SHA-256 documentado;
- backup externo criptografado da chave;
- responsavel pela custodia.

Nunca registrar senha da chave neste documento, em Git ou em logs.

## 6. Aceite final

Registrar no painel:

- aceite tecnico: TI confirma hash, assinatura, instalacao e rollback;
- aceite operacional: responsavel confirma uso real do ponto/portal;
- aceite juridico: responsavel confirma que politica aplicavel foi aprovada.

Cada nova versao exige um novo registro de validacao. Nao reutilize aceite de
uma versao anterior.

O registro operacional histórico da v24 permanece no [changelog](../CHANGELOG.md).
Ele não substitui a conferência da versão publicada e instalada atualmente.
