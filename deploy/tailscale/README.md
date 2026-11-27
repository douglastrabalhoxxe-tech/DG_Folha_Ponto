# Publicacao publica via Tailscale Funnel (Opcao A)

Objetivo: expor o Folha Ponto em `https://ponto.tail4df93c.ts.net` (HTTPS real,
sem VPN no celular, sem VPS, sem custo) e instalar o PWA no telefone.

> `tail4df93c.ts.net` e o sufixo da sua tailnet. Ele **nao pode ser encurtado**;
> apenas o primeiro rotulo (`ponto`) e escolhido por voce.

## Topologia

```
Internet
  |  HTTPS 443 (TLS emitido pelo Tailscale)
  v
tailscaled (Funnel)  -->  http://127.0.0.1:5000
                             |
                             v
                       app.py (systemd --user: folha-ponto.service)
```

Regras que isso impoe:

- O app precisa rodar pela unit `~/.config/systemd/user/folha-ponto.service`,
  **nao** por `nohup` (os dois disputam a porta 5000).
- O Funnel so publica portas **443, 8443 e 10000**. Usamos 443.
- O host publico muda de origem, portanto inscricoes Web Push antigas e PWAs
  ja instalados precisam ser refeitos.

## Estado publicado (2026-11-19)

- URL publica: `https://ponto.tail4df93c.ts.net` (Funnel `on`, TLS do Tailscale).
- **A raiz abre o login do funcionario**: `GET /` responde `302` para
  `/app/funcionario/login` (o quiosque continua em `/tablet/ponto` e o acesso
  administrativo em `/login`, com link no rodape da tela do funcionario).
- `bash deploy/tailscale/check-publico.sh` -> `falhas: 0`, `resultado: OK`.
  Os unicos avisos sao informativos: `http://` nao serve o app (a 80 responde
  outro servico local, `Server: nginx`) e o Funnel publica apenas 443.
- Env ativo do app (drop-in): `TRUST_PROXY=1`, `TRUSTED_PROXY_IPS=127.0.0.1,::1`,
  `COOKIE_SECURE=auto`, `FORCE_HSTS=1`,
  `TRUSTED_HOSTS=ponto.tail4df93c.ts.net,localhost,127.0.0.1`.
  `FORCE_HTTPS` segue desligado de proposito.
- `.env` local alinhado (linhas 11-15, 17) — sem duplicar segredos neste
  repositorio; o env do drop-in sempre vence o `.env`.

### HSTS atras do Funnel (waitress)

`waitress 3.x` descarta `X-Forwarded-*` por padrao quando nao ha
`trusted_proxy` configurado (`clear_untrusted_proxy_headers = True`). Isso
zerava o `ProxyFix`, fazia `request_is_secure()` retornar `False` e omitia o
HSTS. Correcao em `app.py::main()`: quando `FOLHA_PONTO_TRUST_PROXY` esta
ligado, o `serve()` recebe `clear_untrusted_proxy_headers=False`. A validacao
de origem continua no gate de `create_app`, que compara o `REMOTE_ADDR`
original (`werkzeug.proxy_fix.orig`) com `TRUSTED_PROXY_IPS` e responde `400`
para proxy nao confiavel antes de consumir os cabecalhos.

Consequencia operacional: sem `TRUST_PROXY=1` o saneamento padrao do waitress
e mantido — ou seja, os dois lados precisam andar juntos.

## Arquivos deste diretorio

| Arquivo | Papel |
|---|---|
| `folha-ponto.service.d-tailscale.conf` | drop-in com as variaveis `FOLHA_PONTO_*` do proxy |
| `promover-para-systemd.sh` | troca a instancia manual pela unit (mata so o PID da porta 5000, `enable` + `restart`, confere `/health`) |
| `check-publico.sh` | verificacao somente-leitura da URL publica |
| `README.md` | este roteiro |

Nada aqui contem segredo. `config.ini` e chaveiros nao sao copiados nem editados.

## Atalho: promover a instancia manual para a unit

