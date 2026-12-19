PAGE = """<!doctype html>
<html lang="pt-PT">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Enviar para o Everyday Tools</title>
<style>
body{margin:0;font:16px/1.45 Inter,system-ui,sans-serif;color:#26272b;background:#fff}
main{max-width:420px;margin:0 auto;padding:24px 18px 40px}
h1{font-size:24px;margin:0 0 8px}
p{color:#5d5f66}
label,button,input{font:inherit}
button{display:block;width:100%;min-height:48px;margin-top:12px;border:0;background:#962a3b;color:#fff}
button.secondary{background:#fff;color:#26272b;border:1px solid #dedfe2}
#status{margin-top:16px}
</style>
</head>
<body>
<main>
<h1>Enviar ficheiros</h1>
<p>Os ficheiros entram só nesta tarefa. A ligação expira em breve.</p>
<input id="file" type="file" accept="image/*,.pdf,.heic,.jpg,.jpeg,.png" capture="environment" multiple>
<button id="send" type="button">Enviar</button>
<p id="status" role="status"></p>
</main>
<script>
const token = location.pathname.split("/").pop();
const status = document.getElementById("status");
document.getElementById("send").onclick = async () => {
  const files = document.getElementById("file").files;
  if (!files.length) { status.textContent = "Escolhe pelo menos um ficheiro."; return; }
  for (const file of files) {
    status.textContent = "A enviar " + file.name + "…";
    const response = await fetch("/api/phone/" + token + "/files", {
      method: "POST",
      headers: {"X-Requested-With": "EverydayTools", "X-Phone-Token": token, "X-Filename": file.name, "Content-Type": "application/octet-stream"},
      body: file
    });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      status.textContent = data.detail === "expired" ? "Esta ligação expirou." : "Não foi possível enviar. Tenta outra vez.";
      return;
    }
  }
  status.textContent = "Enviado. Podes voltar ao computador.";
};
</script>
</body>
</html>
"""
