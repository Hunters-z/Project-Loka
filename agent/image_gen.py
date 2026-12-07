# Generate gambar dari teks (/gambar) — stdlib saja, tanpa dependensi.
#
# Backend berprioritas (semuanya lewat endpoint OpenAI-compatible
# /images/generations, kecuali fallback terakhir):
#   a. OpenRouter (hostname base_url persis openrouter.ai, skema
#      wajib https, harus enabled + punya api_key) — model default
#      "google/gemini-2.5-flash-image".
#   b. Gemini via endpoint OpenAI-compatible (hostname base_url persis
#      generativelanguage.googleapis.com + path persis /v1beta/openai,
#      skema wajib https) — model default "gemini-2.5-flash-image".
#   c. Fallback tanpa key: Pollinations (GET image.pollinations.ai,
#      model flux, nologo) — HANYA kalau (a) dan (b) tidak tersedia
#      atau gagal. Hasil selalu melaporkan backend yang dipakai.
#
# Hasil disimpan di data/images/<YYYY-MM-DD>/gambar-<timestamp>-<slug>-<token>.png
# (ekstensi mengikuti isi sebenarnya: .png/.jpg/.webp; token 32 karakter
# hex acak supaya URL tidak bisa ditebak — pengganti auth di rute media).
# divalidasi magic bytes-nya dulu — bukan gambar = gagal.
#
# Fail-soft: semua kegagalan dikembalikan sebagai {ok: False, error}
# berbahasa Indonesia; fungsi ini TIDAK PERNAH raise ke pemanggil chat.
# API key tidak pernah ditulis ke log / pesan error.
import base64
import ipaddress
import json
import re
import secrets
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
IMAGES_DIR = BASE / "data" / "images"
WIB = timezone(timedelta(hours=7))

TIMEOUT_S = 120          # generate gambar lambat — beri waktu
MAX_IMAGE_BYTES = 20_000_000  # batas ukuran gambar / respons HTTP (20 MB)
MAX_PROMPT_CHARS = 1000
# LOKA-2-F10: total maks satu /gambar — semua backend + semua retry +
# fallback Pollinations harus selesai dalam ini (gateway Telegram
# menyesuaikan timeout-nya ke 330 dtk — bukan urusan modul ini).
GENERATE_DEADLINE_S = 300
IMAGE_RETENTION_DAYS = 30  # LOKA-2-F8: gambar lebih tua dari ini dihapus
# otomatis saat gambar baru disimpan (pola yang sama seperti video).
_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")
DEFAULT_SIZE = "1024x1024"
DEFAULT_OPENROUTER_MODEL = "google/gemini-2.5-flash-image"
DEFAULT_GEMINI_MODEL = "gemini-2.5-flash-image"
POLLINATIONS_MODEL = "flux"

_IMAGE_SUFFIX = {".png": "image/png", ".jpg": "image/jpeg",
                 ".jpeg": "image/jpeg", ".webp": "image/webp"}


def _now_wib():
    return datetime.now(WIB)


def _parse_size(size):
    """'1024x1024' -> (1024, 1024). Tidak valid -> default."""
    try:
        w, h = str(size or "").lower().replace(" ", "").split("x")
        w, h = int(w), int(h)
        if 128 <= w <= 2048 and 128 <= h <= 2048:
            return w, h
    except Exception:
        pass
    return 1024, 1024


def _slugify(prompt):
    s = re.sub(r"[^a-z0-9]+", "-", (prompt or "").lower()).strip("-")
    return (s or "gambar")[:40].strip("-") or "gambar"


