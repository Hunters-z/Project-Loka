# Konektor Chrome Android untuk Loka Muse.
#
# Idenya: jangan pasang browser baru di Termux — pakai Chrome yang sudah ada
# di HP sebagai mesin browser Loka. Termux tidak bisa menyentuh soket debug
# Chrome langsung (tiap aplikasi Android hidup di sandbox sendiri, beda UID,
# dijaga SELinux), jadi jalurnya lewat ADB:
#
#   Termux --(debug nirkabel)--> adbd --forward--> soket chrome_devtools_remote
#   lalu CDP tersedia di http://127.0.0.1:9222/json dan /json/version.
#
# Modul ini Python stdlib saja dan tanpa efek samping saat diimpor. Semua
# yang butuh ADB lewat subprocess; kalau `adb` tidak ada, semua fungsi
# mengembalikan pesan error yang jelas, bukan exception.
#
# Konfigurasi: data/chrome_android.json (dibuat otomatis saat pertama dipakai).
# Untuk tes, dua env var bisa menimpa default:
#   CHROME_ANDROID_CONFIG — path file config (default: data/chrome_android.json)
#   CHROME_ANDROID_ADB    — path binary adb (default: "adb" dari PATH)
#
# CLI: python3 agent/chrome_android.py status | ensure | stop |
#      connect <port> | pair <port> <kode>

import json
import os
import shlex
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

CONFIG_FILE = Path(os.environ.get(
    "CHROME_ANDROID_CONFIG",
    str(Path(__file__).parent.parent / "data" / "chrome_android.json"),
))
ADB = os.environ.get("CHROME_ANDROID_ADB", "adb")

DEFAULT_CONFIG = {
    "enabled": True,
    "adb_host": "127.0.0.1",
    # Port debug nirkabel. 0 = belum diketahui — baca dari Pengaturan HP:
    # Opsi Developer -> Debug nirkabel -> "IP address & Port". Port ini
    # DIACAK tiap kali debug nirkabel dimatikan lalu dinyalakan lagi.
    "adb_port": 0,
    "last_port": 0,
    "cdp_port": 9222,
    "chrome_package": "com.android.chrome",
    "launch_url": "https://example.com",
    "cdp_timeout": 5,
}

CHROME_MAIN = "com.android.chrome/com.google.android.apps.chrome.Main"
SOCKET_NAME = "chrome_devtools_remote"


# ---------------------------------------------------------------- config

def _coerce_config(cfg):
    """Normalisasi + validasi config: kunci tak dikenal dibuang, tipe
    dipaksa, port dibatasi rentangnya. Config hasil edit tangan yang
    berisi string aneh tidak boleh melempar ValueError tak tertangkap
    atau mengarahkan adb/CDP ke target sembarangan."""
    import re as _re
    out = dict(DEFAULT_CONFIG)
    for k, v in (cfg or {}).items():
        if k not in DEFAULT_CONFIG:
            continue
        if k == "enabled":
            out[k] = v if isinstance(v, bool) else str(v).lower() not in ("false", "0", "no", "")
        elif k in ("adb_port", "last_port", "cdp_port", "cdp_timeout"):
            try:
                out[k] = int(v)
            except Exception:
                continue
        elif k in ("adb_host", "chrome_package", "launch_url"):
            out[k] = str(v)[:200]
    if not _re.fullmatch(r"[A-Za-z0-9_.\-]+", out["adb_host"] or ""):
        out["adb_host"] = "127.0.0.1"
    if not 1 <= out["cdp_port"] <= 65535:
        out["cdp_port"] = 9222
    if not 0 <= out["adb_port"] <= 65535:
        out["adb_port"] = 0
    if not 0 <= out["last_port"] <= 65535:
        out["last_port"] = 0
    if not 1 <= out["cdp_timeout"] <= 60:
        out["cdp_timeout"] = 5
    return out


def load_config():
    try:
        data = json.loads(CONFIG_FILE.read_text())
        if isinstance(data, dict):
            return _coerce_config(data)
    except Exception:
        pass
    return dict(DEFAULT_CONFIG)


def save_config(cfg):
    try:
        CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        if CONFIG_FILE.exists():
            try:
                CONFIG_FILE.with_suffix(".json.bak").write_bytes(CONFIG_FILE.read_bytes())
            except Exception:
                pass
        CONFIG_FILE.write_text(json.dumps(_coerce_config(cfg), indent=2))
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- adb

