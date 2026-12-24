# Web Fetch — ambil isi halaman web jadi teks, tanpa browser.
#
# Plugin paling ringan di Loka: stdlib saja (urllib + html.parser).
# Tidak menjalankan JavaScript, tidak bisa login, tidak bisa klik/ketik.
# Cocok buat baca artikel, dokumentasi, dan halaman statis — kalau
# halamannya butuh JavaScript atau interaksi, pakai plugin Browser.
# Keamanan: URL divalidasi dengan SSRF guard yang sama dengan RSS
# (workflow_runner._safe_fetch_url) — termasuk tiap hop redirect.
import html as _html
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

try:
    from workflow_runner import _safe_fetch_url, _SafeRedirect
except Exception:  # dipakai mandiri (di luar server loka)
    import ipaddress

    _DANGEROUS_NETS = [
        ipaddress.ip_network("127.0.0.0/8"),
        ipaddress.ip_network("10.0.0.0/8"),
        ipaddress.ip_network("172.16.0.0/12"),
        ipaddress.ip_network("192.168.0.0/16"),
        ipaddress.ip_network("169.254.0.0/16"),
        ipaddress.ip_network("0.0.0.0/8"),
        ipaddress.ip_network("224.0.0.0/4"),
        ipaddress.ip_network("::1/128"),
        ipaddress.ip_network("fc00::/7"),
        ipaddress.ip_network("fe80::/10"),
        ipaddress.ip_network("::/128"),
        ipaddress.ip_network("ff00::/8"),
    ]

    def _safe_fetch_url(url):
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https"):
            raise ValueError(f"skema URL tidak diizinkan: {parsed.scheme or '-'}")
        host = (parsed.hostname or "").lower()
        if not host or host == "localhost" or host.endswith(
                (".localhost", ".local", ".internal", ".lan", ".home", ".corp")):
            raise ValueError(f"hostname tidak diizinkan: {host or '-'}")
        try:
            ip = ipaddress.ip_address(host)
            if any(ip in net for net in _DANGEROUS_NETS):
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
            if any(ip in net for net in _DANGEROUS_NETS):
                raise ValueError(f"hostname resolve ke IP privat: {host} -> {ip}")
        return url

    class _SafeRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            _safe_fetch_url(urllib.parse.urljoin(req.full_url, newurl))
            return super().redirect_request(req, fp, code, msg, headers, newurl)

MAX_BYTES = 500_000      # tolak halaman lebih besar dari ini
MAX_TEXT = 6_000         # teks yang dikirim balik ke model per URL
TIMEOUT = 15
ALLOWED_TYPES = ("text/html", "text/plain", "application/json",
                 "application/xml", "text/xml", "application/rss+xml",
                 "application/atom+xml")

# ---------------- Egress governor (pola ARTEX) ----------------
# Sopan ke host yang diambil: jeda minimum antar request ke host yang
# sama, backoff kalau kena 429/503, dan cache GET singkat. State
# backoff disimpan di file supaya bertahan kalau server restart;
# cache cuma di memori proses.
import json as _json
import time as _time
from pathlib import Path as _Path

_GOV_FILE = _Path(__file__).parent.parent / "data" / "webfetch_governor.json"
_MIN_INTERVAL = 1.0     # detik antar request ke host yang sama
_CACHE_TTL = 60         # detik cache GET sukses
_CACHE_MAX = 50
_gov = {}               # host -> {"last": float, "backoff_until": float, "fails": int}
_cache = {}             # url -> (waktu_epoch, step)


def _gov_load():
    global _gov
    try:
        _gov = _json.loads(_GOV_FILE.read_text(encoding="utf-8"))
        if not isinstance(_gov, dict):
            _gov = {}
    except Exception:
        _gov = {}


def _gov_save():
    try:
        _GOV_FILE.parent.mkdir(parents=True, exist_ok=True)
        _GOV_FILE.write_text(_json.dumps(_gov), encoding="utf-8")
    except Exception:
        pass


def _gov_num(v):
    try:
        n = float(v or 0)
    except Exception:
        return 0.0
    return n if n == n and abs(n) != float("inf") else 0.0


def _gov_check(host):
    """(boleh_jalan, pesan). False kalau host masih dalam masa backoff;
    kalau boleh, tunggu jeda minimum sejak request terakhir ke host itu.
    Nilai rusak di file governor tidak boleh melempar exception."""
    now = _time.time()
    st = _gov.get(host) if isinstance(_gov.get(host), dict) else {}
    until = _gov_num(st.get("backoff_until"))
    if now < until:
        return False, ("host %s sedang backoff sampai %s (kena 429/503 "
                       "sebelumnya)" % (host, _time.strftime(
                           "%H:%M", _time.localtime(until))))
    last = _gov_num(st.get("last"))
    wait = _MIN_INTERVAL - (now - last)
    if wait > 0:
        _time.sleep(wait)
    return True, None


