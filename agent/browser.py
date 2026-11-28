# Driver browser CDP untuk Loka Muse — Python stdlib saja.
#
# Browsernya BUKAN milik Loka: Chrome Android yang sudah ada di HP
# (lihat agent/chrome_android.py — ADB forward ke CDP 127.0.0.1:9222).
# Modul ini cuma ngomong CDP (HTTP + WebSocket) ke browser itu.
# Dipakai server /api/chat: model membalas blok ```browser, server
# menjalankan aksinya, hasilnya dikirim balik ke model (agent loop).
#
# Hemat by design: browser baru nyala saat ada aksi browser (lazy,
# lewat chrome_android.ensure), satu tab per tugas, gambar/font/media/
# CSS diblokir (cuma teks + JS yang jalan), screenshot cuma kalau diminta,
# observasi teks dipotong 8.000 karakter, maks 8 aksi per blok,
# maks 3 putaran, total maks 120 detik per chat.
#
# Aman by design: URL dicek _safe_fetch_url (anti-SSRF, dari
# workflow_runner) + skema file/data/javascript/chrome ditolak;
# download ditolak (Browser.setDownloadBehavior deny); field password
# DITOLAK (tidak pernah isi kredensial otomatis); login/pembayaran
# tidak pernah jalan otomatis (lihat skill browser.md).
import base64
import json
import os
import re
import socket
import struct
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

LOKA_ROOT = Path(__file__).parent.parent
SHOTS_DIR = LOKA_ROOT / "data" / "browser" / "shots"

MAX_ACTIONS_PER_BLOCK = 8
MAX_OBS_CHARS = 8000
DEFAULT_BUDGET_S = 120

_BLOCKED_SCHEMES = ("file", "data", "javascript", "blob", "chrome",
                    "view-source", "chrome-extension")
_BLOCK_RESOURCE_TYPES = ("Image", "Font", "Media", "Stylesheet", "Other")


# SSRF guard: di dalam Loka, pakai yang dari workflow_runner (satu
# sumber). Berdiri sendiri (repo browser-agent, tanpa workflow_runner),
# pakai salinan lokal yang sama persis — jadi file ini tetap jalan di
# mana saja tanpa dependensi Loka lain.
try:
    from workflow_runner import _safe_fetch_url