def _run_adb(args, timeout=15):
    """Jalankan adb. Kembalikan (rc, stdout, stderr); rc None = adb tidak ada."""
    try:
        p = subprocess.run(
            [ADB] + args, capture_output=True, text=True, timeout=timeout
        )
        return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()
    except FileNotFoundError:
        return None, "", "adb tidak ditemukan"
    except subprocess.TimeoutExpired:
        return -1, "", "adb timeout"


def adb_installed():
    rc, _, _ = _run_adb(["version"], timeout=10)
    return rc is not None


def adb_devices():
    """Daftar (serial, state) dari `adb devices`."""
    rc, out, _ = _run_adb(["devices"], timeout=10)
    if rc is None or rc != 0:
        return []
    rows = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2:
            rows.append((parts[0], parts[1]))
    return rows


def _target(cfg):
    return "%s:%s" % (cfg["adb_host"], cfg["adb_port"] or cfg["last_port"])


def _serial_prefix(cfg):
    """-s <host:port> bila port diketahui: perintah adb mengarah ke
    perangkat yang dikonfigurasi, bukan perangkat mana pun yang
    kebetulan terhubung (konsisten dengan adb_apps.launch_app)."""
    if cfg.get("adb_port") or cfg.get("last_port"):
        return ["-s", _target(cfg)]
    return []


def is_connected(cfg=None):
    cfg = cfg or load_config()
    port = cfg["adb_port"] or cfg["last_port"]
    if not port:
        return False
    want = "%s:%s" % (cfg["adb_host"], port)
    return any(s == want and st == "device" for s, st in adb_devices())


def connect(port=None, cfg=None):
    """`adb connect 127.0.0.1:<port>`. Port dari argumen, lalu last_port."""
    cfg = cfg or load_config()
    port = port or cfg["adb_port"] or cfg["last_port"]
    try:
        port = int(port) if port else 0
    except Exception:
        return {"ok": False, "error": "port debug nirkabel harus angka"}
    if port and not 1 <= port <= 65535:
        return {"ok": False, "error": "port debug nirkabel di luar rentang 1-65535"}
    if not port:
        return {"ok": False, "error": (
            "port debug nirkabel belum diketahui — baca di HP: Pengaturan > "
            "Opsi Developer > Debug nirkabel > 'IP address & Port', lalu "
            "panggil connect dengan port itu")}
    rc, out, err = _run_adb(["connect", "%s:%s" % (cfg["adb_host"], port)], timeout=20)
    if rc is None:
        return {"ok": False, "error": "adb tidak ditemukan — di Termux: pkg install android-tools"}
    text = (out + " " + err).lower()
    if "connected to" in text or "already connected" in text:
        try:
            cfg["adb_port"] = int(port)
            cfg["last_port"] = int(port)
        except Exception:
            pass
        save_config(cfg)
        return {"ok": True, "device": "%s:%s" % (cfg["adb_host"], port)}
    return {"ok": False, "error": "adb connect gagal: %s" % (out or err or "tidak ada respons")}


def pair(port, code):
    """Pairing sekali saja: `adb pair 127.0.0.1:<port> <kode>`."""
    if not port or not code:
        return {"ok": False, "error": "pair butuh port dan kode pairing"}
    if not str(port).isdigit() or not str(code).isdigit():
        return {"ok": False, "error": "port dan kode pairing harus angka"}
    rc, out, err = _run_adb(
        ["pair", "127.0.0.1:%s" % port, str(code)], timeout=30)
    if rc is None:
        return {"ok": False, "error": "adb tidak ditemukan — di Termux: pkg install android-tools"}
    text = (out + " " + err).lower()
    if "successfully" in text:
        return {"ok": True, "detail": out or err}
    return {"ok": False, "error": "pairing gagal: %s" % (out or err or "tidak ada respons")}


def _forward_spec(cfg):
    return "tcp:%s" % cfg["cdp_port"]


def forward_active(cfg=None):
    cfg = cfg or load_config()
    rc, out, _ = _run_adb(["forward", "--list"], timeout=10)
    if rc is None or rc != 0:
        return False
    want = _forward_spec(cfg)
    # Cocokkan per FIELD (bukan substring): "tcp:922" tidak boleh cocok
    # dengan "tcp:9222". Format baris: <serial> <local> <remote>.
    for line in out.splitlines():
        fields = line.split()
        if want in fields and any(SOCKET_NAME in f for f in fields):
            return True
    return False


