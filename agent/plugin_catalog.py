# Katalog plugin jarak jauh Loka Muse.
#
# Plugin baru tidak perlu menunggu update aplikasi: Loka membaca
# plugins.json di root repo GitHub (repo yang sama dengan cek update),
# lalu menampilkannya di menu Plugin. Entri katalog berisi file-file
# plugin; memasang plugin jarak jauh = mengunduh file-file itu ke
# project + mencatatnya di registry.
#
# Keamanan: hanya file .py di agent/ dan .md di data/skills/, path
# tidak boleh keluar dari project, maks 10 file @ 200 KB, isi harus
# UTF-8. Kode plugin berjalan dengan hak penuh Loka — pasang hanya
# dari sumber yang dipercaya. Katalog yang gagal dibaca (repo belum
# diisi, jaringan mati, isi tidak valid) = fallback ke plugin bawaan;
# server tidak pernah crash karena ini.
import json
import re
import time
import urllib.parse
import urllib.request
import urllib.error
from pathlib import Path

BASE_DIR = Path(__file__).parent.parent
CACHE_FILE = BASE_DIR / "data" / "plugins-catalog.json"
CATALOG_NAME = "plugins.json"
_CACHE_TTL = 3600  # detik
_MAX_FILES = 10
_MAX_FILE_BYTES = 200 * 1024
_ALLOWED_DIRS = ("agent/", "data/skills/")
_ALLOWED_EXTS = (".py", ".md")
# Modul inti Loka tidak boleh ditimpa plugin jarak jauh: memasang
# plugin yang kelihatan jinak tidak boleh mengganti server.py dkk
# (persistensi kode penuh saat restart). Plugin membawa modulnya
# sendiri dengan nama baru + skill .md.
_CORE_MODULES = {
    "agent/server.py", "agent/plugins.py", "agent/plugin_catalog.py",
    "agent/providers_api.py", "agent/projects_api.py",
    "agent/files_api.py", "agent/workflow_runner.py",
    "agent/telegram_gateway.py", "agent/update_check.py",
    "agent/skills.py", "agent/mem.py", "agent/models.py",
    "agent/evidence.py", "agent/image_gen.py", "agent/video_gen.py",
    "agent/voice_gen.py", "agent/adb_apps.py", "agent/browser.py",
    "agent/chrome_android.py", "agent/webfetch.py",
}
_cache = {"at": 0, "result": None}


def _catalog_url(repo, base_url):
    return "%s/%s/main/%s" % (base_url.rstrip("/"), repo, CATALOG_NAME)


def _catalog_host(base_url):
    """Hostname tempat katalog resmi diambil (default
    raw.githubusercontent.com). URL absolut file plugin hanya boleh
    ke host ini (LOKA-2-F24)."""
    try:
        return (urllib.parse.urlparse(base_url).hostname or "").lower()
    except Exception:
        return ""


def _split_absolute_url(url):
    """(is_absolute, host) — absolut = http(s)://... atau
    scheme-relative //host/... . Skema lain (ftp:, file:, ...) bukan
    absolut di sini, tapi ditolak terpisah di bawah."""
    try:
        parsed = urllib.parse.urlparse(url)
    except Exception:
        return False, ""
    if parsed.scheme.lower() in ("http", "https"):
        return True, (parsed.hostname or "").lower()
    if not parsed.scheme and parsed.netloc:
        return True, (parsed.hostname or "").lower()
    return False, ""


def _resolve_file_url(url, repo, base_url):
    """URL file plugin -> URL unduhan. URL relatif diselesaikan ke
    repo katalog resmi; URL absolut HANYA diizinkan bila host-nya sama
    dengan host katalog (LOKA-2-F24) — katalog yang terkompromi tidak
    bisa lagi mengarahkan unduhan file plugin ke host arbitrer.
    Raise ValueError kalau ditolak."""
    absolute, host = _split_absolute_url(url)
    if absolute:
        allowed = _catalog_host(base_url)
        if not allowed or host != allowed:
            raise ValueError(
                "URL file plugin ditolak: host %r di luar katalog resmi "
                "(hanya %s yang diizinkan)" % (host or "-", allowed or "-"))
        if not url.lower().startswith(("http://", "https://")):
            # Scheme-relative ke host katalog -> normalisasi ke https.
            return "https:" + url
        return url
    if urllib.parse.urlparse(url).scheme:
        raise ValueError(
            "URL file plugin ditolak: skema tidak diizinkan (%s)"
            % urllib.parse.urlparse(url).scheme)
    return "%s/%s/main/%s" % (base_url.rstrip("/"), repo, url.lstrip("/"))


