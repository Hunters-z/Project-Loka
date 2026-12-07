# Generate suara dari teks (/suara) — stdlib saja, tanpa dependensi.
#
# Backend berprioritas (urutan ini perintah paduka 2026-12-06, sama
# seperti video: Gemini dipakai dulu karena key-nya sudah ada):
#   a. Gemini native TTS — POST /v1beta/models/{model}:generateContent
#      dengan responseModalities ["AUDIO"]. Endpoint OpenAI-compatible
#      Google TIDAK mendukung /audio/speech (diverifikasi dari dok
#      LiteLLM: endpoint OpenAI yang didukung Gemini hanya
#      /chat/completions, /embeddings, /completions, /videos,
#      /images/edits). Output PCM mentah 24 kHz mono -> dibungkus WAV
#      (stdlib wave) — jadi file .wav, bukan .mp3.
#   b. OpenAI-compatible /audio/speech — OpenRouter dulu, lalu Groq
#      (base_url mengandung "openrouter.ai" / "groq.com", harus enabled
#      + punya api_key). Model default per provider di bawah.
#   c. Fallback tanpa key: Microsoft Edge TTS (WebSocket, SSML; voice
#      default id-ID-ArdiNeural laki-laki, opsi id-ID-GadisNeural
#      perempuan) — HANYA kalau (a) dan (b) tidak tersedia atau gagal.
#      Sejak Okt 2026 host klasik speech.platform.bing.com menolak
#      handshake (403) — dipakai host baru api.msedgeservices.com
#      dengan token Sec-MS-GEC v1 (SHA-256 waktu File Time + token
#      klien publik Edge); host klasik hanya cadangan. Hasil selalu
#      melaporkan backend yang dipakai.
#
# Hasil disimpan di data/audio/<YYYY-MM-DD>/suara-<timestamp>-<slug>-
# <token-acak-32-hex>.mp3 (Gemini native: .wav — ekstensi mengikuti
# isi sebenarnya). Token acak di nama file (LOKA-1-F40) supaya URL
# hasil tidak mudah ditebak. Hasil selalu divalidasi magic bytes-nya
# dulu — bukan audio = gagal.
#
# Fail-soft: semua kegagalan dikembalikan sebagai {ok: False, error}
# berbahasa Indonesia; fungsi ini TIDAK PERNAH raise ke pemanggil chat.
# API key tidak pernah ditulis ke log / pesan error.
# Satu /suara dibatasi total 180 detik (LOKA-1-F20/F44): semua backend
# berbayar + semua retry Edge berbagi satu deadline global.
import base64
import hashlib
import io
import json
import os
import re
import secrets
import socket
import ssl
import struct
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import wave
from datetime import datetime, timezone, timedelta
from pathlib import Path
from xml.sax.saxutils import escape as _xml_escape

BASE = Path(__file__).resolve().parent.parent
AUDIO_DIR = BASE / "data" / "audio"
WIB = timezone(timedelta(hours=7))

TIMEOUT_S = 120          # generate suara bisa lambat — beri waktu
# LOKA-1-F20/F44: batas total satu /suara (semua backend + semua
# retry Edge). Dulu worst-case ~19 menit sinkron tanpa deadline;
# sekarang generate_voice tidak pernah jalan lebih lama dari ini
# (plus overshoot kecil dari request yang sudah berjalan).
GLOBAL_DEADLINE_S = 180
# LOKA-2-F35: jatah Edge TTS sendiri di dalam anggaran global.
# Edge itu fallback terakhir yang flaky (uji hidup: 101,5 dtk untuk
# klip 2,8 dtk) — kalau dibiarkan memakai seluruh sisa waktu, satu
# /suara bisa menghabiskan hampir semua anggaran 180 dtk. Edge hanya
# mendapat min(sisa waktu, EDGE_BUDGET_S); retry di dalamnya memakai
# sisa jatah itu, bukan mengulang penuh.
EDGE_BUDGET_S = 60
MAX_TEXT_CHARS = 1000
# LOKA-1-F18: batas ukuran respons audio / PCM hasil decode. Respons
# yang lebih besar ditolak sebelum disimpan atau dibungkus WAV.
MAX_AUDIO_BYTES = 10_000_000  # 10 MB
# LOKA-2-F13: cap akumulasi header handshake WebSocket (64 KB — header
# HTTP normal jauh di bawah ini) dan cap satu pesan WS setelah
# fragmen digabung (sama dengan cap audio 10 MB yang sudah ada).
MAX_WS_HANDSHAKE_BYTES = 64 * 1024
MAX_WS_MESSAGE_BYTES = MAX_AUDIO_BYTES
AUDIO_RETENTION_DAYS = 30  # LOKA-2-F12: audio lebih tua dari ini dihapus
# otomatis saat audio baru disimpan (pola yang sama seperti video).
_AUDIO_EXTS = (".mp3", ".wav")
# LOKA-1-F17: nama suara custom hanya boleh karakter aman ini
# (huruf, angka, -, _, .) dengan panjang maks 80 karakter.
_VALID_VOICE_RE = re.compile(r"^[A-Za-z0-9._-]{1,80}$")
DEFAULT_OPENROUTER_MODEL = "openai/gpt-4o-mini-tts-2025-12-15"
DEFAULT_GROQ_MODEL = "playai-tts"
DEFAULT_GEMINI_TTS_MODEL = "gemini-2.5-flash-preview-tts"
GEMINI_NATIVE_HOST = "https://generativelanguage.googleapis.com"

