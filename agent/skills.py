# Skill repository manager for Loka Muse
#
# TIDAK ADA lagi skill bawaan "nama saja": 5 entri lama (agent-forge,
# trendradar, loka-agent, google-workspace, browser-dashboard-config)
# dihapus 2026-11-27 karena cuma nama + deskripsi — load_skill() tidak
# punya isi instruksi untuk mereka, jadi memilihnya tidak mengubah
# apa pun di jawaban model. Yang tersisa hanya skill dari file
# Markdown di data/skills/*.md (yang punya isi instruksi beneran).
# Format file skill (SKILL.md): frontmatter opsional di baris awal:
#   ---
#   name: workflow-digest
#   description: ...
#   creator: Loka Muse
#   source: https://github.com/...
#   ---
#   ...isi instruksi...
# creator = pembuat skill (ditampilkan di UI untuk menghormati pembuatnya;
# bawaan Loka bila field tidak ada), source = URL repo sumber (kosong
# untuk skill bawaan Loka). Kalau tanpa frontmatter, nama = nama file,
# deskripsi = baris pertama yang bukan judul. UI /api/skills menampilkan
# nama + deskripsi + kreator (+ tautan sumber bila ada)
# (progressive disclosure: isi lengkap dibaca saat skill dipakai).
from pathlib import Path

SKILLS_BUILTIN = []

SKILLS_DIR = Path(__file__).parent.parent / "data" / "skills"


def _load_file_skills():
    out = []
    if not SKILLS_DIR.exists():
        return out
    for f in sorted(SKILLS_DIR.glob("*.md")):
        try:
            text = f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        name = f.stem
        desc = ""
        creator = "Loka Muse"
        source = ""
        body = text
        if text.startswith("---"):
            head, sep, rest = text[3:].partition("---")
            if sep:
                body = rest
                for line in head.splitlines():
                    low = line.lower().strip()
                    if low.startswith("name:"):
                        name = line.split(":", 1)[1].strip()
                    elif low.startswith("description:"):
                        desc = line.split(":", 1)[1].strip()
                    elif low.startswith("creator:"):
                        creator = line.split(":", 1)[1].strip() or "Loka Muse"
                    elif low.startswith("source:"):
                        source = line.split(":", 1)[1].strip()
        # F56: source hanya boleh URL http(s) — buang skema lain
        # (mis. javascript:) supaya tidak pernah jadi tautan di UI.
        _src = source.strip().lower()
        if source and not (_src.startswith("http://") or _src.startswith("https://")):
            source = ""
        if not desc:
            for line in body.splitlines():
                line = line.strip()
                if line and not line.startswith("#"):
                    desc = line[:140]
                    break
        out.append({"name": name, "description": desc, "file": f.name,
                    "creator": creator, "source": source})
    return out


SKILLS = SKILLS_BUILTIN + _load_file_skills()


def load_skill(name):
    """Baca isi lengkap satu skill (buat dipakai agen)."""
    for s in _load_file_skills():
        if s["name"] == name:
            return (SKILLS_DIR / s["file"]).read_text(encoding="utf-8", errors="ignore")
    return ""
