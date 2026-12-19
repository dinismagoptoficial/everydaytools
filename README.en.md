# Everyday Tools

A file converter you run on your own server. PDFs, documents, images, video and audio. Files stay on your network and delete themselves after an hour.

Created by [Dinis Mago](https://github.com/dinismagoptoficial). Open source under the [MIT license](LICENSE).

[Português](README.md) · [Operations](docs/operations.md) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md)

## Install with Docker

If Docker and the Compose plugin are already installed:

```bash
git clone https://github.com/dinismagoptoficial/everydaytools.git
cd everydaytools
cp .env.example .env
docker compose up -d --build --wait
```

Compose reads `compose.yaml` on its own.

Open `http://SERVER-IP` and create the administrator account. Setup asks for the language, initial limits and optional SMTP. There is no default password.

To change the port, set `PORT=8080` in `.env` before starting. If Nginx Proxy Manager already uses ports 80 and 443, do that and point the proxy at the new port. Details are in [docs/operations.md](docs/operations.md), in Portuguese.

The first start builds the image and downloads the background removal model, so it needs internet. After that, conversions work offline.

On a task page, **Send from the phone** shows a QR code. The phone must be on the same network. The link expires after 15 minutes. In **My account**, the **Shortcuts** tab creates a token for an iPhone shortcut. The value is shown once and can be revoked. Steps are in [docs/atalhos.md](docs/atalhos.md), in Portuguese.

Compress to a size reports the final size, or fails if the limit is not reached. Clean before sharing removes metadata and writes a report. Scanning straightens the page and runs OCR. Personal-data search lists tax numbers, IBAN, citizen card numbers, email, phone and postcodes, and only removes what you confirm. IMAP intake stays off until an administrator configures it.

## Install with the script

On Ubuntu, Debian, Linux Mint or LMDE, the installer sets up Docker, copies the project to `/opt/everyday-tools` and starts the services:

```bash
curl -fsSL https://raw.githubusercontent.com/dinismagoptoficial/everydaytools/main/install.sh | sudo bash
```

When it finishes it prints the address. Open that address and create the administrator account. Running the command again updates the install without touching accounts, settings or files still being processed.

The installer:

- Installs Docker and the Compose plugin if you do not have them
- Adds your account to the `docker` group
- Installs into `/opt/everyday-tools` and starts the services
- Sets up Avahi so `everyday-tools.local` works on the network
- Announces that name again if the IP changes
- Checks that the application answers

FFmpeg, LibreOffice, OCR and the background removal model stay inside the containers. The host only gets Docker, Compose and Avahi.

### What you need

| | |
| --- | --- |
| System | Ubuntu 22.04+, Debian 12+, Linux Mint 21+, LMDE 6+ or another of the same family |
| Kernel | Linux 5.13 or later, for converter isolation |
| Memory | 4 GB recommended. With 2 GB use the reduced profile below |
| Disk | 10 GB free |
| Architecture | amd64 or arm64 |

## Update

In the install directory, usually `/opt/everyday-tools`:

```bash
sudo bash update.sh
```

The script takes a backup, keeps the previous image, pulls the code, rebuilds and checks the services. It does not delete the volume or `.env`.

Or, if the clone can still fast-forward:

```bash
git pull --ff-only
docker compose up -d --build --wait
```

If `git pull` fails because the remote history changed, and you have no local commits to keep:

```bash
git fetch origin
git reset --hard origin/main
docker compose up -d --build --wait
```

`reset --hard` drops local commits that are not on the remote. Accounts and files in the Docker volume stay put.

## Tools

