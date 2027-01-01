# Aplicativos Android: publicar, atualizar e voltar

Há dois aplicativos internos, distribuídos pela própria empresa:

| Aplicativo | Uso | Identificador | Versão no código |
|---|---|---|---|
| Portal do Funcionário | Celular de cada pessoa | `br.com.dgprojetos.folhaponto` | 1.0.0-interno.8 (código 8) |
| Kiosque Fixo | Aparelho da empresa | `com.example.folhaponto.ponto` | 1.0.0-interno.31 (código 31) |

A versão publicada e o SHA-256 que valem são os mostrados em **Ponto Facial > APK e sincronização**. A versão do código não prova o que está instalado em cada aparelho.

## Antes

1. Faça uma cópia de segurança e veja se a **Saúde técnica** está normal.
2. Confira se a chave de assinatura está em `runtime/keys/android` e se há cópia segura fora do servidor.
3. Guarde a versão atual e o SHA-256 dela. Em `runtime/apk`, mantenha a atual e a anterior.
4. Use só arquivo de distribuição assinado. Versão de teste (debug) não vai para aparelhos.
5. **Sincronize todas as batidas pendentes.**

## Gerar o Kiosque Fixo

No Windows, com o Android SDK e a chave:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/windows/gerar_apk_kiosque_offline.ps1
```

O script inclui a tela e os modelos faciais, grava o APK em `runtime/apk` e cria o arquivo `.sha256`. Fotos e referências de funcionários não entram no pacote.

## Publicar

Coloque o arquivo assinado em `runtime/apk` e confira na tela de APK a versão e o SHA-256.

- O Portal pode ser baixado em `/apk`, sem login. O endereço entrega a maior versão publicada.
- O Kiosque e o Portal também podem ser baixados pelo painel, por administrador.
- O Kiosque procura versão nova depois do pareamento e a cada 6 horas, sempre no endereço público fixo gravado no aplicativo. Isso não depende da escolha entre rede local e internet para as batidas.

O aparelho confere o SHA-256 e a assinatura antes de instalar. Em aparelho comum, o Android ainda pede a confirmação de uma pessoa.

## Atualizar um aparelho

1. Confirme que a fila está vazia. Com batida pendente, o Kiosque bloqueia a atualização.
2. Instale por cima. **Não desinstale nem limpe os dados.** Pelo cabo, use `adb install -r arquivo.apk`.
3. Abra o aplicativo e confira o pareamento.
4. Use **Atualizar faciais locais** e espere a quantidade.
5. Faça uma batida com internet e outra sem.
6. Feche e abra o aplicativo: a batida sem internet precisa continuar na lista.
7. Ligue a rede, sincronize e veja se o horário entrou no ponto da pessoa.
8. Confira a versão no painel e clique em **Registrar atualização OK**.

Uma mensagem de sucesso do servidor não basta. Confira a batida no registro de ponto.

## Voltar à versão anterior

1. Não faça isso com batidas pendentes.
2. Confira o SHA-256 do arquivo antigo.
3. Instale o arquivo. O Android pode recusar um código de versão menor. Nesse caso, gere uma versão nova com o conteúdo anterior.
4. Sincronize, repita o teste das duas batidas e clique em **Registrar rollback OK**.

Desinstalar apaga a fila e o pareamento. Só faça isso com a fila comprovadamente vazia.

## Chave de assinatura

Sem a mesma chave, o Android não atualiza o aplicativo instalado. Guarde o arquivo `.jks`, o nome da chave e as senhas em cofre, com cópia fora do servidor e um responsável definido. Nunca coloque senha em documento, log ou Git.

## Aceite

Cada versão precisa de um aceite próprio:

- **técnico:** arquivo, assinatura, instalação e volta conferidos;
- **operacional:** uso real confirmado;
- **jurídico:** política aplicável aprovada pelo responsável.

Aceite de uma versão não vale para outra.
