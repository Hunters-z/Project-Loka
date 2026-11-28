# File project API — baca/tulis file di dalam folder project.
# Dipakai Web UI (file explorer di modal Pilih Project) dan chat: file
# project bisa dilampirkan ke chat (isinya dikirim sebagai teks ke model),
# dan hasil edit AI bisa diterapkan kembali ke file (dengan konfirmasi).
#
# Batasan (sengaja ketat, demi keamanan di HP):
# - Semua path harus di dalam folder project — tolak ".." dan path absolut.
# - File teks saja, maks 200 KB. File biner dan kredensial (.env/.pem/.key)
#   ditolak, supaya token tidak bocor ke chat.
# - Setiap tulis menyimpan versi lama sebagai <nama>.bak di sebelahnya.
import os
import secrets
from pathlib import Path

LOKA_ROOT = Path(__file__).parent.parent
HOME = LOKA_ROOT.parent

MAX_FILE_BYTES = 200_000
MAX_LIST_ENTRIES = 500
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", ".idea", ".vscode"}
BLOCKED_SUFFIXES = {".env", ".pem", ".key", ".pyc", ".bak"}
TEXT_SUFFIXES = {
    ".py", ".js", ".ts", ".jsx", ".tsx", ".vue", ".html", ".css", ".scss",
    ".json", ".md", ".txt", ".sh", ".yaml", ".yml", ".toml", ".ini", ".cfg",
    ".xml", ".csv", ".sql", ".go", ".rs", ".java", ".c", ".h", ".cpp", ".hpp",
    ".rb", ".php", ".lua", ".lock", ".gitignore", ".dockerignore",
}


def resolve_project_root(project):
    """Folder project dari kolom `folder` (mis. ~/loka-muse/projects/x).
    `~` berarti HOME (di Termux: $HOME; di VM tes: parent folder Loka).
    Folder kosong -> None (project belum punya folder)."""
    folder = ((project or {}).get("folder") or "").strip()
    if not folder:
        return None
    if folder.startswith("~/"):
        return (HOME / folder[2:]).resolve()
    p = Path(folder)
    if p.is_absolute():
        return p.resolve()
    return (HOME / folder).resolve()


def _require_root(project):
    root = resolve_project_root(project)
    if root is None:
        raise ValueError("project ini belum punya folder — isi dulu kolom Folder di modal project")
    return root


def resolve_in_root(root, rel):
    """Path relatif di dalam root; tolak absolut dan '..' (traversal)."""
    if not rel or Path(rel).is_absolute():
        raise ValueError("path harus relatif di dalam folder project")
    target = (root / rel).resolve()
    try:
        target.relative_to(root)
    except ValueError:
        raise ValueError("path di luar folder project")
    return target


def _is_blocked(target):
    # Suffix tidak cukup: Path(".env").suffix == "" (dianggap nama file,
    # bukan ekstensi), jadi .env lolos cek suffix. Cek nama juga.
    if target.name == ".env" or target.name.startswith(".env."):
        return True
    return target.suffix.lower() in BLOCKED_SUFFIXES


def _is_loka_secret(target):
    """True kalau file ini rahasia server Loka (di bawah data/) — API key
    provider, token Telegram, sesi chat, memori, state workflow, dll.
    File-file ini TIDAK boleh dibaca/ditulis/diarsip lewat API file
    project: model yang membaca project "Loka Muse" tidak boleh
    mendapatkan rahasianya lewat ```read, dan backup project tidak
    boleh mengarsipkannya. Pengecualian: data/skills/*.md — itu file
    teks biasa (definisi skill), bukan rahasia."""
    try:
        rel = target.resolve().relative_to((LOKA_ROOT / "data").resolve())
    except ValueError:
        return False
    if rel.parts and rel.parts[0] == "skills":
        return False
    return True


