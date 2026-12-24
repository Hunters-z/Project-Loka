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
OFFSET_PATH = BASE / "data" / "telegram_offset.json"
MAX_MSG = 4096
# Batas ukuran file Bot API — dicek via st_size SEBELUM read_bytes()
# (F53) supaya file raksasa tidak dibaca ke memori lalu gagal upload.
MAX_PHOTO_BYTES = 10 * 1024 * 1024   # sendPhoto: 10 MB
MAX_AUDIO_BYTES = 50 * 1024 * 1024   # sendAudio: 50 MB
MAX_VIDEO_BYTES = 50 * 1024 * 1024   # sendVideo: 50 MB
# Batas tunggu retry 429 sendMessage (F54): hormati retry_after Telegram,
# tapi jangan tunggu lebih dari ini.
MAX_SENDMESSAGE_RETRY_AFTER = 60
# LOKA-2-F16: 429 tanpa retry_after tetap di-retry sekali, dengan jeda
# default ini (bukan langsung gagal).
DEFAULT_SENDMESSAGE_RETRY_AFTER = 5
# Batas caption foto/video/audio Telegram.
MAX_CAPTION = 1024
# LOKA-2-F7: penanda disclosure Pollinations di akhir balasan /gambar
# (teks persisnya dibuat server.py). Saat caption dipotong, disclosure
# ini wajib dipertahankan — bukan ikut terpotong bersama prompt.
POLLINATIONS_DISCLOSURE_MARKER = "(Dibuat lewat layanan gratis Pollinations"


def _sanitize_log(value, limit=200):
    """LOKA-2-F34: jadikan satu baris log — ganti CR/LF dari data luar
    (balasan Telegram / str exception) dengan spasi, lalu potong.
    Mencegah injeksi baris log palsu."""
    return str(value).replace("\r", " ").replace("\n", " ")[:limit]


def _truncate_caption(caption, limit=MAX_CAPTION):
    """Potong caption ke `limit` karakter TANPA menghilangkan disclosure
    Pollinations (LOKA-2-F7). Bila caption kepanjangan dan memuat
    disclosure, bagian prompt yang dipotong dulu, disclosure ditempel
    lagi di akhir dalam batas. Tanpa disclosure: potong keras."""
    cap = (caption or "").replace("\r", "")
    if len(cap) <= limit:
        return cap
    idx = cap.find(POLLINATIONS_DISCLOSURE_MARKER)
    if idx == -1:
        return cap[:limit]
    disclosure = cap[idx:]
    if len(disclosure) >= limit:
        return disclosure[:limit]
    head_len = limit - len(disclosure) - 1  # 1 untuk "\n" pemisah
    return cap[:head_len] + "\n" + disclosure


def _split_utf16(text, limit=MAX_MSG):
    """LOKA-2-F32: potong pesan per unit UTF-16 (batas Telegram 4096),
    bukan per code point. Karakter di luar BMP (emoji) = 2 unit; batas
    chunk tidak boleh membelah pasangan surrogate."""
    if not text:
        return [""]
    raw = text.encode("utf-16-le", "surrogatepass")
    unit_bytes = limit * 2
    chunks = []
    i = 0
    while i < len(raw):
        end = min(i + unit_bytes, len(raw))
        if end < len(raw):
            # Unit terakhir chunk adalah high surrogate -> pasangan
            # surrogate terbelah; geser 2 byte ke chunk berikutnya.
            last_unit = int.from_bytes(raw[end - 2:end], "little")
            if 0xD800 <= last_unit <= 0xDBFF:
                end -= 2
        chunks.append(raw[i:end].decode("utf-16-le", "surrogatepass"))
        i = end
    return chunks