def forward(cfg=None):
    cfg = cfg or load_config()
    if forward_active(cfg):
        return {"ok": True, "detail": "forward sudah aktif"}
    rc, out, err = _run_adb(
        _serial_prefix(cfg) + ["forward", _forward_spec(cfg),
                               "localabstract:%s" % SOCKET_NAME],
        timeout=15)
    if rc is None:
        return {"ok": False, "error": "adb tidak ditemukan — di Termux: pkg install android-tools"}
    if rc != 0:
        return {"ok": False, "error": "adb forward gagal: %s" % (err or out or "tidak ada respons")}
    return {"ok": True, "detail": "forward tcp:%s -> %s" % (cfg["cdp_port"], SOCKET_NAME)}


def remove_forward(cfg=None):
    cfg = cfg or load_config()
    rc, _, err = _run_adb(_serial_prefix(cfg) + ["forward", "--remove", _forward_spec(cfg)], timeout=10)
    if rc is None:
        return {"ok": False, "error": "adb tidak ditemukan"}
    return {"ok": rc == 0, "detail": err or "forward dicabut"}


def chrome_socket_present(cfg=None):
    cfg = cfg or load_config()
    """Apakah Chrome mengekspos soket debugnya? Kalau tidak ada, Chrome Play
    Store di HP itu membatasi soket — fallback ke rencana Chromium."""
    rc, out, _ = _run_adb(
        _serial_prefix(cfg) + ["shell", "grep", "-a", SOCKET_NAME, "/proc/net/unix"], timeout=10)
    if rc is None:
        return False
    return rc == 0 and bool(out)


def _valid_launch_url(url):
    """URL peluncuran Chrome harus http/https biasa — skema intent://,
    file://, content://, dsb. bisa meluncurkan komponen aplikasi lain
    lewat parsing intent Android."""
    try:
        import urllib.parse as _up
        p = _up.urlparse(str(url or ""))
        return p.scheme in ("http", "https") and bool(p.netloc)
    except Exception:
        return False


def launch_chrome(url=None, cfg=None):
    cfg = cfg or load_config()
    url = url or cfg["launch_url"]
    if not _valid_launch_url(url):
        return {"ok": False, "error": (
            "URL peluncuran tidak valid (harus http/https): %s" % str(url)[:100])}
    # adb shell menggabung argumen jadi satu perintah shell di HP:
    # URL tanpa quote bisa menyuntik perintah (&, ;, $()) atau pecah
    # di '&' query string. shlex.quote membuat URL satu argumen utuh.
    rc, out, err = _run_adb(_serial_prefix(cfg) + [
        "shell", "am", "start", "-n", CHROME_MAIN,
        "-a", "android.intent.action.VIEW", "-d", shlex.quote(str(url))], timeout=15)
    if rc == 0:
        return {"ok": True, "detail": "Chrome diluncurkan: %s" % url}
    # Fallback: intent VIEW tanpa komponen (buka browser default).
    rc2, out2, err2 = _run_adb(_serial_prefix(cfg) + [
        "shell", "am", "start",
        "-a", "android.intent.action.VIEW", "-d", shlex.quote(str(url))], timeout=15)
    if rc2 == 0:
        return {"ok": True, "detail": "Browser diluncurkan: %s" % url}
    return {"ok": False, "error": "gagal meluncurkan Chrome: %s" % (err or out or err2 or out2)}


# ---------------------------------------------------------------- CDP

def cdp_get(path, cfg=None, timeout=None):
    """GET http://127.0.0.1:<cdp_port><path>. Kembalikan (data, error)."""
    cfg = cfg or load_config()
    if not str(path or "").startswith("/"):
        return None, "path CDP harus diawali /"
    url = "http://127.0.0.1:%d%s" % (int(cfg["cdp_port"]), path)
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout or cfg["cdp_timeout"]) as r:
            return json.loads(r.read(1_000_001).decode()), None
    except Exception as e:
        return None, str(e)


def cdp_version(cfg=None):
    data, err = cdp_get("/json/version", cfg)
    if data is None:
        return None, err
    return data, None


def cdp_targets(cfg=None):
    data, err = cdp_get("/json/list", cfg)
    if data is None:
        return [], err
    return data if isinstance(data, list) else [], None


# ---------------------------------------------------------------- status / ensure / stop

