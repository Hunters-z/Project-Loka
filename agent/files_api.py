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


_BLOCKED_NAMES = {".env", ".npmrc", ".netrc", ".git-credentials",
                  "credentials.json", "id_rsa", "id_dsa", "id_ecdsa",
                  "id_ed25519", "id_ecdsa_sk", "id_ed25519_sk"}
_BLOCKED_DIRS = {".ssh", ".aws", ".gnupg", ".kube", ".docker"}


def _is_blocked(target):
    # Suffix tidak cukup: Path(".env").suffix == "" (dianggap nama file,
    # bukan ekstensi), jadi .env lolos cek suffix. Cek nama juga —
    # termasuk kunci SSH tanpa ekstensi (id_rsa), .npmrc/.netrc yang
    # memuat token, dan folder kredensial (.ssh/.aws/dll).
    name = target.name.lower()
    if name in _BLOCKED_NAMES or name.startswith(".env."):
        return True
    if name.startswith("service-account") and name.endswith(".json"):
        return True
    if any(part.lower() in _BLOCKED_DIRS for part in target.parts):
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
            if f.is_symlink() or _is_blocked(f) or _is_loka_secret(f):
                continue
            try:
                size = f.stat().st_size
            except OSError:
                continue
            files.append({"path": str(f.relative_to(root)), "size": size})
            if len(files) >= MAX_LIST_ENTRIES:
                break
        if len(files) >= MAX_LIST_ENTRIES or len(dirs) >= MAX_LIST_ENTRIES:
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
    if target.is_dir():
        raise ValueError("path adalah folder, bukan file")
    data = (content if isinstance(content, str) else str(content or "")).encode("utf-8")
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

# Kunci rahasia di file JSON — nilainya TIDAK PERNAH masuk arsip Backup
# Data (dikosongkan/redacted). Daftar ini generik: berlaku untuk semua
# file .json di data/ (providers.json, workflow/config.json, dan file
# baru di masa depan), bukan hanya path yang dikenal hari ini.
SECRET_JSON_KEYS = frozenset({
    "api_key", "apikey", "api-key", "token", "bot_token",
    "access_token", "refresh_token", "secret", "client_secret",
    "password", "passwd", "chat_id", "chatid", "authorization",
})


def _is_secret_key(key):
    norm = str(key).lower().replace("-", "").replace("_", "")
    return norm in {k.replace("-", "").replace("_", "")
                    for k in SECRET_JSON_KEYS} or any(
        w in norm for w in ("apikey", "token", "secret", "password",
                            "passwd", "credential", "privatekey",
                            "authorization", "authkey", "accesstoken"))


def _redact_json_value(obj, redacted_paths, path=""):
    """Salinan obj dengan nilai rahasia dikosongkan (""), tanpa mengubah
    aslinya. redacted_paths diisi path field yang dihapus
    (mis. "telegram.bot_token", "[0].api_key"). Hanya nilai string
    tak-kosong yang dihapus — angka (mis. jumlah pemakaian token)
    bukan rahasia dan dibiarkan; chat_id berupa angka juga dihapus
    karena itu identitas, bukan hitungan."""
    if isinstance(obj, dict):
        out = {}
        for key, value in obj.items():
            child = f"{path}.{key}" if path else str(key)
            is_secret = _is_secret_key(key)
            if is_secret and value not in ("", None, [], {}):
                redacted_paths.append(child)
                out[key] = ""
            elif is_secret and key.lower() in {"chat_id", "chatid"} and isinstance(value, int):
                redacted_paths.append(child)
                out[key] = ""
            else:
                out[key] = _redact_json_value(value, redacted_paths, child)
        return out
    if isinstance(obj, list):
        return [_redact_json_value(v, redacted_paths, f"{path}[{i}]")
                for i, v in enumerate(obj)]
    return obj


def _walk_backup(root, exclude_dir_names=frozenset(), include_loka_data=False):
    """Hasilkan (path_absolut, path_relatif) untuk arsip backup.
    Aturan sama seperti list_files: lewati .git/node_modules/dll, dot-dir,
    dotfile kecuali .gitignore, *.bak, dan kredensial (.env/.pem/.key).
    include_loka_data=True HANYA untuk Backup Data: file data/ Loka ikut
    diarsip (dipakai bersama redact_secrets di _write_backup_zip).
    Backup project SELALU False — rahasia server tidak boleh bocor
    lewat arsip project."""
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
            # Symlink tidak ikut: targetnya bisa di luar folder project
            # (mis. link.txt -> ~/.ssh/id_rsa) dan zipfile mengikuti
            # symlink saat menulis arsip.
            if f.is_symlink() or _is_blocked(f):
                continue
            if not include_loka_data and _is_loka_secret(f):
                continue
            try:
                size = f.stat().st_size
            except OSError:
                continue
            yield f, f.relative_to(root), size


