#!/data/data/com.termux/files/usr/bin/bash
# Jalankan Loka Gateway + Web UI di Android (Termux)
# Hasilnya: Website Loka bisa diakses via http://127.0.0.1:8088

set -e

# Folder Loka = folder tempat script ini berada (repo Project-Loka),
# supaya jalan di mana pun repo di-clone — bukan path lama
# (~/android-offline-agent/loka-gateway) yang sudah tidak ada lagi.
LOKA_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"

# --- Wake lock (Termux) ---
# Mencegah Android membekukan Termux saat di latar belakang (Doze /
# optimasi baterai / app standby) sehingga server ikut berhenti.
# Kunci dipasang sebelum server start dan dilepas saat server berhenti,
# lewat trap agar selalu dilepas walau script dihentikan paksa.
WAKE_LOCK_AKTIF=0

lepas_wake_lock() {
    if [ "$WAKE_LOCK_AKTIF" = "1" ]; then
        echo "[LOKA] Melepas wake lock (termux-wake-unlock)..."
        termux-wake-unlock || echo "[LOKA] Peringatan: gagal melepas wake lock."
        WAKE_LOCK_AKTIF=0
    fi
}

SERVER_PID=""
bersihkan() {
    if [ -n "$SERVER_PID" ] && kill -0 "$SERVER_PID" 2>/dev/null; then
        kill "$SERVER_PID" 2>/dev/null || true
    fi
    lepas_wake_lock
}
trap bersihkan EXIT
trap 'bersihkan; exit 130' INT
trap 'bersihkan; exit 143' TERM

pasang_wake_lock() {
    if command -v termux-wake-lock >/dev/null 2>&1; then
        echo "[LOKA] Memasang wake lock (termux-wake-lock) agar server tetap jalan di latar belakang..."
        if termux-wake-lock; then
            WAKE_LOCK_AKTIF=1
            echo "[LOKA] Wake lock aktif."
        else
            echo "[LOKA] Peringatan: gagal memasang wake lock, server tetap dijalankan tanpa wake lock."
        fi
    else
        echo "[LOKA] ⚠️  PERINGATAN BESAR: termux-wake-lock TIDAK DITEMUKAN — server akan DIBEKUKAN Android saat Termux di latar belakang,"
        echo "[LOKA]    dan Web UI tidak akan update sampai Termux dibuka lagi."
        echo "[LOKA]    Pasang dulu: pkg install termux-api"
        echo "[LOKA]    lalu hentikan server ini (Ctrl+C) dan jalankan lagi script ini."
    fi
}

echo "[LOKA] Menyiapkan folder web..."
mkdir -p "$LOKA_DIR/web"
mkdir -p "$LOKA_DIR/data"

# Jika belum ada file web, buat default
if [ ! -f "$LOKA_DIR/web/index.html" ]; then
    echo "[LOKA] Membuat Web UI default..."
    cat > "$LOKA_DIR/web/index.html" << 'EOT'
<!DOCTYPE html>
<html lang="id">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Loka Gateway - Android</title>
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; }
        body { 
            font-family: 'Plus Jakarta Sans', sans-serif;
            background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%);
            color: #f8fafc;
            min-height: 100vh;
            padding: 20px;
        }
        .container {
            max-width: 800px;
            margin: 0 auto;
            background: rgba(30, 41, 59, 0.95);
            border-radius: 20px;
            padding: 30px;
            box-shadow: 0 20px 60px rgba(0,0,0,0.5);
            border: 1px solid #334155;
        }
        h1 { 
            font-size: 28px;
            margin-bottom: 10px;
            color: #38bdf8;
        }
        .status {
            background: #10b981;
            color: #022c22;
            padding: 8px 16px;
            border-radius: 20px;
            font-size: 14px;
            font-weight: 700;
            display: inline-block;
            margin-bottom: 20px;
        }
        .features {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
            gap: 15px;
            margin: 20px 0;
        }
        .feature-card {
            background: #1e293b;
            border: 1px solid #334155;
            border-radius: 12px;
            padding: 16px;
            text-align: center;
        }
        .feature-card h3 { font-size: 14px; color: #38bdf8; margin-bottom: 8px; }
        .feature-card p { font-size: 12px; color: #94a3b8; }
        .api-endpoints {
            background: #0f172a;
            border: 1px solid #1e293b;
            border-radius: 12px;
            padding: 16px;
            font-family: 'JetBrains Mono', monospace;
            font-size: 13px;
            color: #22d3ee;
        }
        .api-endpoints h3 {
            font-size: 14px;
            color: #f8fafc;
            margin-bottom: 12px;
            font-family: 'Plus Jakarta Sans', sans-serif;
        }
        .api-endpoints div {
            padding: 6px 0;
            border-bottom: 1px solid #1e293b;
        }
        .api-endpoints div:last-child { border-bottom: none; }
        .api-method {
            display: inline-block;
            width: 60px;
            font-weight: 700;
            color: #4ade80;
        }
        .footer {
            margin-top: 30px;
            text-align: center;
            font-size: 12px;
            color: #64748b;
        }
    </style>
</head>
<body>
    <div class="container">
        <h1>🐴 Loka Gateway</h1>
        <div class="status">● RUNNING ON ANDROID</div>
        
        <div class="features">
            <div class="feature-card">
                <h3>Multi-Provider</h3>
                <p>Failover otomatis</p>
            </div>
            <div class="feature-card">
                <h3>Scheduler</h3>
                <p>Cron job built-in</p>
            </div>
            <div class="feature-card">
                <h3>Chat API</h3>
                <p>REST endpoint</p>
            </div>
            <div class="feature-card">
                <h3>Memory</h3>
                <p>Local storage</p>
            </div>
        </div>

        <div class="api-endpoints">
            <h3>API Endpoints Aktif</h3>
            <div><span class="api-method">GET</span> /api/status</div>
            <div><span class="api-method">GET</span> /api/schedules</div>
            <div><span class="api-method">GET</span> /api/providers</div>
            <div><span class="api-method">POST</span> /api/chat</div>
        </div>

        <div class="footer">
            &copy; 2026 Loka Gateway &middot; Android Termux &middot; Pure Python
        </div>
    </div>
</body>
</html>
EOT
fi

pasang_wake_lock

PORT="${LOKA_PORT:-8088}"
echo "[LOKA] Menjalankan server di port $PORT..."
cd "$LOKA_DIR"
python3 -u agent/server.py &
SERVER_PID=$!

# Tunggu server aktif
sleep 2

# Pastikan proses server YANG BARU ini masih hidup — jangan tertipu
# server LAMA yang sudah menduduki port 8088 (curl di bawah akan
# berhasil walau server baru mati, karena yang menjawab server lama).
if ! kill -0 $SERVER_PID 2>/dev/null; then
    echo "[LOKA] ❌ Server baru mati saat start — kemungkinan port 8088 sudah dipakai server lama."
    echo "[LOKA]    Matikan server lama dulu (mis. pkill -f agent/server.py), lalu jalankan lagi script ini."
    exit 1
fi

if ! command -v curl >/dev/null 2>&1 || curl -s "http://127.0.0.1:$PORT/api/status" > /dev/null; then
    echo "[LOKA] ✅ Berhasil! Buka browser di: http://127.0.0.1:$PORT"
    echo "[LOKA] Server PID: $SERVER_PID"
    # Wait agar proses tetap jalan
    wait $SERVER_PID
    SERVER_PID=""
else
    echo "[LOKA] ❌ Gagal memulai server. Cek log di atas."
    exit 1
fi
