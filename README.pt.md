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

Precisa de DSM 7.2 ou posterior e do Container Manager.

1. Descarrega o zip do projeto no GitHub e descompacta-o em `/volume1/docker/everyday-tools`. A pasta deve ter o `compose.synology.yaml` e o `Dockerfile`. Não precisas de Git.
2. Cria `/volume1/docker/everyday-tools/data`. A pasta pode pertencer ao teu utilizador DSM. O primeiro arranque prepara-a para o contentor. Não definas PUID nem PGID.
3. No Container Manager, abre Project, cria um projeto, aponta o caminho para essa pasta e cola o `compose.synology.yaml`. O Container Manager procura `docker-compose.yml` a menos que cole o ficheiro.
4. Abre `http://IP-DO-NAS:8080`. Usa o IP ou o nome do NAS. `everyday-tools.local` não é publicado no Synology.

A app usa a porta 8080 para ficar fora das portas do DSM. Ainda não há imagem publicada, por isso o projeto constrói a partir da pasta.

Num NAS com cerca de 2 GB de RAM, arranca com o ficheiro de pouca memória:

```bash
sudo docker compose -f compose.synology.yaml -f compose.low-memory.yaml up -d --build
```

Os kernels do DSM não têm Landlock. As conversões continuam, com os outros limites de isolamento.

Para atualizar, substitui os ficheiros do projeto, mantém a pasta `data` e volta a construir o projeto.

Faz cópia de `/volume1/docker/everyday-tools/data`. Guarda `database/everyday.sqlite3` e `database/secret.key` juntos.

O QuickConnect só chega ao DSM e aos pacotes da Synology. Não abre esta app.

Para a usares fora de casa, escolhe uma destas opções:

1. Reverse proxy do DSM. Aponta o teu domínio, ou um nome DDNS da Synology, para o NAS e reencaminha a porta 443. Junta um certificado HTTPS no DSM. Depois abre Painel de controlo, Portal de início de sessão, Avançado, Reverse Proxy, e envia esse nome para `http://127.0.0.1:8080`.
2. Tailscale. Instala o pacote Tailscale no NAS, inicia sessão e abre o endereço Tailscale do NAS na porta 8080.
3. Cloudflare Tunnel. Aponta o túnel para `http://127.0.0.1:8080`.

Deixa o início de sessão do Everyday Tools ligado.

## Licença

MIT. Criado por [Dinis Mago](https://github.com/dinismagoptoficial).

O contentor inclui o programa `dwg2dxf` do LibreDWG, em GPL-3.0, como processo separado. Ver `THIRD_PARTY_NOTICES.md`.
