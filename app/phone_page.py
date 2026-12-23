from html import escape


def page(language="en"):
    pt = language == "pt-PT"
    title = "Enviar para o Everyday Tools" if pt else "Send to Everyday Tools"
    heading = "Enviar ficheiros" if pt else "Send files"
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
<title>{escape(title)}</title>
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
<body data-empty="{escape(empty)}" data-sending="{escape(sending)}" data-expired="{escape(expired)}" data-failed="{escape(failed)}" data-done="{escape(done)}">
<main>
<h1>{escape(heading)}</h1>
<input id="file" type="file" accept="image/*,.pdf,.heic,.heif,.jpg,.jpeg,.png,.webp,.gif" multiple>
<button id="send" type="button">{escape(send)}</button>
<p id="status" role="status"></p>
</main>
<script src="/phone.js"></script>
</body>
</html>
"""


def expired_page(language="en"):
    pt = language == "pt-PT"
    title = "Ligação expirada" if pt else "Link expired"
    text = "Pede um código novo no computador." if pt else "Ask for a new code on the computer."
    lang = "pt-PT" if pt else "en"
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<style>
body{{margin:0;font:16px/1.45 Inter,system-ui,sans-serif;color:#1c1c1e;background:#fff}}
main{{max-width:420px;margin:0 auto;padding:24px 18px 40px}}
h1{{font-size:24px;margin:0 0 8px}}
p{{color:#5c5f66}}
</style>
</head>
<body>
<main>
<h1>{escape(title)}</h1>
<p>{escape(text)}</p>
</main>
</body>
</html>
"""


PAGE = page("en")
