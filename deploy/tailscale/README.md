# Publicar com Tailscale Funnel

Dá ao sistema um endereço HTTPS na internet, sem abrir portas no roteador e sem instalar VPN no celular. Roteiro para **Linux**. Nos exemplos, troque `ponto.exemplo.ts.net` pelo seu endereço.

> Publicar, mudar ou retirar o endereço de um servidor em uso exige autorização do responsável.

```text
Celular → HTTPS do Tailscale → http://127.0.0.1:5000 → sistema
```

O Funnel aceita só as portas públicas **443, 8443 e 10000**. O sistema continua atendendo apenas o próprio computador.

## Arquivos

| Arquivo | Para quê |
| --- | --- |
| `folha-ponto.service.d-tailscale.conf` | Ajustes do serviço para funcionar atrás do Tailscale |
| `promover-para-systemd.sh` | Troca um sistema aberto à mão pelo serviço do Linux |
| `check-publico.sh` | Confere o endereço público, sem alterar nada |

## Publicar

Antes, [instale o sistema no Linux](../../docs/INSTALACAO_E_OPERACAO.md#linux) como serviço do usuário, com o nome `folha-ponto.service`, e entre no Tailscale. Execute os comandos na pasta do projeto.

1. Dê um nome curto ao computador:

   ```bash
   tailscale set --hostname=ponto
   tailscale status
   ```

2. Copie os ajustes do serviço:

   ```bash
   mkdir -p ~/.config/systemd/user/folha-ponto.service.d
   cp deploy/tailscale/folha-ponto.service.d-tailscale.conf \
      ~/.config/systemd/user/folha-ponto.service.d/tailscale.conf
   ```

3. Na **cópia**, coloque o seu endereço em `FOLHA_PONTO_TRUSTED_HOSTS`, seguido de `localhost,127.0.0.1`.

4. Ligue o serviço e faça-o iniciar com o computador:

   ```bash
   systemctl --user daemon-reload
   systemctl --user enable --now folha-ponto.service
   systemctl --user restart folha-ponto.service
   loginctl enable-linger "$USER"
   curl http://127.0.0.1:5000/health
   ```

   Se o sistema foi aberto à mão e ocupa a porta, use `bash deploy/tailscale/promover-para-systemd.sh`. Ele encerra o programa que estiver na porta 5000, então confirme antes que é o sistema de ponto.

5. Só depois publique:

   ```bash
   tailscale funnel --bg --https=443 http://127.0.0.1:5000
   tailscale funnel status
   ```

   Se o Tailscale pedir permissão para o Funnel, abra o link que ele mostrar.

6. Confira, sempre informando o endereço:

   ```bash
   bash deploy/tailscale/check-publico.sh https://ponto.exemplo.ts.net
   ```

## Ajustes do serviço

| Variável | Valor | Motivo |
| --- | --- | --- |
| `FOLHA_PONTO_TRUST_PROXY` | `1` | Lê do Tailscale o endereço e o HTTPS de quem acessa |
| `FOLHA_PONTO_TRUSTED_PROXY_IPS` | `127.0.0.1,::1` | Só aceita essa informação vinda do próprio computador |
| `FOLHA_PONTO_COOKIE_SECURE` | `auto` | Protege o cookie no HTTPS e mantém o acesso local |
| `FOLHA_PONTO_FORCE_HSTS` | `1` | Manda o navegador usar HTTPS |
| `FOLHA_PONTO_TRUSTED_HOSTS` | Seu endereço | Recusa outros nomes de site |

Os valores do serviço valem no lugar dos que estão no `.env`. Deixe `FOLHA_PONTO_FORCE_HTTPS` desligado: quem cuida do HTTPS é o Tailscale.

## Depois de publicar

- Instale o [portal](../../docs/manual/FUNCIONARIO.md) ou o [terminal](../../docs/manual/TERMINAL.md), um por aparelho.
- Se o endereço mudou, instale de novo no celular, aceite outra vez as notificações e pareie os aparelhos de ponto.
- Use senhas fortes e confira quem é administrador antes de divulgar o link.

## Retirar da internet

```bash
tailscale funnel --https=443 off
```

O sistema continua funcionando no computador. Para desfazer também os ajustes, apague a cópia `tailscale.conf`, rode `systemctl --user daemon-reload` e reinicie o serviço.

## Problemas comuns

| O que aparece | O que verificar |
| --- | --- |
| 502 | O serviço está parado ou em outra porta: `systemctl --user status folha-ponto.service` |
| 400 ao abrir o endereço | Ele falta em `FOLHA_PONTO_TRUSTED_HOSTS` |
| "Proxy não confiável" | `FOLHA_PONTO_TRUSTED_PROXY_IPS` precisa conter `127.0.0.1,::1` |
| O login não permanece no acesso local | Use `FOLHA_PONTO_COOKIE_SECURE=auto` |
| Falta o cabeçalho HSTS | `FOLHA_PONTO_TRUST_PROXY` está desligado |
| Redirecionamento sem fim | Desligue `FOLHA_PONTO_FORCE_HTTPS` |
| Porta 443 já ocupada no Tailscale | Veja `tailscale serve status` antes de desligar o que estiver nela |
| Câmera ou localização negada | Permissões do site no celular |