| Area | What it does |
| --- | --- |
| PDF | Merge, split, reorder, rotate, compress, protect, unlock, Portuguese and English OCR, convert to Word, PNG, JPG or WebP, extract text and images, fill forms, PDF/A, repair, linearize, personal-data search and confirmed redaction |
| PDF editor | Text, images, visual signatures, drawing, highlights, underlining, page numbers, watermarks and permanent redaction |
| Documents | Word, Excel, PowerPoint and OpenDocument to PDF; CSV, XLSX and ODS conversion |
| Images | Conversion, compression, resizing, rotate, flip, crop, metadata removal, scan to a searchable PDF, local background removal and manual mask adjustment |
| Video and audio | Conversion, compression, resolution, codecs, GIF, trim, frame extract, audio extraction, muting, Opus and volume normalisation |
| Sharing | Compress to a size, clean metadata before sending, and saved recipes |
| Archives | Create and extract ZIP, TAR, GZIP and 7z |
| Everyday | QR and barcodes, passwords, passphrases, text, comparisons, units, percentages, age and timestamps |

Compatible tools show up after you pick files. Batch jobs can give individual outputs and a ZIP of everything. Images, PDF, DOCX, XLSX, ODS, CSV and text can be previewed. After background removal you can correct the mask, pick a colour or upload another image and finish the PNG in the browser.

Existing PDF text and pictures can be replaced, moved or resized by covering the original spot and placing editable content on top. Signatures are visual, without digital certificates. Redacted pages are rebuilt as images. Office and PDF to Word fidelity, OCR and background removal edges depend on the input. PDF/A comes from OCRmyPDF, without independent veraPDF validation. Forms support text and list fields, without XFA. GZIP takes one file per operation.

## Smaller servers

The reduced-memory profile runs one task at a time, uses one thread and limits the worker to 1.5 GB of RAM. The web service gets 512 MB. Leave memory for the operating system. Large files can go past these limits.

```bash
docker compose -f compose.yaml -f compose.low-memory.yaml up -d --build --wait
```

Keep both Compose files on later updates:

```bash
COMPOSE_FILE=compose.yaml:compose.low-memory.yaml bash update.sh
```

The normal queue allows up to 3 light, 2 medium and 1 heavy task, plus a global limit and a budget based on container memory. Those estimates only control queue admission. Docker limits are what cap real memory use. CPU, threads and memory are set in `.env`.

## Accounts and data

Each account sees its own files. **My account** holds name, email, language and password. Changing email asks for the current password and signs out other sessions. Administrators can disable or delete regular accounts. Deletion revokes sessions and removes that account's files.

Files expire 60 minutes after the task is created, by default. Downloads and retries do not extend that. Deleting a file stops processing and removes originals, outputs and temporary files. If a process is still stopping, access is revoked immediately and cleanup retries.

The Docker volume holds accounts, settings, temporary jobs and the model. There is no telemetry, remote font service or advertising. The worker has no network. Text tools and calculators run in the browser. Optional SMTP sends account recovery, account creation and test messages. The text follows each account's language. The first account uses the language chosen during setup.

Signed-in users can send bugs and suggestions from the account menu. Administration lists those reports, with filters and status. When SMTP is configured, administrators get new reports and authors get status updates.

The operator controls access, retention, backups and privacy contacts. The admin interface cannot download other accounts' documents. Whoever controls the server still has technical access to storage. Snapshots, external backups and downloaded copies are outside the application. See [privacy and terms](docs/legal.md).

## Maintenance

```bash
cd /opt/everyday-tools
sudo bash backup.sh
sudo bash update.sh
docker compose ps
```

Backups contain accounts, preferences, configuration and `secret.key` when it exists. They leave out documents, jobs and sessions. HTTPS, SMTP and restore steps are in [the operations guide](docs/operations.md), in Portuguese.

Editable limits start in `.env`. After setup, change retention, quotas, registration and concurrency in **Administration**. Container resources stay in `.env`. SMTP can also be set in the admin panel.

## Development

React and TypeScript frontend, FastAPI and SQLite backend, and a separate converter supervisor. Redis is not required.

```bash
python -m venv .venv
# Activate the virtual environment before continuing.
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -q
python -m ruff check app tests scripts
cd web
npm ci
npm run build
```

Installer and sandbox tests need Linux. Browser and converter checks use the disposable Docker project `everyday-tools-test`, on port 8087. See [testing instructions](docs/testing.md).

Dependencies keep their own licenses, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Redistributing the Docker images means meeting the same converter obligations.

© 2026 Dinis Mago and contributors. Developed in partnership with Lusyn Software.
