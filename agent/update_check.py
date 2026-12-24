# Cek update Loka dari repo GitHub.
#
# Sumber: file VERSION di root repo (isinya cuma "1.2.3"), dibaca lewat
# raw.githubusercontent.com/<repo>/main/VERSION.
# Repo dikonfigurasi dari Web UI (Pengaturan -> Data & Backup) dan
# tersimpan di data/update.json. Kalau repo belum diisi, tidak ada
# pengecekan dan badge update di kiri atas tidak tampil.
# Hasil dicek ulang maks 1 jam sekali (cache di memori); tombol
# "Cek Update" memaksa cek baru. Kegagalan apa pun (repo kosong,
# jaringan mati, isi VERSION tidak valid) menghasilkan
# update_available=False — badge diam-diam tidak tampil, server
# tidak pernah crash karena ini.
import json
import re
import time
import urllib.request
import urllib.error
from pathlib import Path

CONFIG_FILE = Path(__file__).parent.parent / "data" / "update.json"
DEFAULT_BASE_URL = "https://raw.githubusercontent.com"
_VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
_CACHE_TTL = 3600  # detik
_cache = {"at": 0, "result": None}


def parse_version(s):
    """'1.2.3' -> (1, 2, 3); bukan format itu -> None."""
    if not isinstance(s, str):
        return None
    m = _VERSION_RE.match(s.strip())
    if not m:
        return None
    return tuple(int(x) for x in m.groups())


def is_newer(latest, current):
    a, b = parse_version(latest), parse_version(current)
    if a is None or b is None:
        return False
    return a > b


def load_config():
    try:
        d = json.loads(CONFIG_FILE.read_text())
        if isinstance(d, dict):
            return {
                "repo": str(d.get("repo") or "").strip(),
                "base_url": str(d.get("base_url") or DEFAULT_BASE_URL).strip()
                or DEFAULT_BASE_URL,
            }
    except Exception:
        pass
    return {"repo": "", "base_url": DEFAULT_BASE_URL}


def save_config(repo):
    cfg = load_config()
    cfg["repo"] = str(repo or "").strip()
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2))
    _cache["at"] = 0  # repo berubah -> cache hangus
    return cfg


def fetch_latest(repo, base_url, timeout=10):
    """Ambil versi terbaru dari {base_url}/{repo}/main/VERSION.

    Mengembalikan (versi_str, None) kalau berhasil, atau
    (None, pesan_error) kalau gagal.
    """
    if not repo or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo or ""):
        return None, "repo belum diisi / format repo tidak valid (owner/nama)"
    url = "%s/%s/main/VERSION" % (base_url.rstrip("/"), repo)
    req = urllib.request.Request(
        url, headers={"User-Agent": "Loka-Muse-update-check"})
    class _SameHostRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            import urllib.parse as _up
            target = _up.urljoin(req.full_url, newurl)
            old, new = _up.urlparse(req.full_url), _up.urlparse(target)
            if new.scheme not in ("http", "https") or \
                    (new.hostname or "").lower() != (old.hostname or "").lower() or \
                    (old.scheme == "https" and new.scheme == "http"):
                raise ValueError("redirect cek update ditolak")
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    try:
        opener = urllib.request.build_opener(_SameHostRedirect())
        with opener.open(req, timeout=timeout) as r:
            text = r.read(200).decode("utf-8", "replace").strip()
    except Exception as e:
        return None, "tidak bisa mengambil %s: %s" % (url, e)
    if parse_version(text) is None:
        return None, "isi VERSION tidak valid"
    return text, None


def check_update(current_version, force=False):
    now = time.time()
    if (not force and _cache["result"] is not None
            and now - _cache["at"] < _CACHE_TTL):
        return dict(_cache["result"])
    cfg = load_config()
    latest, err = fetch_latest(cfg["repo"], cfg["base_url"])
    result = {
        "current": current_version,
        "latest": latest,
        "repo": cfg["repo"],
        "update_available": bool(
            latest and is_newer(latest, current_version)),
        "checked_at": time.strftime("%Y-%m-%d %H:%M", time.localtime(now)),
        "error": err,
    }
    _cache.update({"at": now, "result": result})
    return dict(result)
