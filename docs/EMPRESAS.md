# Empresas

> O painel está pronto no código, mas ainda não foi instalado em nenhum computador.

O **Painel de empresas** é um sistema à parte, com endereço, banco, chaves e login próprios. Ele só cria e acompanha empresas; não tem ponto, funcionários nem relatórios. O sistema principal e cada empresa funcionam sem depender dele.

O usuário `admin` do painel é o dono do sistema. O `admin` de cada empresa existe só no banco dela e não entra no painel nem nas outras empresas.

No painel, informe o nome e clique em **Criar empresa**. O sistema cria:

- o banco de dados da empresa, vazio e separado dos demais;
- as chaves de segurança, geradas só para ela;
- o endereço, a partir do nome: "Padaria do João LTDA" vira `padaria-do-joao`;
- o usuário `admin`, com uma senha provisória que aparece uma única vez e precisa ser trocada no primeiro acesso.

CNPJ, logo e demais dados são preenchidos depois, em Configurações, dentro da própria empresa. Se a senha for perdida, use **Nova senha** na lista: a anterior deixa de valer e as sessões do `admin` são encerradas.

## Como funciona

A tela só registra o pedido. Quem cria e mantém as empresas no ar é um serviço à parte, o supervisor (`scripts/empresas.py servir`), um por servidor. O painel e cada empresa rodam em processos próprios, que só atendem o próprio servidor. O painel fica em `painel.localhost:5098` ou, com o site, em `painel.meusite.com.br`. Se uma cair, ele a liga de novo; as outras não são afetadas.

Se a criação falhar no meio, o que foi criado é desfeito e a tela oferece **Tentar de novo**. Uma pasta que já existia nunca é aproveitada nem apagada.

## O que separa uma empresa da outra

| Item | Separação |
|---|---|
| Banco, fotos, biometria, documentos, logo e logs | pasta própria |
| Backup completo | arquivos e chave próprios de cada empresa |
| Chaves de sessão, campos, backup, auditoria, quiosque e fotos | geradas por empresa, em `config/` da pasta dela |
| Banco trocado ou de outra empresa | a empresa não liga, e a restauração do backup é recusada |
| Chaves e banco do sistema principal | o painel e as empresas não os leem; do `.env` só são usadas as variáveis abaixo |
| Pacote completo, caminhos e atalhos do Windows | só no sistema principal |

O programa, os APKs e os modelos de reconhecimento facial são os mesmos para todas. No servidor, os processos usam a mesma conta do sistema operacional.

## Configuração

Variáveis do `.env` do servidor. Depois de alterá-las, reinicie o serviço de empresas.

| Variável | Uso |
|---|---|
| `FOLHA_PONTO_EMPRESAS_DIR` | Pasta das empresas. Padrão: ao lado do sistema, com `_empresas` no nome |
| `FOLHA_PONTO_EMPRESAS_DOMINIO` | Site próprio, como `meusite.com.br`. Cada empresa fica em `empresa.meusite.com.br` |
| `FOLHA_PONTO_EMPRESAS_CADDY` | Caminho do programa Caddy, que o supervisor liga e configura |
| `FOLHA_PONTO_EMPRESAS_HTTPS` | `tunel` (padrão) ou `caddy` |

Sem o site, o endereço é `http://empresa.localhost:<porta>` e só abre no próprio servidor. Ao configurar o site, todas passam para o endereço novo, sem recriar nada.

## Instalar no Windows

No PowerShell como Administrador:

```powershell
.\scripts\windows\instalar_servico_empresas.ps1
```

O instalador cria o painel e mostra o endereço, o usuário e a senha provisória dele, uma única vez. Se perder a senha: `python scripts/empresas.py nova-senha`. O sistema principal não é alterado; pedidos feitos na tela antiga dele não viram empresas.

## Publicar na internet