def _check_readable(target):
    if _is_blocked(target):
        raise ValueError("file ini tidak boleh dibaca lewat API (kredensial/biner)")
    if _is_loka_secret(target):
        raise ValueError("file data Loka tidak boleh dibaca lewat API file project (rahasia server)")
    if target.suffix and target.suffix.lower() not in TEXT_SUFFIXES:
        raise ValueError(f"file {target.suffix} bukan file teks — tidak bisa dibaca sebagai kode")
    size = target.stat().st_size
    if size > MAX_FILE_BYTES:
        raise ValueError(f"file terlalu besar ({size} byte, maks {MAX_FILE_BYTES})")
    return size


def list_files(project):
    """Daftar file project (rekursif, dibatasi 500 entri)."""
    root = _require_root(project)
    if not root.exists():
        return {"root": str(root), "exists": False, "files": [], "dirs": []}
    files, dirs = [], []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        rel_dir = Path(dirpath).relative_to(root)
        if str(rel_dir) != ".":
            dirs.append(str(rel_dir))
        for name in sorted(filenames):
            if name.startswith(".") and name != ".gitignore":
                continue
            if name.endswith(".bak"):
                continue
            f = Path(dirpath) / name
            if _is_loka_secret(f):
                continue
            try:
                size = f.stat().st_size
            except OSError:
                continue
            files.append({"path": str(f.relative_to(root)), "size": size})
            if len(files) >= MAX_LIST_ENTRIES:
                break
        if len(files) >= MAX_LIST_ENTRIES:
            break
    files.sort(key=lambda f: f["path"])
    dirs.sort()
    return {"root": str(root), "exists": True, "files": files, "dirs": dirs}


def read_file(project, rel):
    """Baca isi file teks. Kembalikan {path, size, content}."""
    root = _require_root(project)
    target = resolve_in_root(root, rel)
    if not target.is_file():
        raise FileNotFoundError(f"file tidak ditemukan: {rel}")
    size = _check_readable(target)
    raw = target.read_bytes()
    if b"\x00" in raw:
        raise ValueError("file biner tidak bisa dibaca sebagai teks")
    return {"path": rel, "size": size, "content": raw.decode("utf-8", errors="replace")}


def write_file(project, rel, content):
    """Tulis file teks (buat folder induk bila perlu). Versi lama, kalau
    ada, disimpan sebagai <nama>.bak. Kembalikan {path, size, backup}."""
    root = _require_root(project)
    target = resolve_in_root(root, rel)
    if _is_blocked(target):
        raise ValueError("file ini tidak boleh ditulis lewat API (kredensial/biner)")
    if _is_loka_secret(target):
        raise ValueError("file data Loka tidak boleh ditulis lewat API file project (rahasia server)")
    data = (content or "").encode("utf-8")
    if len(data) > MAX_FILE_BYTES:
        raise ValueError(f"konten terlalu besar ({len(data)} byte, maks {MAX_FILE_BYTES})")
    backup = False
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        target.with_name(target.name + ".bak").write_bytes(target.read_bytes())
        backup = True
    target.write_bytes(data)
    return {"path": rel, "size": len(data), "backup": backup}


MAX_BACKUP_FILES = 2000
MAX_BACKUP_BYTES = 50_000_000


def _walk_backup(root, exclude_dir_names=frozenset()):
    """Hasilkan (path_absolut, path_relatif) untuk arsip backup.
    Aturan sama seperti list_files: lewati .git/node_modules/dll, dot-dir,
    dotfile kecuali .gitignore, *.bak, dan kredensial (.env/.pem/.key)."""
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames
                       if d not in SKIP_DIRS and d not in exclude_dir_names
                       and not d.startswith(".")]
        for name in sorted(filenames):
            if name.startswith(".") and name != ".gitignore":
                continue
            if name.endswith(".bak"):
                continue
            f = Path(dirpath) / name
            if _is_blocked(f):
                continue
            if _is_loka_secret(f):
                continue
            try:
                size = f.stat().st_size
            except OSError:
                continue
            yield f, f.relative_to(root), size


