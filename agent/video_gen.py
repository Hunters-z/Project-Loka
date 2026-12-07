# Generate video dari teks (/video) — stdlib saja, tanpa dependensi.
#
# Video itu ASINKRON: submit -> poll -> unduh, memakan waktu menit
# (bukan detik seperti gambar). Modul ini menyediakan dua cara pakai:
#   generate_video(prompt, ...) — sinkron, blokir sampai selesai/gagal
#     (maks ~10 menit); dipakai tes + skrip.
#   start_video_job(prompt, ..., chat_id, on_done) — kembali SEGERA,
#     pekerjaan jalan di thread daemon; on_done(result) dipanggil saat
#     selesai/gagal. Dipakai perintah chat /video (perintah harus
#     kembali langsung dengan "lagi dibuat", bukan menunggu video jadi).
#
# Backend berprioritas (keduanya asinkron, keduanya berbayar).
# Urutan ini perintah paduka 2026-12-06: Gemini dipakai dulu (key
# Gemini paduka sudah ada), OpenRouter hanya cadangan kalau gagal.
#   a. Gemini Veo native — POST /v1beta/models/{model}:predictLongRunning
#      {instances:[{prompt}], parameters:{aspectRatio, resolution,
#      durationSeconds, sampleCount:1}} -> {name: "models/.../operations/..."}
#      -> GET /v1beta/{name} sampai done -> unduh
#      response.generateVideoResponse.generatedSamples[0].video.uri
#      Model default "veo-3.1-fast-generate-preview" (4/6/8 detik).
#      Dok: https://ai.google.dev/gemini-api/docs/video
#      PERHATIAN: ID model "-preview" ini punya tanggal shutdown paling
#      awal 22 Okt 2026 di halaman deprecation Google (pengganti yang
#      disebut: gemini-omni-1.1-flash). Kalau suatu hari 404, ganti
#      DEFAULT_GEMINI_MODEL di bawah — atau pakai backend OpenRouter
#      (model katalognya masih aktif per dok yang dibaca 6 Des 2026).
#   b. OpenRouter — POST {origin}/api/v1/videos {model, prompt, duration,
#      resolution, aspect_ratio, generate_audio} -> 202 {id, polling_url}
#      -> GET polling_url sampai completed -> unduh dari urls[0] /
#      unsigned_urls[0] / /api/v1/videos/{id}/content?index=0.
#      Model default "google/veo-3.1-fast" (4/6/8 detik, 720p/1080p,
#      16:9/9:16, audio asli).
#      Dok: https://openrouter.ai/docs/guides/overview/multimodal/video-generation
# TIDAK ADA fallback tanpa key: video gratis tanpa key praktis tidak
# ada. Kalau tidak ada provider video, hasil = error Bahasa Indonesia
# yang jelas (tambah key Gemini/OpenRouter di pengaturan provider).
#
# Hasil disimpan di data/videos/<YYYY-MM-DD>/video-<timestamp>-<slug>-<token>.mp4
# (token acak 32 hex — F40: URL tidak lagi mudah ditebak)
# dan divalidasi magic bytes MP4 dulu — bukan video = gagal.
#
# Fail-soft: semua kegagalan dikembalikan sebagai {ok: False, error}
# berbahasa Indonesia; fungsi ini TIDAK PERNAH raise ke pemanggil chat.
# API key tidak pernah ditulis ke log / pesan error.
import json
import re
import secrets
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
VIDEOS_DIR = BASE / "data" / "videos"
WIB = timezone(timedelta(hours=7))

TIMEOUT_SUBMIT_S = 60     # submit job (Veo kadang lambat menjawab)
TIMEOUT_POLL_S = 30       # satu poll status
TIMEOUT_DOWNLOAD_S = 300  # unduh file video (ukuran MB)
POLL_INTERVAL_OPENROUTER_S = 20   # dok OpenRouter: ~30 dtk; 20 dtk cukup
POLL_INTERVAL_GEMINI_S = 10       # contoh resmi Google: 10 dtk
MAX_WAIT_S = 600          # batas total satu job: 10 menit, lalu menyerah
# F10: tiap attempt backend punya jatah sendiri (di dalam batas total
# di atas) supaya backend pertama yang lambat tidak menghabiskan
# seluruh waktu dan mematikan fallback.
GEMINI_BUDGET_S = 360      # Gemini maks 6 menit per attempt
OPENROUTER_BUDGET_S = 240  # OpenRouter maks 4 menit per attempt
MAX_VIDEO_BYTES = 100_000_000  # F9: respons / file video maks 100 MB
MAX_CONCURRENT_VIDEO_JOBS = 2  # F11: job video berjalan bersamaan
MAX_JOBS = 100                 # F11: total entri _JOBS di memori
JOB_TTL_S = 3600               # F11: job selesai/gagal dihapus setelah 1 jam
VIDEO_RETENTION_DAYS = 30      # F16: video lebih tua dari ini dihapus
                               # otomatis saat video baru disimpan
MAX_PROMPT_CHARS = 1000
VALID_DURATIONS = (4, 6, 8)
DEFAULT_DURATION = 8
VALID_ASPECTS = ("16:9", "9:16")
DEFAULT_ASPECT = "16:9"
# LOKA-2-F42: resolusi hanya 720p/1080p (nilai yang dipakai
# _run_gemini/_run_openrouter). Nilai lain DITOLAK di generate_video /
# start_video_job dengan pesan jelas — bukan diteruskan mentah.
VALID_RESOLUTIONS = ("720p", "1080p")
DEFAULT_RESOLUTION = "720p"
DEFAULT_OPENROUTER_MODEL = "google/veo-3.1-fast"
DEFAULT_GEMINI_MODEL = "veo-3.1-fast-generate-preview"
GEMINI_API_ROOT = "https://generativelanguage.googleapis.com/v1beta"