EDGE_TOKEN = "6A5AA1D4EAFF4E9FB37E23D68491D6F4"  # token klien publik Edge, bukan rahasia
EDGE_GEC_VERSION = "1-143.0.3650.75"
# CATATAN OKT 2026 (diverifikasi live 2026-12-06): host klasik
# speech.platform.bing.com menolak SEMUA handshake dengan 403
# "Invalid Request" — bahkan dengan token Sec-MS-GEC v1. Microsoft
# memindahkan layanan ke host baru api.msedgeservices.com, yang
# menerima token Sec-MS-GEC v1 yang sama. Jadi host baru dicoba dulu;
# host klasik hanya sebagai cadangan kalau host baru ikut menolak.
EDGE_WS_NEW = "wss://api.msedgeservices.com/tts/cognitiveservices/websocket/v1"
EDGE_WS_CLASSIC = ("wss://speech.platform.bing.com/consumer/speech/synthesize/"
                   "readaloud/edge/v1")
EDGE_ORIGIN = "chrome-extension://jdiccldimpdaibmpoljnfkflkdloiamp"
EDGE_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
           "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36 Edg/140.0.0.0")

# Alias suara -> nama suara per backend. String lain diteruskan apa
# adanya sebagai nama suara provider (mis. "Kore", "alloy",
# "Fritz-PlayAI", "id-ID-GadisNeural").
_VOICE_ALIASES = {
    "ardi": "male", "laki-laki": "male", "laki": "male",
    "pria": "male", "cowok": "male", "male": "male",
    "gadis": "female", "perempuan": "female", "wanita": "female",
    "cewek": "female", "female": "female",
}
_OPENROUTER_VOICES = {"male": "onyx", "female": "shimmer", None: "alloy"}
_GROQ_VOICES = {"male": "Fritz-PlayAI", "female": "Arista-PlayAI",
                None: "Fritz-PlayAI"}
_GEMINI_VOICES = {"male": "Charon", "female": "Kore", None: "Kore"}
_EDGE_VOICES = {"male": "id-ID-ArdiNeural", "female": "id-ID-GadisNeural",
                None: "id-ID-ArdiNeural"}

_MP3_BR_MPEG1_L3 = (None, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192,
                    224, 256, 320, None)
_MP3_BR_MPEG2_L3 = (None, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112,
                    128, 144, 160, None)


def _now_wib():
    return datetime.now(WIB)


def _slugify(text):
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return (s or "suara")[:40].strip("-") or "suara"


def _validate_voice_name(voice):
    """LOKA-1-F17: nama suara custom harus aman. Alias (ardi/gadis/
    male/female/...) dan nama kosong (pakai default) selalu lolos;
    nama lain hanya boleh huruf, angka, -, _ dan . (maks 80 karakter).
    Raise ValueError dengan pesan jelas kalau tidak lolos."""
    v = (voice or "").strip()
    if not v or _VOICE_ALIASES.get(v.lower()) is not None:
        return
    if len(v) > 80 or not _VALID_VOICE_RE.fullmatch(v):
        raise ValueError(
            "Nama suara tidak valid: hanya huruf, angka, -, _ dan . "
            "(maks 80 karakter) — contoh: Kore, alloy, "
            "id-ID-GadisNeural.")


def _resolve_voice(voice, backend):
    """Nama suara untuk satu backend. Alias ardi/gadis dipetakan;
    string lain diteruskan apa adanya (setelah divalidasi ketat,
    LOKA-1-F17 — nama berisi spasi/kutip/</> ditolak)."""
    v = (voice or "").strip()
    kind = _VOICE_ALIASES.get(v.lower())
    table = {"openrouter": _OPENROUTER_VOICES, "groq": _GROQ_VOICES,
             "gemini": _GEMINI_VOICES, "edge-tts": _EDGE_VOICES}.get(
                 backend, _EDGE_VOICES)
    if kind is not None or not v:
        return table[kind]
    _validate_voice_name(v)
    return v


def _edge_full_voice(short_name):
    """'id-ID-ArdiNeural' -> nama lengkap yang diminta SSML Edge.
    Nama lengkap yang sudah jadi diteruskan apa adanya."""
    name = (short_name or "").strip()
    if name.startswith("Microsoft Server Speech"):
        return name
    if name.startswith("id-ID-"):
        name = name[len("id-ID-"):]
    elif "," in name:
        name = name.split(",")[-1].strip()
    return ("Microsoft Server Speech Text to Speech Voice "
            f"(id-ID, {name})")


# ---------------------------------------------------------------- deteksi audio

def _mp3_duration_ms(raw):
    """Durasi MP3 dari header frame pertama (bitrate) — estimasi, karena
    file bisa VBR. Gagal parse -> None."""
    try:
        i = 0
        if raw[:3] == b"ID3":  # lewati tag ID3
            size = ((raw[6] & 0x7F) << 21) | ((raw[7] & 0x7F) << 14) | \
                   ((raw[8] & 0x7F) << 7) | (raw[9] & 0x7F)
            i = 10 + size
        if len(raw) < i + 4 or raw[i] != 0xFF or (raw[i + 1] & 0xE0) != 0xE0:
            return None
        version = (raw[i + 1] >> 3) & 0x03   # 3=MPEG1, 2=MPEG2, 0=MPEG2.5
        layer = (raw[i + 1] >> 1) & 0x03     # 1=Layer III
        br_idx = (raw[i + 2] >> 4) & 0x0F
        if layer != 1 or br_idx in (0, 15):
            return None
        table = _MP3_BR_MPEG1_L3 if version == 3 else _MP3_BR_MPEG2_L3
        br = table[br_idx]
        if not br:
            return None
        return int(len(raw) * 8 / (br * 1000) * 1000)
    except Exception:
        return None