def _detect_image(raw):
    """(suffix, width, height) dari magic bytes, atau (None, None, None)
    kalau bukan gambar. Dimensi dibaca dari header PNG; JPEG dicoba
    dari marker SOF; kalau gagal, dimensi = None (pemanggil memakai
    ukuran yang diminta sebagai fallback)."""
    if not raw or len(raw) < 16:
        return None, None, None
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        try:
            w = int.from_bytes(raw[16:20], "big")
            h = int.from_bytes(raw[20:24], "big")
            return ".png", w, h
        except Exception:
            return ".png", None, None
    if raw[:3] == b"\xff\xd8\xff":
        # Pindai marker JPEG sampai ketemu SOF0/SOF1/SOF2.
        i = 2
        try:
            while i + 9 < len(raw):
                if raw[i] != 0xFF:
                    i += 1
                    continue
                marker = raw[i + 1]
                if marker in (0xC0, 0xC1, 0xC2):
                    h = int.from_bytes(raw[i + 5:i + 7], "big")
                    w = int.from_bytes(raw[i + 7:i + 9], "big")
                    return ".jpg", w, h
                if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                    i += 2
                    continue
                seg = int.from_bytes(raw[i + 2:i + 4], "big")
                i += 2 + seg
        except Exception:
            pass
        return ".jpg", None, None
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return ".webp", None, None
    return None, None, None


def _prune_old_images(max_age_s=None):
    """LOKA-2-F8: hapus file gambar di data/images/ yang lebih tua dari
    IMAGE_RETENTION_DAYS (30 hari). Pola yang sama seperti video
    (_prune_old_videos): best-effort, tidak pernah raise. Dipanggil
    tiap _save_image — file baru tidak pernah disentuh.
    Kembalikan jumlah file yang dihapus."""
    if max_age_s is None:
        max_age_s = IMAGE_RETENTION_DAYS * 86400
    try:
        if not IMAGES_DIR.is_dir():
            return 0
        cutoff = time.time() - max_age_s
        removed = 0
        for path in IMAGES_DIR.rglob("*"):
            try:
                if (path.is_file()
                        and path.suffix.lower() in _IMAGE_EXTS
                        and path.stat().st_mtime < cutoff):
                    path.unlink()
                    removed += 1
            except OSError:
                continue
        return removed
    except Exception:
        return 0


def _save_image(raw, prompt):
    """Simpan bytes gambar yang sudah tervalidasi. Kembalikan
    (path_relatif_dari_root, url). Nama file memakai token acak 32
    karakter hex supaya URL media tidak bisa ditebak (rute /images/
    tidak memakai auth karena tag <img> tidak bisa kirim header)."""
    # LOKA-2-F8: bersihkan gambar lama (> 30 hari) sebelum menyimpan
    # yang baru — disk tidak tumbuh tanpa batas.
    _prune_old_images()
    if len(raw) > MAX_IMAGE_BYTES:
        raise ValueError(
            f"gambar terlalu besar ({len(raw)} byte, batas {MAX_IMAGE_BYTES} byte)")
    suffix, w, h = _detect_image(raw)
    if not suffix:
        raise ValueError("bukan gambar")
    day = _now_wib().strftime("%Y-%m-%d")
    stamp = _now_wib().strftime("%H%M%S")
    folder = IMAGES_DIR / day
    folder.mkdir(parents=True, exist_ok=True)
    token = secrets.token_hex(16)  # 32 karakter hex
    slug = _slugify(prompt)
    name = f"gambar-{stamp}-{slug}-{token}{suffix}"
    path = folder / name
    # Hindari timpa file kalau dua gambar dibuat di detik yang sama.
    n = 2
    while path.exists():
        path = folder / f"gambar-{stamp}-{slug}-{token}-{n}{suffix}"
        n += 1
    path.write_bytes(raw)
    # path relatif terhadap root Loka (dipakai balasan chat + gateway
    # Telegram); kalau IMAGES_DIR di-override ke luar root (mis. tes),
    # pakai path absolut supaya file tetap ketemu.
    try:
        rel = path.relative_to(BASE).as_posix()
    except ValueError:
        rel = path.as_posix()
    url = "/images/" + path.relative_to(IMAGES_DIR).as_posix()
    return rel, url, w, h