_JOBS = {}  # job_id -> {status, prompt, duration, aspect_ratio, model, backend, started_at, result}
_JOBS_LOCK = threading.Lock()


def _now_wib():
    return datetime.now(WIB)


def _normalize_duration(duration):
    """Durasi apa pun -> 4/6/8 terdekat (Veo hanya mendukung itu).
    Bukan angka / kosong -> default 8."""
    try:
        d = int(duration)
    except Exception:
        return DEFAULT_DURATION
    if d <= 4:
        return 4
    if d <= 6:
        return 6
    return 8


def _normalize_aspect(aspect):
    a = str(aspect or "").strip().replace(" ", "")
    return a if a in VALID_ASPECTS else DEFAULT_ASPECT


def _slugify(prompt):
    s = re.sub(r"[^a-z0-9]+", "-", (prompt or "").lower()).strip("-")
    return (s or "video")[:40].strip("-") or "video"


# --- F8: validasi --model (choke point) ---
# Model user TIDAK PERNAH diteruskan mentah ke URL/payload provider.
# Gemini: ID Veo, pola ketat ^veo-[A-Za-z0-9._-]+$ (tolak .. / ? & = spasi).
# OpenRouter: provider/model, ^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*$
# (tolak .. dan karakter URL). Satu model cukup valid untuk SALAH SATU
# backend untuk lolos choke point; tiap attempt hanya memakai backend
# yang modelnya valid untuk backend itu (lihat generate_video).
_GEMINI_MODEL_RE = re.compile(r"^veo-[A-Za-z0-9._-]+$")
_OPENROUTER_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*$")


def _is_valid_gemini_model(model):
    return bool(model) and ".." not in model and bool(_GEMINI_MODEL_RE.match(model))


def _is_valid_openrouter_model(model):
    return bool(model) and ".." not in model and bool(_OPENROUTER_MODEL_RE.match(model))


def _model_error(model):
    # LOKA-2-F40: model user dipotong ke 100 karakter (+ "…") —
    # menggemakan --model utuh (sampai ~10k karakter) membanjiri
    # balasan chat / log tanpa guna.
    _m = str(model or "")
    if len(_m) > 100:
        _m = _m[:100] + "…"
    return (f"Model video tidak valid: {_m!r}. "
            "Untuk Gemini pakai ID Veo, mis. veo-3.1-fast-generate-preview; "
            "untuk OpenRouter pakai format provider/model, mis. google/veo-3.1-fast.")


def _prune_jobs_locked(now=None):
    """Hapus job selesai/gagal berumur > 1 jam, lalu tegakkan cap 100
    entri (evict yang selesai paling lama dulu). Dipanggil dengan
    _JOBS_LOCK sudah dipegang."""
    now = time.monotonic() if now is None else now
    finished = []
    for jid, job in list(_JOBS.items()):
        if job.get("status") in ("selesai", "gagal"):
            fin = job.get("finished_monotonic")
            if fin is not None and now - fin > JOB_TTL_S:
                del _JOBS[jid]
            else:
                finished.append((fin if fin is not None else job.get("started_monotonic") or 0, jid))
    if len(_JOBS) > MAX_JOBS:
        # Evict yang selesai paling lama dulu.
        finished.sort()
        for _ts, jid in finished:
            if len(_JOBS) <= MAX_JOBS:
                break
            _JOBS.pop(jid, None)
    if len(_JOBS) > MAX_JOBS:
        # Masih berlebih (seharusnya tak terjadi: job berjalan maks 2)
        # — evict entri paling lama apa pun statusnya.
        ordered = sorted(_JOBS.items(),
                         key=lambda kv: kv[1].get("started_monotonic") or 0)
        for jid, _job in ordered:
            if len(_JOBS) <= MAX_JOBS:
                break
            _JOBS.pop(jid, None)


def _prune_jobs():
    with _JOBS_LOCK:
        _prune_jobs_locked()


def _is_mp4(raw):
    """MP4 asli: box 'ftyp' di offset 4 + ukuran masuk akal.
    Halaman error HTML / JSON dari provider tidak lolos."""
    return bool(raw) and len(raw) > 4096 and raw[4:8] == b"ftyp"


# --- LOKA-1-F12/F13: validasi URL video ---
def _is_provider_host(host, domain):
    """Hostname persis domain resmi, atau subdomain-nya
    (openrouter.ai / api.openrouter.ai lolos; openrouter.ai.evil.com
    tidak — endswith dicek dengan titik di depan)."""
    host = (host or "").lower()
    return host == domain or host.endswith("." + domain)


def _short(text, n=300):
    """Potong pesan error provider ke n karakter (LOKA-1-F15) supaya
    tidak membanjiri chat."""
    return str(text or "")[:n]


