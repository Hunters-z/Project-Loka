# Evidence ledger Loka Muse (pola ARTEX: temuan terikat bukti).
#
# Setiap hasil dari luar — RSS, Web Fetch, browser — dicatat ke
# data/evidence.jsonl: kapan diambil, dari URL apa, judul, dan kutipan
# persis yang dipakai. Satu baris JSON per bukti, maks 500 baris
# (yang paling lama dibuang). Dibaca lewat GET /api/evidence.
# Stdlib saja; gagal mencatat tidak pernah menggagalkan chat.
import json
from datetime import datetime
from pathlib import Path

EVIDENCE_FILE = Path(__file__).parent.parent / "data" / "evidence.jsonl"
MAX_LINES = 500


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def record(kind, url, title="", excerpt="", chat_id="", extra=None):
    try:
        EVIDENCE_FILE.parent.mkdir(parents=True, exist_ok=True)
        line = {"time": _now(), "kind": kind, "url": url or "",
                "title": (title or "")[:200],
                "excerpt": (excerpt or "")[:500],
                "chat_id": chat_id or ""}
        if isinstance(extra, dict):
            line.update(extra)
        with EVIDENCE_FILE.open("a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
        _trim()
        return True
    except Exception:
        return False


def _trim():
    try:
        lines = EVIDENCE_FILE.read_text(encoding="utf-8").splitlines()
        if len(lines) > MAX_LINES:
            EVIDENCE_FILE.write_text(
                "\n".join(lines[-MAX_LINES:]) + "\n", encoding="utf-8")
    except Exception:
        pass


def recent(limit=20):
    try:
        lines = EVIDENCE_FILE.read_text(encoding="utf-8").splitlines()
        out = []
        for ln in lines[-int(limit):]:
            try:
                out.append(json.loads(ln))
            except Exception:
                continue
        return list(reversed(out))
    except Exception:
        return []
