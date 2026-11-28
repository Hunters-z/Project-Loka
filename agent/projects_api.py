# Project management API — daftar project yang dikerjakan Loka.
# Disimpan di data/projects.json: {"projects": [...], "active_id": "<id>"}.
# Project dipilih dari Web UI (tombol di bawah sidebar); project yang aktif
# dikirim sebagai project_id di /api/chat dan ditempel ke system prompt,
# supaya Loka tahu konteks project yang sedang dikerjakan.
import json
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path

WIB = timezone(timedelta(hours=7))
PROJECTS_FILE = Path(__file__).parent.parent / "data" / "projects.json"

SEED_PROJECTS = [
    {
        "id": "loka-muse",
        "name": "Loka Muse",
        "description": "Agen AI ringan yang jalan di HP lewat Termux: chat multi-provider, Workflow RSS terjadwal, gateway Telegram, dan router 9router-nano.",
        "tech": "Python 3 stdlib, Alpine.js, Tailwind",
        "folder": "~/loka-muse",
        "created_at": "2026-11-27 09:41",
    },
    {
        "id": "portfolio-loka",
        "name": "Portfolio Loka Muse",
        "description": "Situs portofolio yang menampilkan project Loka Muse: fitur, arsitektur, perbandingan dengan harness lain, dan cara install di Termux.",
        "tech": "HTML5, CSS, JavaScript",
        "folder": "~/loka-muse/projects/portfolio-loka",
        "created_at": "2026-11-27 09:41",
    },
]


def _now_wib():
    return datetime.now(WIB).strftime("%Y-%m-%d %H:%M")


def _slug(name):
    return re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-") or "project"


def read_projects():
    """Kembalikan {"projects": [...], "active_id": ...}. File belum ada ->
    seed 2 project bawaan (Loka Muse + Portfolio) dan simpan."""
    try:
        if not PROJECTS_FILE.exists():
            data = {"projects": [dict(p) for p in SEED_PROJECTS],
                    "active_id": "portfolio-loka"}
            save_projects(data)
            return data
        data = json.loads(PROJECTS_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("projects"), list):
            # Migrasi sekali (2026-11-28): id portfolio lama
            # "portfolio-loka-muse" -> "portfolio-loka" (rename folder).
            # Instalasi lama yang sudah punya projects.json ikut pindah
            # otomatis saat pertama dibaca; simpan hanya bila berubah.
            changed = False
            for p in data["projects"]:
                if p.get("id") == "portfolio-loka-muse":
                    p["id"] = "portfolio-loka"
                    p["folder"] = "~/loka-muse/projects/portfolio-loka"
                    changed = True
            if data.get("active_id") == "portfolio-loka-muse":
                data["active_id"] = "portfolio-loka"
                changed = True
            if changed:
                save_projects(data)
            return data
        if isinstance(data, list):
            return {"projects": data, "active_id": data[0]["id"] if data else None}
        return {"projects": [], "active_id": None}
    except Exception:
        # File rusak: simpan salinan .bak, kembalikan daftar kosong.
        try:
            raw = PROJECTS_FILE.read_bytes()
            PROJECTS_FILE.with_suffix(".json.bak").write_bytes(raw)
        except Exception:
            pass
        return {"projects": [], "active_id": None}


def save_projects(data):
    if PROJECTS_FILE.exists():
        try:
            PROJECTS_FILE.with_suffix(".json.bak").write_bytes(PROJECTS_FILE.read_bytes())
        except Exception:
            pass
    PROJECTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    PROJECTS_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return True


def get_project(pid):
    data = read_projects()
    for p in data["projects"]:
        if p.get("id") == pid:
            return p
    return None


def add_project(name, description="", tech="", folder=""):
    data = read_projects()
    existing = {p.get("id") for p in data["projects"]}
    slug = _slug(name)
    pid = slug
    n = 2
    while pid in existing:
        pid = f"{slug}-{n}"
        n += 1
    proj = {
        "id": pid,
        "name": (name or "Project Baru").strip(),
        "description": (description or "").strip(),
        "tech": (tech or "").strip(),
        "folder": (folder or "").strip(),
        "created_at": _now_wib(),
    }
    data["projects"].append(proj)
    if not data.get("active_id"):
        data["active_id"] = pid
    save_projects(data)
    return proj


def set_active(pid):
    data = read_projects()
    if not any(p.get("id") == pid for p in data["projects"]):
        return None
    data["active_id"] = pid
    save_projects(data)
    return get_project(pid)


def delete_project(pid):
    data = read_projects()
    data["projects"] = [p for p in data["projects"] if p.get("id") != pid]
    if data.get("active_id") == pid:
        data["active_id"] = data["projects"][0]["id"] if data["projects"] else None
    save_projects(data)
    return data