def _validate_video_download_url(url):
    """LOKA-1-F12: URL unduhan/polling video dari respons provider
    hanya boleh https dengan host allowlist (openrouter.ai dan
    *.googleapis.com — tempat OpenRouter/Gemini menyajikan video).
    Tolak file:///ftp:///http://, URL berkredensial, dan host lain.
    Raise ValueError kalau tidak lolos — pemanggil memutuskan apakah
    kandidat ini dilewati (unduhan) atau gagal (polling/URI tunggal)."""
    try:
        parsed = urllib.parse.urlparse(str(url or ""))
    except Exception:
        raise ValueError("URL video dari provider tidak valid.")
    if parsed.scheme.lower() != "https":
        raise ValueError(
            "URL video dari provider ditolak: skema harus https "
            f"(dapat {parsed.scheme or '-'}).")
    host = (parsed.hostname or "").lower()
    if not host:
        raise ValueError("URL video dari provider ditolak: tanpa hostname.")
    if parsed.username or parsed.password:
        raise ValueError(
            "URL video dari provider ditolak: mengandung kredensial.")
    if (_is_provider_host(host, "openrouter.ai")
            or _is_provider_host(host, "googleapis.com")):
        return
    raise ValueError(
        f"URL video dari provider ditolak: host {host!r} di luar allowlist "
        "(openrouter.ai, *.googleapis.com).")


def _prune_old_videos(max_age_s=None):
    """LOKA-1-F16: hapus file .mp4 di data/videos/ yang lebih tua dari
    VIDEO_RETENTION_DAYS (30 hari). Best-effort: tidak pernah raise.
    Dipanggil tiap _save_video — file baru tidak pernah disentuh.
    Kembalikan jumlah file yang dihapus."""
    if max_age_s is None:
        max_age_s = VIDEO_RETENTION_DAYS * 86400
    try:
        if not VIDEOS_DIR.is_dir():
            return 0
        cutoff = time.time() - max_age_s
        removed = 0
        for path in VIDEOS_DIR.rglob("*.mp4"):
            try:
                if path.is_file() and path.stat().st_mtime < cutoff:
                    path.unlink()
                    removed += 1
            except OSError:
                continue
        return removed
    except Exception:
        return 0


def _save_video(raw, prompt):
    """Simpan bytes video yang sudah tervalidasi. Kembalikan
    (path_relatif_dari_root, url). Raise ValueError kalau bukan MP4
    atau kalau ukurannya > 100 MB (F9). Nama file memakai token acak
    32 hex (F40) supaya URL tidak mudah ditebak."""
    # LOKA-1-F16: bersihkan video lama (> 30 hari) sebelum menyimpan
    # yang baru — disk tidak tumbuh tanpa batas.
    _prune_old_videos()
    if len(raw) > MAX_VIDEO_BYTES:
        raise ValueError("file video terlalu besar (> 100 MB) — unduhan ditolak")
    if not _is_mp4(raw):
        raise ValueError("data yang diunduh bukan file video (MP4)")
    day = _now_wib().strftime("%Y-%m-%d")
    stamp = _now_wib().strftime("%H%M%S")
    folder = VIDEOS_DIR / day
    folder.mkdir(parents=True, exist_ok=True)
    slug = _slugify(prompt)
    name = f"video-{stamp}-{slug}-{secrets.token_hex(16)}.mp4"
    path = folder / name
    # Hindari timpa file kalau token kebetulan sama (praktis mustahil)
    # — buat token baru, bukan menimpa.
    while path.exists():
        path = folder / f"video-{stamp}-{slug}-{secrets.token_hex(16)}.mp4"
    path.write_bytes(raw)
    try:
        rel = path.relative_to(BASE).as_posix()
    except ValueError:
        # VIDEOS_DIR di luar root repo (mis. saat tes) — kembalikan path
        # absolut sebagai rel.
        rel = path.as_posix()
    # URL publik mengikuti route /videos/ di server (bukan "data/..."):
    # /videos/<tanggal>/<file>.mp4 — pola yang sama seperti /images/
    # (route-nya melayani data/videos/... di balik URL /videos/...).
    try:
        url = "/videos/" + path.relative_to(VIDEOS_DIR).as_posix()
    except ValueError:
        url = rel
    return rel, url


def _timeout_for(base_timeout, deadline):
    """Timeout satu panggilan = min(timeout dasar, sisa deadline)
    (LOKA-2-F6). Deadline sudah lewat -> TimeoutError, jangan panggil
    provider lagi."""
    if deadline is None:
        return base_timeout
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("waktu tunggu habis — video belum selesai")
    return max(0.5, min(base_timeout, remaining))


# --- LOKA-2-F3: redirect aman untuk panggilan video ---
# urllib bawaan meneruskan SEMUA header (kecuali content-length /
# content-type) saat redirect — termasuk Authorization + x-goog-api-key —
# dan tidak memvalidasi tujuan redirect (bypass allowlist F12).
_SENSITIVE_HEADER_NAMES = {"authorization", "x-goog-api-key", "x-api-key",
                           "x-auth-token", "cookie"}
_VIDEO_OPENER = None


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Redirect handler video: tiap tujuan redirect divalidasi ulang
    terhadap allowlist video yang sama (https + openrouter.ai /
    *.googleapis.com) SEBELUM di-fetch — redirect ke host lain atau
    http polos ditolak. Header sensitif (Authorization, x-goog-api-key,
    ...) TIDAK ikut redirect ke origin lain (hostname:port berbeda):
    key tidak pernah bocor ke host redirect. Redirect dalam origin
    yang sama tetap membawa auth (endpoint provider yang sama masih
    butuh key — mis. poll di host yang sama)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        newurl = urllib.parse.urljoin(req.full_url, newurl)
        _validate_video_download_url(newurl)
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is None:
            return None
        try:
            old = urllib.parse.urlparse(req.full_url)
            nxt = urllib.parse.urlparse(new.full_url)
            if ((old.hostname or "").lower() != (nxt.hostname or "").lower()
                    or (old.port or None) != (nxt.port or None)):
                for _h in list(new.headers.keys()) + list(new.unredirected_hdrs.keys()):
                    if _h.lower() in _SENSITIVE_HEADER_NAMES:
                        new.headers.pop(_h, None)
                        new.unredirected_hdrs.pop(_h, None)
        except Exception:
            pass
        return new


