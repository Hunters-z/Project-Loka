"""Gateway Telegram untuk Loka Muse — stdlib saja, tanpa dependensi.

Jalan sebagai thread di dalam server Loka. Membaca bot token + chat ID
dari config Workflow yang sama (data/workflow/config.json, diisi dari
tab Workflow -> "Atur Telegram"). Tanpa token/chat ID, gateway tidak
jalan (dormant).

Keamanan (deny-all pairing): HANYA chat ID yang dikonfigurasi yang
dilayani. Pesan dari chat ID lain diabaikan tanpa balasan (dicatat di
log). Gateway tidak pernah mengeksekusi perintah shell dan tidak
menyentuh file — ia hanya meneruskan pesan ke /api/chat Loka sendiri
dan mengembalikan jawabannya.

Batas Telegram: satu pesan max 4096 karakter (dipotong bila lebih).
"""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE / "data" / "workflow" / "config.json"
PROJECTS_PATH = BASE / "data" / "projects.json"
MAX_MSG = 4096


def _load_tg_config():
    try:
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return None, None
    # Bentuk kanonis adalah nested {"telegram": {"bot_token", "chat_id"}}
    # (yang ditulis server /api/workflow/config dan dibaca workflow_runner).
    # Bentuk top-level lama tetap didukung sebagai fallback.
    tg = cfg.get("telegram", {}) if isinstance(cfg.get("telegram"), dict) else {}
    token = (tg.get("bot_token") or cfg.get("telegram_bot_token") or "").strip()
    chat_id = str(tg.get("chat_id") or cfg.get("telegram_chat_id") or "").strip()
    if not token or token.startswith("ISI_") or not chat_id or chat_id.startswith("ISI_"):
        return None, None
    return token, chat_id


def _tg_call(base, token, method, data=None, timeout=35):
    url = f"{base}/bot{token}/{method}"
    body = json.dumps(data or {}).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def _active_project():
    """Project aktif dari data/projects.json (dipilih di Web UI).
    Dipakai supaya chat Telegram punya konteks project yang sama
    dengan Web UI — tanpa ini, gateway tidak tahu project apa pun."""
    try:
        d = json.loads(PROJECTS_PATH.read_text(encoding="utf-8"))
        projects = d.get("projects", [])
        active = d.get("active_id")
        for p in projects:
            if p.get("id") == active:
                return p
        return projects[0] if projects else None
    except Exception:
        return None


def _chat(port, api_key, text):
    url = f"http://127.0.0.1:{port}/api/chat"
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["X-Loka-Key"] = api_key
    body = {"message": text, "chat_id": "telegram", "mode": "instant"}
    # Project aktif (kalau punya folder): kirim sebagai hint lunak
    # supaya loop baca file + format patch server-side juga jalan
    # lewat Telegram, sama seperti Web UI. Server yang memutuskan
    # skill apa yang aktif dari isi pesan (auto-skill).
    proj = _active_project()
    if proj:
        body["project_id"] = proj.get("id")
        if (proj.get("folder") or "").strip():
            body["skill_hint"] = "coding"
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode())
    return data.get("choices", [{}])[0].get("message", {}).get("content", "")


def run_gateway(port=8088, api_key=None, base="https://api.telegram.org",
                max_polls=None):
    """Loop polling getUpdates. Berhenti setelah max_polls (buat tes)."""
    token, allowed_chat = _load_tg_config()
    if not token:
        print("[telegram] gateway tidak aktif: token/chat ID belum diisi "
              "(tab Workflow -> Atur Telegram).")
        return
    if api_key is None:
        api_key = os.environ.get("LOKA_API_KEY", "")
    print(f"[telegram] gateway aktif, hanya melayani chat {allowed_chat}.")
    offset = 0
    polls = 0
    while True:
        if max_polls is not None and polls >= max_polls:
            return
        polls += 1
        try:
            data = _tg_call(base, token, "getUpdates",
                            {"offset": offset, "timeout": 30}, timeout=35)
        except Exception as e:
            print(f"[telegram] getUpdates gagal: {e}")
            time.sleep(5)
            continue
        if not data.get("ok"):
            # Telegram balas 200 tapi ok:false (mis. token dicabut) — jangan
            # putar tanpa jeda, nanti CPU penuh dan log banjir.
            print(f"[telegram] getUpdates ditolak: {str(data)[:200]}")
            time.sleep(5)
            continue
        for upd in data.get("result", []):
            offset = max(offset, upd.get("update_id", 0) + 1)
            msg = upd.get("message") or {}
            chat = msg.get("chat") or {}
            text = (msg.get("text") or "").strip()
            if not text:
                continue
            if str(chat.get("id")) != allowed_chat:
                print(f"[telegram] pesan dari chat tak dikenal {chat.get('id')} "
                      f"diabaikan.")
                continue
            try:
                reply = _chat(port, api_key, text) or "(tidak ada jawaban)"
            except Exception as e:
                reply = f"[Loka] chat gagal: {e}"
            for chunk in [reply[i:i + MAX_MSG] for i in range(0, len(reply), MAX_MSG)] or [""]:
                try:
                    _tg_call(base, token, "sendMessage",
                             {"chat_id": allowed_chat, "text": chunk}, timeout=20)
                except Exception as e:
                    print(f"[telegram] sendMessage gagal: {e}")
