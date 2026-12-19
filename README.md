# Everyday Tools

Conversor de ficheiros para correres no teu servidor. PDFs, documentos, imagens, vídeo e áudio. Os ficheiros ficam na tua rede e apagam-se ao fim de uma hora.

Criado por [Dinis Mago](https://github.com/dinismagoptoficial). Código aberto sob a [licença MIT](LICENSE).

[English](README.en.md) · [Operação](docs/operations.md) · [Segurança](SECURITY.md) · [Contribuir](CONTRIBUTING.md)

## Instalar com Docker

Se já tens Docker e o plugin Compose, este é o caminho normal:

```bash
git clone https://github.com/dinismagoptoficial/everydaytools.git
cd everydaytools
cp .env.example .env
docker compose up -d --build --wait
```

O Compose lê `compose.yaml` sozinho.

Abre `http://IP-DO-SERVIDOR` e cria a conta de administrador. O assistente pede o idioma, os limites iniciais e, se quiseres, o SMTP. Não há palavra-passe predefinida.

Para mudar a porta, define `PORT=8080` no `.env` antes de arrancar. Se o Nginx Proxy Manager já usa as portas 80 e 443, faz isso e aponta o proxy para a porta nova. Os detalhes estão em [docs/operations.md](docs/operations.md).

O primeiro arranque constrói a imagem e descarrega o modelo de remoção de fundo. Precisa de Internet. Depois as conversões funcionam offline.

Na página da tarefa, **Enviar do telemóvel** mostra um código QR. O telemóvel tem de estar na mesma rede e abre uma página só para essa tarefa. O link expira em 15 minutos. Em **A minha conta**, o separador **Atalhos** cria um token para o atalho do iPhone. O valor aparece uma vez e podes revogá-lo. As instruções estão em [docs/atalhos.md](docs/atalhos.md).

A compressão até um tamanho tenta ficar abaixo do limite e diz o tamanho final. Se não chegar lá, a tarefa falha com essa indicação. **Limpar antes de partilhar** tira metadados e deixa um relatório. A digitalização endireita a página, limpa-a e passa o OCR. A procura de dados pessoais lista NIF, IBAN, cartão de cidadão, e-mail, telefone e código postal. Só remove o que confirmares.

A leitura de uma caixa IMAP fica desligada. Um administrador liga-a em `/api/admin/imap`, com servidor, palavra-passe, pasta e lista de remetentes. Cada remetente tem de ser o e-mail de uma conta. O anexo entra na fila dessa conta. A resposta não leva o ficheiro.

## Instalar com o script

Num Ubuntu, Debian, Linux Mint ou LMDE, o instalador trata do Docker, copia o projeto para `/opt/everyday-tools` e arranca os serviços:

```bash
curl -fsSL https://raw.githubusercontent.com/dinismagoptoficial/everydaytools/main/install.sh | sudo bash
```

No fim mostra o endereço:

```text
Everyday Tools está a funcionar.
Endereço local:  http://everyday-tools.local
Acesso por IP:   http://192.168.1.50
```

Correr o comando outra vez atualiza a instalação. Contas, definições e ficheiros a meio do processo ficam como estão.

O instalador:

- Instala o Docker e o plugin Compose, se faltarem
- Junta a tua conta ao grupo `docker`
- Instala em `/opt/everyday-tools` e arranca os serviços
- Configura o Avahi para `everyday-tools.local`
- Volta a anunciar esse nome se o IP mudar
- Confirma que a aplicação responde

FFmpeg, LibreOffice, OCR e o modelo de remoção de fundo ficam dentro dos containers. No sistema entram o Docker, o Compose e o Avahi.

### Preciso de quê

| | |
| --- | --- |
| Sistema | Ubuntu 22.04+, Debian 12+, Linux Mint 21+, LMDE 6+ ou outro da mesma família |
| Núcleo | Linux 5.13 ou posterior, para o isolamento dos conversores |
| Memória | 4 GB recomendados. Com 2 GB usa o [perfil reduzido](#servidores-com-menos-recursos) |
| Disco | 10 GB livres |
| Arquitetura | amd64 ou arm64 |

## Atualizar

Na pasta da instalação, normalmente `/opt/everyday-tools`:

```bash
sudo bash update.sh
```

O script faz backup, guarda a imagem anterior, puxa o código, reconstrói e verifica os serviços. Não apaga o volume nem o `.env`.

Se preferires os comandos à mão, e o clone ainda consegue avançar em fast-forward:

```bash
git pull --ff-only
docker compose up -d --build --wait
```

Se o `git pull` falhar porque o histórico remoto mudou, e não tens alterações locais para guardar:

```bash
git fetch origin
git reset --hard origin/main
docker compose up -d --build --wait
```

O `reset --hard` deita fora commits locais que não estejam no remoto. Contas e ficheiros no volume Docker não são tocados.

## O que inclui

| Área | Ferramentas |
| --- | --- |
| PDF | Juntar, dividir, ordenar, rodar, comprimir, proteger, desbloquear, OCR em português e inglês, converter para Word, PNG, JPG ou WebP, extrair texto e imagens, preencher formulários, PDF/A, reparação, linearização, procura de dados pessoais e ocultação do que confirmares |
| Editor PDF | Texto, imagens, assinatura visual, desenho, realce, sublinhado, numeração, marca de água e ocultação permanente |
| Documentos | Word, Excel, PowerPoint e OpenDocument para PDF; conversão entre CSV, XLSX e ODS |
| Imagens | Conversão, compressão, dimensões, rotação, espelho, recorte, remoção de metadados, digitalização para PDF pesquisável e remoção de fundo com modelo local e ajuste manual da máscara |
| Vídeo e áudio | Conversão, compressão, resolução, codecs, GIF, corte, fotograma, extração de áudio, vídeo sem som, Opus e normalização de volume |
| Partilha | Comprimir até um tamanho, limpar metadados antes de enviar, e receitas guardadas |
| Arquivos | Criar e extrair ZIP, TAR, GZIP e 7z |
| Dia a dia | QR e códigos de barras, palavras-passe, frases-passe, texto, comparação, unidades, percentagens, idade e timestamps |

As ferramentas compatíveis aparecem depois de escolheres os ficheiros. Operações em lote podem dar resultados individuais e um ZIP. Imagens, PDF, DOCX, XLSX, ODS, CSV e texto podem ser pré-visualizados. Na remoção de fundo podes corrigir a máscara, escolher uma cor ou carregar outra imagem e preparar o PNG no browser.

O texto e as imagens que já estão no PDF podem ser substituídos, movidos ou redimensionados. A aplicação cobre a posição original e coloca conteúdo editável por cima. A assinatura é visual, sem certificado digital. As páginas com ocultações permanentes são reconstruídas como imagem. A fidelidade de Office e PDF para Word, o OCR e os contornos da remoção de fundo dependem dos ficheiros. O PDF/A sai do OCRmyPDF, sem validação independente com veraPDF. Os formulários aceitam campos de texto e lista, sem XFA. O GZIP trata um ficheiro de cada vez.

## Servidores com menos recursos

O perfil reduzido corre uma tarefa de cada vez, um thread, e limita o worker a 1,5 GB de RAM. A interface fica com 512 MB. Deixa memória para o sistema. Ficheiros grandes podem passar estes limites.

```bash
docker compose -f compose.yaml -f compose.low-memory.yaml up -d --build --wait
```

Nas atualizações mantém os dois ficheiros:

```bash
COMPOSE_FILE=compose.yaml:compose.low-memory.yaml bash update.sh
```

No perfil normal a fila aceita até 3 tarefas leves, 2 médias e 1 pesada, com um limite global e um orçamento tirado da memória do container. Isto controla a entrada na fila. Os limites do Docker é que cortam a memória a sério. CPU, threads e memória mudam-se no `.env`.

## Contas, ficheiros e privacidade

Cada conta vê os seus ficheiros. Em **A minha conta** mudas nome, e-mail, idioma e palavra-passe. Mudar o e-mail pede a palavra-passe atual e fecha as outras sessões. O administrador pode desativar ou eliminar contas normais. A eliminação revoga sessões e apaga os ficheiros dessa conta.

Por defeito os ficheiros expiram 60 minutos depois de a tarefa ser criada. Downloads e novas tentativas não alargam o prazo. Apagar um ficheiro pára o processamento e remove originais, resultados e temporários. Se o processo ainda estiver a terminar, o acesso é cortado na hora e a limpeza volta a tentar.

O volume Docker guarda contas, definições, tarefas temporárias e o modelo. Não há telemetria, tipos de letra remotos nem publicidade. O worker não tem rede. As ferramentas de texto e as calculadoras correm no browser. O SMTP é opcional e serve para recuperação de acesso, confirmação de conta e testes. O texto segue o idioma de cada conta. A primeira conta usa o idioma escolhido na instalação.

Quem tem sessão iniciada pode enviar erros e sugestões no menu da conta. A administração lista os pedidos, filtra-os e acompanha o estado. Com SMTP, os administradores recebem os pedidos novos e o autor recebe as atualizações.

O administrador define o acesso, a retenção, os backups e os contactos de privacidade. A interface não lhe deixa descarregar documentos de outras contas. Quem controla o servidor continua a ter acesso técnico ao disco. Snapshots, backups externos e cópias já descarregadas ficam fora da aplicação. Ver [privacidade e condições](docs/legal.md).

## Manutenção

```bash
cd /opt/everyday-tools
sudo bash backup.sh    # contas e definições, sem documentos
sudo bash update.sh    # faz cópia, atualiza, reinicia e verifica
docker compose ps      # estado dos serviços
```

O backup inclui contas, preferências, configuração e a chave `secret.key` quando existe. Não inclui documentos, tarefas nem sessões. HTTPS, SMTP e restauro estão em [docs/operations.md](docs/operations.md).

Os limites editáveis começam no `.env`. Depois do setup, retenção, quotas, registos e concorrência mudam-se em **Administração**. Recursos dos containers continuam no `.env`. O SMTP também se configura no painel de administração.

## Desenvolvimento

Interface em React e TypeScript. Servidor em FastAPI e SQLite. Os conversores correm num supervisor à parte. Não precisa de Redis.

```bash
python -m venv .venv
# Ativa o ambiente virtual antes dos comandos seguintes.
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -q
python -m ruff check app tests scripts
cd web
npm ci
npm run build
```

Os testes de instalação e isolamento pedem Linux. Os testes de browser e conversão usam o projeto Docker descartável `everyday-tools-test`, na porta 8087. Ver [docs/testing.md](docs/testing.md).

As dependências mantêm as suas licenças, em [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Quem redistribui as imagens Docker tem de cumprir as mesmas condições dos conversores.

© 2026 Dinis Mago e contribuidores. Projeto desenvolvido em parceria com a Lusyn Software.
