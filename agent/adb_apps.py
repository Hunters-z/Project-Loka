# agent/adb_apps.py — Buka aplikasi tertentu di HP lewat ADB (debug nirkabel).
#
# SEMPIT by design: modul ini HANYA meluncurkan aplikasi yang ada di daftar
# yang diizinkan (data/adb_apps.json, dikelola dari Web UI di Pengaturan).
# TIDAK ada perintah adb shell umum di sini — package yang diluncurkan harus
# lolos regex paket Android dan harus ada di daftar; perintah yang dijalankan
# cuma dua: `pm list packages <pkg>` (cek terpasang) dan `monkey -p <pkg>
# -c android.intent.category.LAUNCHER 1` (luncurkan). Argumen selalu list
# (subprocess tanpa shell), jadi tidak ada injeksi shell lewat nama aplikasi.
#
# Prasyarat di HP (sama seperti konektor Browser): android-tools terpasang
# (`pkg install android-tools`), Debug Nirkabel menyala, sudah `adb pair` +
# `adb connect 127.0.0.1:<port>` sekali. Port disimpan di konfigurasi
# Browser (data/chrome_android.json) dan dipakai ulang di sini.
"""Buka aplikasi yang diizinkan di HP lewat ADB."""
import json
import os
import re
import threading
from pathlib import Path

from chrome_android import _run_adb, adb_installed, is_connected, load_config

APPS_FILE = Path(os.environ.get(
    "ADB_APPS_FILE",
    str(Path(__file__).parent.parent / "data" / "adb_apps.json"),
))

# Paket Android: segmen huruf/angka/_ dipisah titik, minimal satu titik,
# tiap segmen diawali huruf (mis. com.spotify.music). Maks 255 karakter.
PKG_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_]*(\.[a-zA-Z][a-zA-Z0-9_]*)+$")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")
MAX_APPS = 50
MAX_FILE_BYTES = 1_000_000

# Lock baca-ubah-simpan daftar (LOKA-3-F9): dua request tambah/hapus
# bersamaan tidak boleh saling menimpa.
APPS_LOCK = threading.Lock()


def clean_app(d):
    """Validasi satu entri daftar. Kembalikan dict bersih atau None."""
    if not isinstance(d, dict):
        return None
    _id = str(d.get("id", "")).strip().lower()
    _name = str(d.get("name", "")).strip()
    _pkg = str(d.get("package", "")).strip()
    if not ID_RE.fullmatch(_id):
        return None
    if not 1 <= len(_name) <= 80:
        return None
    # Nama tampil: tanpa karakter kontrol/newline — newline bisa memalsukan
    # baris "Paket:"/"ID:" di kartu persetujuan (render <pre>) dan log.
    if any(ord(c) < 0x20 or ord(c) == 0x7F for c in _name):
        return None
    if len(_pkg) > 255 or not PKG_RE.fullmatch(_pkg):
        return None
    return {"id": _id, "name": _name, "package": _pkg}


def load_apps():
    """Baca daftar aplikasi yang diizinkan. File rusak/hilang/terlalu besar
    = daftar kosong."""
    try:
        if APPS_FILE.stat().st_size > MAX_FILE_BYTES:
            return []
        raw = json.loads(APPS_FILE.read_text())
    except Exception:
        return []
    if not isinstance(raw, list):
        return []
    out, seen = [], set()
    for d in raw:
        c = clean_app(d)
        if c and c["id"] not in seen:
            seen.add(c["id"])
            out.append(c)
    return out[:MAX_APPS]


def save_apps(apps):
    """Simpan daftar (sudah tervalidasi). Tulis atomik via file tmp + replace."""
    clean = []
    seen = set()
    for d in (apps or []):
        c = clean_app(d)
        if c and c["id"] not in seen:
            seen.add(c["id"])
            clean.append(c)
    clean = clean[:MAX_APPS]
    APPS_FILE.parent.mkdir(parents=True, exist_ok=True)
    # File lama yang rusak dibackup dulu supaya tambah/hapus di atas daftar
    # yang gagal dibaca tidak menghapus datanya diam-diam (LOKA-3-F10).
    if APPS_FILE.exists():
        try:
            json.loads(APPS_FILE.read_text())
        except Exception:
            try:
                APPS_FILE.with_suffix(".corrupt.bak").write_bytes(APPS_FILE.read_bytes())
            except Exception:
                pass
    tmp = APPS_FILE.parent / (APPS_FILE.name + ".tmp%d" % os.getpid())
    tmp.write_text(json.dumps(clean, indent=2, ensure_ascii=False))
    os.replace(tmp, APPS_FILE)
    return clean


