# Operação

## HTTPS e proxy

Na LAN o acesso por HTTP chega. Com um domínio, o HTTPS termina no reverse proxy. No Nginx Proxy Manager cria um Proxy Host para o IP do servidor e a porta definida em `PORT`.

Se o proxy já ocupa as portas 80 e 443, muda o Everyday Tools para outra porta, por exemplo 8080, antes do primeiro arranque ou no `.env` e volta a correr `docker compose up -d`.

No `.env`:

```dotenv
PORT=8080
BIND_ADDRESS=127.0.0.1
COOKIE_SECURE=true
TRUSTED_PROXY_IPS=127.0.0.1
PUBLIC_URL=https://tools.exemplo.pt
```

`BIND_ADDRESS=127.0.0.1` só serve quando o proxy corre na mesma máquina e consegue falar com localhost. Se o Nginx Proxy Manager estiver noutro container, publica a porta no IP da LAN ou na gateway do Docker e põe em `TRUSTED_PROXY_IPS` o IP real desse proxy. Nunca uses `TRUSTED_PROXY_IPS=*` numa porta aberta a clientes.

O proxy deve enviar `Host`, `X-Forwarded-Proto` e `X-Forwarded-For`. Os cookies são HttpOnly e SameSite=Lax. O CSRF pede um token da sessão e o cabeçalho de pedido da aplicação. Não caches respostas `/api/` e não registes cookies, corpos ou tokens. Com `COOKIE_SECURE=true` ou HTTPS, a aplicação envia `Strict-Transport-Security`. No Nginx Proxy Manager, activa o certificado e o Force SSL no Proxy Host.

O download suporta HTTP range. Evita buffering persistente de uploads no proxy. Se o ligares, os temporários ficam a cargo do proxy e precisam de limpeza.

## SMTP opcional

O SMTP pode ser preenchido no setup ou mais tarde em Administração. Os valores do `.env` (`SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_SECURITY`, `PUBLIC_URL`) só entram na primeira criação da base de dados. Depois disso o painel é que manda. `SMTP_STARTTLS` continua no `.env.example` para ficheiros antigos.

Só o serviço web envia correio. Os conversores não recebem credenciais SMTP nem rede. O link de recuperação serve uma vez e expira em 30 minutos. Mudar a palavra-passe invalida as outras sessões. Não há envio de documentos por e-mail.

## Caixa de entrada opcional

A leitura IMAP fica desligada. Precisa de Internet para chegar à caixa. O processamento continua no servidor. Um administrador configura-a com `PUT /api/admin/imap`: servidor, porta, utilizador, palavra-passe, pasta, lista de remetentes separados por vírgula e a operação a correr. A palavra-passe fica cifrada com a mesma chave do SMTP. Só entram mensagens de remetentes da lista cujo e-mail coincide com uma conta ativa. O serviço web verifica a caixa de minuto a minuto, aceita no máximo 5 mensagens de cada vez e marca-as como lidas. A resposta confirma a receção e não anexa o resultado.

## Restauro

1. Para os serviços com `docker compose stop web worker`.
2. Extrai o backup para um diretório privado, confirma que contém `database.sqlite3` e, se existir, `secret.key`. Ajusta o `.env` ao servidor novo.
3. Arranca só o `init` para preparar o volume. Copia `database.sqlite3` para `/data/database/everyday.sqlite3` e `secret.key` para `/data/database/secret.key` com um container temporário, o volume montado e os serviços parados. Apaga `everyday.sqlite3-wal` e `everyday.sqlite3-shm` antigos antes de substituir a base. São journals da base anterior.
4. A base e a chave devem ficar com dono `10001:10001` e modo `0600`. Arranca com `docker compose up -d --wait`. Sem a chave, a palavra-passe SMTP cifrada não pode ser lida.

O restauro recupera contas e definições. Toda a gente volta a iniciar sessão. Os documentos não voltam, porque não entram no backup.

## Atualização falhada

Vê `docker compose logs --tail 50`. A atualização deixa o backup e a tag `everyday-tools:previous`. Se uma migração mudou o esquema, o rollback do código e da imagem tem de ir com a base compatível. Não arranques código antigo em cima de um esquema incompatível. O script não apaga dados nem faz downgrade automático da base.

Se o `git pull --ff-only` falhar porque o histórico remoto foi reescrito, e não tens commits locais para guardar:

```bash
git fetch origin
git reset --hard origin/main
bash update.sh
```

Isto alinha o clone com o remoto. O volume Docker, o `.env` e os backups ficam onde estão.

## mDNS

O instalador anuncia `everyday-tools.local` com um serviço Avahi próprio (`everyday-tools-mdns.service`), sem mudar o hostname do servidor. O serviço arranca com o sistema e lê o IP nesse momento, por isso o nome continua certo depois de um reboot. Se o DHCP der outro endereço, o serviço volta a anunciar. Reservar o IP no router continua a ser mais estável.

Redes guest, VLANs e alguns dispositivos não propagam mDNS. Nesses casos usa o IP. Se outro dispositivo já publicar o mesmo nome, usa o IP ou escolhe outro nome no serviço.

Em Linux Mint e noutros sistemas de secretária, o `avahi-daemon` e o `libnss-mdns` costumam já estar instalados. O instalador só os acrescenta se faltarem. Com `ufw` ativo, permite o mDNS com `sudo ufw allow 5353/udp`. O instalador avisa quando isto acontece. As portas publicadas pelo Docker não passam pelo `ufw`, por isso o acesso por IP funciona mesmo sem essa regra.

Estado do serviço:

```bash
systemctl status everyday-tools-mdns
avahi-resolve -n everyday-tools.local
```

## Permissões e arranque automático

O instalador adiciona a conta que correu o `sudo` ao grupo `docker`. A mudança só vale depois de terminares sessão e voltares a entrar. Até lá usa `sudo` para `docker`, `update.sh` e `backup.sh`. Os scripts avisam quando não conseguem falar com o Docker.

Depois de reiniciar, o serviço `docker` arranca sozinho e os containers voltam por causa de `restart: unless-stopped` no `compose.yaml`. O volume `everyday-data` é persistente. Instalações, atualizações e backups não o apagam. Confirma com:

```bash
systemctl is-enabled docker everyday-tools-mdns
docker volume ls | grep everyday
```

## Saúde

`docker compose ps` deve mostrar `web` e `worker` saudáveis. O `init` termina com sucesso. `/api/health` mostra a resposta da aplicação e se o supervisor falou há pouco. O disco continua a permitir downloads mesmo quando novos uploads são recusados por quota.

Uma tarefa interrompida por reinício fica marcada como falhada e é limpa, sem repetição automática. O utilizador pode tentar de novo enquanto o original existir. A retenção não aumenta com conversão, download ou nova tentativa.

Os timeouts por classe (`LIGHT_TIMEOUT_SECONDS`, `MEDIUM_TIMEOUT_SECONDS`, `HEAVY_TIMEOUT_SECONDS`) ficam no `.env`. A chave de cifra da palavra-passe SMTP é criada sozinha em `/data/database/secret.key` no primeiro arranque desta versão. Podes definir `EVERYDAY_SECRET_KEY` com 64 caracteres hexadecimais se quiseres controlar a chave. Guarda o backup completo, incluindo `secret.key`.
