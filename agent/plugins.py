# Registry plugin Loka Muse.
#
# Plugin dikirim di dalam paket Loka (kodenya sudah ada di repo), tapi
# TIDAK aktif sampai dipasang dari menu Plugin. Kalau belum dipasang,
# fungsinya tidak ada sama sekali: server tidak memuat kodenya, skill-nya
# tidak muncul di slash menu, dan endpoint-nya menolak (404).
# Pasang/copot = tulis registry ini; tidak perlu restart server karena
# semua gate membaca registry dari file setiap kali dipanggil.
#
# Pengecualian: plugin dengan "default_installed": True tetap aktif
# kalau registry belum mencatat apa-apa (migrasi dari fitur yang dulu
# built-in — ADB). Mencopotnya HARUS menulis {"installed": false}
# secara eksplisit; menghapus entrinya saja akan mengembalikannya ke
# aktif (lihat set_installed).
import json
import os
from pathlib import Path

REGISTRY_FILE = Path(__file__).parent.parent / "data" / "plugins.json"

# Katalog plugin yang dikirim bersama Loka. Satu entri = satu plugin.
# "module" cuma dokumentasi (kode plugin tinggal di agent/ + data/skills/);
# yang menentukan aktif/tidak adalah registry, bukan keberadaan file.
PLUGIN_DEFS = {
    "adb": {
        "id": "adb",
        "name": "Buka Aplikasi (ADB)",
        "version": "1.0.0",
        "description": (
            "Buka aplikasi yang diizinkan di HP lewat ADB (perintah /buka). "
            "Tiap peluncuran minta persetujuan dulu, kecuali tool adb "
            "sudah di-whitelist. Terpasang bawaan — copot dari menu "
            "Plugin kalau tidak dipakai."
        ),
        # Dulu built-in: tetap aktif kecuali dicopot eksplisit.
        "default_installed": True,
        # Kunci whitelist yang disumbang plugin ini ke UI Pengaturan.
        "approval_tool_keys": ["adb"],
        "chat_commands": ["/buka"],
        # File kunci plugin (relatif ke root repo). Dipakai server saat
        # install untuk memastikan file pluginnya masih ada (LOKA-4-F12):
        # install tidak boleh mengembalikan ok:true palsu bila file
        # terhapus.
        "files": ["agent/adb_apps.py", "data/skills/adb.md"],
    },
    "browser": {
        "id": "browser",
        "name": "Browser Agent",
        "version": "1.0.0",
        "description": (
            "Loka membuka halaman web lewat Chrome yang sudah ada di HP "
            "(ADB + CDP). Tanpa Chromium/Node/Playwright di Termux. "
            "Butuh Android 11+ dan Debug Nirkabel sekali di awal."
        ),
        "files": ["agent/browser.py", "agent/chrome_android.py",
                  "data/skills/browser.md"],
    },
    "webfetch": {
        "id": "webfetch",
        "name": "Web Fetch",
        "version": "1.0.0",
        "description": (
            "Ambil isi halaman web jadi teks, tanpa browser. Paling ringan "
            "dan cepat buat baca artikel, dokumentasi, dan halaman statis. "
            "Tidak menjalankan JavaScript dan tidak bisa login — kalau "
            "halaman butuh itu, pakai plugin Browser."
        ),
        "files": ["agent/webfetch.py", "data/skills/webfetch.md"],
    },
}


def _bak_file():
    """File cadangan registry (ditulis save_registry sebelum menimpa)."""
    return REGISTRY_FILE.with_suffix(".json.bak")


def _read_registry_file(path):
    """Baca satu file registry; dict valid atau None (hilang/rusak/
    bukan dict)."""
    try:
        data = json.loads(Path(path).read_text())
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def load_registry():
    """Baca registry.

    Semantik (LOKA-4-F1): file utama valid -> dipakai. File utama
    rusak / bukan dict / hilang TAPI file .bak ada dan valid -> pakai
    .bak (jadi registry rusak/hilang tidak lagi mengembalikan {} yang
    membuat ADB aktif diam-diam lewat default_installed). File TIDAK
    ADA SAMA SEKALI (tanpa .bak) = pengguna baru -> {} -> default
    berlaku (adb aktif)."""
    data = _read_registry_file(REGISTRY_FILE)
    if data is not None:
        return data
    bak = _read_registry_file(_bak_file())
    if bak is not None:
        return bak
    return {}