def _video_opener():
    """Opener khusus panggilan video (satu instance, dipakai ulang).
    build_opener menambahkan handler default (termasuk ProxyHandler
    dari env, seperti urlopen) + _SafeRedirectHandler di atas sebagai
    pengganti HTTPRedirectHandler bawaan."""
    global _VIDEO_OPENER
    if _VIDEO_OPENER is None:
        _VIDEO_OPENER = urllib.request.build_opener(_SafeRedirectHandler())
    return _VIDEO_OPENER


def _http_once(req, timeout=60):
    """Satu panggilan HTTP (lewat opener video: proxy env + redirect
    aman F3). F9: respons dibatasi maks 100 MB — cek Content-Length
    dulu, lalu read(100 MB + 1) dan tolak kalau lebih. Raise
    ValueError kalau respons terlalu besar."""
    with _video_opener().open(req, timeout=timeout) as resp:
        try:
            clen = resp.headers.get("Content-Length") if hasattr(resp, "headers") else None
        except Exception:
            clen = None
        if clen is not None:
            try:
                n = int(clen)
            except Exception:
                n = None
            if n is not None and n > MAX_VIDEO_BYTES:
                raise ValueError("respons provider terlalu besar (> 100 MB) — unduhan ditolak")
        raw = resp.read(MAX_VIDEO_BYTES + 1)
        if len(raw) > MAX_VIDEO_BYTES:
            raise ValueError("respons provider terlalu besar (> 100 MB) — unduhan ditolak")
        return resp.status, raw


def _http_with_retry(req, timeout=60, deadline=None):
    """Satu retry untuk error jaringan saja (timeout / koneksi putus).
    HTTPError (401/404/429/...) tidak di-retry — itu bukan gangguan
    jaringan, dan mengulanginya hanya membuang kuota. LOKA-2-F6:
    tiap percobaan memakai min(timeout, sisa deadline)."""
    last = None
    for _ in range(2):
        try:
            return _http_once(req, timeout=_timeout_for(timeout, deadline))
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
        return ("Model video tidak ditemukan (404) di provider ini — "
                "mungkin ID model sudah pensiun; coba model lain.")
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


def _pick_providers():
    """(openrouter_atau_None, gemini_atau_None) dari provider
    yang enabled + punya api_key. Tanpa baca file mentah — lewat
    read_providers() supaya format list/dict sama-sama ditangani.
    Gemini dikenali dari domainnya saja (endpoint native v1beta
    dibangun sendiri, bukan dari base_url /openai milik chat)."""
    try:
        from providers_api import read_providers
        providers = read_providers()
    except Exception:
        return None, None
    if isinstance(providers, dict):
        providers = providers.get("providers", []) or []
    openrouter = None
    gemini = None
    for p in providers or []:
        if not isinstance(p, dict) or not p.get("enabled"):
            continue
        base = str(p.get("base_url") or p.get("endpoint") or "")
        key = str(p.get("api_key") or "").strip()
        if not base or not key or key.startswith("ISI_"):
            continue
        # LOKA-1-F13: kenali provider dari hostname persis (urlparse)
        # + skema wajib https — substring dulu juga cocok dengan
        # openrouter.ai.evil.example dan http:// polos.
        try:
            parsed = urllib.parse.urlparse(base)
        except Exception:
            continue
        if parsed.scheme.lower() != "https":
            continue
        host = parsed.hostname or ""
        if _is_provider_host(host, "openrouter.ai") and openrouter is None:
            openrouter = p
        elif (_is_provider_host(host, "generativelanguage.googleapis.com")
              and gemini is None):
            gemini = p
    return openrouter, gemini


def _openrouter_origin(base_url):
    """'https://openrouter.ai/api/v1' -> 'https://openrouter.ai';
    'https://openrouter.ai' tetap. Video endpoint = origin +
    '/api/v1/videos'."""
    origin = str(base_url or "").rstrip("/")
    if origin.endswith("/api/v1/videos"):
        origin = origin[: -len("/api/v1/videos")]
    elif origin.endswith("/api/v1"):
        origin = origin[: -len("/api/v1")]
    return origin or "https://openrouter.ai"


def _openrouter_submit(origin, api_key, model, prompt, duration, aspect, resolution,
                       deadline=None):
    """POST /api/v1/videos -> (job_id, polling_url)."""
    # LOKA-1-F13 pertahanan kedua: origin harus https + host OpenRouter
    # persis (bukan dari input user, tapi dari config provider).
    try:
        parsed = urllib.parse.urlparse(origin)
    except Exception:
        parsed = None
    if (parsed is None or parsed.scheme.lower() != "https"
            or not _is_provider_host(parsed.hostname or "", "openrouter.ai")):
        raise ValueError(
            "Origin OpenRouter tidak valid (harus https://openrouter.ai).")
    url = origin + "/api/v1/videos"
    payload = {"model": model, "prompt": prompt, "duration": duration,
               "resolution": resolution, "aspect_ratio": aspect}
    if "veo" in model.lower():
        payload["generate_audio"] = True  # Veo 3.1: audio asli
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {api_key}"},
        method="POST")
    # LOKA-2-F6: timeout submit dipotong sisa deadline attempt.
    _status, raw = _http_with_retry(req, timeout=TIMEOUT_SUBMIT_S, deadline=deadline)
    try:
        data = json.loads(raw.decode("utf-8", "ignore"))
    except Exception:
        raise ValueError("respons provider bukan JSON")
    job_id = data.get("id")
    polling_url = data.get("polling_url")
    if not job_id or not polling_url:
        err = (data.get("error") or {})
        raise ValueError(str(err.get("message") or "provider tidak mengembalikan job video"))
    return job_id, polling_url