def _write_backup_zip(out, root, exclude_dir_names=frozenset()):
    """Tulis zip dari _walk_backup; kembalikan jumlah file. Lempar
    ValueError kalau kosong / terlalu banyak / terlalu besar."""
    import zipfile

    count = 0
    total = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f, rel, size in _walk_backup(root, exclude_dir_names):
            total += size
            if total > MAX_BACKUP_BYTES:
                raise ValueError(f"terlalu besar untuk dibackup (melebihi {MAX_BACKUP_BYTES // 1_000_000} MB)")
            count += 1
            if count > MAX_BACKUP_FILES:
                raise ValueError(f"terlalu banyak file untuk dibackup (maks {MAX_BACKUP_FILES})")
            z.write(f, rel)
    if count == 0:
        out.unlink(missing_ok=True)
        raise ValueError("tidak ada file yang bisa dibackup")
    return count


def create_project_backup(project, filename_prefix=None):
    """Arsipkan seluruh file project jadi satu .zip di data/backups/
    (nama: <id-project>-<YYYYMMDD-HHMMSS>-<token-acak>.zip, atau
    <prefix>-<stamp>-<token>.zip bila filename_prefix diisi — dipakai
    untuk backup pengaman sebelum restore). Kredensial (.env/.pem/.key)
    dan rahasia server Loka (data/*.json dkk.) TIDAK ikut diarsip —
    backup ini untuk file kerja, bukan rahasia. Kembalikan {filename,
    size_bytes, files, url}."""
    import datetime
    import re

    root = _require_root(project)
    if not root.exists():
        raise ValueError("folder project tidak ditemukan di disk")
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", (project.get("id") or "project")).strip("-") or "project"
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    # Token acak di nama file: /backups/ diunduh lewat tautan biasa
    # (tanpa header auth), jadi nama yang bisa ditebak dari jam saja
    # tidak cukup — token 48 bit membuat URL tidak bisa ditebak.
    token = secrets.token_hex(6)
    out_dir = LOKA_ROOT / "data" / "backups"
    out_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{filename_prefix}-{stamp}-{token}.zip" if filename_prefix else f"{slug}-{stamp}-{token}.zip"
    out = out_dir / filename
    count = _write_backup_zip(out, root)
    return {"filename": filename, "size_bytes": out.stat().st_size, "files": count, "url": f"/backups/{filename}"}


def restore_project_backup(project, zip_bytes):
    """Pulihkan folder project dari file .zip hasil Backup Project.
    Pengaman (dicek SEBELUM ada file yang ditulis): maks 50 MB, zip
    valid, tiap entri harus path relatif aman (tolak absolut, '..',
    symlink); kredensial (.env/.pem/.key) dan *.bak di dalam zip
    dilewati. Backup pengaman project saat ini dibuat dulu
    (<id>-before-restore-<stamp>.zip di data/backups/). File project
    yang tidak ada di dalam zip dibiarkan (tidak dihapus). Kembalikan
    {restored_files, safety_backup, skipped}."""
    import io
    import zipfile

    if len(zip_bytes) > MAX_BACKUP_BYTES:
        raise ValueError(f"file backup terlalu besar (maks {MAX_BACKUP_BYTES // 1_000_000} MB)")
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile:
        raise ValueError("file bukan .zip yang valid")
    root = _require_root(project)
    if not root.exists():
        raise ValueError("folder project tidak ditemukan di disk")
    entries = []
    for info in zf.infolist():
        name = info.filename
        if name.endswith("/") or info.is_dir():
            continue
        parts = name.split("/")
        if name.startswith("/") or ".." in parts:
            raise ValueError(f"entri tidak aman di dalam zip: {name}")
        if (info.external_attr >> 16) & 0o170000 == 0o120000:
            raise ValueError(f"entri symlink tidak diizinkan: {name}")
        if name.endswith(".bak") or _is_blocked(Path(name)):
            continue
        # Zip hasil tangan tidak boleh menimpa rahasia server Loka
        # (data/providers.json dkk.) lewat restore project.
        if _is_loka_secret((root.resolve() / name).resolve()):
            continue
        entries.append(info)
    if not entries:
        raise ValueError("zip tidak berisi file project yang bisa dipulihkan")
    slug = project.get("id") or "project"
    safety = create_project_backup(project, filename_prefix=f"{slug}-before-restore")
    skipped = []
    for info in entries:
        target = (root / info.filename).resolve()
        try:
            target.relative_to(root.resolve())
        except ValueError:
            skipped.append(info.filename)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(zf.read(info.filename))
    return {
        "restored_files": len(entries) - len(skipped),
        "safety_backup": safety["filename"],
        "skipped": skipped,
    }