Se o app ja esta no ar iniciado a mao (`python app.py`/`nohup`), nao e preciso
matar nada na mao: o script detecta o dono da porta 5000, encerra **somente**
esse PID (ignora quem ja pertence a `folha-ponto.service`), espera a porta
liberar, roda `daemon-reload` + `enable` + `restart` e confirma `/health` 200.

```bash
bash /home/douglas/Projetos/DG_Folha_Ponto/deploy/tailscale/promover-para-systemd.sh
```

Nao usa `sudo`, nao toca em banco, dados, `.env` nem no drop-in. Pode ser
rodado de novo sem risco (idempotente: se a unit ja estiver no comando, o PID
e mantido e so o `restart` acontece).

## Passo a passo (comandos do usuario; exigem `sudo`/`systemctl`/`tailscale`)

### 1. Liberar a porta 5000

Encerrar a instancia iniciada por `nohup` (se ainda existir) e conferir que
ninguem mais escuta na porta:

```bash
pkill -f 'DG_Folha_Ponto/.venv/bin/python .*app.py'   # confira o PID antes
ss -ltnp 'sport = :5000'
```

Ou use o atalho acima (`promover-para-systemd.sh`), que faz o mesmo de forma
segura e ja reinicia a unit.

### 2. Instalar o drop-in

```bash
mkdir -p ~/.config/systemd/user/folha-ponto.service.d
cp /home/douglas/Projetos/DG_Folha_Ponto/deploy/tailscale/folha-ponto.service.d-tailscale.conf \
   ~/.config/systemd/user/folha-ponto.service.d/tailscale.conf
```

### 3. Renomear o no (nome curto e estavel)

```bash
tailscale set --hostname=ponto
tailscale status | head -3        # deve mostrar ponto.tail4df93c.ts.net
```

### 4. Subir o app pela unit

```bash
systemctl --user daemon-reload
systemctl --user restart folha-ponto.service
systemctl --user status folha-ponto.service --no-pager
curl -sS http://127.0.0.1:5000/health    # {"status":"ok"}
```

#### 4.1 Iniciar sempre com o Linux (reboot sem login)

A unit precisa de duas coisas: estar `enabled` e o **linger** ligado para o
usuario (sem ele, units `--user` so sobem quando voce abre sessao).

```bash
systemctl --user enable folha-ponto.service
loginctl enable-linger "$USER"          # requer sudo em algumas distros
ls -l /var/lib/systemd/linger/"$USER"   # arquivo existir = linger ativo
ls -l ~/.config/systemd/user/default.target.wants/folha-ponto.service
systemd-analyze --user verify folha-ponto.service   # exit 0 = unit/drop-in validos
```

Com isso, apos reiniciar o PC a unit sobe junto com `default.target` do usuario,
o `Restart=on-failure`/`RestartSec=5` cobre quedas do processo e o Funnel
(`tailscale funnel --bg`) continua publicando a mesma URL.

### 5. Publicar o Funnel na 443

```bash
tailscale funnel --bg --https=443 http://127.0.0.1:5000
tailscale funnel status
```

Saida esperada: `https://ponto.tail4df93c.ts.net` -> `http://127.0.0.1:5000`.

Ordem importa: o passo 4 (restart com o drop-in) precisa vir **antes** do Funnel.
Sem `FOLHA_PONTO_TRUSTED_HOSTS`, o Flask responde `400` ao Host publico.

Se aparecer erro de atributo/ACL (`funnel` node attribute), abra o link que o
proprio comando imprime e habilite Funnel para o no no admin do Tailscale.

Observacao: ja existe `serve` na 5443 apontando para a 5000. Ele continua
valido apenas na tailnet e pode ser removido depois com
`tailscale serve --https=5443 off`.

### 6. Validar

```bash
bash /home/douglas/Projetos/DG_Folha_Ponto/deploy/tailscale/check-publico.sh
```

O script e **somente leitura** (GET/HEAD) e confere: `/health`, cabecalhos de
seguranca, cookie `Secure`, manifest, service worker e recusa de `Host` alheio.
Codigo de saida diferente de 0 = item a corrigir.

### 7. Instalar o PWA

