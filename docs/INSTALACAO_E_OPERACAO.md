# Instalação e operação

Os endereços deste guia são exemplos. Troque `ponto.exemplo.com.br` pelo seu.

## Do que precisa

- Python 3.12.
- Espaço para o banco, fotos, anexos e cópias de segurança.
- HTTPS para usar câmera e localização fora do próprio computador.
- Redis é opcional.

## Windows

No PowerShell como Administrador, na pasta do sistema:

```powershell
.\scripts\windows\instalar_dependencias.ps1 -BaseDir (Get-Location)
.\scripts\windows\gerar_chaves_config.ps1
.\scripts\windows\instalar_servico_windows.ps1
```

1. O primeiro comando prepara o Python e as bibliotecas.
2. O segundo gera as chaves que faltam no `config.ini`.
3. Confira as [chaves obrigatórias](CONFIGURACAO.md#chaves-obrigatórias) antes de instalar o serviço.
4. O terceiro cria o serviço `FolhaPontoService`, que liga junto com o computador.

Use `-DryRun` no instalador do serviço para ver o que seria feito.

| Tarefa | Comando |
|---|---|
| Ver o serviço | `Get-Service FolhaPontoService` |
| Reiniciar | `Restart-Service FolhaPontoService` |
| Liberar a rede local | `scripts\windows\configurar_acesso_rede_local.ps1 -Subnet "192.168.0.0/24"` |
| Publicar por Cloudflare Tunnel | `scripts\windows\instalar_cloudflare_servico.ps1 -Hostname ponto.exemplo.com.br` |
| Conferir o acesso do celular | `scripts\windows\verificar_acesso_mobile.ps1 -PublicUrl https://ponto.exemplo.com.br` |

O programa da bandeja, ao lado do relógio do Windows, mostra o estado do serviço e liga ou desliga.

## Linux

```bash
sudo apt update && sudo apt install -y git python3 python3-venv curl
sudo git clone https://github.com/douglastrabalhoxxe-tech/DG_Folha_Ponto.git /opt/folha-ponto
cd /opt/folha-ponto
bash scripts/linux/setup_developer.sh
```

O script cria o ambiente Python, o `.env` e o `config.ini`. Preencha os dois. Para servidor, parta de `deploy/env.production.example`, com permissão `0600`.

Depois, escolha **um** tipo de serviço:

| Uso | Instalar | Acompanhar |
|---|---|---|
| Servidor | `sudo bash scripts/linux/install_service.sh --system` | `sudo systemctl status folha-ponto` |
| Computador de uma pessoa | `bash scripts/linux/install_service.sh` | `systemctl --user status folha-ponto` |

No segundo caso, rode `loginctl enable-linger "$USER"` para o serviço ligar sem login.

> O serviço instalado atende a rede inteira (`FOLHA_PONTO_HOST=0.0.0.0`). Se houver um proxy no mesmo servidor, mude para `127.0.0.1`.

Para o dia a dia:

```bash
python scripts/linux/folha_ponto_ctl.py status
python scripts/linux/folha_ponto_ctl.py restart
python scripts/linux/folha_ponto_ctl.py logs 50
python scripts/linux/folha_ponto_ctl.py health
```

### Proxy com nginx

```nginx
server {
    listen 443 ssl;
    server_name ponto.exemplo.com.br;
    # ssl_certificate e ssl_certificate_key do seu certificado
    client_max_body_size 20M;

    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

Ligue `FOLHA_PONTO_TRUST_PROXY=1`, `FOLHA_PONTO_COOKIE_SECURE=1` e `FOLHA_PONTO_TRUSTED_HOSTS=ponto.exemplo.com.br`. Para restaurar cópias grandes pela tela, aumente `client_max_body_size`.

Publicação com Tailscale: [guia próprio](../deploy/tailscale/README.md).

## Container

A imagem leva só o programa. **Ela não contém banco, fotos nem chaves.**

1. Copie `.env.example` para `.env` e preencha as chaves.
2. Em `FOLHA_PONTO_SEED_DIR`, informe a pasta do computador que tem o `folha_ponto.db` inicial, as fotos e a biometria.
3. Revise `FOLHA_PONTO_TRUSTED_HOSTS` no `docker-compose.yml` com o seu endereço.
4. Rode:

```bash
docker compose up -d --build
docker compose ps
docker compose logs -f
```

Na primeira execução, os dados da pasta são copiados para o volume `folha_data`. Nas seguintes, vale o volume. `docker compose down` preserva os dados; **`docker compose down -v` apaga tudo**.

Kubernetes local: [guia próprio](../k8s/README.md).

## Várias empresas

Cada empresa tem processo, banco e chaves próprios. Use o [painel de empresas](EMPRESAS.md).

## Primeiro acesso

Em banco novo, defina `FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD` com uma senha forte antes de ligar. Sem ela, o primeiro início é recusado. O sistema cria o usuário `admin` e pede a troca da senha no primeiro acesso. Depois, apague a variável.

Depois:

1. preencha os dados da empresa e a logo;
2. cadastre os feriados do ano e a jornada padrão;
3. crie os usuários com as permissões certas;
4. cadastre os funcionários e os turnos;
5. configure as cópias e teste uma restauração;
6. prepare os aparelhos.

## Arquivos de chaves das fotos e dos aparelhos

Fotos de aceite e dados dos aparelhos usam dois arquivos de chaves em `config/segredos`. Em instalação nova, crie-os uma vez, na raiz do sistema e com o ambiente Python ativo:

```bash
python -c "from nucleo.signature_photo_crypto import provision_signature_photo_keyring as criar; criar()"
python -c "from nucleo.tablet_data_crypto import provision_tablet_data_keyring as criar; criar()"
```

O comando não troca um arquivo que já existe. Inclua os dois na cópia de segurança: sem eles, as fotos antigas não abrem. O painel de empresas cria os das empresas sozinho.

**No container**, só a pasta de dados é permanente. Defina no `.env` `FOLHA_PONTO_SIGNATURE_PHOTO_KEY_FILE=/app/dados/segredos/fotos_faciais.keys.json` e `FOLHA_PONTO_TABLET_DATA_KEY_FILE=/app/dados/segredos/tablet_dados.keys.json`, e rode os comandos dentro dele.

## Modelos de reconhecimento facial

São dois arquivos na pasta `dados/modelos_face` (ou em `FOLHA_PONTO_FACE_MODELS_DIR`). Sem eles, o servidor não reconhece rostos, mas o restante funciona.

| Arquivo | SHA-256 |
|---|---|
| `face_detection_yunet_2023mar.onnx` | `8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4` |
| `face_recognition_sface_2021dec.onnx` | `0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79` |

Baixe manualmente. Os endereços fixos estão na etapa “Fetch pinned facial models” de [ci.yml](../.github/workflows/ci.yml). Confira o SHA-256 com `sha256sum` ou `Get-FileHash` e reinicie o serviço. O instalador automático citado na tela não está completo nesta versão.

## Atualizar

1. Leia o [histórico](../CHANGELOG.md) e veja se há mudança no banco.
2. Faça uma [cópia de segurança](BACKUP_E_RESTAURACAO.md) e confira se ela abre.
3. Escolha um horário sem batidas e pare o serviço.
4. Atualize os arquivos e as bibliotecas (`pip install -r requirements.txt`).
5. Ligue o serviço. As mudanças do banco rodam sozinhas.
6. Confira `/health`, `/ready`, a versão na tela de login e o registro de ponto.

Trocar os arquivos sem reiniciar deixa a versão antiga no ar.

### Voltar à versão anterior

Pare o serviço, volte os arquivos **e restaure o banco copiado antes da atualização**. A partir da 3.3.48, salários e textos ficam cifrados de um jeito que versões antigas não leem. Batidas feitas depois da cópia precisam ser recuperadas à parte.

## Conferir se está tudo bem

| Endereço | Mostra |
|---|---|
| `/live` | O programa está rodando |
| `/ready` | O banco está pronto e atualizado |
| `/health` | Estado geral |
| `/sistema/saude` | Banco, cópias, tarefas, lentidão e erros (exige login) |

## Problemas comuns

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| Não liga e cita uma chave | Chave vazia, curta ou de exemplo | Preencha as [chaves](CONFIGURACAO.md#chaves-obrigatórias) |
| Não abre em outro computador | Atende só o próprio computador | Ajuste `FOLHA_PONTO_HOST` e o firewall |
| Erro 400 no endereço público | Site não autorizado ou proxy não confiável | Confira `TRUSTED_HOSTS`, `TRUST_PROXY` e `TRUSTED_PROXY_IPS` |
| O login volta para a tela inicial | Cookie seguro em conexão HTTP | Use HTTPS ou `FOLHA_PONTO_COOKIE_SECURE=auto` |
| Câmera ou localização não abrem | Página sem HTTPS | Publique com HTTPS |
| Anexo recusado por tamanho | Limite do proxy | Aumente `client_max_body_size` |
| `/ready` com erro | Banco ou migração com problema | Veja os logs e não repita a atualização sem cópia |
| Erro nas fotos do pedido de ajuste | Falta o arquivo de chaves das fotos | Restaure `config/segredos` |