def _wav_duration_ms(raw):
    """Durasi WAV dari header (eksak). Gagal parse -> None."""
    try:
        if len(raw) < 44 or raw[:4] != b"RIFF" or raw[8:12] != b"WAVE":
            return None
        # Cari chunk fmt + data (fmt tidak selalu di offset 20).
        pos = 12
        fmt = None
        data_len = None
        while pos + 8 <= len(raw):
            cid = raw[pos:pos + 4]
            size = int.from_bytes(raw[pos + 4:pos + 8], "little")
            if cid == b"fmt " and size >= 16:
                fmt = raw[pos + 8:pos + 8 + 16]
            elif cid == b"data":
                data_len = size
                break
            pos += 8 + size + (size % 2)
        if fmt is None or data_len is None:
            return None
        channels = int.from_bytes(fmt[2:4], "little")
        rate = int.from_bytes(fmt[4:8], "little")
        bits = int.from_bytes(fmt[14:16], "little")
        byte_rate = rate * channels * (bits // 8)
        if not byte_rate:
            return None
        return int(data_len / byte_rate * 1000)
    except Exception:
        return None


def _detect_audio(raw):
    """(suffix, duration_ms) dari magic bytes, atau (None, None)
    kalau bukan audio yang dikenali.
    LOKA-1-F23: duration_ms None berarti header audio ketemu tapi
    durasi TAK BISA di-parse (mis. file ID3 tanpa frame MP3 yang
    valid) — pemanggil harus MENOLAK hasil seperti itu, bukan
    menyimpannya sebagai sukses."""
    if not raw or len(raw) < 16:
        return None, None
    if raw[:3] == b"ID3" or (raw[0] == 0xFF and (raw[1] & 0xE0) == 0xE0):
        return ".mp3", _mp3_duration_ms(raw)
    if raw[:4] == b"RIFF" and raw[8:12] == b"WAVE":
        return ".wav", _wav_duration_ms(raw)
    return None, None


def _prune_old_audio(max_age_s=None):
    """LOKA-2-F12: hapus file audio di data/audio/ yang lebih tua dari
    AUDIO_RETENTION_DAYS (30 hari). Pola yang sama seperti video
    (_prune_old_videos): best-effort, tidak pernah raise. Dipanggil
    tiap _save_audio — file baru tidak pernah disentuh.
    Kembalikan jumlah file yang dihapus."""
    if max_age_s is None:
        max_age_s = AUDIO_RETENTION_DAYS * 86400
    try:
        if not AUDIO_DIR.is_dir():
            return 0
        cutoff = time.time() - max_age_s
        removed = 0
        for path in AUDIO_DIR.rglob("*"):
            try:
                if (path.is_file()
                        and path.suffix.lower() in _AUDIO_EXTS
                        and path.stat().st_mtime < cutoff):
                    path.unlink()
                    removed += 1
            except OSError:
                continue
        return removed
    except Exception:
        return 0


def _save_audio(raw, text, suffix):
    """Simpan bytes audio yang sudah tervalidasi. Kembalikan
    (path_relatif_dari_root, url, durasi_ms). URL mengikuti rute
    /audio/ yang disajikan server (lihat INTEGRASI-SUARA.md).
    LOKA-1-F40: nama file berisi token acak 32-hex (secrets.token_hex)
    supaya URL hasil tidak mudah ditebak; file lama tidak di-rename."""
    # LOKA-2-F12: bersihkan audio lama (> 30 hari) sebelum menyimpan
    # yang baru — disk tidak tumbuh tanpa batas.
    _prune_old_audio()
    day = _now_wib().strftime("%Y-%m-%d")
    stamp = _now_wib().strftime("%H%M%S")
    folder = AUDIO_DIR / day
    folder.mkdir(parents=True, exist_ok=True)
    token = secrets.token_hex(16)  # 32 karakter hex acak
    base = f"suara-{stamp}-{_slugify(text)}-{token}"
    path = folder / f"{base}{suffix}"
    n = 2
    while path.exists():
        path = folder / f"{base}-{n}{suffix}"
        n += 1
    path.write_bytes(raw)
    try:
        rel = path.relative_to(BASE).as_posix()
    except ValueError:
        # AUDIO_DIR dipindah (mis. saat tes) — pakai path absolut.
        rel = path.as_posix()
    url = f"/audio/{day}/{path.name}"
    _s, dur = _detect_audio(raw)
    return rel, url, dur


# ---------------------------------------------------------------- HTTP umum

def _http_once(req, timeout=TIMEOUT_S):
    """Satu panggilan HTTP (urllib memakai proxy env bila ada).
    LOKA-1-F18: respons suara dibatasi 10 MB — Content-Length yang
    melebihi batas ditolak sebelum dibaca, lalu read() dibatasi
    MAX_AUDIO_BYTES + 1 dan sisanya ditolak."""
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        clen = None
        try:
            headers = getattr(resp, "headers", None)
            if headers is not None:
                clen = headers.get("Content-Length")
            if clen is None and hasattr(resp, "getheader"):
                clen = resp.getheader("Content-Length")
        except Exception:
            clen = None
        if clen is not None:
            try:
                n = int(str(clen).strip())
            except (TypeError, ValueError):
                n = None
            if n is not None and n > MAX_AUDIO_BYTES:
                raise ValueError(
                    f"Respons suara terlalu besar ({n} byte, "
                    f"maks {MAX_AUDIO_BYTES} byte) — ditolak.")
        raw = resp.read(MAX_AUDIO_BYTES + 1)
        if len(raw) > MAX_AUDIO_BYTES:
            raise ValueError(
                f"Respons suara terlalu besar (lebih dari "
                f"{MAX_AUDIO_BYTES} byte) — ditolak.")
        return getattr(resp, "status", 200), raw


def _http_with_retry(req, timeout=TIMEOUT_S):
    """Satu retry untuk error jaringan saja (timeout / koneksi putus).
    HTTPError (401/404/429/...) tidak di-retry — itu bukan gangguan
    jaringan, dan mengulanginya hanya membuang kuota.
    timeout di sini adalah anggaran TOTAL (bukan per percobaan):
    percobaan kedua hanya mendapat sisa waktu — supaya satu backend
    tidak bisa menghabiskan 2x timeout sendirian (bagian dari
    deadline global LOKA-1-F20/F44)."""
    last = None
    start = time.monotonic()
    for _ in range(2):
        left = timeout - (time.monotonic() - start)
        if left <= 0:
            raise TimeoutError(
                f"melewati batas waktu {timeout:.0f} detik untuk provider suara")
        try:
            return _http_once(req, timeout=left)
        except urllib.error.HTTPError:
            raise
        except (urllib.error.URLError, TimeoutError, socket.timeout,
                ConnectionError, OSError) as e:
            last = e
            time.sleep(1)
    raise last


def _friendly_http_error(e):
    """Pesan error HTTP yang aman ditampilkan (tanpa key, tanpa body
    mentah yang panjang)."""
    code = getattr(e, "code", "")
    try:
        detail = e.read(4096).decode("utf-8", "ignore")[:200] if hasattr(e, "read") else ""
    except Exception:
        detail = ""
    if code in (401, 403):
        return "API key ditolak (401/403) — periksa provider di Pengaturan."
    if code == 404:
        return "Model suara tidak ditemukan (404) di provider ini."
    if code == 429:
        return "Provider menolak: kuota/limit habis (429)."
    if code == 402:
        return "Provider menolak: saldo/kuota habis (402)."
    if code:
        msg = f"Provider mengembalikan HTTP {code}."
        if detail:
            msg += f" ({' '.join(detail.split())[:150]})"
        return msg
    return f"Gagal terhubung ke provider: {e}"


# ---------------------------------------------------------------- backend (a)

def _post_openai_audio(base_url, api_key, model, voice, text, timeout=TIMEOUT_S):
    """POST {base_url}/audio/speech (OpenAI-compatible). Kembalikan
    bytes audio mentah. Raise ValueError/HTTPError kalau gagal —
    ditangkap pemanggil. timeout = anggaran total panggilan ini
    (bagian dari deadline global LOKA-1-F20/F44)."""
    url = base_url.rstrip("/") + "/audio/speech"
    payload = {"model": model, "input": text, "voice": voice,
               "response_format": "mp3"}
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {api_key}"},
        method="POST")
    _status, raw = _http_with_retry(req, timeout=timeout)
    # LOKA-1-F23: bukan audio ATAU durasi tak ter-parse -> tolak.
    suffix, dur = _detect_audio(raw)
    if not suffix or dur is None:
        raise ValueError(
            "provider tidak mengembalikan file audio yang valid "
            "(durasi tidak bisa dibaca)")
    return raw


