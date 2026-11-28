#!/usr/bin/env python3
"""Workflow — runner ringan, Python stdlib saja.

Tidak ada UI web, tidak ada drag-drop node, tidak perlu
Node.js. Workflow ditulis sebagai JSON di workflows/, dijalankan sesuai
jadwal (cron) oleh daemon ini, atau sekali jalan dengan --run-once.

Node yang didukung (langkah dieksekusi berurutan):
  schedule  pemicu cron "menit jam tgl bln hari" (WIB, tanpa DST)
  rss       ambil feed RSS/Atom, masukkan ke daftar item
  merge     gabungkan item dari semua feed (append)
  dedupe_top buang duplikat, urutkan terbaru, ambil N teratas
  score     skor garapan + label risiko (aturan sama seperti workflow garapan)
  format    susun pesan digest (template "ai" atau "garapan")
  telegram  kirim pesan ke Telegram (butuh bot token + chat id di config.json)
  csv       simpan baris backlog ke file CSV (pengganti Google Sheets)
  file      simpan pesan digest ke file teks

Penggunaan:
  python3 workflow_runner.py --list
  python3 workflow_runner.py --run-once ai-riset-harian
  python3 workflow_runner.py --daemon

Di Termux: jalankan lewat ./workflow-start (sesi sendiri, bareng loka-muse
dan 9router-go). Matikan dengan Ctrl+C atau: pkill -f workflow_runner.py
"""
import argparse
import csv
import ipaddress
import json
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Di dalam Loka Muse: workflows + config tinggal di data/workflow/
# (bukan di samping file ini seperti runner standalone).
BASE = Path(__file__).resolve().parent.parent
WORKFLOW_DIR = BASE / "data" / "workflow"
WORKFLOWS_DIR = WORKFLOW_DIR / "workflows"
CONFIG_PATH = WORKFLOW_DIR / "config.json"
WIB = timezone(timedelta(hours=7))  # Asia/Jakarta, tanpa DST

RED_FLAGS = [
    "jasa kyc", "beli akun", "jual akun", "seed phrase", "private key",
    "deposit dulu", "bayar dulu", "kirim ktp ke",
]


def log(msg):
    print(f"[{datetime.now(WIB).strftime('%Y-%m-%d %H:%M:%S')}] {msg}", flush=True)


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def now_wib():
    return datetime.now(WIB)


# ---------------- cron ----------------

def _field_match(field, value, lo, hi, is_dow=False):
    """Cocokkan satu kolom cron. Dukung *, daftar koma, rentang a-b,
    dan step */n atau a-b/n. Tidak pernah raise (nilai sampah -> False).
    lo/hi = rentang valid kolom (menit 0-59, jam 0-23, tgl 1-31,
    bulan 1-12, hari 0-6). Untuk hari, 7 juga berarti Minggu."""
    field = str(field).strip()
    if field == "*":
        return True
    for part in field.split(","):
        part = part.strip()
        if not part:
            continue
        if part == "*":
            return True
        try:
            if "/" in part:
                base, step_s = part.split("/", 1)
                step = int(step_s)
                if step <= 0:
                    continue
                if base == "*":
                    start, end = lo, hi
                elif "-" in base:
                    a, b = base.split("-", 1)
                    start, end = int(a), int(b)
                else:
                    start = end = int(base)
                if start <= value <= end and (value - start) % step == 0:
                    return True
                if is_dow and end == 7 and value == 0 and (7 - start) % step == 0:
                    return True
            elif "-" in part:
                a, b = part.split("-", 1)
                a, b = int(a), int(b)
                if a <= value <= b:
                    return True
                if is_dow and b == 7 and value == 0:
                    return True
            else:
                if int(part) == value:
                    return True
                if is_dow and int(part) == 7 and value == 0:
                    return True
        except ValueError:
            continue
    return False


def valid_cron(expr):
    """True kalau expr cron 5 kolom dan tiap bagiannya bisa diparse."""
    try:
        parts = str(expr).split()
    except Exception:
        return False
    if len(parts) != 5:
        return False
    import re as _re
    atom = r"(\*|\d+|\d+-\d+)(/\d+)?"
    for p in parts:
        for x in p.split(","):
            x = x.strip()
            if not x or not _re.fullmatch(atom, x):
                return False
            if "/" in x and int(x.split("/", 1)[1]) <= 0:
                return False
    return True


