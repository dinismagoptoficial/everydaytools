# Everyday Tools

Ferramentas para PDF, Office, imagens, vídeo e áudio no teu servidor. Os ficheiros ficam na tua rede e são apagados ao fim de uma hora.

[English](README.md)

## Instalar

Num servidor Linux com apt, dnf, yum, zypper, pacman ou apk:

```bash
curl -fsSL https://raw.githubusercontent.com/dinismagoptoficial/everydaytools/main/install.sh | sudo bash
```

Abre `http://everyday-tools.local` ou o IP do servidor e cria a conta de administrador. Não há password por omissão.

Se `.local` não resolver na rede, usa o IP.

Com Docker Compose, a partir de uma cópia do repositório:

```bash
cp .env.example .env
docker compose up -d --build --wait
```

## Instalar com um assistente de IA

Dá este pedido ao assistente:

```
Instala o Everyday Tools a partir de https://github.com/dinismagoptoficial/everydaytools nesta máquina. Lê o AGENTS.md desse repositório e segue-o. Pergunta-me antes de qualquer passo com sudo ou destrutivo. Não apagues volumes Docker nem dados. Quando estiver a correr, confirma /api/health e diz-me o URL.
```

## Atualizar

```bash
sudo everyday-tools update
```

Isto faz primeiro uma cópia de segurança, mantém o volume de dados, o `secret.key` e as contas, e volta atrás se o health check falhar.

## Dados

O programa fica em `/opt/everyday-tools`. As contas e as definições estão no volume Docker `everyday-tools_everyday-data`. As cópias de segurança vão para `/opt/everyday-tools/backups`.

```bash
sudo everyday-tools backup
```

## Synology

DSM 7.2 ou posterior, com Container Manager. Copia este repositório para o NAS, por exemplo em `/volume1/docker/everyday-tools/src`. Cria a pasta `/volume1/docker/everyday-tools/data`. A pasta pode pertencer ao teu utilizador DSM. O primeiro arranque passa-a para o utilizador 10001 do contentor. Não definas PUID nem PGID. Esta imagem não lê essas variáveis.

Na pasta do repositório, por SSH:

```bash
sudo docker compose -f compose.synology.yaml up -d --build
```

Ou no Container Manager: Project, Create, escolhe a pasta do repositório e cola `compose.synology.yaml`. O Container Manager procura `docker-compose.yml` por omissão, por isso cola o ficheiro ou copia-o para esse nome. O projeto constrói a imagem a partir do repositório. Ainda não há imagem publicada no GHCR. Depois da primeira tag `v*`, o workflow de release publica `linux/amd64` e `linux/arm64`.

A aplicação escuta na porta 8080. Assim não choca com as portas 5000, 5001, 80 e 443 do DSM. Abre `http://IP-DO-NAS:8080`. Usa o IP ou o nome do NAS. `everyday-tools.local` não é publicado no Synology.

A configuração normal precisa de cerca de 4 GB de RAM. Num modelo com 2 GB, junta o ficheiro de pouca memória:

```bash
sudo docker compose -f compose.synology.yaml -f compose.low-memory.yaml up -d --build
```

Os kernels do DSM são anteriores ao Linux 5.13, por isso não têm Landlock. O site pode arrancar, mas as conversões falham enquanto o kernel não tiver Landlock. Confirma com `uname -r`.

Para atualizar, atualiza os ficheiros do repositório e volta a construir o projeto no Container Manager, ou corre o mesmo comando. A pasta de dados fica no sítio.

Faz cópia de `/volume1/docker/everyday-tools/data`. Guarda `database/everyday.sqlite3` e `database/secret.key` juntos.

## Licença

MIT. Criado por [Dinis Mago](https://github.com/dinismagoptoficial).

O contentor inclui o programa `dwg2dxf` do LibreDWG, em GPL-3.0, como processo separado. Ver `THIRD_PARTY_NOTICES.md`.