def find_app(apps, query):
    """Cari aplikasi dari daftar.
    Urutan: id persis, nama persis (tanpa huruf besar/kecil), lalu satu-satunya
    yang namanya mengandung query. Kembalikan (app_atau_None, kandidat)."""
    q = (query or "").strip().lower()
    if not q:
        return None, []
    for a in apps:
        if a["id"] == q:
            return a, []
    for a in apps:
        if a["name"].lower() == q:
            return a, []
    hits = [a for a in apps if q in a["name"].lower() or q in a["id"]]
    if len(hits) == 1:
        return hits[0], []
    return None, hits


def adb_status():
    """Status ADB: terpasang + terhubung + host/port yang dipakai."""
    cfg = load_config()
    return {
        "installed": adb_installed(),
        "connected": is_connected(cfg),
        "host": cfg.get("adb_host", "127.0.0.1"),
        "port": cfg.get("adb_port") or cfg.get("last_port") or 0,
    }


def _target_serial(cfg):
    """Serial perangkat ADB untuk target yang terkonfigurasi (host:port).
    None kalau port belum diketahui — pemanggil jalan tanpa -s."""
    port = cfg.get("adb_port") or cfg.get("last_port") or 0
    if not port:
        return None
    return "%s:%s" % (cfg.get("adb_host", "127.0.0.1"), port)


def _scrub(text, cfg):
    """Bersihkan stderr adb untuk pesan error: satu baris, maks 120 karakter,
    target koneksi (host:port) disamarkan jadi 'HP' (LOKA-3-F21)."""
    t = " ".join((text or "").split())[:120]
    serial = _target_serial(cfg or {})
    if serial:
        t = t.replace(serial, "HP")
    return t


def launch_app(app):
    """Luncurkan satu aplikasi dari daftar. Kembalikan dict {ok, ...}."""
    if not isinstance(app, dict) or not PKG_RE.fullmatch(str(app.get("package", ""))):
        return {"ok": False, "error": "aplikasi tidak valid — periksa daftar aplikasi yang diizinkan"}
    pkg = app["package"]
    if not adb_installed():
        return {"ok": False,
                "error": "adb tidak ditemukan — di Termux: pkg install android-tools"}
    cfg = load_config()
    if not is_connected(cfg):
        return {"ok": False,
                "error": ("ADB belum terhubung — nyalakan Debug Nirkabel di HP, "
                          "lalu di Termux: adb pair 127.0.0.1:<port> <kode> "
                          "dan adb connect 127.0.0.1:<port>")}
    # -s <serial>: perintah mengarah ke perangkat yang terkonfigurasi
    # (bukan "perangkat mana pun") — penting bila lebih dari satu
    # perangkat terhubung ke adb (LOKA-3-F8).
    _serial = _target_serial(cfg)
    _prefix = (["-s", _serial] if _serial else [])
    # 1) Pastikan paketnya terpasang (cocok persis pada baris package:<pkg>).
    rc, out, err = _run_adb(_prefix + ["shell", "pm", "list", "packages", pkg], timeout=15)
    if rc is None:
        return {"ok": False, "error": "adb tidak ditemukan saat memeriksa paket"}
    if rc != 0:
        _detail = _scrub(err or out, cfg)
        return {"ok": False, "error": "gagal memeriksa paket di HP" + (": " + _detail if _detail else "")}
    if ("package:%s" % pkg) not in out.split():
        return {"ok": False, "error": "paket %s tidak terpasang di HP" % pkg}
    # 2) Luncurkan lewat monkey (tidak butuh nama activity). Sukses hanya
    # bila returncode 0 DAN ada baris "Events injected: 1" (LOKA-3-F6).
    rc, out, err = _run_adb(
        _prefix + ["shell", "monkey", "-p", pkg, "-c",
                   "android.intent.category.LAUNCHER", "1"],
        timeout=30)
    text = ((out or "") + "\n" + (err or "")).strip()
    if rc is None:
        return {"ok": False, "error": "adb tidak ditemukan saat meluncurkan"}
    if rc == 0 and "Events injected: 1" in text:
        return {"ok": True, "app": {"id": app.get("id", ""),
                                     "name": app.get("name", ""),
                                     "package": pkg}}
    _detail = _scrub(text, cfg)
    return {"ok": False,
            "error": "gagal membuka %s" % app.get("name", pkg) + (": " + _detail if _detail else "")}
