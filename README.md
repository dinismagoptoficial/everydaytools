# Everyday Tools

Convert PDFs, documents, images, video and audio on your own server. Files stay on your network and are deleted after an hour.

Created by [Dinis Mago](https://github.com/dinismagoptoficial). MIT license.

[Português](README.pt.md) · [Operations](docs/operations.md) · [Security](docs/security.md) · [Tests](docs/testing.md)

## Install

On Ubuntu, Debian, Linux Mint or LMDE:

```bash
curl -fsSL https://raw.githubusercontent.com/dinismagoptoficial/everydaytools/main/install.sh | sudo bash
```

Open `http://SERVER-IP` and create the administrator account. There is no default password.

## Update

From anywhere on the server:

```bash
sudo everyday-tools update
```

That command takes a backup, pulls the new code, rebuilds, checks health, and restores the previous version if the check fails. Accounts, the data volume and `.env` are left alone.

If the helper is not installed yet, run the install command again. It updates an existing install the same way.

## What it does

PDF, Office, images, video, audio and archives. Phone upload by QR code, recipes, metadata cleanup, scanning and personal-data redaction all run on the server. Details are in [docs/operations.md](docs/operations.md).