def _openrouter_poll_once(origin, api_key, polling_url, deadline=None):
    """Satu poll ke polling_url (URL absolut dari submit)."""
    # LOKA-1-F12: polling_url dari respons provider divalidasi dulu —
    # file:// atau host lain tidak pernah di-fetch.
    _validate_video_download_url(polling_url)
    req = urllib.request.Request(
        polling_url, method="GET",
        headers={"Authorization": f"Bearer {api_key}"})
    # LOKA-2-F6: timeout poll dipotong sisa deadline attempt.
    _status, raw = _http_with_retry(req, timeout=TIMEOUT_POLL_S, deadline=deadline)
    try:
        return json.loads(raw.decode("utf-8", "ignore"))
    except Exception:
        raise ValueError("respons polling provider bukan JSON")


def _download_first_ok(candidates, deadline=None):
    """candidates: [(url, headers_dict)] berurutan. Kembalikan bytes
    MP4 pertama yang valid; raise ValueError kalau semuanya gagal.
    F10: unduhan dicek deadline-nya dulu dan memakai timeout = sisa
    waktu (maks TIMEOUT_DOWNLOAD_S), supaya thread tidak hidup
    melewati deadline."""
    last_err = "tidak ada URL unduhan dari provider"
    for url, headers in candidates:
        if not url:
            continue
        # LOKA-1-F12: kandidat di luar allowlist (mis. file:// atau
        # host CDN asing dari respons provider) DILEWATI, bukan
        # di-fetch — kandidat berikutnya (termasuk /content endpoint
        # di origin OpenRouter sendiri) tetap dicoba.
        try:
            _validate_video_download_url(url)
        except ValueError as e:
            last_err = str(e)
            continue
        if deadline is not None and time.monotonic() > deadline:
            raise TimeoutError("waktu tunggu habis — video belum selesai")
        dl_timeout = TIMEOUT_DOWNLOAD_S
        if deadline is not None:
            dl_timeout = max(1, min(TIMEOUT_DOWNLOAD_S, int(deadline - time.monotonic())))
        try:
            req = urllib.request.Request(url, method="GET", headers=headers or {})
            _status, raw = _http_once(req, timeout=dl_timeout)
            if _is_mp4(raw):
                return raw
            last_err = "unduhan dari provider bukan file video (MP4)"
        except urllib.error.HTTPError as e:
            last_err = _friendly_http_error(e)
        except Exception as e:
            # LOKA-1-F15: pesan error unduhan dipotong ke 300 karakter.
            last_err = _short(f"unduhan gagal: {e}")
    raise ValueError(last_err)


def _run_openrouter(provider, prompt, duration, aspect, resolution, model, deadline):
    """Submit + poll + unduh lewat OpenRouter. Kembalikan bytes MP4."""
    origin = _openrouter_origin(provider.get("base_url") or provider.get("endpoint"))
    api_key = str(provider.get("api_key"))
    job_id, polling_url = _openrouter_submit(
        origin, api_key, model, prompt, duration, aspect, resolution, deadline=deadline)
    # LOKA-2-F41: job_id dari respons provider divalidasi ketat
    # sebelum diinterpolasi ke URL /content (tolak .. / ? # dst).
    _validate_provider_job_id(job_id)
    failures = 0
    while True:
        if time.monotonic() > deadline:
            raise TimeoutError("waktu tunggu habis — video belum selesai")
        time.sleep(POLL_INTERVAL_OPENROUTER_S)
        if time.monotonic() > deadline:
            raise TimeoutError("waktu tunggu habis — video belum selesai")
        try:
            data = _openrouter_poll_once(origin, api_key, polling_url, deadline=deadline)
        except Exception:
            failures += 1
            if failures >= 3:
                raise ValueError("polling status video gagal 3x berturut-turut")
            continue
        failures = 0
        status = str(data.get("status") or "").lower()
        if status == "completed":
            urls = data.get("urls") or []
            unsigned = data.get("unsigned_urls") or []
            auth = {"Authorization": f"Bearer {api_key}"}
            candidates = []
            if urls:
                candidates.append((urls[0], {}))  # signed URL, tanpa key
            if unsigned:
                candidates.append((unsigned[0], auth))
            candidates.append((f"{origin}/api/v1/videos/{urllib.parse.quote(job_id, safe='')}/content?index=0", auth))
            return _download_first_ok(candidates, deadline=deadline)
        if status in ("failed", "cancelled", "expired"):
            err = data.get("error") or {}
            msg = err.get("message") if isinstance(err, dict) else str(err)
            # LOKA-1-F15: pesan error provider dipotong ke 300 karakter.
            raise ValueError(f"video gagal di provider ({status})"
                             + (f": {_short(msg)}" if msg else ""))
        if status not in ("pending", "in_progress", "processing", "queued"):
            raise ValueError(f"status video tidak dikenal dari provider: {status or '-'}")


