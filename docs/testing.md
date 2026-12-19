# Testes

Há três níveis. Os dois primeiros correm em qualquer sistema. O terceiro precisa de Docker.

## 1. Testes unitários e de integração (Python)

```bash
python -m venv .venv
# Ativar .venv de acordo com o sistema
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -q
python -m ruff check app tests scripts
```

Cobrem autenticação, sessões, CSRF, permissões e IDOR, sanitização de nomes, limites de upload e quota, retenção e limpeza depois de reinício, atribuição da fila, equidade entre utilizadores, eliminação imediata, limites de extração de arquivos, validação exacta de formato, lotes com um ficheiro mau, nova conversão dentro da retenção, nomes de saída, limpeza antes de partilhar, procura e ocultação de dados pessoais, envio pelo telemóvel e revogação de tokens. Cada teste usa uma base de dados e um diretório de tarefas temporários. A instalação real não é tocada.

`tests/test_install.py` verifica o instalador sem root nem apt. As funções do `install.sh` são carregadas com `EVERYDAY_INSTALL_LIB_ONLY=1` e testadas contra ficheiros `/etc/os-release` reais de Linux Mint 21 e 22, LMDE 6, Ubuntu, Debian, Pop!_OS e Fedora. Confirma o repositório Docker de cada sistema (Mint 22 → `ubuntu noble`, LMDE 6 → `debian bookworm`), a avaliação do núcleo quanto ao Landlock, o anúncio mDNS do endereço atual, e que correr o instalador duas vezes preserva `data/`, `.env` e `backups/`.

Em Windows não há `libmagic`, por isso a identificação de formatos usa assinaturas e cabeçalhos. O isolamento Landlock e os conversores externos (FFmpeg, LibreOffice, Ghostscript, OCR) só entram no nível 3.

## 2. Interface (Playwright)

```bash
cd web
npm ci
npx playwright install --with-deps chromium
```

Os testes de browser precisam de uma instalação a correr. Usa sempre a instalação **descartável** abaixo, nunca a de utilização real. Os testes criam contas e ficheiros.

## 3. Instalação descartável com Docker

Os testes de browser e de conversores usam um projeto Compose separado, na porta 8087, com o seu próprio volume.

```bash
bash scripts/test-stack.sh up      # constrói e arranca em http://127.0.0.1:8087
cd web && npm run test:e2e         # cria o administrador de teste e percorre a aplicação
cd .. && .venv/bin/python tests/docker_smoke.py
bash scripts/test-stack.sh down    # para os serviços e elimina o volume de teste
```

A ordem importa: `docker_smoke.py` inicia sessão com a conta que o primeiro teste Playwright cria (`family@example.test`). Os comandos diretos equivalentes são:

```bash
PORT=8087 BIND_ADDRESS=127.0.0.1 docker compose -p everyday-tools-test up -d --build --wait
docker compose -p everyday-tools-test down -v
```

O `-p everyday-tools-test` é obrigatório. Sem ele, os comandos atuam sobre a instalação real e o `down -v` elimina os dados dessa instalação.

### O que cada nível verifica

`web/e2e/app.spec.ts` percorre a configuração inicial, mudança de idioma, ferramentas locais do browser, upload, escolha de operação, conversão, download, eliminação imediata e o ecrã de telemóvel. Falha se a página pedir qualquer endereço externo ou produzir um erro de JavaScript. É assim que se confirma que a aplicação funciona sem Internet.

`tests/docker_smoke.py` corre cada conversor real dentro do container: operações de PDF, o editor com ocultação permanente, proteger e desbloquear, Office e folhas de cálculo, imagens, remoção de fundo com o modelo local, vídeo, áudio, arquivos e preenchimento de formulários. Cada tarefa é descarregada, comparada com o tamanho anunciado e eliminada no fim.

### Sem rede

Para confirmar o funcionamento offline depois da instalação:

```bash
docker network disconnect bridge everyday-tools-test-web-1
cd web && npm run test:e2e
```

O serviço de processamento já corre sem rede (`network_mode: none` em `compose.yaml`), por isso os conversores são sempre exercitados sem Internet.

## Limpeza

`bash scripts/test-stack.sh down` remove containers e o volume de teste. `web/test-results/` guarda capturas e tracing das falhas e pode ser apagado quando quiseres.