def status(cfg=None):
    cfg = cfg or load_config()
    installed = adb_installed()
    connected = is_connected(cfg) if installed else False
    fwd = forward_active(cfg) if connected else False
    # CDP dicek langsung, bukan lewat daftar forward — yang menentukan
    # adalah /json/version menjawab atau tidak (timeout pendek supaya
    # status tidak ngaret saat Chrome mati).
    ver, _ = cdp_get("/json/version", cfg, timeout=2) if connected else (None, None)
    targets, _ = cdp_get("/json/list", cfg, timeout=2) if ver else ([], None)
    return {
        "enabled": cfg["enabled"],
        "adb_installed": installed,
        "adb_connected": connected,
        "adb_target": _target(cfg) if (cfg["adb_port"] or cfg["last_port"]) else None,
        "forward_active": fwd,
        "cdp_port": cfg["cdp_port"],
        "cdp_ok": bool(ver),
        "browser": (ver or {}).get("Browser"),
        "protocol": (ver or {}).get("Protocol-Version"),
        "targets": len(targets),
        "ws_url": (ver or {}).get("webSocketDebuggerUrl"),
    }


def ensure(url=None, wait_s=10, cfg=None):
    """Pastikan CDP Chrome bisa dijangkau. Langkah-langkah dicatat di `steps`
    supaya jelas apa yang terjadi (dan apa yang gagal)."""
    cfg = cfg or load_config()
    steps = []
    if not cfg["enabled"]:
        return {"ok": False, "error": "konektor Chrome Android nonaktif", "steps": steps}
    if not adb_installed():
        return {"ok": False, "steps": steps,
                "error": "adb tidak ditemukan — di Termux: pkg install android-tools"}
    if not is_connected(cfg):
        steps.append("adb belum terhubung, mencoba connect")
        r = connect(cfg=cfg)
        if not r["ok"]:
            return {"ok": False, "steps": steps, "error": r["error"]}
        steps.append("adb terhubung: %s" % r["device"])
    else:
        steps.append("adb sudah terhubung")
    r = forward(cfg)
    if not r["ok"]:
        return {"ok": False, "steps": steps, "error": r["error"]}
    steps.append(r["detail"])
    ver, _ = cdp_version(cfg)
    if ver:
        steps.append("CDP sudah menjawab: %s" % ver.get("Browser"))
        return {"ok": True, "steps": steps, "browser": ver.get("Browser"),
                "ws_url": ver.get("webSocketDebuggerUrl")}
    # CDP diam: Chrome mungkin belum jalan, atau soketnya memang dibatasi.
    if not chrome_socket_present(cfg):
        steps.append("soket chrome_devtools_remote tidak ada — Chrome belum jalan, meluncurkan")
        r = launch_chrome(url, cfg)
        if not r["ok"]:
            return {"ok": False, "steps": steps, "error": (
                r["error"] + " — fallback: buka Chrome manual di HP lalu ulangi, "
                "atau pakai rencana Chromium")}
        steps.append(r["detail"])
    else:
        steps.append("soket Chrome ada tapi CDP diam — forward diulang")
        remove_forward(cfg)
        r = forward(cfg)
        if not r["ok"]:
            return {"ok": False, "steps": steps, "error": r["error"]}
    deadline = time.time() + wait_s
    while time.time() < deadline:
        ver, _ = cdp_version(cfg)
        if ver:
            steps.append("CDP menjawab: %s" % ver.get("Browser"))
            return {"ok": True, "steps": steps, "browser": ver.get("Browser"),
                    "ws_url": ver.get("webSocketDebuggerUrl")}
        time.sleep(1)
    return {"ok": False, "steps": steps, "error": (
        "CDP tetap diam setelah Chrome diluncurkan — kemungkinan Chrome Play "
        "Store di HP ini membatasi soket debug; cek `adb shell grep -a "
        "chrome_devtools_remote /proc/net/unix`, atau fallback ke Chromium")}


def stop(cfg=None):
    """Cabut forward CDP. Koneksi ADB dibiarkan (dipakai lagi lain waktu)."""
    cfg = cfg or load_config()
    return remove_forward(cfg)


# ---------------------------------------------------------------- CLI

if __name__ == "__main__":
    import sys

    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "status":
        print(json.dumps(status(), indent=2, ensure_ascii=False))
    elif cmd == "ensure":
        url = sys.argv[2] if len(sys.argv) > 2 else None
        print(json.dumps(ensure(url), indent=2, ensure_ascii=False))
    elif cmd == "stop":
        print(json.dumps(stop(), indent=2, ensure_ascii=False))
    elif cmd == "connect":
        port = int(sys.argv[2]) if len(sys.argv) > 2 else None
        print(json.dumps(connect(port), indent=2, ensure_ascii=False))
    elif cmd == "pair":
        port = sys.argv[2] if len(sys.argv) > 2 else None
        code = sys.argv[3] if len(sys.argv) > 3 else None
        print(json.dumps(pair(port, code), indent=2, ensure_ascii=False))
    else:
        print("pakai: status | ensure [url] | stop | connect <port> | pair <port> <kode>")
