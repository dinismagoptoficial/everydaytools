# Everyday Tools

Converte PDFs, documentos, imagens, vídeo e áudio no teu servidor. Os ficheiros ficam na tua rede e são apagados ao fim de uma hora.

Criado por [Dinis Mago](https://github.com/dinismagoptoficial). Licença MIT.

[English](README.md) · [Operação](docs/operations.md)

## Instalar

```bash
curl -fsSL https://raw.githubusercontent.com/dinismagoptoficial/everydaytools/main/install.sh | sudo bash
```

Abre `http://IP-DO-SERVIDOR` e cria a conta de administrador.

## Atualizar

```bash
sudo everyday-tools update
```

O comando faz backup, atualiza, verifica a saúde e repõe a versão anterior se a verificação falhar. Contas, volume e `.env` ficam como estão.