def _valid_install_path(path):
    """True bila path aman ditulis ke project: relatif (bukan absolut),
    tanpa segmen '..', di bawah _ALLOWED_DIRS, dan ekstensi di
    _ALLOWED_EXTS. Satu-satunya sumber kebenaran aturan path — dipakai
    validate_entry() dan install_remote() (LOKA-4-F11)."""
    if not isinstance(path, str):
        return False
    p = path.strip().replace("\\", "/")
    if not p or p.startswith("/") or ".." in p.split("/"):
        return False
    if not p.startswith(_ALLOWED_DIRS):
        return False
    if not p.endswith(_ALLOWED_EXTS):
        return False
    # Normalisasi segmen "." / "//" sebelum cek modul inti, supaya
    # agent/./server.py tidak lolos.
    norm = "/".join(seg for seg in p.split("/") if seg not in ("", "."))
    if norm in _CORE_MODULES:
        return False
    if norm.startswith("agent/") and norm.count("/") != 1:
        return False
    return True


def validate_entry(raw, allowed_host=None):
    """Normalisasi satu entri katalog; tidak valid -> None.
    allowed_host (hostname katalog resmi): kalau diisi, file dengan
    URL absolut ke host lain DIBUANG dari entri (bukan cuma dicatat)
    — lapis pertama F24; lapis kedua ada di _resolve_file_url saat
    install (raise). Tanpa allowed_host, perilaku lama dipertahankan
    (pemanggil lama yang tidak tahu host katalog)."""
    if not isinstance(raw, dict):
        return None
    pid = str(raw.get("id") or "").strip()
    name = str(raw.get("name") or "").strip()
    if not pid or not name or not re.match(r"^[a-z0-9][a-z0-9_-]*$", pid):
        return None
    files = []
    for f in (raw.get("files") or [])[:_MAX_FILES]:
        if not isinstance(f, dict):
            continue
        path = str(f.get("path") or "").strip().replace("\\", "/")
        url = str(f.get("url") or "").strip()
        if not path or not url:
            continue
        if not _valid_install_path(path):
            continue
        if allowed_host:
            absolute, host = _split_absolute_url(url)
            if absolute and host != str(allowed_host).lower():
                continue
            if not absolute and urllib.parse.urlparse(url).scheme:
                continue
        files.append({"path": path, "url": url})
    return {
        "id": pid,
        "name": name,
        "version": str(raw.get("version") or "1.0.0").strip(),
        "description": str(raw.get("description") or "").strip(),
        "files": files,
    }