except Exception:
    import ipaddress
    _DANGEROUS_NETS = [
        # loopback, RFC1918, link-local, unspecified, multicast — JANGAN
        # pakai ip.is_private (terlalu luas: ikut memblokir 198.18.0.0/15
        # yang dipakai CDN TechCrunch dkk).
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

    def _ip_is_dangerous(ip):
        """True kalau IP mengarah ke jaringan dalam (loopback/RFC1918/dll)."""
        return any(ip in net for net in _DANGEROUS_NETS)

    def _safe_fetch_url(url):
        """Tolak URL yang mengarah ke jaringan dalam (SSRF): skema bukan
        http/https, hostname localhost/*.local/*.internal, IP literal privat,
        atau hostname yang resolve ke IP privat."""
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https"):
            raise ValueError(f"skema URL tidak diizinkan: {parsed.scheme or '-'}")
        host = (parsed.hostname or "").lower()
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


def validate_url(url):
    """URL boleh dinavigasi? SSRF guard + tolak skema non-web."""
    u = (url or "").strip()
    if not u:
        raise ValueError("URL kosong")
    scheme = urllib.parse.urlparse(u).scheme.lower()
    if scheme == "about":
        if u.lower() == "about:blank":
            return u
        raise ValueError("URL about: tidak diizinkan: %s" % u)
    if scheme in _BLOCKED_SCHEMES:
        raise ValueError("skema URL tidak diizinkan: %s" % (scheme or "-"))
    if scheme not in ("http", "https"):
        raise ValueError("skema URL tidak diizinkan: %s" % (scheme or "-"))
    return _safe_fetch_url(u)


def parse_browser_block(reply):
    """Ambil aksi dari blok ```browser di balasan model (maks 8)."""
    actions = []
    for m in re.finditer(r"```browser\s*\n([\s\S]*?)```", reply or ""):
        for line in m.group(1).split("\n"):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            low = line.lower()
            if low.startswith("goto "):
                actions.append({"kind": "goto", "url": line[5:].strip()})
            elif low == "extract":
                actions.append({"kind": "extract"})
            elif low.startswith("click "):
                actions.append({"kind": "click", "text": line[6:].strip()})
            elif low.startswith("type "):
                rest = line[5:].strip()
                if " :: " in rest:
                    field, _, content = rest.partition(" :: ")
                    actions.append({"kind": "type", "field": field.strip(),
                                    "content": content.strip()})
                else:
                    actions.append({"kind": "unknown", "raw": line})
            elif low == "shot" or low.startswith("shot "):
                actions.append({"kind": "shot",
                                "name": line[5:].strip() if low.startswith("shot ") else ""})
            else:
                actions.append({"kind": "unknown", "raw": line})
            if len(actions) >= MAX_ACTIONS_PER_BLOCK:
                return actions
    return actions


# ---------------------------------------------------------------- WebSocket

class WSClient:
    """Klien WebSocket minimal (stdlib): cukup buat CDP."""

    def __init__(self, ws_url, timeout=15):
        rest = ws_url.split("://", 1)[1]
        hostport, _, path = rest.partition("/")
        host, _, port = hostport.partition(":")
        self.sock = socket.create_connection(
            (host, int(port or 80)), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        req = ("GET /%s HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\n"
               "Connection: Upgrade\r\nSec-WebSocket-Key: %s\r\n"
               "Sec-WebSocket-Version: 13\r\n\r\n" % (path, hostport, key))
        self.sock.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise RuntimeError("handshake WebSocket gagal: koneksi putus")
            buf += chunk
        if b"101" not in buf.split(b"\r\n")[0]:
            raise RuntimeError("handshake WebSocket gagal: %r" % buf[:200])
        self.buf = b""
        self.next_id = 0

    def _recv_exact(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise RuntimeError("websocket putus")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def recv_msg(self):
        parts = b""
        while True:
            b1, b2 = self._recv_exact(2)
            fin = b1 & 0x80
            op = b1 & 0x0F
            ln = b2 & 0x7F
            if ln == 126:
                ln = struct.unpack(">H", self._recv_exact(2))[0]
            elif ln == 127:
                ln = struct.unpack(">Q", self._recv_exact(8))[0]
            if b2 & 0x80:
                self._recv_exact(4)
            payload = self._recv_exact(ln) if ln else b""
            if op == 9:
                self.send_frame(payload, 0xA)
                continue
            if op == 8:
                raise RuntimeError("websocket ditutup server")
            parts += payload
            if fin:
                return parts.decode("utf-8", "replace")

    def send_frame(self, payload, opcode=1):
        if isinstance(payload, str):
            payload = payload.encode()
        mask = os.urandom(4)
        ln = len(payload)
        head = bytes([0x80 | opcode])
        if ln < 126:
            head += bytes([0x80 | ln])
        elif ln < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", ln)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", ln)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(head + mask + masked)

    def set_timeout(self, s):
        self.sock.settimeout(s)

    def close(self):
        try:
            self.send_frame(b"", 0x8)
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass


# ---------------------------------------------------------------- Driver

class Browser:
    """Satu sesi browser: satu tab, dipakai satu chat (satu tugas)."""

    def __init__(self, cdp_port=9222, shots_dir=None, auto_ensure=True,
                 budget_s=DEFAULT_BUDGET_S):
        self.cdp_port = cdp_port
        self.shots_dir = Path(shots_dir or SHOTS_DIR)
        self.auto_ensure = auto_ensure
        self.budget_s = budget_s
        self.ws = None
        self.session = None
        self.target_id = None
        self.url = None
        self.fetch_enabled = False
        self._shot_n = 0

    # -- koneksi --

    def _http_json(self, path, timeout=10):
        url = "http://127.0.0.1:%d%s" % (self.cdp_port, path)
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())

    def connect(self):
        if self.auto_ensure:
            import chrome_android
            r = chrome_android.ensure()
            if not r.get("ok"):
                raise RuntimeError("Browser tidak tersedia: %s" % r.get("error", "?"))
        ver = self._http_json("/json/version")
        ws_url = ver.get("webSocketDebuggerUrl")
        if not ws_url:
            raise RuntimeError("CDP tidak memberi webSocketDebuggerUrl")
        self.ws = WSClient(ws_url)
        # Tolak download; nyalakan Network + Fetch (blokir aset non-teks).
        # Tidak semua server CDP mendukung ketiganya — gagal = lanjut
        # tanpa itu (bukan error fatal).
        try:
            self._call_raw("Browser.setDownloadBehavior",
                           {"behavior": "deny"})
        except Exception:
            pass
        try:
            self._call_raw("Network.enable")
        except Exception:
            pass
        try:
            self._call_raw("Fetch.enable", {"patterns": [
                {"urlPattern": "*", "requestStage": "Request"}]})
            self.fetch_enabled = True
        except Exception:
            self.fetch_enabled = False

    # -- pompa pesan: satu tempat yang menangani event Fetch --

    def _send(self, method, params=None, session=None):
        self.ws.next_id += 1
        mid = self.ws.next_id
        msg = {"id": mid, "method": method}
        if params:
            msg["params"] = params
        if session:
            msg["sessionId"] = session
        self.ws.send_frame(json.dumps(msg))
        return mid

    def _call_raw(self, method, params=None, session=None, timeout=30):
        mid = self._send(method, params, session)
        return self._pump(expect_id=mid, timeout=timeout)

    def _pump(self, expect_id=None, expect_event=None, timeout=30):
        """Tunggu balasan (id) atau event tertentu. Event Fetch.requestPaused
        dijawab langsung di sini supaya halaman tidak macet."""
        deadline = time.time() + timeout
        while True:
            left = deadline - time.time()
            if left <= 0:
                raise TimeoutError("menunggu %s/%s timeout"
                                   % (expect_id, expect_event))
            self.ws.set_timeout(left)
            try:
                raw = self.ws.recv_msg()
            except socket.timeout:
                raise TimeoutError("menunggu %s/%s timeout"
                                   % (expect_id, expect_event))
            msg = json.loads(raw)
            method = msg.get("method", "")
            if method == "Fetch.requestPaused":
                self._answer_fetch(msg.get("params", {}))
                continue
            if expect_id is not None and msg.get("id") == expect_id:
                if "error" in msg:
                    raise RuntimeError("CDP %s: %s" % (
                        msg.get("error", {}).get("message", "?"),
                        msg.get("error", {}).get("data", "")))
                return msg.get("result", {})
            if expect_event is not None and method == expect_event:
                return msg.get("params", {})
            # Balasan lain (mis. jawaban Fetch.continueRequest) diabaikan.

    def _answer_fetch(self, params):
        rid = params.get("requestId")
        if not rid:
            return
        rt = params.get("resourceType", "")
        try:
            if rt in _BLOCK_RESOURCE_TYPES:
                self._send("Fetch.failRequest",
                           {"requestId": rid, "errorReason": "BlockedByClient"})
            else:
                self._send("Fetch.continueRequest", {"requestId": rid})
        except Exception:
            pass

    # -- aksi --

    def _ensure_page(self):
        if self.session:
            return
        if not self.ws:
            self.connect()
        r = self._call_raw("Target.createTarget", {"url": "about:blank"})
        self.target_id = r.get("targetId")
        r = self._call_raw("Target.attachToTarget",
                           {"targetId": self.target_id, "flatten": True})
        self.session = r.get("sessionId")
        self._call_raw("Page.enable", session=self.session)
        try:
            self._call_raw("Runtime.enable", session=self.session)
        except Exception:
            pass

    def _evaluate(self, expr, timeout=30):
        r = self._call_raw("Runtime.evaluate",
                           {"expression": expr, "returnByValue": True,
                            "awaitPromise": True},
                           session=self.session, timeout=timeout)
        res = r.get("result", {})
        if res.get("subtype") == "error" or "exceptionDetails" in r:
            detail = (r.get("exceptionDetails", {}).get("exception", {})
                      .get("description", "JS error"))
            raise RuntimeError(detail)
        return res.get("value")

    def goto(self, url):
        validate_url(url)
        self._ensure_page()
        self._call_raw("Page.navigate", {"url": url}, session=self.session,
                       timeout=30)
        try:
            self._pump(expect_event="Page.loadEventFired", timeout=30)
            note = ""
        except TimeoutError:
            note = " (halaman belum load penuh saat timeout 30 dtk, tetap dilanjutkan)"
        self.url = url
        title = self._evaluate("document.title") or ""
        return "Buka %s%s — judul: %s" % (url, note, title)

    def extract(self):
        self._ensure_page()
        val = self._evaluate(
            "({title: document.title, url: location.href, "
            "text: (document.body ? document.body.innerText : '')})")
        if not isinstance(val, dict):
            return "Halaman kosong."
        text = (val.get("text") or "").strip()
        if len(text) > MAX_OBS_CHARS:
            text = text[:MAX_OBS_CHARS] + "\n... [dipotong: isi lebih panjang dari 8.000 karakter]"
        return "Judul: %s\nURL: %s\n%s" % (
            val.get("title", ""), val.get("url", self.url or ""), text)

    def click(self, text):
        self._ensure_page()
        js = ("(() => { const q = %s; const els = [...document.querySelectorAll("
              "'a, button, input[type=submit], input[type=button], [role=button]')]; "
              "const el = els.find(e => (e.innerText || e.value || '').toLowerCase()"
              ".includes(q) && e.offsetParent !== null); "
              "if (!el) return {found: false}; "
              "el.scrollIntoView({block: 'center'}); el.click(); "
              "return {found: true, tag: el.tagName, text: (el.innerText || el.value || '').trim().slice(0, 120), "
              "href: el.href || ''}; })()" % json.dumps(text.lower()))
        val = self._evaluate(js)
        if not isinstance(val, dict) or not val.get("found"):
            raise RuntimeError("tidak ketemu tombol/link berisi: %s" % text)
        time.sleep(1)
        try:
            self._pump(expect_event="Page.loadEventFired", timeout=10)
        except TimeoutError:
            pass
        cur = self._evaluate("location.href") or self.url or ""
        self.url = cur
        return "Klik %s (%s) -> %s" % (
            val.get("tag"), val.get("text"), cur)

    def type_text(self, field, content):
        self._ensure_page()
        js = ("(() => { const q = %s; const els = [...document.querySelectorAll("
              "'input, textarea, select')]; "
              "const hay1 = e => [e.placeholder, e.name, e.id, e.getAttribute('aria-label'), "
              "(e.labels && e.labels[0] ? e.labels[0].innerText : ''), "
              "(e.closest('label') ? e.closest('label').innerText : '')].join(' ').toLowerCase(); "
              "const hay2 = e => (e.parentElement ? e.parentElement.innerText : '').toLowerCase(); "
              "const el = els.find(e => hay1(e).includes(q)) || els.find(e => hay2(e).includes(q)); "
              "if (!el) return {found: false}; "
              "if ((el.type || '').toLowerCase() === 'password') return {found: true, password: true}; "
              "const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set "
              "|| Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value')?.set; "
              "if (setter) setter.call(el, %s); else el.value = %s; "
              "el.dispatchEvent(new Event('input', {bubbles: true})); "
              "el.dispatchEvent(new Event('change', {bubbles: true})); "
              "return {found: true, name: el.name || el.id || el.placeholder || el.tagName}; })()"
              % (json.dumps(field.lower()), json.dumps(content), json.dumps(content)))
        val = self._evaluate(js)
        if not isinstance(val, dict) or not val.get("found"):
            raise RuntimeError("tidak ketemu field berisi: %s" % field)
        if val.get("password"):
            raise RuntimeError(
                "field password ditolak — jangan isi kredensial otomatis; "
                "minta user login sendiri")
        return "Isi field '%s' (%d karakter)" % (val.get("name"), len(content))

    def shot(self, name=""):
        self._ensure_page()
        r = self._call_raw("Page.captureScreenshot", {"format": "png"},
                           session=self.session, timeout=30)
        data = base64.b64decode(r.get("data", ""))
        if not data:
            raise RuntimeError("screenshot kosong")
        self.shots_dir.mkdir(parents=True, exist_ok=True)
        self._shot_n += 1
        safe = re.sub(r"[^A-Za-z0-9_-]+", "-", (name or "shot")).strip("-") or "shot"
        fname = "%s_%s_%d.png" % (
            time.strftime("%Y%m%d_%H%M%S"), safe[:30], self._shot_n)
        (self.shots_dir / fname).write_bytes(data)
        return {"file": fname, "url": "/browser-shots/" + fname,
                "bytes": len(data)}

    def close(self):
        try:
            if self.session and self.target_id:
                self._call_raw("Target.closeTarget",
                               {"targetId": self.target_id}, timeout=5)
        except Exception:
            pass
        try:
            if self.ws:
                self.ws.close()
        except Exception:
            pass
        self.ws = None
        self.session = None
        self.target_id = None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    # -- menjalankan satu blok aksi --

    def run_actions(self, actions, deadline=None):
        """Jalankan daftar aksi hasil parse_browser_block. Kembalikan
        {"steps": [...], "shots": [...]}. Satu tab untuk semua aksi."""
        steps = []
        shots = []
        for act in (actions or [])[:MAX_ACTIONS_PER_BLOCK]:
            if deadline is not None and time.time() > deadline:
                steps.append({"action": act.get("kind", "?"), "ok": False,
                              "result": "batas waktu 120 detik tercapai — berhenti"})
                break
            kind = act.get("kind")
            label = {"goto": "goto %s" % act.get("url", ""),
                     "extract": "extract",
                     "click": "click %s" % act.get("text", ""),
                     "type": "type %s" % act.get("field", ""),
                     "shot": "shot %s" % (act.get("name") or ""),
                     "unknown": act.get("raw", "?")}.get(kind, "?")
            try:
                if kind == "goto":
                    res = self.goto(act["url"])
                elif kind == "extract":
                    res = self.extract()
                elif kind == "click":
                    res = self.click(act["text"])
                elif kind == "type":
                    res = self.type_text(act["field"], act["content"])
                elif kind == "shot":
                    res = self.shot(act.get("name") or "")
                    shots.append(res)
                    res = "Screenshot disimpan: %s (%d byte) — lihat di %s" % (
                        res["file"], res["bytes"], res["url"])
                else:
                    raise RuntimeError("aksi tidak dikenal: %s" % act.get("raw", "?"))
                steps.append({"action": label, "ok": True, "result": res})
            except Exception as e:
                steps.append({"action": label, "ok": False, "result": str(e)})
        return {"steps": steps, "shots": shots}