def save_registry(reg):
    """Simpan registry secara atomik (tmp + os.replace, seperti
    save_apps di adb_apps.py) supaya pembaca tidak pernah melihat
    file setengah tertulis (LOKA-4-F1)."""
    try:
        REGISTRY_FILE.parent.mkdir(parents=True, exist_ok=True)
        if REGISTRY_FILE.exists():
            try:
                _bak_file().write_bytes(REGISTRY_FILE.read_bytes())
            except Exception:
                pass
        tmp = REGISTRY_FILE.parent / (
            REGISTRY_FILE.name + ".tmp%d" % os.getpid())
        tmp.write_text(json.dumps(reg, indent=2))
        os.replace(tmp, REGISTRY_FILE)
        return True
    except Exception:
        _tmp = locals().get("tmp")
        if _tmp is not None:
            try:
                _tmp.unlink(missing_ok=True)
            except Exception:
                pass
        return False


def missing_builtin_files(plugin_id):
    """File kunci plugin bawaan yang hilang (relatif ke root repo).
    [] = semua ada. Dipakai server saat install (LOKA-4-F12)."""
    base = Path(__file__).parent.parent
    out = []
    for f in (PLUGIN_DEFS.get(plugin_id, {}).get("files") or []):
        if isinstance(f, str) and not (base / f).is_file():
            out.append(f)
    return out


def is_installed(plugin_id):
    """Aktif atau tidak. Entri registry eksplisit menang; kalau belum ada
    entrinya, pakai "default_installed" dari PLUGIN_DEFS (default mati).
    ADB default aktif karena dulu built-in — mencopotnya harus menulis
    {"installed": false} (lihat set_installed)."""
    reg = load_registry()
    entry = reg.get(plugin_id)
    if isinstance(entry, dict) and "installed" in entry:
        # LOKA-4-F9: hanya nilai bool asli yang dihitung. String
        # "false"/"no"/"0" (dan 0/1) bukan bool — diperlakukan sebagai
        # "kunci tidak ada", jadi jatuh ke default_installed. bool()
        # mentah sebelumnya menghitung string tak-kosong apa pun
        # sebagai TERPASANG.
        _v = entry.get("installed")
        if isinstance(_v, bool):
            return _v
    return bool(PLUGIN_DEFS.get(plugin_id, {}).get("default_installed", False))


def set_installed(plugin_id, installed):
    if plugin_id not in known_ids():
        return False
    reg = load_registry()
    if installed:
        from datetime import datetime
        reg[plugin_id] = {
            "installed": True,
            "installed_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        }
    elif PLUGIN_DEFS.get(plugin_id, {}).get("default_installed"):
        # Default terpasang: copot HARUS ditulis eksplisit — pop() saja
        # akan mengembalikannya ke aktif lewat default_installed.
        reg[plugin_id] = {"installed": False}
    else:
        reg.pop(plugin_id, None)
    return save_registry(reg)


def known_ids():
    """Semua id plugin yang dikenal: bawaan + yang ada di katalog jarak jauh."""
    ids = set(PLUGIN_DEFS)
    try:
        import plugin_catalog as _cat
        ids |= {e["id"] for e in _cat.catalog_entries()}
    except Exception:
        pass
    return ids


def get_plugin(plugin_id):
    """Satu entri plugin (gabungan bawaan + katalog) atau None."""
    for p in list_plugins():
        if p["id"] == plugin_id:
            return p
    return None


def list_plugins():
    reg = load_registry()
    try:
        import plugin_catalog as _cat
        _catalog = {e["id"]: e for e in _cat.catalog_entries()}
    except Exception:
        _catalog = {}
    out = []
    for pid, info in PLUGIN_DEFS.items():
        entry = dict(info)
        entry["source"] = "builtin"
        entry["remote"] = False
        cat = _catalog.get(pid)
        if cat:
            # Katalog boleh memperbarui versi/deskripsi plugin bawaan.
            if cat.get("version"):
                entry["version"] = cat["version"]
            if cat.get("description"):
                entry["description"] = cat["description"]
            entry["files"] = cat.get("files", [])
        entry["installed"] = is_installed(pid)
        entry["installed_at"] = (
            reg.get(pid, {}).get("installed_at") if isinstance(reg.get(pid), dict)
            else None)
        out.append(entry)
    for pid, cat in _catalog.items():
        if pid in PLUGIN_DEFS:
            continue
        entry = dict(cat)
        entry["source"] = "catalog"
        entry["remote"] = True
        entry["installed"] = is_installed(pid)
        entry["installed_at"] = (
            reg.get(pid, {}).get("installed_at") if isinstance(reg.get(pid), dict)
            else None)
        out.append(entry)
    return out