def _http_once(req, timeout=TIMEOUT_S, opener=None):
    """Satu panggilan HTTP (urllib memakai proxy env bila ada).
    Body dibatasi MAX_IMAGE_BYTES: Content-Length di atas batas
    ditolak sebelum dibaca, dan baca memakai read(batas + 1) supaya
    body tanpa Content-Length yang ternyata lebih besar juga ditolak
    tanpa memenuhi RAM/disk.
    opener: opener urllib kustom (mis. dengan _SafeRedirectHandler)
    — kalau None, pakai urllib.request.urlopen biasa."""
    open_fn = opener.open if opener is not None else urllib.request.urlopen
    with open_fn(req, timeout=timeout) as resp:
        declared = None
        try:
            declared = resp.headers.get("Content-Length")
        except Exception:
            declared = None
        if declared is not None:
            try:
                declared_n = int(declared)
            except (TypeError, ValueError):
                declared_n = None  # header bukan angka — abaikan, baca tetap dibatasi
            if declared_n is not None and declared_n > MAX_IMAGE_BYTES:
                raise ValueError(
                    "respons provider terlalu besar "
                    f"(Content-Length {declared_n} byte, batas "
                    f"{MAX_IMAGE_BYTES} byte) — ditolak sebelum diunduh")
        raw = resp.read(MAX_IMAGE_BYTES + 1)
        if len(raw) > MAX_IMAGE_BYTES:
            raise ValueError(
                "respons provider terlalu besar "
                f"(melebihi {MAX_IMAGE_BYTES} byte) — ditolak")
        return resp.status, raw


def _http_with_retry(req, timeout=TIMEOUT_S, opener=None):
    """Satu retry untuk error jaringan saja (timeout / koneksi putus),
    plus satu retry untuk 429/503 (rate-limit / layanan sibuk — respons
    Pollinations sendiri bilang 'Retry after 10s'). HTTPError lain
    (401/404/429 setelah retry, ...) tidak di-retry: itu bukan gangguan
    sementara, dan mengulanginya hanya membuang kuota.
    LOKA-2-F10: timeout di sini adalah anggaran TOTAL (bukan per
    percobaan) — percobaan kedua + jeda retry hanya mendapat sisa
    waktu, supaya satu backend tidak bisa menghabiskan 2x timeout
    sendirian dan deadline global generate_image tidak diterobos."""
    start = time.monotonic()
    net_retried = False
    slow_retried = False
    while True:
        left = timeout - (time.monotonic() - start)
        if left <= 0:
            raise TimeoutError(
                f"melewati batas waktu {timeout:.0f} detik untuk provider gambar")
        try:
            # opener hanya diteruskan kalau ada — supaya mock/pemanggil
            # lama _http_once(req, timeout) tetap jalan.
            if opener is not None:
                return _http_once(req, timeout=left, opener=opener)
            return _http_once(req, timeout=left)
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and not slow_retried:
                slow_retried = True
                try:
                    wait = int(e.headers.get("Retry-After", "10"))
                except Exception:
                    wait = 10
                left = timeout - (time.monotonic() - start)
                if left <= 0:
                    raise TimeoutError(
                        f"melewati batas waktu {timeout:.0f} detik untuk provider gambar")
                time.sleep(max(1, min(wait, 30, left)))
                continue
            raise
        except (urllib.error.URLError, TimeoutError, socket.timeout,
                ConnectionError, OSError) as e:
            if net_retried:
                raise
            net_retried = True
            left = timeout - (time.monotonic() - start)
            if left <= 0:
                raise TimeoutError(
                    f"melewati batas waktu {timeout:.0f} detik untuk provider gambar")
            time.sleep(min(1, left))


# --- LOKA-1-F2/F3: validasi URL (SSRF via provider / config) ---
# CATATAN: validasi ini hanya memeriksa URL-nya secara harfiah
# (skema + hostname + IP literal) — TIDAK resolve DNS. Alasannya:
# DNS rebinding (hostname menjawab IP publik saat dicek, IP privat
# saat connect) adalah kelas yang sama dengan LOKA-1-F26 dan tidak
# bisa ditutup dengan cek-saat-validasi (TOCTOU); menutupnya butuh
# pinning IP saat connect, di luar cakupan perbaikan ini.

def _ip_is_forbidden(host):
    """True kalau host adalah IP literal privat/loopback/link-local/
    multicast/reserved/unspecified. Bukan IP literal -> False.
    Selain notasi dotted-quad biasa, ikut diperiksa bentuk inet_aton
    yang juga di-resolve socket ke IP ("127.1", "2130706433",
    "0x7f000001" semuanya = 127.0.0.1) — itu jalur bypass klasik
    validator yang hanya memeriksa urlparse."""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is None:
        try:
            packed = socket.inet_aton(host)
        except Exception:
            return False
        ip = ipaddress.ip_address(packed)
    return (ip.is_private or ip.is_loopback or ip.is_link_local
            or ip.is_multicast or ip.is_reserved or ip.is_unspecified)