1. Registre o site e deixe o DNS dele no Cloudflare.
2. Instale o Caddy (`-ComSite` no Windows) e preencha `FOLHA_PONTO_EMPRESAS_DOMINIO` e `FOLHA_PONTO_EMPRESAS_CADDY`.
3. Escolha a entrada:
   - **`tunel`**: crie no Cloudflare Tunnel o endereço `*.meusite.com.br` apontando para `http://127.0.0.1:5100`. Não é preciso abrir portas no roteador.
   - **`caddy`**: em servidor com IP público, aponte `*.meusite.com.br` para ele e libere as portas 80 e 443. O Caddy emite os certificados.

O endereço geral (`*`) é criado uma vez. Empresa nova não exige mexer no DNS.

## Instalar na nuvem (Linux)

1. Instale o sistema como em [Instalação no Linux](INSTALACAO_E_OPERACAO.md#linux).
2. Crie a pasta das empresas, com dono igual ao usuário do serviço e permissão `0700`.
3. Com o usuário do serviço e `FOLHA_PONTO_EMPRESAS_DIR` apontando para essa pasta, rode `python scripts/empresas.py painel` e anote o primeiro acesso.
4. Preencha `scripts/linux/folha-ponto-empresas.service.template`, copie para `/etc/systemd/system/folha-ponto-empresas.service` e ligue com `systemctl enable --now folha-ponto-empresas`.

Para mudar de servidor, pare o serviço, leve a pasta das empresas inteira, que inclui o painel (`_painel`), e ligue no novo.

## Suspender e reativar

**Suspender** desliga a empresa em poucos segundos: ninguém entra nem bate ponto. Os dados continuam guardados e o backup diário também. Com o site publicado, o endereço mostra um aviso de acesso suspenso. **Reativar** a põe de volta com os mesmos dados e senhas.

## Backup

Uma vez por dia, com a empresa no ar, o supervisor faz um backup completo dela em dois arquivos de mesmo nome:

| Arquivo | Conteúdo | Pasta padrão, dentro da pasta das empresas |
|---|---|---|
| `.dados` | banco, fotos, biometria, documentos, logo e ajustes, cifrados com uma chave usada só naquele backup | `_backups/<empresa>` |
| `.chaves` | essa chave e as chaves da empresa | `_chaves/<empresa>` |

O arquivo de chaves só abre com o **código de recuperação**, mostrado uma única vez ao criar a primeira empresa. O servidor não guarda o código, por isso nem quem copiar os dois arquivos lê os dados. **Sem o código, o backup não abre.** Guarde-o fora do servidor.

Se perder o código com o servidor funcionando, use **Gerar outro código**: um backup novo é feito em seguida. Os anteriores continuam pedindo o código antigo.

São guardados os 7 backups mais recentes de cada empresa. Para resistir à perda do disco, mude as pastas para outro disco ou copie as duas para fora do servidor:

| Variável | Uso |
|---|---|
| `FOLHA_PONTO_EMPRESAS_BACKUP_DIR` | Pasta dos arquivos `.dados` |
| `FOLHA_PONTO_EMPRESAS_BACKUP_CHAVES_DIR` | Pasta dos arquivos `.chaves` |

### Restaurar

No mesmo servidor, suspenda a empresa antes. Em um servidor novo, instale antes o painel.

```
python scripts/empresas.py restaurar CAMINHO.dados CAMINHO.chaves
```

O programa pede o código, confere os arquivos, o banco e as chaves, e só então põe a empresa no lugar. Ela volta suspensa; clique em **Reativar**. A pasta que existia é guardada com o nome `_antes_...` e nunca é apagada: confira a empresa e depois remova a pasta, que tem dados pessoais. Se algo não conferir, tudo fica como estava.

O banco da empresa também tem o backup diário comum, feito por ela mesma e visível em Configurações.

## Remover uma empresa

Ainda não há botão, para evitar perda de dados. Para tirar do ar, use **Suspender**. A remoção é manual, inclui os backups e deve respeitar os prazos de guarda dos registros de ponto e a LGPD.