# ---------------------------------------------------------------- backend (b)

def _wrap_pcm_wav(pcm, rate=24000):
    """Bungkus PCM 16-bit mono mentah jadi file WAV (stdlib wave).
    LOKA-1-F18: PCM di atas 10 MB ditolak sebelum dibungkus."""
    if len(pcm) > MAX_AUDIO_BYTES:
        raise ValueError(
            f"Audio Gemini terlalu besar ({len(pcm)} byte, "
            f"maks {MAX_AUDIO_BYTES} byte) — ditolak.")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


def _post_gemini_native(api_key, model, voice, text, timeout=TIMEOUT_S):
    """POST /v1beta/models/{model}:generateContent dengan
    responseModalities AUDIO. Kembalikan (bytes WAV, '.wav').
    timeout = anggaran total panggilan ini (bagian dari deadline
    global LOKA-1-F20/F44)."""
    url = f"{GEMINI_NATIVE_HOST}/v1beta/models/{model}:generateContent"
    payload = {
        "contents": [{"parts": [{"text": text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {
                "voiceName": voice}}},
        },
    }
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "x-goog-api-key": api_key},
        method="POST")
    _status, raw = _http_with_retry(req, timeout=timeout)
    try:
        data = json.loads(raw.decode("utf-8", "ignore"))
    except Exception:
        raise ValueError("respons Gemini bukan JSON")
    pcm = None
    for cand in data.get("candidates") or []:
        for part in ((cand.get("content") or {}).get("parts") or []):
            inline = part.get("inlineData") or {}
            if inline.get("data"):
                try:
                    pcm = base64.b64decode(inline["data"])
                except Exception:
                    raise ValueError("data audio Gemini rusak")
                # LOKA-1-F18: tolak PCM hasil decode yang > 10 MB
                # sebelum dibungkus WAV / ditulis.
                if len(pcm) > MAX_AUDIO_BYTES:
                    raise ValueError(
                        f"Audio Gemini terlalu besar ({len(pcm)} byte, "
                        f"maks {MAX_AUDIO_BYTES} byte) — ditolak.")
                break
        if pcm:
            break
    if not pcm:
        err = (data.get("error") or {}).get("message", "")
        raise ValueError("Gemini tidak mengembalikan audio"
                         + (f": {err[:150]}" if err else ""))
    return _wrap_pcm_wav(pcm), ".wav"


# ---------------------------------------------------------------- backend (c)

def _sec_ms_gec():
    """Token Sec-MS-GEC v1: SHA-256 (huruf besar) dari waktu Windows
    File Time (detik Unix + offset epoch Windows, dibulatkan ke bawah
    ke 5 menit, dalam satuan 100-nanodetik) + token klien Edge.
    Berlaku ~5 menit — dihitung baru tiap koneksi."""
    ticks = (int(time.time()) + 11644473600) * 10_000_000
    ticks -= ticks % 3_000_000_000
    return hashlib.sha256(f"{ticks}{EDGE_TOKEN}".encode()).hexdigest().upper()