def _gemini_submit(api_key, model, prompt, duration, aspect, resolution, deadline=None):
    """POST :predictLongRunning -> nama operasi
    ('models/<model>/operations/<id>')."""
    # F8 pertahanan kedua: model di-quote penuh (safe="") saat masuk URL,
    # jadi karakter apa pun yang lolos validasi tidak bisa mengubah path/query.
    url = f"{GEMINI_API_ROOT}/models/{urllib.parse.quote(model, safe='')}:predictLongRunning"
    payload = {"instances": [{"prompt": prompt}],
               "parameters": {"aspectRatio": aspect,
                              "resolution": resolution,
                              "durationSeconds": duration,
                              "sampleCount": 1}}
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "x-goog-api-key": api_key},
        method="POST")
    # LOKA-2-F6: timeout submit dipotong sisa deadline attempt.
    _status, raw = _http_with_retry(req, timeout=TIMEOUT_SUBMIT_S, deadline=deadline)
    try:
        data = json.loads(raw.decode("utf-8", "ignore"))
    except Exception:
        raise ValueError("respons provider bukan JSON")
    name = data.get("name")
    if not name:
        err = (data.get("error") or {})
        raise ValueError(str(err.get("message") or "provider tidak mengembalikan operasi video"))
    return name


# --- LOKA-2-F41: ID dari respons provider divalidasi ketat ---
# Operation name Gemini bentuknya models/<model>/operations/<id>;
# job_id OpenRouter satu segmen polos. Keduanya ditolak kalau berisi
# "..", "/", "?", "#", spasi, atau karakter URL lain — sebelum
# diinterpolasi ke URL poll/unduh.
_OPERATION_RE = re.compile(r"^models/[A-Za-z0-9._-]+/operations/[A-Za-z0-9._-]+$")
_JOB_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def _validate_operation_name(name):
    if (not isinstance(name, str) or ".." in name
            or not _OPERATION_RE.match(name)):
        raise ValueError("nama operasi video dari provider tidak valid.")


def _validate_provider_job_id(job_id):
    if (not isinstance(job_id, str) or ".." in job_id
            or not _JOB_ID_RE.match(job_id)):
        raise ValueError("job_id video dari provider tidak valid.")


def _gemini_poll_once(api_key, operation_name, deadline=None):
    """Satu poll operasi: GET /v1beta/{operation_name}."""
    # LOKA-2-F41: nama operasi dari respons provider divalidasi dulu.
    _validate_operation_name(operation_name)
    url = f"{GEMINI_API_ROOT}/{operation_name}"
    req = urllib.request.Request(
        url, method="GET", headers={"x-goog-api-key": api_key})
    # LOKA-2-F6: timeout poll dipotong sisa deadline attempt.
    _status, raw = _http_with_retry(req, timeout=TIMEOUT_POLL_S, deadline=deadline)
    try:
        return json.loads(raw.decode("utf-8", "ignore"))
    except Exception:
        raise ValueError("respons polling provider bukan JSON")


def _gemini_video_uri(poll_data):
    """URI unduhan dari operasi yang done. Cek dua ejaan kunci
    respons yang beredar di dok/forum."""
    resp = poll_data.get("response") or {}
    gen = resp.get("generateVideoResponse") or resp.get("generateVideosResponse") or {}
    samples = gen.get("generatedSamples") or []
    if samples and isinstance(samples[0], dict):
        video = samples[0].get("video") or {}
        uri = video.get("uri")
        if uri:
            return uri
    return None


def _run_gemini(api_key, prompt, duration, aspect, resolution, model, deadline):
    """Submit + poll + unduh lewat Gemini Veo native. Kembalikan bytes MP4."""
    operation = _gemini_submit(api_key, model, prompt, duration, aspect, resolution,
                               deadline=deadline)
    failures = 0
    while True:
        if time.monotonic() > deadline:
            raise TimeoutError("waktu tunggu habis — video belum selesai")
        time.sleep(POLL_INTERVAL_GEMINI_S)
        if time.monotonic() > deadline:
            raise TimeoutError("waktu tunggu habis — video belum selesai")
        try:
            data = _gemini_poll_once(api_key, operation, deadline=deadline)
        except Exception:
            failures += 1
            if failures >= 3:
                raise ValueError("polling status video gagal 3x berturut-turut")
            continue
        failures = 0
        if data.get("done"):
            if data.get("error"):
                err = data["error"] or {}
                # LOKA-1-F15: pesan error provider dipotong ke 300 karakter.
                msg = err.get("message") if isinstance(err, dict) else ""
                raise ValueError("video gagal di provider"
                                 + (f": {_short(msg)}" if msg else ""))
            uri = _gemini_video_uri(data)
            if not uri:
                raise ValueError("operasi selesai tapi provider tidak mengembalikan URI video")
            # LOKA-1-F12: URI unduhan dari respons provider divalidasi
            # dulu (https + *.googleapis.com) sebelum di-fetch.
            _validate_video_download_url(uri)
            # F10: cek deadline sebelum unduh; timeout unduhan = sisa waktu.
            if time.monotonic() > deadline:
                raise TimeoutError("waktu tunggu habis — video belum selesai")
            dl_timeout = max(1, min(TIMEOUT_DOWNLOAD_S, int(deadline - time.monotonic())))
            req = urllib.request.Request(
                uri, method="GET", headers={"x-goog-api-key": api_key})
            _status, raw = _http_once(req, timeout=dl_timeout)
            if not _is_mp4(raw):
                raise ValueError("unduhan dari provider bukan file video (MP4)")
            return raw
        # Belum done -> poll lagi (status operasi tidak punya field
        # status terpisah; 'done' satu-satunya penanda akhir).


