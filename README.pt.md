# Everyday Tools

Ferramentas para PDF, Office, imagens, vídeo e áudio no teu servidor. Os ficheiros ficam na tua rede e são apagados ao fim de uma hora.

[English](README.md)

## Instalar

```bash
curl -fsSL https://raw.githubusercontent.com/dinismagoptoficial/everydaytools/main/install.sh | sudo bash
```

Abre `http://everyday-tools.local` ou o IP do servidor e cria a conta de administrador.

## Atualizar

```bash
sudo everyday-tools update
```

## Synology

1. Descarrega o zip do projeto no GitHub e descompacta-o em `/volume1/docker/everyday-tools`. A pasta deve ter o `compose.synology.yaml` e o `Dockerfile`.
2. Cria a pasta `/volume1/docker/everyday-tools/data`.
3. No Container Manager, abre Project, cria um projeto, aponta o caminho para `/volume1/docker/everyday-tools` e usa o `compose.synology.yaml`.
4. Abre `http://IP-DO-NAS:8080`. Usa o IP ou o nome do NAS.

A app usa a porta 8080 para não chocar com o DSM. Não precisas de Git.

Para atualizar, substitui os ficheiros do projeto, mantém a pasta `data` e volta a construir o projeto no Container Manager.

O QuickConnect só chega ao DSM e aos pacotes da Synology. Não abre esta app.

Para a usares fora de casa, escolhe uma destas opções:

1. Reverse proxy do DSM. Aponta o teu domínio, ou um nome DDNS da Synology, para o NAS e reencaminha a porta 443. Junta um certificado HTTPS no DSM. Depois abre Painel de controlo, Portal de início de sessão, Avançado, Reverse Proxy, e envia esse nome para `http://127.0.0.1:8080`.
2. Tailscale. Instala o pacote Tailscale no NAS, inicia sessão e abre o endereço Tailscale do NAS na porta 8080.
3. Cloudflare Tunnel. Aponta o túnel para `http://127.0.0.1:8080`.

Deixa o início de sessão do Everyday Tools ligado.

## Licença

MIT. Criado por [Dinis Mago](https://github.com/dinismagoptoficial).

O contentor inclui o programa `dwg2dxf` do LibreDWG, em GPL-3.0, como processo separado. Ver `THIRD_PARTY_NOTICES.md`.
