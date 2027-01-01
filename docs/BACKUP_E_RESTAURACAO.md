# Cópias de segurança e restauração

Uma cópia só serve se abrir. Teste a restauração em uma pasta separada pelo menos a cada mudança importante.

## Três tipos de cópia

| Tipo | O que leva | Quando |
|---|---|---|
| Automática do banco | Só o banco, cifrado | Todo dia, na hora configurada (padrão: 12h) |
| Pacote completo | Banco, configuração, chaves, fotos, biometria, anexos, logo própria, aplicativos e programa | Quando você pedir |
| Backup das empresas | Cada empresa criada pelo painel | Todo dia. Ver [Empresas](EMPRESAS.md#backup) |

> **Pacotes feitos antes desta versão não têm a pasta de anexos dos funcionários nem a de logo própria.** Guarde uma cópia à parte das duas até fazer um pacote novo.

O pacote procura os anexos em `FOLHA_PONTO_DOCUMENTACAO_DIR` ou, sem ela, em `documentação/`. Se o banco citar anexos e a pasta não existir, o pacote é recusado. Aberto em uma pasta nova, os anexos ficam sempre em `documentação/` e a logo em `branding/`.

Por padrão, ficam as 3 cópias automáticas mais recentes, no mesmo disco do sistema. **Leve uma cópia para outro disco ou lugar.** O sistema principal não faz isso sozinho.

## O que precisa sobreviver

- Banco `dados/folha_ponto.db`.
- `.env`, `config.ini` e a pasta `config/segredos`.
- Fotos, biometria e assinaturas em `dados/`.
- Pasta de anexos.
- `runtime/keys`, com a chave que assina os aplicativos Android.
- A chave do pacote completo, **guardada fora do pacote e fora do servidor**.

Sem as chaves, o banco restaurado não abre os campos cifrados.

## Copiar o banco

Em **Administração > Configurações > Sistema**, clique para criar a cópia. O arquivo `.db.enc` vem com um manifesto que guarda o tamanho e o SHA-256. Mantenha os dois juntos.

Antes de aceitar a cópia, o sistema abre uma versão temporária e confere a integridade do banco.

## Restaurar o banco

1. Avise as pessoas e escolha um horário sem batidas.
2. Em **Configurações > Sistema**, escolha o arquivo do computador ou do servidor.
3. Confirme.

O sistema confere o arquivo, faz uma cópia do banco atual, troca, aplica as mudanças que faltarem e confere de novo. Se algo falhar, o banco anterior volta. Cópia sem manifesto é recusada.

Depois, confira o login, um mês fechado, o ponto de hoje e os aparelhos.

## Pacote completo

Defina `FOLHA_PONTO_FULL_BACKUP_KEY` na sessão, com a chave guardada no seu cofre.

```powershell
.\scripts\windows\backup_sistema.ps1 -OutputDir E:\Copias
```

```bash
python scripts/full_backup_package.py create --base-dir /opt/folha-ponto --output-dir /mnt/copias
```

Para abrir, use sempre uma **pasta nova e vazia**:

```bash
python scripts/full_backup_package.py restore --package ARQUIVO.tar.gz.aesgcm --destination /tmp/teste-restauracao
```

Teste nessa pasta, em outra porta e sem internet, para não misturar com a produção. Apague-a no fim: ela tem dados pessoais.

## Trocar as chaves

`scripts/ops/trocar_chaves.py` troca as chaves e cifra tudo de novo. Não edite o `.env` à mão para isso.

| Ação | O que faz | Serviço |
|---|---|---|
| `ensaiar` | Testa tudo em uma cópia | Pode ficar ligado |
| `aplicar` | Troca de verdade | Precisa estar parado |
| `voltar` | Desfaz a última troca | Precisa estar parado |

```bash
python scripts/ops/trocar_chaves.py ensaiar --raiz /opt/folha-ponto --area /caminho/privado/troca
```

1. Faça o pacote completo e prove que ele abre.
2. Rode `ensaiar` e leia o resultado.
3. Se o ensaio apontar valores que a chave atual já não abre, pare e investigue. `--preservar-ilegiveis` mantém esses valores como estão.
4. Pare o serviço, rode `aplicar` e ligue de novo.
5. Confira o login, o ponto, as fotos e os aparelhos.
6. Retire `FOLHA_PONTO_SECRET_ANTERIOR` depois de 30 dias.

Guarde as chaves antigas enquanto houver cópias feitas com elas. A ferramenta ainda não atende às empresas criadas pelo painel.

## Cuidados

- Cópias têm dados pessoais. Restrinja a pasta e não envie por e-mail ou mensagem.
- Cópias anteriores à 3.3.48 podem ter salário sem cifra dentro do banco.
- Apague cópias conforme o prazo definido pela empresa e a [privacidade](PRIVACIDADE.md).