def cron_matches(expr, dt):
    """expr: 'menit jam tgl bln hari-minggu' (0=Min, 6=Sab, 7=Min).
    Bukan string (angka/null/list dari JSON rusak) -> tidak pernah cocok,
    supaya satu workflow rusak tidak mematikan daemon/scheduler."""
    if not isinstance(expr, str):
        return False
    try:
        minute, hour, dom, month, dow = expr.split()
    except ValueError:
        return False
    # Python: Mon=0..Sun=6 ; cron: Sun=0..Sat=6
    cron_dow = (dt.weekday() + 1) % 7
    return (
        _field_match(minute, dt.minute, 0, 59)
        and _field_match(hour, dt.hour, 0, 23)
        and _field_match(dom, dt.day, 1, 31)
        and _field_match(month, dt.month, 1, 12)
        and _field_match(dow, cron_dow, 0, 6, is_dow=True)
    )


def next_runs(expr, count=3):
    """Perkiraan jadwal berikutnya (maks 8 hari ke depan)."""
    out = []
    probe = now_wib().replace(second=0, microsecond=0) + timedelta(minutes=1)
    for _ in range(8 * 24 * 60):
        if cron_matches(expr, probe):
            out.append(probe)
            if len(out) >= count:
                break
        probe += timedelta(minutes=1)
    return out


def prev_runs(expr, count=1):
    """Jadwal terakhir yang sudah lewat (maks 8 hari ke belakang).
    Dipakai kebijakan catch-up: kalau server sempat mati saat jadwal
    lewat, jalankan sekali saja selama masih dalam 60 menit."""
    out = []
    probe = now_wib().replace(second=0, microsecond=0) - timedelta(minutes=1)
    for _ in range(8 * 24 * 60):
        if cron_matches(expr, probe):
            out.append(probe)
            if len(out) >= count:
                break
        probe -= timedelta(minutes=1)
    return out


# ---------------- keamanan fetch ----------------

