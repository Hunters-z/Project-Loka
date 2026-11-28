import json
from pathlib import Path

MEM_PATH = Path(__file__).parent.parent / "data" / "memory" / "session.json"

# Batas memori: file memori tidak boleh tumbuh tanpa batas.
# Kunci yang dilindungi tidak pernah dibuang saat pemangkasan.
MAX_KEYS = 100
MAX_LIST_ITEMS = 50
MAX_STR_CHARS = 4000
PROTECTED_KEYS = {"user_profile", "total_chats", "welcome_back", "provider_count", "last_login"}


def load():
    return json.loads(MEM_PATH.read_text()) if MEM_PATH.exists() else {}


def _cap(d):
    """Pangkas isi memori sebelum disimpan: daftar dipotong ke item terakhir,
    string panjang dipotong, kunci tertua (di luar yang dilindungi) dibuang."""
    if not isinstance(d, dict):
        return d
    out = {}
    for k, v in d.items():
        if isinstance(v, list):
            v = v[-MAX_LIST_ITEMS:]
        elif isinstance(v, str) and len(v) > MAX_STR_CHARS:
            v = v[:MAX_STR_CHARS] + "… (dipotong)"
        out[k] = v
    if len(out) > MAX_KEYS:
        # Pertahankan kunci yang dilindungi + kunci TERBARU (akhir dict);
        # kunci tertua di luar itu dibuang.
        keep = {k: out[k] for k in PROTECTED_KEYS if k in out}
        newest = [(k, v) for k, v in out.items() if k not in PROTECTED_KEYS]
        for k, v in newest[-(MAX_KEYS - len(keep)):]:
            keep[k] = v
        out = keep
    return out


def save(d):
    MEM_PATH.parent.mkdir(parents=True, exist_ok=True)
    MEM_PATH.write_text(json.dumps(_cap(d), indent=2))
    return True


def update(key, val):
    d = load(); d[key] = val; save(d)
    return True