def generate_video(prompt, duration=DEFAULT_DURATION, aspect_ratio=DEFAULT_ASPECT,
                   resolution=DEFAULT_RESOLUTION, model=None):
    """Buat satu video dari prompt (sinkron — blokir sampai selesai).

    Kembalikan dict:
      ok: {ok, path, url, backend, model, duration, aspect_ratio}
      gagal: {ok: False, error}
    Tidak pernah raise.
    """
    prompt = (prompt or "").strip()
    if not prompt:
        return {"ok": False, "error": "Prompt kosong. Cara pakai: /video <prompt> [--durasi 4|6|8]"}
    # LOKA-1-F42: prompt > 1000 karakter DITOLAK dengan pesan jelas
    # (seperti /suara) — dulu dipotong diam-diam, padahal job video
    # berbayar jalan dengan prompt terpotong. generate_video tidak
    # pernah raise (fail-soft): penolakan dikembalikan sebagai dict
    # error; handler /video di server.py menampilkannya lewat
    # start_video_job (lihat di bawah) sebelum job dimulai.
    if len(prompt) > MAX_PROMPT_CHARS:
        return {"ok": False,
                "error": f"Prompt terlalu panjang ({len(prompt)}/{MAX_PROMPT_CHARS} karakter) — "
                         "potong prompt lalu coba lagi."}
    duration = _normalize_duration(duration)
    aspect = _normalize_aspect(aspect_ratio)
    # LOKA-2-F42: resolusi di luar allowlist DITOLAK dengan pesan jelas.
    resolution = str(resolution or DEFAULT_RESOLUTION).strip() or DEFAULT_RESOLUTION
    if resolution not in VALID_RESOLUTIONS:
        return {"ok": False,
                "error": f"Resolusi video tidak valid: {resolution!r} (pilih 720p atau 1080p)."}

    # F8 choke point: model tidak valid untuk backend mana pun -> tolak
    # SEBELUM satu request pun terkirim (juga sebelum _pick_providers).
    if model is not None and not (_is_valid_gemini_model(model)
                                  or _is_valid_openrouter_model(model)):
        return {"ok": False, "error": _model_error(model)}

    openrouter, gemini = _pick_providers()
    if openrouter is None and gemini is None:
        return {"ok": False, "error": (
            "Video butuh provider yang mendukung generate video "
            "(Gemini atau OpenRouter) — tambahkan key-nya di Pengaturan "
            "Provider. Tidak ada jalur video gratis tanpa key.")}
    global_deadline = time.monotonic() + MAX_WAIT_S
    # F10: tiap attempt dapat jatah waktunya sendiri (Gemini 6 mnt,
    # OpenRouter 4 mnt), tetap di dalam batas total global 10 menit.
    # Model yang hanya valid untuk satu backend -> attempt backend lain
    # dilewati TANPA request (bukan dicoba lalu gagal).
    attempts = []  # (label, budget_s, model_untuk_backend) berurutan:
    # Gemini dulu (perintah paduka — key Gemini sudah ada), baru OpenRouter.
    if gemini is not None:
        m = model or DEFAULT_GEMINI_MODEL
        if model is None or _is_valid_gemini_model(m):
            attempts.append(("gemini", GEMINI_BUDGET_S, m))
    if openrouter is not None:
        m = model or DEFAULT_OPENROUTER_MODEL
        if model is None or _is_valid_openrouter_model(m):
            attempts.append(("openrouter", OPENROUTER_BUDGET_S, m))
    if not attempts:
        # Model valid untuk satu backend, tapi provider backend itu
        # tidak tersedia — tetap tolak tanpa request.
        return {"ok": False, "error": _model_error(model) + " (atau provider untuk model itu belum diatur.)"}

    last_error = ""
    for label, budget, use_model in attempts:
        # Deadline attempt ini = min(batas global, sekarang + jatah backend).
        deadline = min(global_deadline, time.monotonic() + budget)
        if time.monotonic() >= deadline:
            last_error = f"Backend {label} gagal: waktu tunggu habis — video belum selesai"
            continue
        try:
            if label == "gemini":
                raw = _run_gemini(str(gemini.get("api_key")), prompt, duration,
                                  aspect, resolution, use_model, deadline)
            else:
                raw = _run_openrouter(openrouter, prompt, duration, aspect,
                                      resolution, use_model, deadline)
            if not _is_mp4(raw):
                last_error = f"Backend {label} mengembalikan data bukan video."
                continue
            rel, url = _save_video(raw, prompt)
            return {"ok": True, "path": rel, "url": url, "backend": label,
                    "model": use_model,
                    "duration": duration, "aspect_ratio": aspect}
        except urllib.error.HTTPError as e:
            last_error = _friendly_http_error(e)
        except Exception as e:
            # LOKA-1-F15: last_error dipotong ke 300 karakter.
            last_error = _short(f"Backend {label} gagal: {e}")
    return {"ok": False, "error": last_error or "Video gagal dibuat (penyebab tidak diketahui)."}