_DANGEROUS_NETS = [
    # loopback, RFC1918, link-local, unspecified, multicast — JANGAN pakai
    # ip.is_private (terlalu luas: ikut memblokir 198.18.0.0/15 yang dipakai
    # CDN TechCrunch dkk — sengaja tetap diizinkan, lihat komentar di bawah).
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("224.0.0.0/4"),
    # CGNAT (100.64/10) sering dipakai operator seluler untuk layanan dalam.
    ipaddress.ip_network("100.64.0.0/10"),
    # Dokumentasi / reserved — bukan alamat host publik.
    ipaddress.ip_network("192.0.0.0/24"),
    ipaddress.ip_network("192.0.2.0/24"),
    ipaddress.ip_network("198.51.100.0/24"),
    ipaddress.ip_network("203.0.113.0/24"),
    ipaddress.ip_network("240.0.0.0/4"),
    # IPv4-mapped IPv6 (::ffff:127.0.0.1) dan NAT64 (64:ff9b::/96)
    # membungkus alamat IPv4 — harus ikut diblokir.
    ipaddress.ip_network("::ffff:0:0/96"),
    ipaddress.ip_network("64:ff9b::/96"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("::/128"),
    ipaddress.ip_network("ff00::/8"),
]


def _ip_is_dangerous(ip):
    """True kalau IP mengarah ke jaringan dalam (loopback/RFC1918/dll).
    Alamat IPv6 yang membungkus IPv4 (mapped / 6to4 / Teredo) dibuka
    bungkusnya dulu — ::ffff:127.0.0.1 harus ketahuan sebagai 127.0.0.1."""
    if any(ip in net for net in _DANGEROUS_NETS):
        return True
    v4 = getattr(ip, "ipv4_mapped", None)
    if v4 is None:
        v4 = getattr(ip, "sixtofour", None)
    if v4 is None:
        v4 = getattr(ip, "teredo", None)
    if v4 is not None:
        return any(v4 in net for net in _DANGEROUS_NETS)
    return False


def _safe_fetch_url(url):
    """Tolak URL yang mengarah ke jaringan dalam (SSRF): skema bukan
    http/https, hostname localhost/*.local/*.internal, IP literal privat,
    atau hostname yang resolve ke IP privat. Dipakai juga buat tiap
    hop redirect, bukan cuma URL awal."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"skema URL tidak diizinkan: {parsed.scheme or '-'}")
    # Normalisasi: trailing dot ("localhost.", "127.0.0.1.") sama saja
    # dengan tanpa dot di DNS — kupas dulu sebelum semua pengecekan.
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host or host == "localhost" or host.endswith(
            (".localhost", ".local", ".internal", ".lan", ".home", ".corp")):
        raise ValueError(f"hostname tidak diizinkan: {host or '-'}")
    try:
        ip = ipaddress.ip_address(host)
        if _ip_is_dangerous(ip):
            raise ValueError(f"IP tidak diizinkan: {host}")
        return url
    except ValueError as e:
        if "tidak diizinkan" in str(e):
            raise
    try:
        infos = socket.getaddrinfo(host, None)
    except Exception:
        raise ValueError(f"tidak bisa resolve hostname: {host}")
    for _, _, _, _, sockaddr in infos:
        try:
            ip = ipaddress.ip_address(sockaddr[0])
        except ValueError:
            continue
        if _ip_is_dangerous(ip):
            raise ValueError(f"hostname resolve ke IP privat: {host} -> {ip}")
    return url


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    """Redirect handler yang memvalidasi tiap URL tujuan (anti-SSRF)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _safe_fetch_url(urllib.parse.urljoin(req.full_url, newurl))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


# ---------------- RSS ----------------

# Batas ukuran feed RSS (2 MB): feed tanpa batas bisa menghabiskan memori
# daemon; parser stdlib juga meng-expand entitas XML internal (Billion
# Laughs), jadi DTD dengan <!ENTITY ditolak mentah-mentah — feed RSS
# yang sah tidak memakai entitas kustom.
MAX_RSS_BYTES = 2_000_000


def fetch_rss(url, timeout=20):
    _safe_fetch_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": "workflow/1.0"})
    opener = urllib.request.build_opener(_SafeRedirect())
    with opener.open(req, timeout=timeout) as resp:
        try:
            clen = int(resp.headers.get("Content-Length") or 0)
        except ValueError:
            clen = 0
        if clen > MAX_RSS_BYTES:
            raise ValueError(f"feed RSS terlalu besar (Content-Length {clen} byte)")
        raw = resp.read(MAX_RSS_BYTES + 1)
        if len(raw) > MAX_RSS_BYTES:
            raise ValueError("feed RSS terlalu besar (melebihi 2 MB)")
    if b"<!ENTITY" in raw:
        raise ValueError("feed RSS memakai entitas XML (<!ENTITY) — ditolak")
    root = ET.fromstring(raw)
    items = []
    # RSS 2.0: channel/item ; Atom: entry — cocokkan nama lokal tag, karena
    # feed Atom (mis. Google Alerts, GitHub releases) memakai namespace
    # default sehingga iter("entry") tidak menemukan apa-apa.
    for el in root.iter():
        local = el.tag.rsplit("}", 1)[-1]
        if local == "item":
            items.append(_rss_item(el, "rss"))
        elif local == "entry":
            items.append(_rss_item(el, "atom"))
    return [i for i in items if i.get("title") or i.get("link")]


def _text(el, tag):
    """Cari anak berdasarkan nama lokal tag (tahan namespace dc:, content:)."""
    for child in el:
        local = child.tag.rsplit("}", 1)[-1].rsplit(":", 1)[-1]
        if local == tag:
            return (child.text or "").strip()
    return ""


def _rss_item(el, kind):
    if kind == "rss":
        title = _text(el, "title")
        link = _text(el, "link")
        pub = _text(el, "pubDate") or _text(el, "isoDate")
        source = _text(el, "creator") or _text(el, "author")
        snippet = _text(el, "description") or _text(el, "content:encoded")
    else:
        title = _text(el, "title")
        link = ""
        for child in el:
            if child.tag.rsplit("}", 1)[-1] == "link" and child.get("rel") in (None, "alternate"):
                link = child.get("href", "")
                break
        # Google Alerts membungkus link asli dalam redirect google.com/url
        # — buka bungkusnya supaya digest menampilkan URL artikel aslinya.
        if "google.com/url" in link:
            q = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
            if q.get("url"):
                link = q["url"][0]
        pub = _text(el, "published") or _text(el, "updated")
        source = _text(el, "author")
        snippet = _text(el, "summary") or _text(el, "content")
    return {
        "title": title,
        "link": link,
        "pubDate": pub,
        "source": source,
        "snippet": snippet[:300],
    }


def parse_pubdate(s):
    """Kembalikan datetime (WIB) atau None."""
    if not s:
        return None
    s = s.strip()
    for fmt in ("%a, %d %b %Y %H:%M:%S %z", "%a, %d %b %Y %H:%M:%S GMT",
                "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S.%f%z",
                "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S.%fZ",
                "%Y-%m-%d %H:%M:%S"):
        try:
            dt = datetime.strptime(s, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(WIB)
        except ValueError:
            continue
    return None


# ---------------- node ----------------

def step_rss(ctx, step):
    url = step.get("url", "")
    if not url or url.startswith("ISI_"):
        log(f"  rss dilewati (URL belum diisi): {step.get('name', url)}")
        return
    try:
        items = fetch_rss(url)
        log(f"  rss {url} -> {len(items)} item")
        ctx["items"].extend(items)
        # Bukti tercatat (pola ARTEX): feed apa, kapan, berapa item,
        # judul 3 item pertama — supaya digest bisa dilacak sumbernya.
        try:
            import evidence
            evidence.record("rss", url, "",
                            "\n".join(i.get("title", "") for i in items[:3]),
                            "", {"items": len(items)})
        except Exception:
            pass
    except Exception as e:
        log(f"  rss GAGAL {url}: {e} (lanjut dengan feed lain)")


def step_dedupe_top(ctx, step):
    seen = set()
    out = []
    for item in ctx["items"]:
        link = item.get("link") or item.get("title", "")
        if not link or link in seen:
            continue
        seen.add(link)
        item["_pub"] = parse_pubdate(item.get("pubDate", ""))
        out.append(item)
    out.sort(key=lambda i: i["_pub"] or datetime.min.replace(tzinfo=WIB), reverse=True)
    ctx["items"] = out[: int(step.get("limit", 5))]
    log(f"  dedupe+top -> {len(ctx['items'])} item")


def step_score(ctx, step):
    seen = set()
    out = []
    for item in ctx["items"]:
        link = item.get("link") or item.get("title", "")
        if not link or link in seen:
            continue
        seen.add(link)
        text = f"{item.get('title', '')} {item.get('snippet', '')}".lower()
        skor = 0
        if "airdrop" in text:
            skor += 3
        if "testnet" in text:
            skor += 3
        if "kyc" in text:
            skor += 2
        if "promo" in text:
            skor += 2
        if "survey" in text or "survei" in text:
            skor += 2
        if "berbayar" in text or "gratis" in text or "claim" in text:
            skor += 1
        risiko = "CEK LINK RESMI"
        if any(f in text for f in RED_FLAGS):
            risiko = "WASPADA — ada red flag, jangan bayar / kirim data"
        elif "kyc" in text:
            risiko = "CEK DULU — KYC, jangan kirim KTP ke orang asing"
        item["skor"] = skor
        item["risiko"] = risiko
        item["status"] = "baru"
        item["_pub"] = parse_pubdate(item.get("pubDate", ""))
        out.append(item)
    out.sort(key=lambda i: (i["skor"], i["_pub"] or datetime.min.replace(tzinfo=WIB)), reverse=True)
    ctx["items"] = out[: int(step.get("limit", 8))]
    log(f"  score -> {len(ctx['items'])} item")


HARI_ID = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
BULAN_ID = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli",
            "Agustus", "September", "Oktober", "November", "Desember"]


def tanggal_id(dt):
    return f"{HARI_ID[dt.weekday()]}, {dt.day} {BULAN_ID[dt.month - 1]} {dt.year}"


def format_ai(items, today):
    if not items:
        return f"📰 Riset AI Harian — {today}\n\nTidak ada item baru dari RSS hari ini."
    lines = "\n\n".join(f"{i + 1}. {it['title']}\n{it['link']}" for i, it in enumerate(items))
    return (f"📰 Riset AI Harian — {today}\n\n{lines}\n\n"
            f"Balas nomor 1-{len(items)} buat dipilih jadi topik video hari ini. "
            "Posting tetap nunggu persetujuan paduka.")


def format_garapan(items, today):
    if not items:
        return f"💰 Garapan — {today}\n\nTidak ada item baru dari Google Alerts hari ini."
    lines = "\n\n".join(
        f"{i + 1}. [skor {it.get('skor', 0)}] {it['title']}\n{it['link']}\nRisiko: {it.get('risiko', '')}"
        for i, it in enumerate(items)
    )
    return (f"💰 Garapan Harian — {today}\n\n{lines}\n\n"
            "⚠️ DYOR: cek deadline + link resmi. Jangan kirim seed phrase / "
            "KTP ke orang asing, jangan bayar jasa KYC.")


def step_format(ctx, step):
    today = tanggal_id(now_wib())
    template = step.get("template", "ai")
    ctx["message"] = format_garapan(ctx["items"], today) if template == "garapan" else format_ai(ctx["items"], today)
    log(f"  format ({template}) -> {len(ctx['message'])} karakter")


def step_telegram(ctx, step, config):
    tg = config.get("telegram", {})
    token = tg.get("bot_token", "")
    chat_id = step.get("chat_id") or tg.get("chat_id", "")
    if not token or token.startswith("ISI_") or not chat_id or str(chat_id).startswith("ISI_"):
        log("  telegram dilewati (bot token / chat id belum diisi di config.json)")
        ctx["telegram_sent"] = False
        return
    # chat_id hanya boleh ID numerik (bisa negatif untuk grup) atau
    # @username channel — penulis workflow tidak boleh mengarahkan
    # digest ke sembarang tujuan lewat nilai aneh.
    import re as _re
    if not _re.fullmatch(r"-?\d+|@[A-Za-z0-9_]{5,}", str(chat_id)):
        log(f"  telegram dilewati (chat_id tidak valid: {str(chat_id)[:40]})")
        ctx["telegram_sent"] = False
        return
    payload = json.dumps({"chat_id": chat_id, "text": ctx.get("message", "")}).encode()
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=payload, headers={"Content-Type": "application/json"}, method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode())
        ok = bool(data.get("ok"))
        log(f"  telegram -> {'terkirim' if ok else 'gagal: ' + str(data)[:200]}")
        ctx["telegram_sent"] = ok
    except Exception as e:
        log(f"  telegram GAGAL: {e}")
        ctx["telegram_sent"] = False