def _validate_https_public_url(url):
    """LOKA-1-F2: URL dari respons provider hanya boleh https publik.
    Tolak skema lain (http/file/ftp/...), URL tanpa hostname, URL
    berkredensial (user:pass@), hostname 'localhost', dan IP literal
    privat/loopback/link-local. Raise ValueError kalau tidak lolos —
    SEBELUM fetch apa pun dilakukan."""
    try:
        parsed = urllib.parse.urlparse(str(url or ""))
    except Exception:
        raise ValueError("URL gambar dari provider tidak valid")
    if parsed.scheme.lower() != "https":
        raise ValueError(
            "URL gambar dari provider ditolak: skema harus https "
            f"(dapat {parsed.scheme or '-'}).")
    host = (parsed.hostname or "").lower()
    if not host:
        raise ValueError("URL gambar dari provider ditolak: tanpa hostname.")
    if parsed.username or parsed.password:
        raise ValueError(
            "URL gambar dari provider ditolak: mengandung kredensial.")
    if host == "localhost" or host.endswith(".localhost"):
        raise ValueError(
            "URL gambar dari provider ditolak: hostname localhost.")
    if _ip_is_forbidden(host):
        raise ValueError(
            "URL gambar dari provider ditolak: IP privat/loopback/link-local.")


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """LOKA-1-F2: redirect dari unduhan gambar hanya boleh ke URL
    https publik (validasi yang sama seperti URL awal) dan maks 5
    kali total — redirect ke http/file/FTP, ke IP privat, atau
    berantai panjang ditolak dengan ValueError."""

    max_redirects = 5

    def __init__(self):
        super().__init__()
        self._redirect_count = 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self._redirect_count += 1
        if self._redirect_count > self.max_redirects:
            raise ValueError(
                "URL gambar dari provider ditolak: terlalu banyak redirect "
                f"(maks {self.max_redirects}).")
        _validate_https_public_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _http_get_validated(url, timeout=TIMEOUT_S):
    """GET satu URL yang sudah divalidasi (F2) lewat opener dengan
    _SafeRedirectHandler. Kembalikan (status, raw) seperti _http_once.
    timeout = anggaran total panggilan ini (bagian dari deadline
    global LOKA-2-F10)."""
    _validate_https_public_url(url)
    req = urllib.request.Request(url, method="GET")
    opener = urllib.request.build_opener(_SafeRedirectHandler())
    return _http_with_retry(req, timeout=timeout, opener=opener)


def _is_provider_host(host, domain):
    """Hostname persis domain resmi, atau subdomain-nya
    (openrouter.ai / api.openrouter.ai lolos; openrouter.ai.evil.com
    tidak — endswith dicek dengan titik di depan)."""
    host = (host or "").lower()
    return host == domain or host.endswith("." + domain)


def _friendly_http_error(e):
    """Pesan error HTTP yang aman ditampilkan (tanpa key, tanpa body
    mentah yang panjang)."""
    code = getattr(e, "code", "")
    try:
        # Baca secukupnya saja (hanya 200 karakter pertama yang dipakai)
        # supaya body error raksasa tidak ikut memenuhi RAM.
        detail = e.read(4096).decode("utf-8", "ignore")[:200] if hasattr(e, "read") else ""
    except Exception:
        detail = ""
    if code == 401 or code == 403:
        return "API key ditolak (401/403) — periksa provider di Pengaturan."
    if code == 404:
        return "Model gambar tidak ditemukan (404) di provider ini."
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