def _job_worker(job_id, prompt, duration, aspect, resolution, model, on_done,
                ready_event=None):
    """Jalan di thread daemon: generate sinkron, simpan hasil,
    panggil on_done(result). Tidak pernah raise keluar thread."""
    try:
        result = generate_video(prompt, duration=duration, aspect_ratio=aspect,
                                resolution=resolution, model=model)
    except Exception as e:  # pengaman terakhir — generate_video mestinya tidak raise
        result = {"ok": False, "error": f"Video gagal: {e}"}
    result = dict(result)
    result["job_id"] = job_id
    with _JOBS_LOCK:
        job = _JOBS.get(job_id) or {}
        job["status"] = "selesai" if result.get("ok") else "gagal"
        job["result"] = result
        job["finished_monotonic"] = time.monotonic()
        if result.get("backend"):
            job["backend"] = result["backend"]
        _JOBS[job_id] = job
    if ready_event is not None:
        # LOKA-2-F5: tunggu handler selesai menulis pesan user +
        # balasan "lagi dibuat" ke riwayat SEBELUM on_done menulis
        # hasil — kalau tidak, "video gagal" bisa muncul SEBELUM
        # perintahnya di riwayat. Timeout 30 dtk supaya handler yang
        # gagal tidak menggantung thread worker selamanya.
        ready_event.wait(timeout=30)
    if on_done is not None:
        try:
            on_done(result)
        except Exception as e:
            print(f"[video] on_done gagal: {e}")


def start_video_job(prompt, duration=DEFAULT_DURATION, aspect_ratio=DEFAULT_ASPECT,
                    resolution=DEFAULT_RESOLUTION, model=None,
                    chat_id="default", on_done=None, ready_event=None):
    """Mulai job video di background. KEMBALI SEGERA — tidak menunggu
    video jadi. Kembalikan:
      valid: {ok: True, started: True, job_id, prompt, duration, aspect_ratio}
      prompt kosong / model tidak valid / sudah 2 job berjalan:
        {ok: False, error} (tidak ada thread yang jalan).
    Hasil akhir: tersimpan di _JOBS (get_job) + on_done(result)
    dipanggil saat selesai/gagal. ready_event (LOKA-2-F5): event yang
    di-set handler setelah riwayat ditulis; on_done menunggu event
    ini dulu (maks 30 dtk)."""
    prompt = (prompt or "").strip()
    if not prompt:
        return {"ok": False, "error": "Prompt kosong. Cara pakai: /video <prompt> [--durasi 4|6|8]"}
    # LOKA-1-F42: tolak prompt > 1000 karakter SEBELUM job dimulai
    # (sebelum thread dibuat dan sebelum _JOBS diisi) — handler /video
    # di server.py sudah menampilkan penolakan ini di chat (pola yang
    # sama seperti F11/F8: cek _v_started.get("ok")).
    if len(prompt) > MAX_PROMPT_CHARS:
        return {"ok": False,
                "error": f"Prompt terlalu panjang ({len(prompt)}/{MAX_PROMPT_CHARS} karakter) — "
                         "potong prompt lalu coba lagi."}
    # F8: tolak model buruk di sini juga, sebelum thread dibuat.
    if model is not None and not (_is_valid_gemini_model(model)
                                  or _is_valid_openrouter_model(model)):
        return {"ok": False, "error": _model_error(model)}
    # LOKA-2-F42: resolusi di luar allowlist DITOLAK sebelum thread dibuat.
    resolution = str(resolution or DEFAULT_RESOLUTION).strip() or DEFAULT_RESOLUTION
    if resolution not in VALID_RESOLUTIONS:
        return {"ok": False,
                "error": f"Resolusi video tidak valid: {resolution!r} (pilih 720p atau 1080p)."}
    duration = _normalize_duration(duration)
    aspect = _normalize_aspect(aspect_ratio)
    stamp = _now_wib().strftime("%Y%m%d%H%M%S")
    job_id = f"vid-{stamp}-{_slugify(prompt)[:12]}"
    with _JOBS_LOCK:
        _prune_jobs_locked()
        # F11: maks 2 job berjalan bersamaan — job ke-3 DITOLAK, bukan antre.
        running = sum(1 for j in _JOBS.values() if j.get("status") == "berjalan")
        if running >= MAX_CONCURRENT_VIDEO_JOBS:
            return {"ok": False, "error": (
                "Sedang ada 2 video yang dibuat bersamaan — tunggu salah "
                "satunya selesai lalu coba lagi.")}
        n = 2
        base_id = job_id
        while job_id in _JOBS:
            job_id = f"{base_id}-{n}"
            n += 1
        _JOBS[job_id] = {"status": "berjalan", "prompt": prompt[:200],
                         "duration": duration, "aspect_ratio": aspect,
                         "model": model, "chat_id": chat_id,
                         "started_at": _now_wib().strftime("%Y-%m-%d %H:%M"),
                         "started_monotonic": time.monotonic()}
    t = threading.Thread(target=_job_worker,
                         args=(job_id, prompt, duration, aspect, resolution, model, on_done,
                               ready_event),
                         daemon=True)
    t.start()
    return {"ok": True, "started": True, "job_id": job_id,
            "prompt": prompt[:200], "duration": duration, "aspect_ratio": aspect}


def get_job(job_id):
    """Salinan record satu job (atau None). Pembersihan job lama
    (F11) jalan di sini juga."""
    with _JOBS_LOCK:
        _prune_jobs_locked()
        job = _JOBS.get(job_id)
        return dict(job) if job else None


def list_jobs():
    """Ringkasan semua job video di memori sesi ini (tidak persisten:
    hilang kalau server restart). Pembersihan job lama (F11) jalan
    di sini juga."""
    with _JOBS_LOCK:
        _prune_jobs_locked()
        out = []
        for jid, job in list(_JOBS.items()):
            item = {k: v for k, v in job.items() if k != "result"}
            item["job_id"] = jid
            out.append(item)
        return out