- URL para instalar: `https://ponto.tail4df93c.ts.net` (a raiz ja abre o login
  do funcionario).
- Android/Chrome: abrir a URL, menu `⋮` -> **Instalar app**.
- iOS/Safari: **Compartilhar** -> **Adicionar a Tela de Inicio**.
- Escolher **um** PWA por aparelho: portal do funcionario (`scope /`) **ou**
  quiosque (`/tablet/`), nunca os dois no mesmo telefone.

Depois de instalar: entrar, aceitar notificacoes (isso recria a inscricao Web
Push no novo dominio) e conceder camera/GPS quando solicitado. HTTPS e
pre-requisito para camera — antes, por `http://192.168...`, ela era bloqueada.

Tablets pareados com a origem antiga precisam ser repareados/reprovisionados.

## Reverter

```bash
tailscale funnel --https=443 off
systemctl --user stop folha-ponto.service
rm ~/.config/systemd/user/folha-ponto.service.d/tailscale.conf
systemctl --user daemon-reload
tailscale set --hostname=douglas-sve14123cbb   # ou o nome anterior
```

Sem o drop-in, o app volta ao comportamento local (cookies sem `Secure`).

## Cookie de sessao: `COOKIE_SECURE=auto`

O drop-in usa `FOLHA_PONTO_COOKIE_SECURE=auto`. Nesse modo o cookie de sessao
recebe o atributo `Secure` **somente** quando a requisicao corrente e reconhecida
como HTTPS (TLS direto ou `X-Forwarded-Proto: https` de um proxy confiavel, como
o `tailscaled` no loopback). Efeitos:

- `https://ponto.tail4df93c.ts.net` continua com cookie `Secure` (Funnel intacto).
- `http://127.0.0.1:5000` e `http://IP-da-LAN:5000` voltam a autenticar, sem
  exigir editar a unit para testar localmente.
- `COOKIE_SECURE=1` ainda forca `Secure` sempre; `COOKIE_SECURE=0` desliga.
  Valores aceitos como `auto`: `auto`, `adaptive`, `request`.

## Problemas comuns

| Sintoma | Causa provavel | Acao |
|---|---|---|
| `502` na URL publica | app fora do ar ou em outra porta | `systemctl --user status`, `ss -ltnp 'sport = :5000'` |
| `400 Proxy nao confiavel` | header de proxy chegando de IP fora da allowlist | manter `FOLHA_PONTO_TRUSTED_PROXY_IPS=127.0.0.1,::1` |
| `400`/`421` de Host | host publico ausente em `TRUSTED_HOSTS` | conferir o drop-in e reiniciar a unit |
| login nao persiste cookie | `COOKIE_SECURE=1` acessando por `http://` (inclusive `http://IP-da-LAN:5000`) | use `COOKIE_SECURE=auto`: Secure so em HTTPS; login HTTP local volta a funcionar |
| sem `Strict-Transport-Security` | `TRUST_PROXY` desligado: o waitress remove `X-Forwarded-*` antes do Flask | ligar `TRUST_PROXY=1` (o app desliga o saneamento sozinho) e reiniciar |
| `400 Proxy nao confiavel` no Funnel | `TRUSTED_PROXY_IPS` sem o IP do tailscaled | manter `127.0.0.1,::1` |
| camera/GPS negados no PWA | permissao do navegador | reabrir o PWA e conceder em Ajustes do site |
| loop de `301` | `FOLHA_PONTO_FORCE_HTTPS=1` ligado sem proto | remover a variavel |
| `funnel` recusa a 443 por handler existente | `serve` ja publica `:443` para `127.0.0.1:3500` | `tailscale serve --https=443 off` e repetir o passo 5 |

## Seguranca

- A URL fica acessivel na internet: use senha forte, mantenha o rate limit
  ativo e revise usuarios administradores antes de divulgar o link.
- TLS e terminado pelo Tailscale; a origem continua em `127.0.0.1`.
- Nao publique portas adicionais e nao reutilize este no para outros servicos.
- Nenhum dado real, foto ou credencial e criado por este roteiro.