def _safe_update_id(upd):
    """Ambil update_id secara defensif (LOKA-2-F15): hanya int murni
    yang diterima (bool bukan int yang valid di sini). Kembalikan None
    bila update bukan dict / update_id bukan angka."""
    if not isinstance(upd, dict):
        return None
    uid = upd.get("update_id")
    if isinstance(uid, bool) or not isinstance(uid, int):
        return None
    return uid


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
    # PERINGATAN (F51): URL di bawah ini memuat token bot
    # (https://api.telegram.org/bot<TOKEN>/...).
    # JANGAN pernah log e.url / req.full_url / url di fungsi ini
    # maupun di pemanggilnya — token akan bocor ke log. Yang aman
    # dicetak hanya str(e): str(HTTPError) = "HTTP Error 401:
    # Unauthorized" (tanpa URL) dan str(URLError) juga tidak memuat URL.
    url = f"{base}/bot{token}/{method}"
    body = json.dumps(data or {}).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read(2_000_001).decode())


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
    # /gambar bisa lama (generate gambar dibatasi total maks 300 dtk
    # di image_gen — LOKA-2-F10) — beri 330 dtk (300 + margin 30)
    # supaya hasil yang jadi di ujung batas tidak hilang diam-diam.
    # /suara juga, dan lebih lama lagi: deadline server /suara ~180 dtk
    # (F49; F20/F44) — pakai 240 dtk supaya hasil TTS yang jadi di
    # ujung deadline tidak hilang diam-diam di gateway.
    _stripped = text.strip()
    if _stripped.startswith("/suara"):
        _timeout = 240
    elif _stripped.startswith("/gambar"):
        _timeout = 330
    else:
        _timeout = 60
    with urllib.request.urlopen(req, timeout=_timeout) as resp:
        data = json.loads(resp.read(2_000_001).decode())
    content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
    images = data.get("images", []) or []
    audios = data.get("audios", []) or []
    return content, images, audios


