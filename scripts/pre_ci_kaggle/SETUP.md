# Pré-CI Kaggle V3

Este fluxo executa uma validação pré-CI isolada no Kaggle. A bateria cloud
canônica continua em `scripts/kaggle/`; este fluxo usa dataset/kernel separados
e slugs próprios (`dg-folha-ponto-pre-ci-src` e `dg-folha-ponto-pre-ci`).

## Pré-requisitos

- Python 3.12+ e Git no computador de origem.
- CLI Kaggle instalada e autorizada com uma credencial local ou
  `KAGGLE_API_TOKEN` no ambiente. Não grave tokens no repositório.
- Commit limpo na branch `teste`. O empacotador rejeita outra branch e cria o
  TAR com `git archive`; arquivos ignorados e não commitados não são enviados.
- `requirements.lock` versionado, com hashes, incluindo dependências runtime e
  de teste. O lock deste pacote é para Linux x86_64/Python 3.12.
- O gate segue o CI canônico: 100% de cobertura de linhas e branches para
  `app`, `nucleo`, `servicos`, `modelos` e `rotas`.

O runner remoto instala Python 3.12.16 e os modelos ONNX por downloads com
SHA-256 fixado. Usa o `tests/conftest.py` real do projeto: o snippet genérico de
isolamento do ZIP não deve ser copiado nem substituir esse arquivo.

## Validar e executar

Na raiz do repositório, no PowerShell:

```powershell
& .venv\Scripts\python.exe -m unittest discover -s scripts\pre_ci_kaggle\tests -v
& .venv\Scripts\python.exe scripts\pre_ci_kaggle\sync_kaggle.py --dry-run
& .venv\Scripts\python.exe scripts\pre_ci_kaggle\sync_kaggle.py --run
```

Em Linux, use o Python do ambiente virtual e os mesmos caminhos relativos com
separadores `/`.

`--dry-run` lista os arquivos commitados incluídos, verifica exclusões e
possíveis segredos e grava o pacote local em `.kaggle_stage/<nonce>/`; não faz
upload. Antes do upload, revise essa lista e os arquivos do commit. `--run`
solicita confirmação literal `sim`, envia o dataset privado e executa o kernel
privado. O resultado remoto valida hash/nonce/commit, testes não pulados e
100% de cobertura de linhas e branches. O runner fixa esse gate e rejeita
metadados que tentem reduzi-lo.

Não use `--push` nem `--merge-pr` sem autorização explícita separada. Esses
flags podem enviar commits ao GitHub e, no segundo caso, fazer merge de PR.
`--clean` apaga todo o diretório local `.kaggle_stage/`; use apenas quando não
precisar mais dos artefatos daquela execução.

O scanner de segredos é uma defesa adicional, não substitui revisão humana. O
fluxo foi projetado para recursos Kaggle exclusivos e privados; confira a
privacidade no painel antes de enviar código. Não envia credenciais GitHub.
