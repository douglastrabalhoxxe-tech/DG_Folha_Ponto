# Política de segurança

## Relatar uma falha

Não abra uma issue pública com detalhes que permitam explorar a falha. Use o relato privado do GitHub (aba **Security > Report a vulnerability**), se estiver disponível, ou fale diretamente com o responsável pelo projeto.

Informe a versão, o ambiente, o que esperava, o que aconteceu e o impacto. Use dados inventados e diga o que foi testado e o que é suposição.

## O que pode ser testado

- Use uma cópia própria, com banco temporário e dados inventados.
- A empresa Teste (porta 5002) só pode ser testada com autorização.
- **A produção (porta 5001) está fora**, salvo autorização explícita e prévia do responsável.
- Não acesse, copie ou altere dados de pessoas.

O escopo inclui servidor, API, portal, quiosque, sincronização, banco, cópias e aplicativos Android.

## O que o sistema deve garantir

- Cada empresa usa os próprios caminhos, banco, chaves e arquivos.
- Documentos e dados do portal só abrem para a própria pessoa ou para quem tem permissão e escopo.
- Encerrar uma sessão corta o acesso. Ações com cookie respeitam a proteção CSRF.
- O ponto e suas alterações guardam autor, origem e histórico.
- Dado cifrado que não passar na conferência interrompe a leitura.
- A resposta de `/health` não prova que os registros estão íntegros nem que as empresas estão isoladas.

Os controles estão em [Segurança](docs/SEGURANCA.md).

## Dados e chaves

O repositório é público. Nunca versione dados reais, credenciais, chaves, certificados, fotos pessoais, telas com pessoas reais ou cópias de segurança. Segredos da verificação automática ficam nos segredos do GitHub Actions.

Chave exposta precisa ser **trocada**. Apagar o arquivo não basta. Use o [procedimento de troca](docs/BACKUP_E_RESTAURACAO.md#trocar-as-chaves).

Nenhuma exceção de risco foi aprovada neste documento. As dependências com alerta aberto estão em [Pendências](docs/PENDENCIAS.md#dependência-externa).