def _tg_send_photo(base, token, chat_id, rel_path, caption=""):
    """Kirim satu file gambar lokal sebagai foto Telegram
    (multipart/form-data, stdlib saja). rel_path harus di dalam
    data/images/ — path di luar itu ditolak. Kembalikan True kalau
    Telegram menjawab ok."""
    try:
        p = (BASE / rel_path).resolve()
        p.relative_to((BASE / "data" / "images").resolve())
        if p.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
            return False
        # F53: tolak file di atas batas Bot API SEBELUM dibaca ke memori.
        _size = p.stat().st_size
        if _size > MAX_PHOTO_BYTES:
            print(f"[telegram] sendPhoto ditolak: file {_size} byte "
                  f"melebihi batas 10 MB")
            return False
        raw = p.read_bytes()
    except Exception:
        return False
    import uuid
    boundary = "----loka" + uuid.uuid4().hex
    mime = {"png": "image/png", "jpg": "image/jpeg",
            "jpeg": "image/jpeg", "webp": "image/webp"}[p.suffix.lower().lstrip(".")]
    parts = []
    parts.append(f"--{boundary}\r\nContent-Disposition: form-data; "
                 f"name=\"chat_id\"\r\n\r\n{chat_id}\r\n".encode())
    if caption:
        # Caption Telegram maks 1024 karakter (LOKA-2-F7: potong via
        # _truncate_caption supaya disclosure Pollinations di akhir
        # tidak ikut terpotong bersama prompt yang panjang).
        cap = _truncate_caption(caption)
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; "
                     f"name=\"caption\"\r\n\r\n{cap}\r\n".encode())
    parts.append(f"--{boundary}\r\nContent-Disposition: form-data; "
                 f"name=\"photo\"; filename=\"{p.name}\"\r\n"
                 f"Content-Type: {mime}\r\n\r\n".encode())
    parts.append(raw)
    parts.append(f"\r\n--{boundary}--\r\n".encode())
    body = b"".join(parts)
    req = urllib.request.Request(
        f"{base}/bot{token}/sendPhoto", data=body, method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return bool(json.loads(resp.read().decode()).get("ok"))
    except Exception as e:
        print(f"[telegram] sendPhoto gagal: {_sanitize_log(e)}")
        return False


def send_video_file(path, caption="", base="https://api.telegram.org"):
    """Kirim file video ke chat Telegram yang dikonfigurasi (sendVideo,
    multipart/form-data — satu-satunya cara kirim file lewat Bot API).
    Dipakai on_done job /video (bukan loop gateway). Kembalikan True
    kalau Telegram menjawab ok. Tidak pernah raise.
    LOKA-2-F18: parameter base seperti send_photo/send_audio (default
    api.telegram.org) supaya bisa diarahkan ke mock/base lain."""
    import uuid
    try:
        token, chat_id = _load_tg_config()
        if not token:
            return False
        # F14: path confinement seperti send_audio_file — hanya file
        # .mp4 di dalam data/videos/ yang boleh dikirim. resolve() dulu
        # supaya traversal (../) dan symlink tidak bisa lolos.
        fpath = Path(path)
        if not fpath.is_absolute():
            fpath = BASE / fpath
        fpath = fpath.resolve()
        fpath.relative_to((BASE / "data" / "videos").resolve())
        if fpath.suffix.lower() != ".mp4":
            return False
        if not fpath.is_file():
            return False
        # F53: tolak file di atas batas Bot API SEBELUM dibaca ke memori.
        _size = fpath.stat().st_size
        if _size > MAX_VIDEO_BYTES:
            print(f"[telegram] sendVideo ditolak: file {_size} byte "
                  f"melebihi batas 50 MB")
            return False
        boundary = "----LokaVideo" + uuid.uuid4().hex
        body = b""
        body += (f"--{boundary}\r\nContent-Disposition: form-data; "
                 f"name=\"chat_id\"\r\n\r\n{chat_id}\r\n").encode()
        if caption:
            # F52: samakan dengan photo/audio — strip \r dari caption.
            # LOKA-2-F7: via _truncate_caption supaya disclosure
            # Pollinations tidak terpotong.
            cap = _truncate_caption(caption)
            body += (f"--{boundary}\r\nContent-Disposition: form-data; "
                     f"name=\"caption\"\r\n\r\n{cap}\r\n").encode()
        data = fpath.read_bytes()
        body += (f"--{boundary}\r\nContent-Disposition: form-data; "
                 f"name=\"video\"; filename=\"{fpath.name}\"\r\n"
                 f"Content-Type: video/mp4\r\n\r\n").encode()
        body += data + f"\r\n--{boundary}--\r\n".encode()
        req = urllib.request.Request(
            f"{base}/bot{token}/sendVideo",
            data=body, method="POST",
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        with urllib.request.urlopen(req, timeout=180) as resp:
            return bool(json.loads(resp.read().decode()).get("ok"))
    except Exception as e:
        print(f"[telegram] sendVideo gagal: {_sanitize_log(e)}")
        return False


def send_audio_file(base, token, chat_id, rel_path, caption=""):
    """Kirim satu file audio lokal sebagai audio Telegram (sendAudio,
    multipart/form-data, stdlib saja). rel_path harus di dalam
    data/audio/ dan berekstensi .mp3/.wav — path di luar itu ditolak.
    Kembalikan True kalau Telegram menjawab ok."""
    try:
        p = (BASE / rel_path).resolve()
        p.relative_to((BASE / "data" / "audio").resolve())
        if p.suffix.lower() not in (".mp3", ".wav"):
            return False
        # F53: tolak file di atas batas Bot API SEBELUM dibaca ke memori.
        _size = p.stat().st_size
        if _size > MAX_AUDIO_BYTES:
            print(f"[telegram] sendAudio ditolak: file {_size} byte "
                  f"melebihi batas 50 MB")
            return False
        raw = p.read_bytes()
    except Exception:
        return False
    import uuid
    boundary = "----loka" + uuid.uuid4().hex
    mime = "audio/mpeg" if p.suffix.lower() == ".mp3" else "audio/wav"
    parts = []
    parts.append(f"--{boundary}\r\nContent-Disposition: form-data; "
                 f"name=\"chat_id\"\r\n\r\n{chat_id}\r\n".encode())
    if caption:
        # Caption Telegram maks 1024 karakter (LOKA-2-F7: via
        # _truncate_caption supaya disclosure tidak terpotong).
        cap = _truncate_caption(caption)
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; "
                     f"name=\"caption\"\r\n\r\n{cap}\r\n".encode())
    parts.append(f"--{boundary}\r\nContent-Disposition: form-data; "
                 f"name=\"audio\"; filename=\"{p.name}\"\r\n"
                 f"Content-Type: {mime}\r\n\r\n".encode())
    parts.append(raw)
    parts.append(f"\r\n--{boundary}--\r\n".encode())
    body = b"".join(parts)
    req = urllib.request.Request(
        f"{base}/bot{token}/sendAudio", data=body, method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        # LOKA-2-F17: 180 dtk seperti sendVideo (file sampai 50 MB).
        with urllib.request.urlopen(req, timeout=180) as resp:
            return bool(json.loads(resp.read().decode()).get("ok"))
    except Exception as e:
        print(f"[telegram] sendAudio gagal: {_sanitize_log(e)}")
        return False


def _retry_after_from_http_error(e):
    """Ambil retry_after (detik) dari body JSON sebuah HTTPError Telegram.
    Kembalikan None bila tidak ada / tidak bisa dibaca. Jangan pernah
    log e.url — memuat token bot (F51)."""
    try:
        body = e.read()
        if not body:
            return None
        params = json.loads(body.decode()).get("parameters") or {}
        val = params.get("retry_after") if isinstance(params, dict) else None
        return val if isinstance(val, (int, float)) and val > 0 else None
    except Exception:
        return None


def _send_message(base, token, chat_id, text, timeout=20):
    """Kirim satu pesan teks (sendMessage). F54: periksa respons ok,
    log error_code/description bila gagal, dan retry SEKALI pada 429
    dengan menghormati retry_after (maks MAX_SENDMESSAGE_RETRY_AFTER
    detik). LOKA-2-F16: 429 TANPA retry_after tetap di-retry sekali
    dengan jeda default DEFAULT_SENDMESSAGE_RETRY_AFTER. Kembalikan
    True hanya bila Telegram menjawab ok."""
    payload = {"chat_id": chat_id, "text": text}
    for attempt in range(2):
        try:
            resp = _tg_call(base, token, "sendMessage", payload,
                            timeout=timeout)
        except urllib.error.HTTPError as e:
            # 429 dari urlopen muncul sebagai HTTPError; retry_after ada
            # di body JSON-nya. str(e) aman dicetak (tanpa URL).
            if e.code == 429 and attempt == 0:
                retry_after = _retry_after_from_http_error(e)
                wait = (min(retry_after, MAX_SENDMESSAGE_RETRY_AFTER)
                        if retry_after is not None
                        else DEFAULT_SENDMESSAGE_RETRY_AFTER)
                time.sleep(wait)
                continue
            print(f"[telegram] sendMessage gagal: {_sanitize_log(e)}")
            return False
        except Exception as e:
            print(f"[telegram] sendMessage gagal: {_sanitize_log(e)}")
            return False
        if resp.get("ok"):
            return True
        err_code = resp.get("error_code")
        desc = resp.get("description", "")
        if err_code == 429 and attempt == 0:
            params = resp.get("parameters") or {}
            retry_after = params.get("retry_after") if isinstance(params, dict) else None
            wait = (min(retry_after, MAX_SENDMESSAGE_RETRY_AFTER)
                    if isinstance(retry_after, (int, float)) and retry_after > 0
                    else DEFAULT_SENDMESSAGE_RETRY_AFTER)
            time.sleep(wait)
            continue
        # LOKA-2-F34: description datang dari Telegram — sanitasi
        # newline sebelum log supaya tidak menyisip baris log palsu.
        print(f"[telegram] sendMessage ditolak: error_code={err_code} "
              f"{_sanitize_log(desc)}")
        return False
    return False


def _load_offset():
    try:
        v = json.loads(OFFSET_PATH.read_text(encoding="utf-8")).get("offset")
        return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else 0
    except Exception:
        return 0


def _save_offset(offset):
    try:
        OFFSET_PATH.parent.mkdir(parents=True, exist_ok=True)
        OFFSET_PATH.write_text(json.dumps({"offset": int(offset)}), encoding="utf-8")
    except Exception:
        pass


def run_gateway(port=8088, api_key=None, base="https://api.telegram.org",
                max_polls=None):
    """Loop polling getUpdates. Berhenti setelah max_polls (buat tes).
    Kembalikan True bila selesai tanpa ada chunk balasan yang gagal
    terkirim, False bila gateway tidak aktif / ada chunk yang gagal
    (LOKA-2-F33: pemanggil tidak lagi membuang kegagalan diam-diam)."""
    token, allowed_chat = _load_tg_config()
    if not token and max_polls is not None:
        print("[telegram] gateway tidak aktif: token/chat ID belum diisi "
              "(tab Workflow -> Atur Telegram).")
        return False
    # Tanpa config: jangan mati permanen — user bisa mengisi token di
    # Web UI kapan saja; gateway menunggu dan membaca ulang config
    # (dulu harus restart server dulu supaya Telegram aktif).
    while not token:
        time.sleep(15)
        token, allowed_chat = _load_tg_config()
    if api_key is None:
        api_key = os.environ.get("LOKA_API_KEY", "")
    print(f"[telegram] gateway aktif, hanya melayani chat {allowed_chat}.")
    offset = _load_offset()
    polls = 0
    send_failed = False
    while True:
        if max_polls is not None and polls >= max_polls:
            return not send_failed
        polls += 1
        _tok2, _chat2 = _load_tg_config()
        if _tok2 and (_tok2 != token or _chat2 != allowed_chat):
            token, allowed_chat = _tok2, _chat2
            offset = 0
            print("[telegram] config berubah — gateway memakai token/chat baru.")
        try:
            data = _tg_call(base, token, "getUpdates",
                            {"offset": offset, "timeout": 30}, timeout=35)
        except Exception as e:
            print(f"[telegram] getUpdates gagal: {_sanitize_log(e)}")
            time.sleep(5)
            continue
        # LOKA-2-F14: respons JSON yang bukan dict (list/string/null)
        # tidak boleh membunuh thread — log + lanjut/retry, jangan raise.
        if not isinstance(data, dict):
            print(f"[telegram] getUpdates ditolak: respons bukan dict: "
                  f"{_sanitize_log(data)}")
            time.sleep(5)
            continue
        if not data.get("ok"):
            # Telegram balas 200 tapi ok:false (mis. token dicabut) — jangan
            # putar tanpa jeda, nanti CPU penuh dan log banjir.
            # LOKA-2-F34: sanitasi — data datang dari Telegram.
            print(f"[telegram] getUpdates ditolak: {_sanitize_log(data)}")
            time.sleep(5)
            continue
        result = data.get("result", [])
        if not isinstance(result, list):
            print(f"[telegram] getUpdates ditolak: result bukan list: "
                  f"{_sanitize_log(result)}")
            time.sleep(5)
            continue
        offset_before = offset
        for upd in result:
            # LOKA-2-F15: majukan offset SEBELUM mem-parse isi update,
            # secara defensif (hanya update_id int yang diterima). Satu
            # update beracun tidak boleh menahan offset selamanya.
            uid = _safe_update_id(upd)
            if uid is not None:
                offset = max(offset, uid + 1)
            try:
                if uid is None:
                    # Update tanpa update_id yang bisa dipakai (bukan
                    # dict / id bukan angka): lewati + catat. Offset
                    # tidak bisa maju melewatinya lewat id — fallback
                    # di bawah (offset += 1 bila satu batch tidak maju
                    # sama sekali) yang mencegah refetch selamanya.
                    print(f"[telegram] update tanpa update_id valid "
                          f"diabaikan: {_sanitize_log(upd)}")
                    continue
                msg = upd.get("message") or {}
                chat = msg.get("chat") or {}
                text = (msg.get("text") or "").strip()
                if not text:
                    continue
                if str(chat.get("id")) != allowed_chat:
                    print(f"[telegram] pesan dari chat tak dikenal "
                          f"{_sanitize_log(chat.get('id'))} diabaikan.")
                    continue
                try:
                    reply, images, audios = _chat(port, api_key, text)
                    if not reply:
                        reply = "(tidak ada jawaban)"
                except Exception as e:
                    reply = f"[Loka] chat gagal: {e}"
                    images = []
                    audios = []
                # Kalau balasannya membawa gambar (hasil /gambar): kirim
                # sebagai foto dulu. Berhasil -> teks tidak dikirim lagi
                # (caption foto sudah berisi balasannya). Gagal -> jatuh
                # ke sendMessage biasa di bawah.
                _photo_sent = False
                for _img in (images or []):
                    _rel = (_img or {}).get("path") or (_img or {}).get("url", "").lstrip("/")
                    if not _rel:
                        continue
                    if _tg_send_photo(base, token, allowed_chat, _rel, reply):
                        _photo_sent = True
                if _photo_sent:
                    continue
                # Kalau balasannya membawa audio (hasil /suara): kirim
                # sebagai audio dulu, pola yang sama seperti foto di atas.
                _audio_sent = False
                for _aud in (audios or []):
                    _rel = (_aud or {}).get("path") or (_aud or {}).get("url", "").lstrip("/")
                    if not _rel:
                        continue
                    if send_audio_file(base, token, allowed_chat, _rel, reply):
                        _audio_sent = True
                if _audio_sent:
                    continue
                # LOKA-2-F32: potong per unit UTF-16, bukan code point.
                # LOKA-2-F33: periksa hasil tiap chunk — yang gagal
                # dicatat + menandai run ini gagal, jangan diam.
                _chunks = _split_utf16(reply)
                for _i, chunk in enumerate(_chunks):
                    # F54: _send_message memeriksa ok + retry sekali pada 429.
                    if not _send_message(base, token, allowed_chat, chunk):
                        print(f"[telegram] chunk balasan {_i + 1}/{len(_chunks)} "
                              f"gagal terkirim (panjang {len(chunk)} karakter).")
                        send_failed = True
            except Exception as e:
                # F50: satu update malformed tidak boleh membunuh thread
                # gateway — catat lalu lanjut ke update berikutnya.
                # Offset SUDAH maju di atas (bila update_id valid),
                # jadi update ini tidak diambil ulang.
                print(f"[telegram] update malformed diabaikan: "
                      f"{_sanitize_log(e)}")
                continue
        if result and offset == offset_before:
            # LOKA-2-F15 (fallback): satu batch penuh tidak memajukan
            # offset sama sekali (semua update tanpa update_id valid).
            # Maju 1 supaya batch beracun yang sama tidak diambil ulang
            # selamanya; dicatat sebagai peringatan.
            print("[telegram] peringatan: satu batch update tidak "
                  "memajukan offset (tanpa update_id valid) — offset "
                  "dimajukan 1 secara defensif.")
            offset += 1
        if offset != offset_before:
            # Offset persisten: restart tidak memproses ulang pesan lama.
            _save_offset(offset)