def create_data_backup(filename_prefix="loka-data"):
    """Arsipkan seluruh folder data/ Loka (sesi chat, plugin, provider,
    project, workflow, memori, pemakaian, bukti, skill) jadi satu .zip
    di data/backups/ (nama: <prefix>-<YYYYMMDD-HHMMSS>-<token-acak>.zip).
    Folder backups/ sendiri TIDAK ikut (supaya zip tidak mengarsip
    dirinya sendiri). PERINGATAN: zip ini BERISI RAHASIA — API key
    provider di providers.json dan token Telegram di workflow/config.json
    — jadi jangan dibagikan ke siapa pun. Kembalikan {filename,
    size_bytes, files, url, warning}."""
    import datetime

    root = LOKA_ROOT / "data"
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    # Token acak di nama file (alasan sama seperti backup project).
    token = secrets.token_hex(6)
    out_dir = root / "backups"
    out_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{filename_prefix}-{stamp}-{token}.zip"
    out = out_dir / filename
    count = _write_backup_zip(out, root, exclude_dir_names={"backups"})
    return {
        "filename": filename,
        "size_bytes": out.stat().st_size,
        "files": count,
        "url": f"/backups/{filename}",
        "warning": "berisi API key provider + token Telegram — jangan dibagikan",
    }


def restore_data_backup(zip_bytes):
    """Pulihkan folder data/ dari file .zip hasil Backup Data.
    Langkah pengaman (berurutan, semua dicek SEBELUM ada file yang
    ditulis): (1) ukuran maks 50 MB; (2) zip valid; (3) tiap entri
    harus path relatif di dalam data/ (tolak absolut, '..', symlink);
    (4) zip harus berisi penanda backup Loka — messages.json DAN
    providers.json — dan semua entri .json harus bisa diparse;
    (5) backup pengaman data saat ini dibuat dulu
    (loka-data-before-restore-<stamp>.zip di data/backups/).
    File data yang tidak ada di dalam zip dibiarkan (tidak dihapus).
    Entri backups/ dan *.bak di dalam zip dilewati. Kembalikan
    {restored_files, safety_backup, skipped}."""
    import io
    import json
    import zipfile

    if len(zip_bytes) > MAX_BACKUP_BYTES:
        raise ValueError(f"file backup terlalu besar (maks {MAX_BACKUP_BYTES // 1_000_000} MB)")
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile:
        raise ValueError("file bukan .zip yang valid")
    names = zf.namelist()
    if "messages.json" not in names or "providers.json" not in names:
        raise ValueError("zip ini bukan backup data Loka (tidak ada messages.json + providers.json)")
    entries = []
    for info in zf.infolist():
        name = info.filename
        if name.endswith("/"):
            continue
        if name.startswith("backups/") or name.endswith(".bak"):
            continue
        parts = name.split("/")
        if info.is_dir() or name.startswith("/") or ".." in parts:
            raise ValueError(f"entri tidak aman di dalam zip: {name}")
        if (info.external_attr >> 16) & 0o170000 == 0o120000:
            raise ValueError(f"entri symlink tidak diizinkan: {name}")
        entries.append(info)
    # Validasi isi JSON dulu — jangan tulis apa pun kalau ada yang rusak.
    for info in entries:
        if info.filename.endswith(".json"):
            try:
                json.loads(zf.read(info.filename).decode("utf-8"))
            except Exception:
                raise ValueError(f"file JSON rusak di dalam zip: {info.filename}")
    safety = create_data_backup(filename_prefix="loka-data-before-restore")
    root = LOKA_ROOT / "data"
    skipped = []
    for info in entries:
        target = (root / info.filename).resolve()
        try:
            target.relative_to(root.resolve())
        except ValueError:
            skipped.append(info.filename)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(zf.read(info.filename))
    return {
        "restored_files": len(entries) - len(skipped),
        "safety_backup": safety["filename"],
        "skipped": skipped,
    }
