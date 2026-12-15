# Pré-CI no Kaggle

O pré-CI executa a suíte sintética no Kaggle privado. O portão exige 100% de
linhas e ramos para app, nucleo, servicos, modelos e rotas, com testes
executados e sem falhas, erros ou casos pulados.

## Preparação

Use a branch teste ou uma branch test/ para o PR. Publique o commit antes de
validar e confira a árvore de trabalho com git status --short.
No Windows, inclua C:\Program Files\Git\bin no PATH da sessão se necessário.
Use a CLI Kaggle autenticada e defina KAGGLE_USERNAME com sua conta.

O pacote offline contém Python 3.12, modelos públicos com hashes fixados e as
dependências de requirements.lock. Prepare esses arquivos em D:\temp antes de
enviar. A internet permanece desativada no notebook. Use somente código
necessário, dependências e dados sintéticos.

## Execução e revisão

Consulte --help em prepare_offline.py e sync_kaggle.py. Use --dry-run para
revisar os caminhos incluídos e --run com o pacote offline para enviar ao Kaggle.
Confirme o commit e os totais de testes e de cobertura na saída.
O notebook e o dataset são exclusivos da execução e devem ser excluídos ao fim.
Registre no PR o resultado antes de integrar em teste.