def _edge_ws_urls():
    """Daftar URL WebSocket Edge yang dicoba berurutan: host baru dulu,
    host klasik sebagai cadangan. Tiap URL bawa token + ConnectionId
    segar."""
    gec = _sec_ms_gec()
    cid = uuid.uuid4()
    return [
        (f"{EDGE_WS_NEW}?Ocp-Apim-Subscription-Key={EDGE_TOKEN}"
         f"&Sec-MS-GEC={gec}&Sec-MS-GEC-Version={EDGE_GEC_VERSION}"
         f"&ConnectionId={cid}"),
        (f"{EDGE_WS_CLASSIC}?TrustedClientToken={EDGE_TOKEN}"
         f"&Sec-MS-GEC={gec}&Sec-MS-GEC-Version={EDGE_GEC_VERSION}"
         f"&ConnectionId={cid}"),
    ]


def _edge_timestamp():
    """Format X-Timestamp yang dipakai Edge (UTC, gaya JS Date)."""
    return time.strftime("%a %b %d %Y %H:%M:%S GMT+0000 "
                         "(Coordinated Universal Time)", time.gmtime())


def _edge_ssml(text, voice_short):
    """SSML untuk satu suara Edge id-ID.
    LOKA-1-F17: nama voice di-escape untuk konteks ATRIBUT XML
    (kutip tunggal + ganda + < > &) — defense in depth di samping
    validasi ketat di _resolve_voice — supaya nama berisi
    "x'><break .../>" hanya jadi teks, bukan tag SSML aktif."""
    full = _edge_full_voice(voice_short)
    escaped_full = _xml_escape(full, {'"': "&quot;", "'": "&apos;"})
    body = _xml_escape(text)
    return (f"<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' "
            f"xml:lang='id-ID'><voice name='{escaped_full}'>"
            f"<prosody rate='+0%' pitch='+0Hz'>{body}</prosody>"
            f"</voice></speak>")


def _edge_config_message():
    return ("X-Timestamp:%s\r\n"
            "Content-Type:application/json; charset=utf-8\r\n"
            "Path:speech.config\r\n\r\n"
            "{\"context\":{\"synthesis\":{\"audio\":{\"metadataoptions\":"
            "{\"sentenceBoundaryEnabled\":\"false\",\"wordBoundaryEnabled\":"
            "\"false\"},\"outputFormat\":\"audio-24khz-48kbitrate-mono-mp3\"}}}}"
            % _edge_timestamp())


def _edge_ssml_message(text, voice_short):
    return ("X-RequestId:%s\r\n"
            "Content-Type:application/ssml+xml\r\n"
            "X-Timestamp:%s\r\n"
            "Path:ssml\r\n\r\n%s"
            % (str(uuid.uuid4()), _edge_timestamp(),
               _edge_ssml(text, voice_short)))


def _split_edge_message(msg):
    """Satu pesan WebSocket Edge -> ('audio', bytes) | ('end', None) |
    ('other', None). Dua format pesan dikenal:
    - Klasik (speech.platform.bing.com): pesan langsung dimulai header
      teks "Path:audio\\r\\n...\\r\\n\\r\\n" + bytes audio.
    - Host baru (api.msedgeservices.com): pesan audio diawali 2 byte
      panjang header (big-endian), lalu header teks ("X-RequestId:
      ...\\r\\nPath:audio\\r\\n"), lalu bytes audio langsung — tanpa
      pemisah \\r\\n\\r\\n. Pesan teks (turn.start/response) tetap
      tanpa prefix. Ditemukan lewat debug live 2026-12-06: parser lama
      membuang semua audio host baru karena tidak mengenal prefix ini.
    """
    if not msg:
        return "other", None
    if len(msg) > 2 and msg[0] == 0x00:
        hlen = int.from_bytes(msg[:2], "big")
        if 0 < hlen < len(msg):
            header = msg[2:2 + hlen]
            if b"Path:" in header:
                if b"Path:turn.end" in header:
                    return "end", None
                if b"Path:audio" in header:
                    return "audio", msg[2 + hlen:]
                return "other", None
    if b"Path:turn.end" in msg[:200]:
        return "end", None
    if msg.startswith(b"Path:audio"):
        sep = msg.find(b"\r\n\r\n")
        if sep == -1:
            return "other", None
        return "audio", msg[sep + 4:]
    return "other", None


