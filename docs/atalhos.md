# Atalho no iPhone

O atalho corre no telemóvel e fala só com o teu servidor, na rede de casa. Não há serviço externo.

## Criar o token

1. Entra na aplicação.
2. Abre **A minha conta** e o separador **Atalhos**.
3. Cria um token e copia-o. O valor só aparece uma vez.

O token fica com hash na base de dados. Podes revogá-lo no mesmo ecrã. Serve para criar tarefas, enviar ficheiros, correr uma operação e descarregar o resultado.

## Montar o atalho

Na aplicação Atalhos:

1. Cria um atalho novo. Activa **Mostrar na folha de partilha** e aceita ficheiros.
2. **Obter conteúdo do URL**
   - URL: `http://IP-DO-SERVIDOR/api/jobs`
   - Método: POST
   - Cabeçalhos: `Authorization` = `Bearer TOKEN`, `X-Requested-With` = `EverydayTools`, `Content-Type` = `application/json`
   - Corpo JSON: `{"files":[{"name":"ficheiro","size":1}]}`. O tamanho exacto pode ser o do ficheiro partilhado se o atalho o calcular; se o tamanho não coincidir, o envio falha.
3. Lê o campo `id` da resposta.
4. **Obter conteúdo do URL** para `http://IP-DO-SERVIDOR/api/jobs/ID/files/0`, método PUT, os mesmos cabeçalhos de autorização, corpo = o ficheiro partilhado.
5. **Obter conteúdo do URL** para `http://IP-DO-SERVIDOR/api/jobs/ID/run`, método POST, JSON `{"operation":"clean_share"}` ou outra operação do catálogo.
6. Espera e consulta `GET /api/jobs/ID` até `state` ser `COMPLETED`.
7. Descarrega `GET /api/jobs/ID/download/0` e mostra o resultado.

O tamanho no passo 2 tem de ser o número real de bytes. Se o atalho não conseguir esse número, usa primeiro o envio por QR na aplicação.

O servidor tem de estar acessível no Wi-Fi de casa. Fora dessa rede o atalho não chega ao servidor, a menos que tenhas VPN ou um proxy teu.
