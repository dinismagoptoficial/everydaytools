const token = location.pathname.split("/").pop();
const status = document.getElementById("status");
const input = document.getElementById("file");
const copy = document.body.dataset;

function extFromType(type) {
  const map = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/heic": "heic",
    "image/heif": "heif",
    "image/webp": "webp",
    "image/gif": "gif",
    "application/pdf": "pdf",
  };
  return map[type] || "";
}

function filename(file) {
  const name = (file.name || "").trim();
  if (name.includes(".")) return name;
  const ext = extFromType(file.type);
  return ext ? (name || "photo") + "." + ext : name || "photo.jpg";
}

document.getElementById("send").onclick = async () => {
  const files = input.files;
  if (!files.length) {
    status.textContent = copy.empty;
    return;
  }
  for (const file of files) {
    status.textContent = copy.sending + file.name;
    const response = await fetch("/api/phone/" + token + "/files", {
      method: "POST",
      headers: {
        "X-Requested-With": "EverydayTools",
        "X-Phone-Token": token,
        "X-Filename": encodeURIComponent(filename(file)),
        "Content-Type": "application/octet-stream",
      },
      body: file,
    });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      status.textContent = data.detail === "expired" ? copy.expired : copy.failed;
      return;
    }
  }
  const finished = await fetch("/api/phone/" + token + "/done", {
    method: "POST",
    headers: {
      "X-Requested-With": "EverydayTools",
      "X-Phone-Token": token,
    },
  });
  status.textContent = finished.ok ? copy.done : copy.failed;
};
