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

Copia este repositório para o NAS e cria `/volume1/docker/everyday-tools/data`. Na pasta do repositório:

```bash
docker compose -f compose.synology.yaml up -d --build
```

Ou no Container Manager abre Project, cria um projeto a partir dessa pasta e usa `compose.synology.yaml`. O ficheiro constrói a imagem a partir do repositório. Ainda não há imagem publicada no GHCR. A aplicação escuta na porta 8080 para não chocar com o DSM. Abre `http://IP-DO-NAS:8080`.

Para atualizar, atualiza os ficheiros do repositório e corre o mesmo comando. A pasta de dados fica no sítio.

## Licença

MIT. Criado por [Dinis Mago](https://github.com/dinismagoptoficial).

O contentor inclui o programa `dwg2dxf` do LibreDWG, em GPL-3.0, como processo separado. Ver `THIRD_PARTY_NOTICES.md`.
