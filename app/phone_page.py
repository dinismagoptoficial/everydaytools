def page(language="en"):
    pt = language == "pt-PT"
    title = "Enviar para o Everyday Tools" if pt else "Send to Everyday Tools"
    heading = "Enviar ficheiros" if pt else "Send files"
    note = "Os ficheiros entram só nesta tarefa. A ligação expira em breve." if pt else "Files go only to this task. The link expires soon."
    send = "Enviar" if pt else "Send"
    empty = "Escolhe pelo menos um ficheiro." if pt else "Choose at least one file."
    sending = "A enviar " if pt else "Sending "
    expired = "Esta ligação expirou." if pt else "This link has expired."
    failed = "Não foi possível enviar. Tenta outra vez." if pt else "Could not send. Try again."
    done = "Enviado. Podes voltar ao computador." if pt else "Sent. You can return to the computer."
    lang = "pt-PT" if pt else "en"
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
body{{margin:0;font:16px/1.45 Inter,system-ui,sans-serif;color:#1c1c1e;background:#fff}}
main{{max-width:420px;margin:0 auto;padding:24px 18px 40px}}
h1{{font-size:24px;margin:0 0 8px}}
p{{color:#5c5f66}}
label,button,input{{font:inherit}}
button{{display:block;width:100%;min-height:48px;margin-top:12px;border:0;background:#962a3b;color:#fff}}
#status{{margin-top:16px}}
</style>
</head>
<body>
<main>
<h1>{heading}</h1>
<p>{note}</p>
<input id="file" type="file" accept="image/*,.pdf,.heic,.jpg,.jpeg,.png" capture="environment" multiple>
<button id="send" type="button">{send}</button>
<p id="status" role="status"></p>
</main>
<script>
const token = location.pathname.split("/").pop();
const status = document.getElementById("status");
document.getElementById("send").onclick = async () => {{
  const files = document.getElementById("file").files;
  if (!files.length) {{ status.textContent = {empty!r}; return; }}
  for (const file of files) {{
    status.textContent = {sending!r} + file.name;
    const response = await fetch("/api/phone/" + token + "/files", {{
      method: "POST",
      headers: {{"X-Requested-With": "EverydayTools", "X-Phone-Token": token, "X-Filename": file.name, "Content-Type": "application/octet-stream"}},
      body: file
    }});
    if (!response.ok) {{
      const data = await response.json().catch(() => ({{}}));
      status.textContent = data.detail === "expired" ? {expired!r} : {failed!r};
      return;
    }}
  }}
  status.textContent = {done!r};
}};
</script>
</body>
</html>
"""


PAGE = page("en")