def _gov_note(host, status):
    """Catat hasil request; kembalikan detik backoff yang dipasang
    (0 kalau tidak ada). 429/503: backoff 60 dtk, ganda tiap gagal,
    maks 300 dtk. Sukses: reset backoff."""
    now = _time.time()
    st = _gov.get(host) if isinstance(_gov.get(host), dict) else {}
    st = {"last": _gov_num(st.get("last")),
          "backoff_until": _gov_num(st.get("backoff_until")),
          "fails": int(_gov_num(st.get("fails")))}
    st["last"] = now
    backoff = 0
    if status in (429, 503):
        fails = int(_gov_num(st.get("fails"))) + 1
        st["fails"] = fails
        backoff = min(60 * (2 ** (fails - 1)), 300)
        st["backoff_until"] = now + backoff
    else:
        st["fails"] = 0
        st["backoff_until"] = 0
    _gov[host] = st
    if len(_gov) > 500:  # governor tidak tumbuh tanpa batas
        for _k in sorted(_gov, key=lambda k: _gov_num(
                (_gov.get(k) or {}).get("last") if isinstance(_gov.get(k), dict) else 0))[:len(_gov) - 500]:
            _gov.pop(_k, None)
    _gov_save()
    return backoff


_gov_load()


class _TextExtractor(HTMLParser):
    """HTML -> teks biasa. Abaikan script/style, simpan judul."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._skip = 0
        self._title = ""
        self._in_title = False
        self._parts = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "svg"):
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag in ("p", "div", "h1", "h2", "h3", "h4", "li", "tr", "br"):
            self._parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg"):
            self._skip = max(0, self._skip - 1)
        elif tag == "title":
            self._in_title = False
        elif tag in ("p", "div", "h1", "h2", "h3", "h4", "li"):
            self._parts.append("\n")

    def handle_data(self, data):
        if self._skip:
            return
        if self._in_title:
            self._title += data
            return
        self._parts.append(data)

    def text(self):
        raw = "".join(self._parts)
        raw = re.sub(r"[ \t\r]+", " ", raw)
        raw = re.sub(r"\n\s*\n+", "\n", raw)
        return _html.unescape(raw).strip()


def parse_fetch_block(reply):
    """Daftar URL dari blok ```fetch di balasan model (maks 5)."""
    out = []
    for m in re.finditer(r"```fetch\s*\n([\s\S]*?)```", reply or ""):
        for line in m.group(1).split("\n"):
            line = line.strip().strip("`")
            if not line or " " in line or len(line) > 500:
                continue
            if line not in out:
                out.append(line)
    return out[:5]


def fetch_url(url):
    """Ambil satu URL -> step dict {url, ok, title, text/result}."""
    step = {"url": url, "ok": False, "title": "", "text": "", "result": ""}
    try:
        _safe_fetch_url(url)
    except Exception as e:
        step["result"] = str(e)
        return step
    # Cache GET singkat (60 dtk): baca ulang halaman yang sama tidak
    # perlu kena jaringan lagi.
    _cached = _cache.get(url)
    if _cached and _time.time() - _cached[0] < _CACHE_TTL:
        _hit = dict(_cached[1])
        _hit["result"] = "OK (dari cache 60 dtk)"
        return _hit
    _host = (urllib.parse.urlparse(url).hostname or "").lower()
    _ok, _msg = _gov_check(_host)
    if not _ok:
        step["result"] = _msg
        return step
    try:
        opener = urllib.request.build_opener(_SafeRedirect)
        req = urllib.request.Request(url, headers={
            "User-Agent": "LokaMuse-WebFetch/1.0",
            "Accept": "text/html,application/json,text/plain,*/*;q=0.5",
        })
        with opener.open(req, timeout=TIMEOUT) as resp:
            ctype = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype and not ctype.startswith(ALLOWED_TYPES):
                step["result"] = f"tipe konten tidak didukung: {ctype}"
                _gov_note(_host, 200)
                return step
            raw = resp.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                step["result"] = "halaman terlalu besar (>500 KB)"
                _gov_note(_host, 200)
                return step
            charset = resp.headers.get_content_charset() or "utf-8"
            try:
                text = raw.decode(charset, errors="replace")
            except Exception:
                text = raw.decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        if e.code in (429, 503):
            _b = _gov_note(_host, e.code)
            step["result"] = f"HTTP {e.code} — host backoff {_b} dtk"
        else:
            _gov_note(_host, e.code)
            step["result"] = f"HTTP {e.code}"
        return step
    except Exception as e:
        step["result"] = f"gagal fetch: {e}"
        return step
    if ctype in ("text/html", ""):
        ex = _TextExtractor()
        try:
            ex.feed(text)
        except Exception:
            pass
        step["title"] = ex._title.strip()
        body = ex.text()
    else:
        body = text.strip()
    if len(body) > MAX_TEXT:
        body = body[:MAX_TEXT] + "\n... [dipotong]"
    step.update(ok=True, text=body, result="OK (%d karakter)" % len(body))
    _gov_note(_host, 200)
    if len(_cache) >= _CACHE_MAX:
        _cache.clear()
    _cache[url] = (_time.time(), dict(step))
    return step


def fetch_all(urls):
    return [fetch_url(u) for u in (urls or [])[:5]]
