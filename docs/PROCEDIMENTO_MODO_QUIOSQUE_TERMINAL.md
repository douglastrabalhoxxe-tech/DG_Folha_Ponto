# Modo quiosque do terminal

Como preparar um aparelho Android só para bater ponto com o Kiosque Fixo. O uso diário está no [manual do terminal](manual/TERMINAL.md).

O Kiosque é diferente do Portal do Funcionário, que fica no celular de cada pessoa.

## Como funciona

- A tela e o reconhecimento facial ficam dentro do aplicativo. Ele abre sem servidor e sem internet.
- A batida é gravada cifrada no aparelho e só depois enviada.
- Há um só rosto de referência por pessoa.
- A lista mostra os cinco últimos pontos, com nome, horário e situação.
- A tela fica ligada, em tela cheia, e dificulta capturas.
- As configurações têm um único acesso, pelo ícone no canto superior direito. Os controles ficam em uma faixa própria e não cobrem a tela do ponto.

## Preparar

1. Instale os [modelos faciais](INSTALACAO_E_OPERACAO.md#modelos-de-reconhecimento-facial) no servidor.
2. Atualize o Android, acerte data e hora automáticas e ligue na tomada.
3. Instale o APK assinado.
4. No painel, cadastre o aparelho como **Terminal exclusivo**, com **GPS fixo** e coordenadas salvas.
5. Faça o pareamento com o código do painel.
6. Nas configurações, informe os endereços do servidor e use **Testar**.
7. Autorize as pessoas e toque em **Atualizar faciais locais**. Espere o OK com a quantidade.

Para abrir as configurações, mantenha o ícone pressionado e confirme o bloqueio do aparelho.

| Destino | Regra |
|---|---|
| Internet | Precisa ser HTTPS |
| Rede local | Pode ser HTTP, mas só com endereço privado, como `http://192.168.0.10:5000` |

Os dois podem ficar ligados, e pelo menos um é obrigatório. Essa escolha vale para batidas e rostos. A atualização do aplicativo usa sempre o endereço público fixo.

## Travar o aparelho

Para impedir que alguém saia do aplicativo, use um aparelho gerenciado pela empresa (Device Owner ou MDM):

1. restaure o aparelho de fábrica e coloque-o no gerenciador;
2. autorize o pacote `com.example.folhaponto.ponto` no modo de tarefa bloqueada;
3. bloqueie a instalação de outros aplicativos;
4. defina quem pode sair do modo, e como.

Sem gerenciador, o aplicativo abre em tela cheia, mas uma pessoa ainda pode sair. A fixação de tela do Android ajuda.

## Envio das batidas

- O envio começa em poucos segundos e também quando a rede volta ou o aplicativo abre.
- Vai em grupos de até 10. Em caso de falha, as tentativas ficam mais espaçadas, até 5 minutos.
- Uma batida só sai da fila com o recibo de que entrou no ponto oficial.
- A fila não vence e não é apagada por idade.
- O pedido de sincronização feito no painel é consultado a cada 5 minutos, com o aplicativo aberto.

## Rostos

O aparelho não busca rostos a cada batida. Ele consulta o servidor no primeiro uso, quando o pacote local falta ou está inválido, e quando alguém toca em **Atualizar faciais locais**.

O resultado mostra a quantidade ou o erro. Se falhar, os rostos anteriores continuam valendo. “Conectado” quer dizer só que há rede, não que os rostos foram atualizados.

## Testar antes de liberar

- [ ] Abre com a internet e o servidor desligados.
- [ ] Reconhece a pessoa certa e recusa quem não está cadastrado.
- [ ] Salva uma batida com rede e outra sem rede.
- [ ] A batida sem rede continua depois de fechar e abrir.
- [ ] A fila é enviada quando a rede volta, com o horário original e sem duplicar.
- [ ] As batidas aparecem no ponto da pessoa.
- [ ] O pedido de sincronização do painel termina como concluído.
- [ ] A atualização dos rostos mostra a quantidade.
- [ ] O local salvo é o certo.
- [ ] Não dá para sair do aplicativo, se houver gerenciador.
- [ ] A foto da batida some ao voltar para a tela inicial.

Anote aparelho, local, versão, data e responsável no controle da empresa. Não use o documento público para isso.

## O que não fazer

- Limpar dados, desinstalar ou trocar o relógio com batida pendente.
- Gerar novo pareamento com batida pendente: isso invalida o pacote anterior.
- Colocar o mesmo identificador em dois aparelhos.
- Usar a versão de teste no dia a dia.

## Trocar ou retirar

Envie a fila, confira o ponto e revogue o aparelho. O histórico e a prova dos rostos usados ficam guardados, e a exclusão de aparelho com histórico é recusada. Para voltar a usar, cadastre o mesmo identificador e refaça o teste.