def _write_backup_zip(out, root, exclude_dir_names=frozenset(), redact_secrets=False):
    """Tulis zip dari _walk_backup; kembalikan (jumlah file, peta redaksi
    {rel: [path-field]}). Lempar ValueError kalau kosong / terlalu
    banyak / terlalu besar / ada JSON rusak (saat redact_secrets).
    Bila redact_secrets, file .json dibaca dan nilai rahasianya
    dikosongkan, lalu entri backup-manifest.json ditulis paling awal
    sebagai catatan apa yang dihapus. Entri backup-manifest.json lama
    di dalam folder tidak ikut (supaya tidak ganda di dalam zip)."""
    import datetime
    import json
    import zipfile

    entries = list(_walk_backup(root, exclude_dir_names,
                                include_loka_data=redact_secrets))
    if redact_secrets:
        entries = [e for e in entries if str(e[1]) != "backup-manifest.json"]
    if len(entries) > MAX_BACKUP_FILES:
        raise ValueError(f"terlalu banyak file untuk dibackup (maks {MAX_BACKUP_FILES})")
    total = sum(size for _f, _rel, size in entries)
    if total > MAX_BACKUP_BYTES:
        raise ValueError(f"terlalu besar untuk dibackup (melebihi {MAX_BACKUP_BYTES // 1_000_000} MB)")
    if not entries:
        raise ValueError("tidak ada file yang bisa dibackup")

    redacted = {}
    redacted_bytes = {}
    if redact_secrets:
        for f, rel, _size in entries:
            if f.suffix.lower() != ".json":
                continue
            try:
                data = json.loads(f.read_bytes().decode("utf-8"))
            except Exception:
                raise ValueError(f"file JSON rusak, backup dibatalkan: {rel}")
            paths = []
            clean = _redact_json_value(data, paths)
            if paths:
                redacted[str(rel)] = paths
                redacted_bytes[str(rel)] = json.dumps(
                    clean, indent=2, ensure_ascii=False).encode("utf-8")

    count = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        if redact_secrets:
            manifest = {
                "kind": "loka-data",
                "version": 1,
                "created": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "redacted": redacted,
                "note": ("API key provider, token dan chat ID Telegram DIHAPUS "
                         "dari arsip ini — isi ulang di Pengaturan setelah restore."),
            }
            z.writestr("backup-manifest.json",
                       json.dumps(manifest, indent=2, ensure_ascii=False))
        for f, rel, _size in entries:
            rel_s = str(rel)
            if rel_s in redacted_bytes:
                z.writestr(rel_s, redacted_bytes[rel_s])
            else:
                z.write(f, rel_s)
            count += 1
    return count, redacted


def _safe_filename_prefix(prefix, fallback="backup"):
    import re
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", str(prefix or "")).strip("-")
    return slug or fallback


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
    filename = (f"{_safe_filename_prefix(filename_prefix)}-{stamp}-{token}.zip"
                if filename_prefix else f"{slug}-{stamp}-{token}.zip")
    out = out_dir / filename
    count, _redacted = _write_backup_zip(out, root)
    return {"filename": filename, "size_bytes": out.stat().st_size, "files": count, "url": f"/backups/{filename}"}


def _validate_zip_entries(zf):
    """Batas zip-bomb: jumlah entri + total ukuran TIDAK terkompresi
    dicek dari header sebelum file apa pun dibaca/ditulis. Body zip
    50 MB bisa mengembang jadi GB tanpa cek ini."""
    infos = [i for i in zf.infolist() if not i.is_dir()]
    if len(infos) > MAX_BACKUP_FILES:
        raise ValueError(f"terlalu banyak file di dalam zip (maks {MAX_BACKUP_FILES})")
    total = sum(max(0, i.file_size) for i in infos)
    if total > MAX_BACKUP_BYTES:
        raise ValueError(
            f"isi zip terlalu besar setelah dibuka (maks {MAX_BACKUP_BYTES // 1_000_000} MB)")
    names = [i.filename for i in infos]
    if len(set(names)) != len(names):
        raise ValueError("zip berisi nama file ganda")
    return infos