def _post_openai_images(base_url, api_key, model, prompt, w, h,
                        timeout=TIMEOUT_S):
    """POST {base_url}/images/generations. Kembalikan bytes gambar
    (dari b64_json, atau unduh dari url). Raise ValueError/HTTPError
    kalau gagal — ditangkap pemanggil. timeout = anggaran total
    panggilan ini (bagian dari deadline global LOKA-2-F10)."""
    url = base_url.rstrip("/") + "/images/generations"
    payload = {"model": model, "prompt": prompt,
               "size": f"{w}x{h}", "n": 1}
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {api_key}"},
        method="POST")
    status, raw = _http_with_retry(req, timeout=timeout)
    try:
        data = json.loads(raw.decode("utf-8", "ignore"))
    except Exception:
        raise ValueError("respons provider bukan JSON")
    items = data.get("data") or []
    if not items:
        err = (data.get("error") or {})
        # LOKA-1-F7: pesan error JSON provider dipotong ke 150 karakter
        # (seperti _friendly_http_error) supaya tidak membanjiri chat.
        msg = str(err.get("message") or "provider tidak mengembalikan gambar")
        raise ValueError(msg[:150])
    first = items[0] or {}
    if first.get("b64_json"):
        b64 = first["b64_json"]
        # Perkirakan ukuran hasil decode SEBELUM decode (b64 ~4/3 dari
        # aslinya) supaya payload raksasa ditolak tanpa memenuhi RAM.
        est = (len(b64) * 3) // 4
        if est > MAX_IMAGE_BYTES:
            raise ValueError(
                "gambar dari provider terlalu besar "
                f"(perkiraan {est} byte, batas {MAX_IMAGE_BYTES} byte) — ditolak")
        try:
            raw = base64.b64decode(b64)
        except Exception:
            raise ValueError("data gambar (base64) dari provider rusak")
        if len(raw) > MAX_IMAGE_BYTES:
            raise ValueError(
                "gambar dari provider terlalu besar "
                f"({len(raw)} byte, batas {MAX_IMAGE_BYTES} byte) — ditolak")
        return raw
    if first.get("url"):
        # LOKA-1-F2: URL dari respons provider divalidasi dulu (https
        # publik saja, tanpa redirect liar) sebelum di-fetch.
        _s, img = _http_get_validated(first["url"], timeout=timeout)
        if not _detect_image(img)[0]:
            raise ValueError("URL gambar dari provider bukan file gambar")
        return img
    raise ValueError("provider tidak mengembalikan gambar (tanpa b64/url)")


def _fetch_pollinations(prompt, w, h, timeout=TIMEOUT_S):
    """GET image.pollinations.ai — tanpa key. Kembalikan bytes gambar.
    timeout = anggaran total panggilan ini (bagian dari deadline
    global LOKA-2-F10)."""
    q = urllib.parse.quote(prompt, safe="")
    url = (f"https://image.pollinations.ai/prompt/{q}"
           f"?width={w}&height={h}&model={POLLINATIONS_MODEL}&nologo=true")
    req = urllib.request.Request(url, method="GET",
                                 headers={"User-Agent": "Loka-Muse/1.1"})
    _status, raw = _http_with_retry(req, timeout=timeout)
    if not _detect_image(raw)[0]:
        raise ValueError("Pollinations tidak mengembalikan file gambar")
    return raw


def _is_gemini_openai_path(path):
    """LOKA-2-F31: path persis endpoint OpenAI-compatible Gemini:
    /v1beta/openai (slash akhir diabaikan). Substring dulu juga cocok
    dengan /v1beta/openai2 atau /x/v1beta/openai — salah endpoint
    -> 404 -> fallback Pollinations yang tidak perlu."""
    return (path or "").rstrip("/") == "/v1beta/openai"


def _pick_providers():
    """(openrouter_atau_None, gemini_openai_atau_None) dari provider
    yang enabled + punya api_key. Tanpa baca file mentah — lewat
    read_providers() supaya format list/dict sama-sama ditangani."""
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
        # LOKA-1-F3: kenali provider dari hostname persis (urlparse)
        # + skema wajib https — substring "openrouter.ai" dulu juga
        # cocok dengan openrouter.ai.evil.example dan http:// polos.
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
              and _is_gemini_openai_path(parsed.path) and gemini is None):
            gemini = p
    return openrouter, gemini