def _safe_data_path(data_dir, name):
    """Nama file dari workflow JSON harus basename aman di dalam data_dir:
    tolak path absolut, pemisah folder, dan '..' — supaya step file/csv
    tidak bisa menulis ke luar folder data."""
    name = str(name or "").strip()
    if not name or name != Path(name).name or ".." in name:
        raise ValueError(f"nama file tidak aman: {name}")
    target = (data_dir / name).resolve()
    try:
        target.relative_to(data_dir.resolve())
    except ValueError:
        raise ValueError(f"nama file di luar folder data: {name}")
    return target


def _csv_cell(v):
    """Netralisasi formula spreadsheet: nilai yang diawali = + - @ (atau
    tab/CR) diberi awalan ' supaya Excel/Sheets tidak mengeksekusinya."""
    s = "" if v is None else str(v)
    if s[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


def step_csv(ctx, step, data_dir):
    path = _safe_data_path(data_dir, step.get("file", "backlog.csv"))
    columns = step.get("columns", ["tanggal", "judul", "link", "sumber"])
    today = now_wib().strftime("%Y-%m-%d")
    is_new = not path.exists() or path.stat().st_size == 0
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns)
        if is_new:
            w.writeheader()
        for it in ctx["items"]:
            row = {"tanggal": today, "judul": it.get("title", ""), "link": it.get("link", ""),
                   "sumber": it.get("source", "")}
            if "skor" in columns:
                row["skor"] = it.get("skor", "")
            if "risiko" in columns:
                row["risiko"] = it.get("risiko", "")
            if "status" in columns:
                row["status"] = it.get("status", "")
            w.writerow({c: _csv_cell(row.get(c, "")) for c in columns})
    log(f"  csv -> {len(ctx['items'])} baris ke {path.name}")