class _CatalogRedirect(urllib.request.HTTPRedirectHandler):
    """Redirect unduhan katalog/plugin hanya ke host yang sama dan
    tanpa turun https->http: cek host URL awal saja tidak cukup,
    host katalog bisa 30x ke host asing/internal."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urljoin(req.full_url, newurl)
        old = urllib.parse.urlparse(req.full_url)
        new = urllib.parse.urlparse(target)
        if new.scheme not in ("http", "https") \
                or (new.hostname or "").lower() != (old.hostname or "").lower() \
                or (old.scheme == "https" and new.scheme == "http"):
            raise ValueError("redirect katalog ditolak: %s" % target[:120])
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _catalog_opener():
    return urllib.request.build_opener(_CatalogRedirect())


def _save_cache(result):
    try:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        CACHE_FILE.write_text(json.dumps(result, indent=2))
    except Exception:
        pass


def _load_cache_file():
    try:
        d = json.loads(CACHE_FILE.read_text())
        if isinstance(d, dict) and isinstance(d.get("plugins"), list):
            # LOKA-4-F11 (nuansa koordinator): cache bisa dirusak di
            # disk — jalankan tiap entri lewat validate_entry() (tanpa
            # allowed_host, validasi path/id saja) dan buang yang
            # tidak lolos, supaya path jahat tidak sampai ke
            # install_remote.
            cleaned = []
            for entry in d["plugins"]:
                v = validate_entry(entry)
                if v:
                    cleaned.append(v)
            d["plugins"] = cleaned
            return d
    except Exception:
        pass
    return None


def fetch_catalog(force=False):
    now = time.time()
    if (not force and _cache["result"] is not None
            and now - _cache["at"] < _CACHE_TTL):
        return dict(_cache["result"])
    import update_check as _upd
    cfg = _upd.load_config()
    repo = cfg.get("repo", "")
    base_url = cfg.get("base_url", _upd.DEFAULT_BASE_URL)
    if not repo or "/" not in repo:
        result = {"repo": "", "plugins": [], "fetched_at": None,
                  "error": "repo belum diisi"}
        _cache.update({"at": now, "result": result})
        return dict(result)
    url = _catalog_url(repo, base_url)
    try:
        req = urllib.request.Request(
            url, headers={"User-Agent": "Loka-Muse-plugin-catalog"})
        with _catalog_opener().open(req, timeout=10) as r:
            raw = json.loads(r.read(64 * 1024).decode("utf-8"))
    except Exception as e:
        cached = _load_cache_file()
        if cached and cached.get("repo") == repo:
            result = dict(cached)
            result["error"] = "katalog tidak bisa diperbarui: %s" % e
            _cache.update({"at": now, "result": result})
            return dict(result)
        result = {"repo": repo, "plugins": [], "fetched_at": None,
                  "error": "tidak bisa mengambil katalog: %s" % e}
        _cache.update({"at": now, "result": result})
        return dict(result)
    plugins = []
    if isinstance(raw, dict):
        for entry in (raw.get("plugins") or [])[:50]:
            # LOKA-2-F24: teruskan host katalog resmi supaya entri
            # dengan URL absolut ke host asing dibuang di sini.
            v = validate_entry(entry, allowed_host=_catalog_host(base_url))
            if v:
                plugins.append(v)
    result = {"repo": repo, "plugins": plugins,
              "fetched_at": time.strftime("%Y-%m-%d %H:%M",
                                          time.localtime(now)),
              "error": None}
    _cache.update({"at": now, "result": result})
    _save_cache(result)
    return dict(result)


def catalog_entries(force=False):
    return fetch_catalog(force=force).get("plugins", [])


def install_remote(entry):
    """Unduh file-file plugin katalog ke project.

    Semua file divalidasi path-nya dulu, lalu diunduh dan divalidasi;
    kalau satu saja gagal, tidak ada file yang ditulis. Menimpa file
    yang sudah ada dan isinya berbeda menyimpan salinan lama sebagai
    .bak di samping file (LOKA-4-F10); isi sama -> tanpa .bak.
    Mengembalikan daftar path yang ditulis.
    """
    import update_check as _upd
    cfg = _upd.load_config()
    base_url = cfg.get("base_url", _upd.DEFAULT_BASE_URL)
    repo = cfg.get("repo", "")
    # LOKA-4-F11: validasi path DI SINI sebelum menulis apa pun —
    # entri mentah (bukan dari validate_entry) tidak boleh lolos
    # traversal. Normalisasi sama seperti validate_entry.
    raw_files = entry.get("files") or []
    if not isinstance(raw_files, list) or len(raw_files) > _MAX_FILES:
        raise ValueError("daftar file plugin tidak valid / terlalu banyak")
    files = []
    for f in raw_files:
        if not isinstance(f, dict):
            raise ValueError("entri file plugin tidak valid")
        path = str(f.get("path") or "").strip().replace("\\", "/")
        url = str(f.get("url") or "").strip()
        if not path or not url or not _valid_install_path(path):
            raise ValueError("path file plugin ditolak: %r" % (path or "-"))
        if any(x["path"] == path for x in files):
            raise ValueError("path file plugin ganda: %r" % path)
        files.append({"path": path, "url": url})
    downloaded = []
    for f in files:
        url = _resolve_file_url(f["url"], repo, base_url)
        req = urllib.request.Request(
            url, headers={"User-Agent": "Loka-Muse-plugin-install"})
        try:
            with _catalog_opener().open(req, timeout=15) as r:
                data = r.read(_MAX_FILE_BYTES + 1)
        except Exception as e:
            raise ValueError("gagal mengunduh %s: %s" % (f["path"], e))
        if len(data) > _MAX_FILE_BYTES:
            raise ValueError("file %s melebihi 200 KB" % f["path"])
        try:
            text = data.decode("utf-8")
        except Exception:
            raise ValueError("file %s bukan UTF-8" % f["path"])
        downloaded.append((f["path"], text))
    written = []
    for path, text in downloaded:
        dest = (BASE_DIR / path).resolve()
        try:
            dest.relative_to(BASE_DIR.resolve())
        except ValueError:
            raise ValueError("path file plugin di luar project: %r" % path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            # LOKA-4-F10: backup isi lama bila berbeda dengan yang
            # diunduh (pola save_registry di plugins.py).
            try:
                old = dest.read_bytes()
            except Exception:
                old = None
            if old is not None and old != text.encode("utf-8"):
                try:
                    dest.with_suffix(dest.suffix + ".bak").write_bytes(old)
                except Exception:
                    pass
        dest.write_text(text, encoding="utf-8")
        written.append(path)
    return written
