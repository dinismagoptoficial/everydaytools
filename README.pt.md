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

Cria a pasta `/volume1/docker/everyday-tools/data`. No Container Manager abre Project, cria um projeto e cola o `compose.synology.yaml`. A app fica na porta 8080 para não chocar com o DSM. Abre `http://IP-DO-NAS:8080`. No NAS usa o IP ou o nome do próprio NAS.

O QuickConnect não publica esta app. A lista da Synology cobre o DSM e os pacotes da Synology. Apps de terceiros não entram nessa lista. Um endereço QuickConnect não abre a porta 8080 e não segue uma regra de reverse proxy deste contentor.

Para abrir fora da rede de casa:

1. Reverse proxy do DSM. Aponta o teu domínio, ou um nome DDNS da Synology, para o NAS e reencaminha a porta 443. Junta um certificado HTTPS no DSM. Em Painel de controlo, Portal de início de sessão, Avançado, Reverse Proxy, envia esse nome para `http://127.0.0.1:8080`.
2. Tailscale. Instala o pacote Tailscale no NAS, inicia sessão e abre o endereço Tailscale do NAS na porta 8080 a partir de um aparelho na mesma rede Tailscale.
3. Cloudflare Tunnel. Corre um túnel que envia o teu nome para `http://127.0.0.1:8080`.

Mantém o início de sessão do Everyday Tools ligado. Não ponhas a app na internet sem conta.

## Licença

MIT. Criado por [Dinis Mago](https://github.com/dinismagoptoficial).

O contentor inclui o programa `dwg2dxf` do LibreDWG, em GPL-3.0, como processo separado. Ver `THIRD_PARTY_NOTICES.md`.