class _EdgeWS:
    """Klien WebSocket minimal (stdlib) buat Edge TTS. Pola yang sama
    seperti WSClient di browser.py, tapi mengembalikan bytes mentah
    (bukan str) karena pesannya berisi audio biner, dan mendukung
    CONNECT lewat proxy env (sandbox tanpa direct egress)."""

    def __init__(self, url, timeout=60):
        self.timeout = timeout
        self.buf = b""
        u = urllib.parse.urlparse(url)
        self.secure = u.scheme == "wss"
        self.host = u.hostname
        self.port = u.port or (443 if self.secure else 80)
        path = u.path or "/"
        if u.query:
            path += "?" + u.query
        self.sock = self._connect()
        key = base64.b64encode(os.urandom(16)).decode()
        # Header set lengkap ala browser Edge — host baru menolak
        # handshake yang header-nya kurang lengkap (403) walaupun
        # tokennya benar (diverifikasi live: tanpa Pragma/Cache-Control/
        # Accept-Encoding/Accept-Language -> 403; dengan -> 101).
        req = ("GET %s HTTP/1.1\r\nHost: %s\r\n"
               "Upgrade: websocket\r\nConnection: Upgrade\r\n"
               "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n"
               "Pragma: no-cache\r\nCache-Control: no-cache\r\n"
               "Origin: %s\r\nUser-Agent: %s\r\n"
               "Accept-Encoding: gzip, deflate, br\r\n"
               "Accept-Language: en-US,en;q=0.9\r\n\r\n"
               % (path, u.netloc, key, EDGE_ORIGIN, EDGE_UA))
        self.sock.sendall(req.encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise RuntimeError("handshake WebSocket gagal: koneksi putus")
            head += chunk
            # LOKA-2-F13: header handshake tanpa cap — server jahat /
            # rusak bisa membuat head tumbuh tanpa batas. Header HTTP
            # normal jauh di bawah 64 KB.
            if len(head) > MAX_WS_HANDSHAKE_BYTES:
                raise RuntimeError(
                    "handshake WebSocket gagal: header terlalu besar "
                    f"(melebihi {MAX_WS_HANDSHAKE_BYTES // 1024} KB) — ditolak")
        first = head.split(b"\r\n", 1)[0]
        if b"101" not in first:
            raise RuntimeError("handshake WebSocket gagal: %r" % head[:200])
        expect = base64.b64encode(hashlib.sha1(
            (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()
        ).digest()).decode()
        accept = ""
        for line in head.split(b"\r\n\r\n", 1)[0].decode("latin-1").split("\r\n")[1:]:
            if line.lower().startswith("sec-websocket-accept:"):
                accept = line.split(":", 1)[1].strip()
                break
        if accept != expect:
            raise RuntimeError("handshake WebSocket gagal: Sec-WebSocket-Accept tidak cocok")

    def _connect(self):
        proxy = (os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY")
                 or os.environ.get("http_proxy") or os.environ.get("HTTP_PROXY") or "")
        # no_proxy: host lokal / yang dikecualikan tidak lewat proxy.
        no_proxy = (os.environ.get("no_proxy") or os.environ.get("NO_PROXY") or "")
        host_low = (self.host or "").lower().rstrip(".")
        bypass = host_low in ("localhost", "127.0.0.1", "::1")
        if not bypass and no_proxy:
            for ent in no_proxy.split(","):
                ent = ent.strip().lower().lstrip(".")
                if ent and (ent == "*" or host_low == ent
                            or host_low.endswith("." + ent)):
                    bypass = True
                    break
        if proxy and not bypass:
            pu = urllib.parse.urlparse(proxy)
            if pu.hostname and pu.port:
                # CONNECT lewat proxy — host tujuan tetap dibungkus TLS.
                # Proxy di sini butuh auth (user:pass di URL proxy) —
                # tanpa header Proxy-Authorization, CONNECT ditolak 403.
                connect_req = ("CONNECT %s:%d HTTP/1.1\r\nHost: %s:%d\r\n"
                               % (self.host, self.port, self.host, self.port))
                if pu.username:
                    auth = base64.b64encode(
                        ("%s:%s" % (urllib.parse.unquote(pu.username),
                                     urllib.parse.unquote(pu.password or ""))).encode()
                    ).decode()
                    connect_req += f"Proxy-Authorization: Basic {auth}\r\n"
                connect_req += "\r\n"
                # LOKA-1-F20: koneksi TCP/proxy menghormati timeout
                # percobaan ini (bukan 30 detik tetap) supaya deadline
                # global generate_voice tidak diterobos dari sini.
                raw = socket.create_connection(
                    (pu.hostname, pu.port),
                    timeout=max(1, min(self.timeout, 30)))
                raw.sendall(connect_req.encode())
                resp = b""
                while b"\r\n\r\n" not in resp:
                    chunk = raw.recv(4096)
                    if not chunk:
                        raise RuntimeError("proxy CONNECT gagal: koneksi putus")
                    resp += chunk
                    # LOKA-2-F13: cap yang sama seperti header handshake.
                    if len(resp) > MAX_WS_HANDSHAKE_BYTES:
                        raise RuntimeError(
                            "proxy CONNECT gagal: header terlalu besar "
                            f"(melebihi {MAX_WS_HANDSHAKE_BYTES // 1024} KB) — ditolak")
                if b" 200" not in resp.split(b"\r\n", 1)[0]:
                    raise RuntimeError("proxy CONNECT ditolak: %r" % resp[:200])
                raw = self._wrap(raw)
                return raw
        raw = socket.create_connection(
            (self.host, self.port),
            timeout=max(1, min(self.timeout, 30)))
        return self._wrap(raw)

    def _wrap(self, raw):
        if self.secure:
            ctx = ssl.create_default_context()
            return ctx.wrap_socket(raw, server_hostname=self.host)
        return raw

    def _recv_exact(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise RuntimeError("websocket putus")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def recv_msg(self):
        """Satu pesan lengkap sebagai bytes (fragmentasi digabung).
        Ping dijawab pong; close -> RuntimeError.
        LOKA-2-F13: panjang frame yang dideklarasikan + akumulasi
        fragmen dibatasi MAX_WS_MESSAGE_BYTES (10 MB, sama seperti cap
        audio) — server tidak bisa membuat parts tumbuh tanpa batas."""
        parts = b""
        while True:
            b1, b2 = self._recv_exact(2)
            fin = b1 & 0x80
            op = b1 & 0x0F
            ln = b2 & 0x7F
            if ln == 126:
                ln = struct.unpack(">H", self._recv_exact(2))[0]
            elif ln == 127:
                ln = struct.unpack(">Q", self._recv_exact(8))[0]
            if ln > MAX_WS_MESSAGE_BYTES:
                raise ValueError(
                    "pesan WebSocket terlalu besar "
                    f"({ln} byte, maks {MAX_WS_MESSAGE_BYTES} byte) — ditolak")
            if b2 & 0x80:
                self._recv_exact(4)  # server tidak mask, tapi buang saja
            payload = self._recv_exact(ln) if ln else b""
            if op == 9:  # ping -> pong
                self.send_frame(payload, 0xA)
                continue
            if op == 8:
                raise RuntimeError("websocket ditutup server")
            parts += payload
            if len(parts) > MAX_WS_MESSAGE_BYTES:
                raise ValueError(
                    "pesan WebSocket terlalu besar "
                    f"(melebihi {MAX_WS_MESSAGE_BYTES} byte setelah fragmen "
                    "digabung) — ditolak")
            if fin:
                return parts

    def send_frame(self, payload, opcode=1):
        if isinstance(payload, str):
            payload = payload.encode()
        mask = os.urandom(4)
        ln = len(payload)
        head = bytes([0x80 | opcode])
        if ln < 126:
            head += bytes([0x80 | ln])
        elif ln < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", ln)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", ln)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(head + mask + masked)

    def set_timeout(self, s):
        self.sock.settimeout(s)

    def close(self):
        try:
            self.send_frame(b"", 0x8)
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass


_EDGE_RETRY_DELAYS = (5, 15)  # jeda antar percobaan ulang handshake (detik)


def _is_transient_edge_error(e):
    """403 handshake / timeout / koneksi putus = sementara (Microsoft
    me-rate-limit IP, atau proxy lambat) — layak dicoba ulang.
    Error isi (mis. 'tidak mengembalikan audio') = bukan sementara."""
    if isinstance(e, (TimeoutError, socket.timeout, ConnectionError, OSError)):
        return True
    msg = str(e)
    return ("403" in msg or "handshake WebSocket gagal" in msg
            or "koneksi putus" in msg or "timeout" in msg.lower())


def _fetch_edge_tts(text, voice_short, timeout=60):
    """Synthesize via Edge TTS. Kembalikan bytes MP3. Coba host baru
    dulu, lalu host klasik kalau host baru menolak handshake.
    Handshake 403 itu flaky (rate-limit IP bersama di sandbox —
    2026-12-06: 3 berhasil / 3 gagal 403 dalam ~10 menit) — tiap host
    dicoba ulang sampai 3x dengan jeda 5 lalu 15 detik sebelum pindah
    host. Error isi langsung pindah host tanpa jeda.
    LOKA-1-F20: timeout di sini adalah anggaran TOTAL seluruh
    percobaan + jeda (bukan per percobaan). generate_voice memanggil
    dengan sisa waktu menuju deadline global — jadi jeda retry tidak
    bisa lagi membuat satu /suara menggantung melewati deadline."""
    deadline = time.monotonic() + timeout
    last_error = None
    for url in _edge_ws_urls():
        for attempt, delay in enumerate((0,) + _EDGE_RETRY_DELAYS):
            if attempt:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(
                        f"Edge TTS melewati batas waktu ({timeout:.0f} detik)")
                time.sleep(min(delay, remaining))
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(
                    f"Edge TTS melewati batas waktu ({timeout:.0f} detik)")
            try:
                return _fetch_edge_tts_once(
                    text, voice_short, url, min(timeout, remaining))
            except Exception as e:
                last_error = e
                if not _is_transient_edge_error(e):
                    break
                continue
    raise RuntimeError(f"Edge TTS gagal di semua host: {last_error}")


def _fetch_edge_tts_once(text, voice_short, url, timeout=60):
    """Satu kali synthesize lewat satu URL WebSocket Edge."""
    ws = _EdgeWS(url, timeout=timeout)
    deadline = time.time() + timeout
    try:
        ws.set_timeout(timeout)
        ws.send_frame(_edge_config_message())
        ws.send_frame(_edge_ssml_message(text, voice_short))
        audio = bytearray()
        while True:
            left = deadline - time.time()
            if left <= 0:
                raise TimeoutError("Edge TTS timeout")
            ws.set_timeout(left)
            kind, data = _split_edge_message(ws.recv_msg())
            if kind == "audio" and data:
                audio += data
                if len(audio) > MAX_AUDIO_BYTES:
                    raise ValueError(
                        "Audio Edge TTS terlalu besar (> 10 MB) — ditolak.")
            elif kind == "end":
                break
        if not audio:
            raise ValueError("Edge TTS tidak mengembalikan audio")
        return bytes(audio)
    finally:
        ws.close()


# ---------------------------------------------------------------- pilih provider

def _is_provider_host(host, domain):
    """Hostname persis domain resmi, atau subdomain-nya
    (api.groq.com lolos; groq.com.evil.example tidak — endswith
    dicek dengan titik di depan). LOKA-1-F22."""
    host = (host or "").lower()
    return host == domain or host.endswith("." + domain)


def _pick_providers():
    """(openrouter, groq, gemini) dari provider yang enabled + punya
    api_key. Tanpa baca file mentah — lewat read_providers() supaya
    format list/dict sama-sama ditangani."""
    try:
        from providers_api import read_providers
        providers = read_providers()
    except Exception:
        return None, None, None
    if isinstance(providers, dict):
        providers = providers.get("providers", []) or []
    openrouter = groq = gemini = None
    for p in providers or []:
        if not isinstance(p, dict) or not p.get("enabled"):
            continue
        base = str(p.get("base_url") or p.get("endpoint") or "")
        key = str(p.get("api_key") or "").strip()
        if not base or not key or key.startswith("ISI_"):
            continue
        # LOKA-1-F22: kenali provider dari hostname persis (urlparse)
        # + skema wajib https — substring dulu juga cocok dengan
        # openrouter.ai.evil.example dan http:// polos.
        try:
            parsed = urllib.parse.urlparse(base)
        except Exception:
            continue
        if parsed.scheme.lower() != "https":
            continue
        host = (parsed.hostname or "").lower()

        if _is_provider_host(host, "openrouter.ai") and openrouter is None:
            openrouter = p
        elif _is_provider_host(host, "groq.com") and groq is None:
            groq = p
        elif (_is_provider_host(host, "generativelanguage.googleapis.com")
              and gemini is None):
            gemini = p
    return openrouter, groq, gemini


# ---------------------------------------------------------------- API utama

def generate_voice(text, voice=None):
    """Buat satu file suara dari teks.

    Kembalikan dict:
      ok: {ok, path, url, backend, model, voice, format, duration_ms}
      gagal: {ok: False, error}
    Tidak pernah raise.
    """
    text = (text or "").strip()
    if not text:
        return {"ok": False, "error": "Teks kosong. Cara pakai: /suara <teks> [--suara ardi|gadis]"}
    if len(text) > MAX_TEXT_CHARS:
        return {"ok": False,
                "error": f"Teks terlalu panjang ({len(text)}/{MAX_TEXT_CHARS} karakter) — potong jadi beberapa bagian."}
    # LOKA-1-F17: tolak nama suara custom yang tidak valid di awal,
    # sebelum provider mana pun dipanggil (generate_voice tidak raise).
    try:
        _validate_voice_name(voice)
    except ValueError as e:
        return {"ok": False, "error": str(e)}

    # LOKA-1-F20/F44: deadline global — semua backend berbayar +
    # semua retry Edge harus selesai dalam GLOBAL_DEADLINE_S (180
    # detik) sejak generate_voice dipanggil. Tiap panggilan hanya
    # mendapat SISA waktu (timeout=remaining), jadi total tidak bisa
    # melewati deadline kecuali overshoot kecil dari request yang
    # sudah berjalan saat deadline tiba.
    deadline = time.monotonic() + GLOBAL_DEADLINE_S

    def _remaining():
        return deadline - time.monotonic()

    openrouter, groq, gemini = _pick_providers()
    attempts = []  # (label, model, voice, callable) sesuai prioritas:
    # Gemini dulu (perintah paduka — key Gemini sudah ada), baru OpenRouter, lalu Groq.
    if gemini is not None:
        attempts.append(("gemini", DEFAULT_GEMINI_TTS_MODEL,
                         _resolve_voice(voice, "gemini"),
                         lambda m, v, timeout: _post_gemini_native(
                             str(gemini.get("api_key")), m, v, text,
                             timeout=timeout)))
    if openrouter is not None:
        attempts.append(("openrouter", DEFAULT_OPENROUTER_MODEL,
                         _resolve_voice(voice, "openrouter"),
                         lambda m, v, timeout: _post_openai_audio(
                             str(openrouter.get("base_url") or openrouter.get("endpoint")),
                             str(openrouter.get("api_key")), m, v, text,
                             timeout=timeout)))
    if groq is not None:
        attempts.append(("groq", DEFAULT_GROQ_MODEL,
                         _resolve_voice(voice, "groq"),
                         lambda m, v, timeout: _post_openai_audio(
                             str(groq.get("base_url") or groq.get("endpoint")),
                             str(groq.get("api_key")), m, v, text,
                             timeout=timeout)))

    last_error = ""
    for label, model, vname, fn in attempts:
        remaining = _remaining()
        if remaining <= 0:
            last_error = (
                f"Suara gagal: melewati batas waktu {GLOBAL_DEADLINE_S} detik — "
                "coba lagi dengan teks yang lebih pendek.")
            break
        try:
            out = fn(model, vname, timeout=remaining)
            raw, forced_suffix = (out if isinstance(out, tuple) else (out, None))
            suffix, dur = _detect_audio(raw)
            if not suffix:
                last_error = f"Backend {label} mengembalikan data bukan audio."
                continue
            # LOKA-1-F23: durasi tak ter-parse (file rusak/truncate)
            # ditolak, bukan disimpan sebagai sukses.
            if dur is None:
                last_error = (f"Backend {label} mengembalikan audio yang rusak "
                              "(durasi tidak bisa dibaca).")
                continue
            if forced_suffix:
                # Gemini native: PCM dibungkus WAV — deteksi sudah lolos,
                # paksa suffix .wav supaya ekstensi sesuai isi.
                suffix = forced_suffix
            rel, url, dur2 = _save_audio(raw, text, suffix)
            return {"ok": True, "path": rel, "url": url, "backend": label,
                    "model": model, "voice": vname,
                    "format": suffix.lstrip("."), "duration_ms": dur2 or dur}
        except urllib.error.HTTPError as e:
            last_error = _friendly_http_error(e)
        except Exception as e:
            last_error = f"Backend {label} gagal: {e}"

    # Fallback terakhir — tanpa key. Dipakai kalau tidak ada provider
    # suara, atau semua backend di atas gagal.
    edge_voice = _resolve_voice(voice, "edge-tts")
    remaining = _remaining()
    if remaining <= 0:
        # Deadline sudah lewat sebelum Edge dicoba — jangan panggil
        # Edge (retry-nya saja bisa makan 20+ detik), langsung gagal
        # dengan pesan yang jelas.
        err = (f"Edge TTS dilewati: melewati batas waktu "
               f"{GLOBAL_DEADLINE_S} detik.")
    else:
        try:
            # LOKA-2-F35: Edge hanya dapat jatahnya sendiri
            # (min(sisa, 60 dtk)) — bukan seluruh sisa anggaran.
            raw = _fetch_edge_tts(text, edge_voice,
                                  timeout=min(remaining, EDGE_BUDGET_S))
            suffix, dur = _detect_audio(raw)
            if not suffix:
                raise ValueError("Edge TTS mengembalikan data bukan audio")
            # LOKA-1-F23: durasi tak ter-parse -> tolak.
            if dur is None:
                raise ValueError(
                    "Edge TTS mengembalikan audio yang rusak "
                    "(durasi tidak bisa dibaca)")
            rel, url, dur2 = _save_audio(raw, text, suffix)
            return {"ok": True, "path": rel, "url": url, "backend": "edge-tts",
                    "model": "edge-tts", "voice": edge_voice,
                    "format": suffix.lstrip("."), "duration_ms": dur2 or dur}
        except urllib.error.HTTPError as e:
            err = _friendly_http_error(e)
        except Exception as e:
            err = f"Edge TTS gagal: {e}"
    if last_error:
        return {"ok": False, "error": f"{last_error} Fallback Edge TTS juga gagal: {err}"}
    return {"ok": False, "error": err}