def generate_image(prompt, size=DEFAULT_SIZE, model=None):
    """Buat satu gambar dari prompt.

    Kembalikan dict:
      ok: {ok, path, url, backend, model, width, height}
      gagal: {ok: False, error}
    Tidak pernah raise.
    """
    prompt = (prompt or "").strip()
    if not prompt:
        return {"ok": False, "error": "Prompt kosong. Cara pakai: /gambar <prompt> [--ukuran 1024x1024]"}
    # LOKA-1-F41: prompt > 1000 karakter DITOLAK dengan pesan jelas
    # (seperti /suara) — dulu dipotong diam-diam, user mengira seluruh
    # prompt dipakai. generate_image tidak pernah raise (fail-soft):
    # penolakan dikembalikan sebagai dict error, dan handler /gambar
    # di server.py menampilkannya di balasan chat.
    if len(prompt) > MAX_PROMPT_CHARS:
        return {"ok": False,
                "error": f"Prompt terlalu panjang ({len(prompt)}/{MAX_PROMPT_CHARS} karakter) — "
                         "potong prompt lalu coba lagi."}
    w, h = _parse_size(size)

    # LOKA-2-F10: deadline global — semua backend berbayar + semua
    # retry + fallback Pollinations harus selesai dalam
    # GENERATE_DEADLINE_S (300 detik) sejak generate_image dipanggil.
    # Tiap panggilan hanya mendapat SISA waktu (timeout=remaining),
    # jadi total tidak bisa melewati deadline kecuali overshoot kecil
    # dari request yang sudah berjalan saat deadline tiba.
    deadline = time.monotonic() + GENERATE_DEADLINE_S

    def _remaining():
        return deadline - time.monotonic()

    openrouter, gemini = _pick_providers()
    attempts = []  # (label, callable) berurutan sesuai prioritas
    if openrouter is not None:
        attempts.append(("openrouter",
                         lambda timeout: _post_openai_images(
                             str(openrouter.get("base_url") or openrouter.get("endpoint")),
                             str(openrouter.get("api_key")),
                             model or DEFAULT_OPENROUTER_MODEL, prompt, w, h,
                             timeout=timeout)))
    if gemini is not None:
        attempts.append(("gemini",
                         lambda timeout: _post_openai_images(
                             str(gemini.get("base_url") or gemini.get("endpoint")),
                             str(gemini.get("api_key")),
                             model or DEFAULT_GEMINI_MODEL, prompt, w, h,
                             timeout=timeout)))

    last_error = ""
    for label, fn in attempts:
        remaining = _remaining()
        if remaining <= 0:
            last_error = (
                f"Melewati batas waktu {GENERATE_DEADLINE_S} detik — "
                "coba lagi nanti.")
            break
        try:
            raw = fn(timeout=remaining)
            suffix, iw, ih = _detect_image(raw)
            if not suffix:
                last_error = f"Backend {label} mengembalikan data bukan gambar."
                continue
            rel, url, _w, _h = _save_image(raw, prompt)
            return {"ok": True, "path": rel, "url": url, "backend": label,
                    "model": (model or (DEFAULT_OPENROUTER_MODEL if label == "openrouter"
                                        else DEFAULT_GEMINI_MODEL)),
                    "width": iw or w, "height": ih or h}
        except urllib.error.HTTPError as e:
            last_error = _friendly_http_error(e)
        except Exception as e:
            last_error = f"Backend {label} gagal: {e}"

    # Fallback terakhir — tanpa key. Dipakai kalau tidak ada provider
    # gambar, atau semua backend di atas gagal.
    remaining = _remaining()
    if remaining <= 0:
        # Deadline sudah lewat sebelum Pollinations dicoba — jangan
        # panggil (retry-nya saja bisa makan 2x timeout), langsung
        # gagal dengan pesan yang jelas.
        err = (f"Pollinations dilewati: melewati batas waktu "
               f"{GENERATE_DEADLINE_S} detik.")
    else:
        try:
            raw = _fetch_pollinations(prompt, w, h, timeout=remaining)
            rel, url, iw, ih = _save_image(raw, prompt)
            return {"ok": True, "path": rel, "url": url, "backend": "pollinations",
                    "model": POLLINATIONS_MODEL, "width": iw or w, "height": ih or h}
        except urllib.error.HTTPError as e:
            err = _friendly_http_error(e)
        except Exception as e:
            err = f"Pollinations gagal: {e}"
    if last_error:
        return {"ok": False, "error": f"{last_error} Fallback Pollinations juga gagal: {err}"}
    return {"ok": False, "error": err}