def _read_zip_entry(zf, info, budget):
    """Baca satu entri dengan batas keras (header file_size bisa
    berbohong). budget = sisa byte yang boleh dibaca."""
    chunks, got = [], 0
    with zf.open(info) as fh:
        while True:
            chunk = fh.read(min(1024 * 1024, budget - got + 1))
            if not chunk:
                break
            got += len(chunk)
            if got > budget:
                raise ValueError("isi zip melebihi batas ukuran setelah dibuka")
            chunks.append(chunk)
    return b"".join(chunks)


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
    _validate_zip_entries(zf)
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
        target.write_bytes(_read_zip_entry(zf, info, MAX_BACKUP_BYTES))
    return {
        "restored_files": len(entries) - len(skipped),
        "safety_backup": safety["filename"],
        "skipped": skipped,
    }


def create_data_backup(filename_prefix="loka-data"):
    """Arsipkan seluruh folder data/ Loka (sesi chat, plugin, provider,
    project, workflow, memori, pemakaian, bukti, skill, media) jadi satu
    .zip di data/backups/ (nama: <prefix>-<YYYYMMDD-HHMMSS>-<token-acak>.zip).
    Folder backups/ sendiri TIDAK ikut (supaya zip tidak mengarsip
    dirinya sendiri). RAHASIA DIHAPUS: nilai API key provider
    (providers.json), token + chat ID Telegram (workflow/config.json),
    dan field rahasia lain di file .json TIDAK masuk arsip — diganti
    string kosong dan dicatat di backup-manifest.json di dalam zip.
    Setelah restore, isi ulang API key + token/chat Telegram di
    Pengaturan. Isi chat/history ikut apa adanya: kalau pernah ada
    rahasia ditempel di dalam chat, teks itu ada di arsip — jangan
    bagikan file backup ke siapa pun. Kembalikan {filename,
    size_bytes, files, url, warning, redacted}."""
    import datetime

    root = LOKA_ROOT / "data"
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    # Token acak di nama file (alasan sama seperti backup project).
    token = secrets.token_hex(6)
    out_dir = root / "backups"
    out_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{_safe_filename_prefix(filename_prefix, 'loka-data')}-{stamp}-{token}.zip"
    out = out_dir / filename
    count, redacted = _write_backup_zip(out, root, exclude_dir_names={"backups"},
                                        redact_secrets=True)
    return {
        "filename": filename,
        "size_bytes": out.stat().st_size,
        "files": count,
        "url": f"/backups/{filename}",
        "warning": ("API key provider + token/chat Telegram dihapus dari arsip "
                    "(redacted) — isi ulang di Pengaturan setelah restore."),
        "redacted": redacted,
    }


def restore_data_backup(zip_bytes):
    """Pulihkan folder data/ dari file .zip hasil Backup Data.
    Langkah pengaman (berurutan, semua dicek SEBELUM ada file yang
    ditulis): (1) ukuran maks 50 MB; (2) zip valid; (3) tiap entri
    harus path relatif di dalam data/ (tolak absolut, '..', symlink);
    (4) zip harus berisi penanda backup Loka — backup-manifest.json
    dengan kind "loka-data", atau (backup lama) messages.json DAN
    providers.json — dan semua entri .json harus bisa diparse;
    (5) backup pengaman data saat ini dibuat dulu
    (loka-data-before-restore-<stamp>.zip di data/backups/) — kecuali
    data/ masih kosong, maka tidak ada safety backup (safety_backup
    = None) dan restore tetap jalan.
    File data yang tidak ada di dalam zip dibiarkan (tidak dihapus).
    Entri backups/ dan *.bak di dalam zip dilewati. CATATAN: arsip
    Backup Data TIDAK berisi API key/token/chat ID asli (diredaksi
    saat backup) — setelah restore, provider punya api_key kosong
    dan Telegram belum terisi; isi ulang di Pengaturan. Kembalikan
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
    _validate_zip_entries(zf)
    names = zf.namelist()
    if "backup-manifest.json" in names:
        try:
            manifest = json.loads(zf.read("backup-manifest.json").decode("utf-8"))
        except Exception:
            raise ValueError("backup-manifest.json rusak di dalam zip")
        if manifest.get("kind") != "loka-data":
            raise ValueError("zip ini bukan backup data Loka (manifest tidak cocok)")
    elif "messages.json" not in names or "providers.json" not in names:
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
    # Backup pengaman data saat ini. Kalau data/ masih kosong (mis.
    # install baru / pindah HP pertama kali), tidak ada yang bisa
    # dibackup — restore tetap jalan, safety_backup = None.
    try:
        safety = create_data_backup(filename_prefix="loka-data-before-restore")
        safety_name = safety["filename"]
    except ValueError as e:
        if "tidak ada file yang bisa dibackup" not in str(e):
            raise
        safety_name = None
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
        target.write_bytes(_read_zip_entry(zf, info, MAX_BACKUP_BYTES))
    return {
        "restored_files": len(entries) - len(skipped),
        "safety_backup": safety_name,
        "skipped": skipped,
    }
