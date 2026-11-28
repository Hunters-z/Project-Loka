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
_cache = {"at": 0, "result": None}


def _catalog_url(repo, base_url):
    return "%s/%s/main/%s" % (base_url.rstrip("/"), repo, CATALOG_NAME)


def _resolve_file_url(url, repo, base_url):
    if url.startswith(("http://", "https://")):
        return url
    return "%s/%s/main/%s" % (base_url.rstrip("/"), repo, url.lstrip("/"))


def validate_entry(raw):
    """Normalisasi satu entri katalog; tidak valid -> None."""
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
        if path.startswith("/") or ".." in path.split("/"):
            continue
        if not path.startswith(_ALLOWED_DIRS):
            continue
        if not path.endswith(_ALLOWED_EXTS):
            continue
        files.append({"path": path, "url": url})
    return {
        "id": pid,
        "name": name,
        "version": str(raw.get("version") or "1.0.0").strip(),
        "description": str(raw.get("description") or "").strip(),
        "files": files,
    }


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
        with urllib.request.urlopen(req, timeout=10) as r:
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
            v = validate_entry(entry)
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

    Semua file diunduh dulu dan divalidasi; kalau satu saja gagal,
    tidak ada file yang ditulis. Mengembalikan daftar path yang ditulis.
    """
    import update_check as _upd
    cfg = _upd.load_config()
    base_url = cfg.get("base_url", _upd.DEFAULT_BASE_URL)
    repo = cfg.get("repo", "")
    downloaded = []
    for f in entry.get("files", []):
        url = _resolve_file_url(f["url"], repo, base_url)
        req = urllib.request.Request(
            url, headers={"User-Agent": "Loka-Muse-plugin-install"})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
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
        dest = BASE_DIR / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")
        written.append(path)
    return written
