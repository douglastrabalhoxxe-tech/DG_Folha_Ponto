# Manual do terminal de ponto

Para quem instala e acompanha o aparelho da empresa. Há dois modos:

| Modo | Uso | A batida entra no ponto |
|---|---|---|
| Quiosque fixo | Aparelho preso em um local, usado por todos | Sozinha |
| Aparelho móvel | Celular ou tablet que muda de lugar | Depois da aprovação do gestor |

## Cadastrar o aparelho

1. No painel, abra **Ponto Facial > Dispositivos** e cadastre nome e identificador único.
2. Para o quiosque, marque como terminal exclusivo e salve a localização fixa.
3. Anote o código de pareamento que o sistema gerar.
4. No aparelho, abra o terminal, informe o identificador e o código e toque em **Autorizar tablet**.

O código tem 8 dígitos, vale 5 minutos e serve uma vez. A tela do aparelho ainda fala em 4 dígitos: digite o código inteiro mostrado no painel. Se ele vencer, gere outro. Depois de 5 erros, aguarde 1 minuto.

![Parear o terminal](imagens/terminal-parear.png)

## Liberar as pessoas

1. Em **Ponto Facial > Funcionários**, autorize quem pode usar o terminal.
2. Em **Biometria facial**, cadastre uma foto de frente, com boa luz e um só rosto.
3. No quiosque, abra as configurações e toque em **Atualizar faciais locais**. Espere aparecer a quantidade ou o erro.

Repita o passo 3 quando alguém entrar, sair ou trocar a foto.

## Bater o ponto

1. A pessoa fica de frente para a câmera.
2. O terminal mostra o nome. Ela confere e confirma.
3. A tela mostra que a batida foi salva, e a lista dos últimos pontos é atualizada.

Quem não usa o rosto pode registrar sem câmera, conforme a orientação do RH.

## Sem internet

O quiosque reconhece o rosto no próprio aparelho, guarda a batida cifrada e envia quando a conexão volta, em grupos de até 10. A batida só sai da fila depois que o servidor confirma que entrou no ponto.

**Enquanto houver pendência, não limpe os dados, não desinstale e não troque de aparelho.**

Para acelerar o envio, toque em **Sincronizar pendentes** no aparelho ou use **Solicitar sincronização** no painel. O pedido feito pelo painel pode levar até 5 minutos, com o aplicativo aberto e conectado.

## Trocar ou retirar um aparelho

1. Confirme que não há batidas pendentes.
2. Em **Dispositivos**, clique em **Revogar**.

O histórico continua guardado. Aparelho com batidas não pode ser excluído. Para voltar a usá-lo, cadastre o mesmo identificador.

## Problemas comuns

| Situação | O que fazer |
|---|---|
| Não reconhece a pessoa | Melhore a luz, confira a foto e atualize as faciais locais |
| A pessoa não está liberada | Autorize em Ponto Facial > Funcionários |
| Código recusado | Gere outro e use em até 5 minutos |
| Câmera não abre | Libere a câmera. No navegador, o endereço precisa ser HTTPS |
| Pendências não diminuem | Confira a rede, abra o aplicativo e sincronize |
| Aviso para aguardar 3 minutos | A batida anterior já foi registrada |

A preparação completa do aparelho está em [Modo quiosque](../PROCEDIMENTO_MODO_QUIOSQUE_TERMINAL.md).