def step_file(ctx, step, data_dir):
    name = step.get("file", "digest.txt")
    safe = _safe_data_path(data_dir, name)
    path = data_dir / now_wib().strftime("%Y-%m-%d") / safe.name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(ctx.get("message", ""), encoding="utf-8")
    (data_dir / f"latest-{safe.name}").write_text(ctx.get("message", ""), encoding="utf-8")
    log(f"  file -> {path}")


# ---------------- workflow ----------------

def load_workflows():
    out = {}
    for path in sorted(WORKFLOWS_DIR.glob("*.json")):
        try:
            wf = load_json(path)
            wid = wf.get("id", path.stem)
            if wid in out:
                log(f"peringatan: id workflow '{wid}' bentrok — {path.name} menimpa {out[wid][0].name}")
            out[wid] = (path, wf)
        except Exception as e:
            log(f"workflow rusak, dilewati: {path.name}: {e}")
    return out


def run_workflow(wf, config, data_dir):
    log(f"▶ menjalankan workflow: {wf.get('name', '?')}")
    ctx = {"items": [], "message": ""}
    for step in wf.get("steps", []):
        kind = step.get("type")
        try:
            if kind == "schedule":
                continue
            elif kind == "rss":
                step_rss(ctx, step)
            elif kind == "merge":
                log(f"  merge -> {len(ctx['items'])} item terkumpul")
            elif kind == "dedupe_top":
                step_dedupe_top(ctx, step)
            elif kind == "score":
                step_score(ctx, step)
            elif kind == "format":
                step_format(ctx, step)
            elif kind == "telegram":
                step_telegram(ctx, step, config)
            elif kind == "csv":
                step_csv(ctx, step, data_dir)
            elif kind == "file":
                step_file(ctx, step, data_dir)
            else:
                log(f"  node tidak dikenal, dilewati: {kind}")
        except Exception as e:
            log(f"  node {kind} ERROR: {e} (lanjut)")
    log(f"✔ selesai: {len(ctx['items'])} item, telegram={'ya' if ctx.get('telegram_sent') else 'tidak'}")
    return ctx


