# Model profiles — default 'loka' agent
import json
from pathlib import Path

_ACTIVE_FILE = Path(__file__).parent.parent / "data" / "active-model.json"

MODEL_PROFILES = [
    {
        "id": "p_default",
        "name": "Loka (Default)",
        "model": "",
        "provider": "auto",
        "endpoint": "",
        "temperature": 0.7,
        "max_tokens": 2048,
        "system_prompt": "Kamu adalah Loka Muse, asisten AI utama.",
        "active": True
    }
]

def get_active():
    try:
        saved = json.loads(_ACTIVE_FILE.read_text()).get("id") if _ACTIVE_FILE.exists() else None
    except Exception:
        saved = None
    if saved:
        match = next((p for p in MODEL_PROFILES if p["id"] == saved), None)
        if match:
            return match
    return next((p for p in MODEL_PROFILES if p["active"]), MODEL_PROFILES[0])

def activate(profile_id):
    for p in MODEL_PROFILES:
        p["active"] = (p["id"] == profile_id)
    try:
        _ACTIVE_FILE.parent.mkdir(parents=True, exist_ok=True)
        _ACTIVE_FILE.write_text(json.dumps({"id": profile_id}))
    except Exception:
        pass
    return get_active()
