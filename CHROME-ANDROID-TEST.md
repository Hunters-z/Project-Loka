# Tes Konektor Chrome Android di HP (3 langkah)

Konektornya (`agent/chrome_android.py`) sudah dites di workspace melawan
mock ADB + server CDP beneran — 19/19 tes logika lulus, dan WebSocket CDP
(createTarget → navigate → baca judul) jalan. Yang belum dites: HP paduka
beneran. Ikuti 3 langkah ini di Termux.

## Langkah 1 — Pasang adb + pairing (sekali saja)

Di Termux:

```bash
pkg install android-tools
```

Di HP: Pengaturan → Tentang ponsel → ketuk "Nomor build" 7x (Opsi Developer
aktif) → Pengaturan → Sistem → Opsi Developer → nyalakan **Debug nirkabel**.

Lalu: Debug nirkabel → **Pair device with pairing code**. Layar HP nunjukin
port pairing + kode 6 digit. Di Termux (jangan tutup layar pairing-nya):

```bash
adb pair 127.0.0.1:<port-pairing> <kode>
# contoh: adb pair 127.0.0.1:41743 482913
```

Harus keluar `Successfully paired to 127.0.0.1:...`. Kalau gagal, jangan
tutup pop-up pairing sebelum perintah selesai (pakai split screen:
Pengaturan di atas, Termux di bawah).

## Langkah 2 — Connect + forward + cek CDP

Di menu Debug nirkabel, lihat **IP address & Port** (mis. `192.168.1.5:37871`
— yang dipakai cuma port-nya, `37871`). Di Termux:

```bash
adb connect 127.0.0.1:37871
adb devices   # harus ada: 127.0.0.1:37871  device
```

Buka Chrome di HP (satu tab apa saja), lalu:

```bash
adb forward tcp:9222 localabstract:chrome_devtools_remote
curl -s http://127.0.0.1:9222/json/version
```

Harus keluar JSON berisi `"Browser": "Chrome/..."` dan
`"webSocketDebuggerUrl": "ws://127.0.0.1:9222/..."`. Kalau keluar itu,
jalurnya HIDUP — Termux sudah ngomong CDP ke Chrome HP.

Kalau `curl` kosong / connection refused:

```bash
adb shell grep -a chrome_devtools_remote /proc/net/unix
```

- Kalau perintah ini TIDAK keluar apa-apa: Chrome di HP ini tidak
  mengekspos soket debug → jalur ini tidak bisa dipakai, fallback ke
  rencana Chromium (amv-playwright).
- Kalau keluar satu baris berisi `chrome_devtools_remote`: soket ada,
  berarti forward-nya yang bermasalah — ulangi `adb forward` di atas.

## Langkah 3 — Cek lewat Loka (opsional, kalau Loka sudah jalan)

Dengan server Loka jalan + kunci API yang sama:

```bash
curl -s -X POST -H "X-Loka-Key: <kunci>" -H "Content-Type: application/json" \
  -d '{"adb_port": 37871}' http://127.0.0.1:8088/api/browser/ensure
```

Harus keluar `{"ok": true, "browser": "Chrome/...", ...}`. Atau dari
Termux langsung (di folder loka-muse):

```bash
python3 agent/chrome_android.py ensure
python3 agent/chrome_android.py status
```

Habis selesai, cabut forward-nya (jangan dibiarkan nyala):

```bash
adb forward --remove tcp:9222
```

## Catatan

- **Port debug berubah tiap kali** debug nirkabel dimatikan lalu dinyalakan
  lagi (termasuk habis restart HP). Kalau `adb connect` gagal, baca port
  baru di menu Debug nirkabel dan ulangi langkah 2. Konektor menyimpan
  port terakhir yang berhasil di `data/chrome_android.json`.
- **Chrome harus tetap jalan.** Kalau Android mematikan Chrome di
  background, `ensure` akan meluncurkannya lagi sendiri
  (`adb shell am start`).
- **Keamanan:** ADB itu akses kuat (bisa shell, bisa install aplikasi).
  Matikan Debug nirkabel kalau sedang tidak dipakai Loka. Forward 9222
  cuma dibuka selama tugas browser jalan.