def main():
    parser = argparse.ArgumentParser(description="Workflow — runner ringan")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--run-once", metavar="WORKFLOW_ID")
    parser.add_argument("--daemon", action="store_true")
    args = parser.parse_args()

    config = load_json(CONFIG_PATH) if CONFIG_PATH.exists() else {}
    data_dir = WORKFLOW_DIR / config.get("data_dir", "data")
    data_dir.mkdir(parents=True, exist_ok=True)
    workflows = load_workflows()
    if not workflows:
        log("tidak ada workflow di workflows/")
        sys.exit(1)

    if args.list:
        for wid, (_, wf) in workflows.items():
            crons = [s.get("cron") for s in wf.get("steps", []) if s.get("type") == "schedule"]
            print(f"\n{wid} — {wf.get('name', '')}")
            for cron in crons:
                nxt = next_runs(cron)
                print(f"  cron {cron} -> berikutnya: " + (", ".join(d.strftime("%a %d %b %H:%M") for d in nxt) or "-"))
        return

    if args.run_once:
        if args.run_once not in workflows:
            log(f"workflow tidak dikenal: {args.run_once} (pilihan: {', '.join(workflows)})")
            sys.exit(1)
        run_workflow(workflows[args.run_once][1], config, data_dir)
        return

    if args.daemon:
        state_path = data_dir / "state.json"
        state = load_json(state_path) if state_path.exists() else {}
        log(f"workflow daemon jalan ({len(workflows)} workflow). Ctrl+C untuk berhenti.")
        for wid, (_, wf) in workflows.items():
            for s in wf.get("steps", []):
                if s.get("type") == "schedule":
                    try:
                        nxt = next_runs(s["cron"], 1)
                    except Exception as e:
                        log(f"  {wid}: cron rusak ({s.get('cron')!r}): {e}")
                        continue
                    log(f"  {wid}: cron {s['cron']} -> {nxt[0].strftime('%a %d %b %H:%M') if nxt else '-'}")
        try:
            while True:
                now = now_wib()
                stamp = now.strftime("%Y-%m-%d %H:%M")
                for wid, (_, wf) in workflows.items():
                    for s in wf.get("steps", []):
                        if s.get("type") != "schedule":
                            continue
                        key = f"{wid}|{s.get('cron')}"
                        try:
                            due_now = cron_matches(s["cron"], now)
                            prev = prev_runs(s["cron"], 1) if not due_now else []
                        except Exception as e:
                            log(f"  {wid}: jadwal rusak ({s.get('cron')!r}): {e}")
                            continue
                        if due_now and state.get(key) != stamp:
                            state[key] = stamp
                            state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
                            try:
                                run_workflow(wf, config, data_dir)
                            except Exception as e:
                                log(f"  {wid}: gagal jalan: {e}")
                        else:
                            # Catch-up: jadwal terakhir terlewat (daemon sempat
                            # mati) dan masih dalam 60 menit -> jalankan SEKALI
                            # saja. Lebih dari 60 menit = hangus, bukan burst.
                            if prev:
                                due = prev[0]
                                due_stamp = due.strftime("%Y-%m-%d %H:%M")
                                if state.get(key) != due_stamp and (now - due).total_seconds() <= 3600:
                                    state[key] = due_stamp
                                    state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
                                    try:
                                        run_workflow(wf, config, data_dir)
                                    except Exception as e:
                                        log(f"  {wid}: gagal jalan: {e}")
                time.sleep(20)
        except KeyboardInterrupt:
            log("daemon berhenti.")
        return

    parser.print_help()


if __name__ == "__main__":
    main()
