# Full provider management API
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path

WIB = timezone(timedelta(hours=7))
PROVIDERS_FILE = Path(__file__).parent.parent / "data" / "providers.json"


def _now_wib():
    return datetime.now(WIB).strftime("%Y-%m-%d %H:%M")


def read_providers():
    try:
        if not PROVIDERS_FILE.exists():
            return []
        data = json.loads(PROVIDERS_FILE.read_text())
        # providers.json may be a list [...] or the default dict {"providers": [...]}
        if isinstance(data, dict):
            return data.get("providers", [])
        return data
    except Exception:
        # File rusak: jangan diam-diam menimpa — simpan salinan .bak supaya
        # isinya tidak hilang, lalu kembalikan daftar kosong.
        try:
            raw = PROVIDERS_FILE.read_bytes()
            PROVIDERS_FILE.with_suffix(".json.bak").write_bytes(raw)
        except Exception:
            pass
        return []


def save_providers(providers):
    # Backup isi lama sebelum menimpa, supaya kegagalan tulis tidak
    # menghilangkan seluruh daftar provider.
    if PROVIDERS_FILE.exists():
        try:
            PROVIDERS_FILE.with_suffix(".json.bak").write_bytes(PROVIDERS_FILE.read_bytes())
        except Exception:
            pass
    if PROVIDERS_FILE.exists():
        try:
            data = json.loads(PROVIDERS_FILE.read_text())
            if isinstance(data, dict):
                data["providers"] = providers
                PROVIDERS_FILE.write_text(json.dumps(data, indent=2))
                return True
        except Exception:
            pass
    PROVIDERS_FILE.write_text(json.dumps(providers, indent=2))
    return True


def add_provider(name, endpoint, api_key="", model="default", priority=0):
    providers = read_providers()
    # ids must stay unique even after deletions
    existing = {p.get("id") for p in providers if isinstance(p, dict)}
    n = len(providers) + 1
    while f"prov_{n}" in existing:
        n += 1
    pid = f"prov_{n}"
    providers.append({
        "id": pid,
        "name": name,
        # /api/chat reads base_url; keep endpoint too for the Web UI / test-provider
        "base_url": endpoint,
        "endpoint": endpoint,
        "model": model or "default",
        "api_key": api_key,
        "enabled": True,
        "priority": priority,
        "status": "unknown",
        "added_at": _now_wib()
    })
    save_providers(providers)
    return providers[-1]


def delete_provider(pid, name=None, endpoint=None):
    """Hapus provider berdasarkan id. Mengembalikan (sisa, terhapus).

    PERBAIKAN 2026-11-29: kalau tidak ada yang cocok berdasarkan id,
    coba cocokkan berdasarkan nama + endpoint — entri lama tanpa id
    (atau id sintetis 'prov-<idx>' yang dibuat UI saat memuat) tidak
    bisa dihapus lewat id saja, sehingga provider "hidup lagi" tiap
    refresh walau UI sudah menampilkan "Provider Dihapus".
    """
    providers = read_providers()
    remaining = [p for p in providers if p.get("id") != pid]
    deleted = len(remaining) != len(providers)
    if not deleted and name:
        remaining = [p for p in providers
                     if not (p.get("name") == name
                             and (p.get("endpoint") == endpoint
                                  or p.get("base_url") == endpoint))]
        deleted = len(remaining) != len(providers)
    if deleted:
        save_providers(remaining)
    return remaining, deleted


def update_provider(pid, name=None, model=None, endpoint=None, api_key=None):
    """Perbarui provider dari Web UI Pengaturan (nama/model/endpoint/kunci).

    Mengembalikan (provider, terupdate). Field None = tidak diubah;
    api_key kosong = kunci lama dipertahankan, supaya mengedit model
    atau endpoint tidak menghapus kunci yang sudah tersimpan.
    """
    providers = read_providers()
    for p in providers:
        if p.get("id") != pid:
            continue
        # Hanya string yang diterima; tipe lain (objek/angka dari body
        # JSON) diabaikan supaya file provider tidak rusak.
        if isinstance(name, str) and name:
            p["name"] = name
        if isinstance(model, str) and model:
            p["model"] = model
        if isinstance(endpoint, str) and endpoint:
            p["base_url"] = endpoint
            p["endpoint"] = endpoint
        if isinstance(api_key, str) and api_key:
            p["api_key"] = api_key
        save_providers(providers)
        return p, True
    return None, False
