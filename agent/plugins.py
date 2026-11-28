# Registry plugin Loka Muse.
#
# Plugin dikirim di dalam paket Loka (kodenya sudah ada di repo), tapi
# TIDAK aktif sampai dipasang dari menu Plugin. Kalau belum dipasang,
# fungsinya tidak ada sama sekali: server tidak memuat kodenya, skill-nya
# tidak muncul di slash menu, dan endpoint-nya menolak (404).
# Pasang/copot = tulis registry ini; tidak perlu restart server karena
# semua gate membaca registry dari file setiap kali dipanggil.
import json
from pathlib import Path

REGISTRY_FILE = Path(__file__).parent.parent / "data" / "plugins.json"

# Katalog plugin yang dikirim bersama Loka. Satu entri = satu plugin.
# "module" cuma dokumentasi (kode plugin tinggal di agent/ + data/skills/);
# yang menentukan aktif/tidak adalah registry, bukan keberadaan file.
PLUGIN_DEFS = {
    "browser": {
        "id": "browser",
        "name": "Browser Agent",
        "version": "1.0.0",
        "description": (
            "Loka membuka halaman web lewat Chrome yang sudah ada di HP "
            "(ADB + CDP). Tanpa Chromium/Node/Playwright di Termux. "
            "Butuh Android 11+ dan Debug Nirkabel sekali di awal."
        ),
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
    },
}


def load_registry():
    """Baca registry; file tidak ada = semua plugin belum terpasang."""
    try:
        data = json.loads(REGISTRY_FILE.read_text())
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def save_registry(reg):
    try:
        REGISTRY_FILE.parent.mkdir(parents=True, exist_ok=True)
        if REGISTRY_FILE.exists():
            try:
                REGISTRY_FILE.with_suffix(".json.bak").write_bytes(
                    REGISTRY_FILE.read_bytes())
            except Exception:
                pass
        REGISTRY_FILE.write_text(json.dumps(reg, indent=2))
        return True
    except Exception:
        return False


def is_installed(plugin_id):
    reg = load_registry()
    entry = reg.get(plugin_id)
    return bool(isinstance(entry, dict) and entry.get("installed"))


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
        entry["installed"] = bool(
            isinstance(reg.get(pid), dict) and reg.get(pid, {}).get("installed"))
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
        entry["installed"] = bool(
            isinstance(reg.get(pid), dict) and reg.get(pid, {}).get("installed"))
        entry["installed_at"] = (
            reg.get(pid, {}).get("installed_at") if isinstance(reg.get(pid), dict)
            else None)
        out.append(entry)
    return out
