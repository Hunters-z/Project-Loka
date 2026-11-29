# Loka Muse — Agen AI Ringan (Python Stdlib)

**Versi 1.1.0** (28 November 2026).

> English version: [README.en.md](README.en.md)

Loka Muse adalah agen AI ringan yang jalan di Termux (Android), VPS Linux,
atau server lokal. Tanpa model lokal bawaan dan tanpa dependensi: Loka
meneruskan chat ke provider API yang OpenAI-compatible — langsung ke
Groq, OpenRouter, Gemini, DeepSeek, dan sejenisnya, atau lewat
9router-nano (opsional, untuk multi-provider). Semua pengaturan lewat
Web UI di `http://127.0.0.1:8088`.

> Dibangun dari basis open-source yang sudah diperbaiki dan
> dikembangkan lebih lanjut.

## Daftar isi

- [Persyaratan](#persyaratan)
- [Cara instalasi](#cara-instalasi)
- [Memperbarui Loka](#memperbarui-loka)
- [Konfigurasi](#konfigurasi)
- [Fitur](#fitur)
- [Cara pakai](#cara-pakai)
- [API](#api)
- [Struktur file](#struktur-file)
- [Backup & keamanan](#backup--keamanan)
- [Yang TIDAK ada](#yang-tidak-ada)
- [Riwayat perubahan](#riwayat-perubahan)

## Persyaratan

- Python 3 (stdlib saja, tanpa `pip install`)
- Provider API yang OpenAI-compatible (langsung, atau lewat 9router-nano)
- Opsional: Android 11+ dengan Chrome + Debug Nirkabel (plugin Browser),
  bot Telegram (digest workflow)

## Cara instalasi

Ikuti tahapan ini untuk memakai Loka:

### 1. Ambil kodenya

```bash
git clone https://github.com/Hunters-z/Project-Loka
cd Project-Loka
```

Atau unduh ZIP dari https://github.com/Hunters-z/Project-Loka lalu
ekstrak.

### 2. Syarat

- Python 3 (stdlib saja, tanpa `pip install`).
- Provider API yang OpenAI-compatible (langsung, atau lewat
  9router-nano — lihat bagian tambahan di bawah).

### 3. Buat API key (sekali saja)

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(24))"
```

### 4. Jalankan server

```bash
LOKA_API_KEY='key-dari-langkah-3' LOKA_PORT=8088 python3 agent/server.py
```

Server hanya listen di `127.0.0.1:8088` — akses dari luar butuh SSH
tunnel atau reverse proxy sendiri.

> Di Termux (HP Android) maupun VPS/Linux, perintahnya sama; yang
> beda hanya tempat menjalankannya.

> Di Termux, jalankan lewat `bash loka_android.sh` supaya server
> tetap jalan di latar belakang (memasang wake lock otomatis) — lihat
> "Pemecahan masalah" di bawah.

### 5. Buka Web UI

Buka `http://127.0.0.1:8088` dan masukkan key yang sama saat diminta.

### 6. Tambah provider langsung

Tambah provider di Web UI (atau di `data/providers.json`):

| Provider | `base_url` | Keterangan |
|---|---|---|
| Groq | `https://api.groq.com/openai/v1` | API key dari Groq |
| OpenRouter | `https://openrouter.ai/api/v1` | API key dari OpenRouter |
| Gemini | `https://generativelanguage.googleapis.com/v1beta/openai` | Model `gemini-3.5-flash-lite` teruji jalan |
| DeepSeek | `https://api.deepseek.com/v1` | API key dari DeepSeek |

Tiap provider butuh `api_key` sendiri. Failover berjalan berurutan
otomatis kalau satu gagal (termasuk 429/kuota).

### Tambahan (opsional): 9router-nano untuk multi-provider

9router-nano adalah router ringan TAMBAHAN (opsional) — berguna kalau
mau me-route banyak provider lewat satu endpoint. Loka tetap jalan
tanpa nano (cukup langkah 6 di atas).

Untuk mengunduh, build, dan menjalankan nano, ikuti Quick start di
repo-nya: https://github.com/Hunters-z/9Router-nano (build butuh
Go 1.27+ + Bun; nano jalan di :20128; password dashboard awal
`123456` — wajib diganti).

Setelah nano jalan, yang perlu diatur di sisi Loka hanya ini:

- Di dashboard nano, buat Provider **NODE** lalu **CONNECTION** di
  bawahnya — Node saja tidak bisa di-route; tanpa Connection, chat
  mengembalikan 502. Catat API key dari dashboard nano.
- Di pengaturan provider Loka, tambah provider yang mengarah ke nano:

  - `base_url`: `http://127.0.0.1:20128/v1`
  - `model`: sesuai yang diekspos nano (misalnya `<provider>/<model>`)
  - `api_key`: API key nano dari dashboard

Provider bisa dicampur: 9router-nano + provider langsung bersamaan.

### Plugin agen Browser (opsional)

Plugin Browser Agent membuat Loka bisa membuka halaman web lewat Chrome
yang sudah ada — via ADB + CDP di HP, atau Chrome lokal dengan remote
debugging di desktop/VPS. Tanpa Chromium/Node/Playwright.

**Pasang:** Web UI → menu Plugin → cari **Browser Agent** → Install.
Tidak perlu restart server. Setelah terpasang, skill `browser` muncul
dan `/browser` bisa dipakai.

**Syarat:**

- **HP (Chrome Android):** Android 11+ dengan debug nirkabel diaktifkan
  sekali (Pengaturan → Opsi Developer). Pairing sekali, lalu connect
  dan forward:

```bash
adb pair 127.0.0.1:<port-pairing> <kode>
adb connect 127.0.0.1:<port-debug>
adb forward tcp:9222 localabstract:chrome_devtools_remote
```

  Port debug berubah setiap kali debug nirkabel di-restart — baca port
  baru dari menu debug nirkabel. Panduan lengkap 3 langkah:
  [`CHROME-ANDROID-TEST.md`](CHROME-ANDROID-TEST.md). Cabut forward
  kalau selesai: `adb forward --remove tcp:9222`.

- **Desktop / VPS:** jalankan Chrome dengan `--remote-debugging-port=9222`;
  Loka terhubung ke `127.0.0.1:9222` langsung (tanpa ADB).

**Tes:** `curl http://127.0.0.1:9222/json/version` harus mengembalikan JSON
Chrome; lalu `POST /api/browser/ensure` (header `X-Loka-Key`) harus
mengembalikan `{"ok": true, "browser": "Chrome/..."}` — atau di Termux,
`python3 agent/chrome_android.py ensure`.

**Batas:** tolak download, field password, dan URL lokal; maks 3 putaran,
8 aksi per blok, 120 detik.

## Memperbarui Loka

### Memeriksa update

Loka membandingkan `VERSION` lokal dengan file `VERSION` di root repo
GitHub — repo diisi di Pengaturan → Data & Backup → kartu "Update
Loka" (mis. `Hunters-z/Project-Loka`). Kalau ada versi baru, badge
**"Update vX.Y.Z"** muncul di kiri atas; klik badge untuk membuka kartu
update. Pengecekan ulang maks 1 jam sekali; tombol **"Cek Update"**
memaksa cek baru. Tidak ada update otomatis — Loka tidak pernah
mengunduh dan memasang update sendiri.

### Update via git pull (disarankan)

```bash
cd Project-Loka
git pull
```

Lalu restart server: hentikan server (Ctrl+C), lalu jalankan lagi
dengan `LOKA_API_KEY` yang sama seperti saat instalasi:

```bash
LOKA_API_KEY='key-yang-sama' LOKA_PORT=8088 python3 agent/server.py
```

### Update via ZIP

1. Unduh ZIP terbaru dari https://github.com/Hunters-z/Project-Loka.
2. Ekstrak, lalu timpa file Loka yang lama — KECUALI direktori `data/`.
3. Pertahankan `data/` supaya tidak ada yang hilang:
   `data/providers.json` (provider + API key), `data/memory/`,
   `data/workflow/`, `data/plugins.json`. API key server
   (`LOKA_API_KEY`) tidak ada di file — dia ada di perintah jalankan.
4. Restart server seperti di atas.

### Termux

Sama seperti git pull di atas; untuk restart, hentikan server (Ctrl+C
di Termux) lalu jalankan lagi perintah yang sama.

### Verifikasi

Footer Web UI menampilkan versi baru ("Loka Muse vX.Y.Z …") dan badge
update hilang setelah cek ulang.

### Catatan

Rilis perbaikan UI terbaru ini tetap versi 1.1.0, jadi badge update
TIDAK muncul untuknya — update kali ini manual via `git pull`. Mulai
rilis berikutnya yang menaikkan nomor versi, badge akan muncul seperti
biasa.

## Pemecahan masalah

### Server berhenti saat Termux di latar belakang

Android membekukan aplikasi yang di-background (Doze / optimasi
baterai / app standby), jadi server ikut berhenti walau Termux masih
tampak jalan. Yang harus dilakukan:

1. Jalankan server lewat `bash loka_android.sh` (bukan langsung
   `python3 agent/server.py`). Script itu memasang `termux-wake-lock`
   sebelum server start dan melepasnya saat server berhenti — butuh
   paket `termux-api` terpasang (`pkg install termux-api`). Tanpa
   `termux-wake-lock`, script tetap jalan tapi tanpa perlindungan.
2. Matikan optimasi baterai untuk Termux: Pengaturan → Aplikasi →
   Termux → Baterai → **Tanpa batasan** (Unrestricted).
3. Kunci Termux di layar recent apps (ikon kunci/gembok) supaya tidak
   disapu saat membersihkan aplikasi.
4. Di HP Xiaomi / Oppo / Vivo / Samsung yang agresif mematikan
   aplikasi background, aktifkan juga izin **autostart** / **jalan di
   latar belakang** untuk Termux bila ada di pengaturan.

Wake lock bukan jaminan mutlak — Android tetap bisa membunuh proses
dalam kondisi ekstrem (mis. memori habis). Progres workflow/scheduler
yang berhenti saat server mati akan lanjut saat server jalan lagi
(jadwal yang terlewat ≤ 60 menit tetap dikejar).

### "API Key Salah" / gagal unauthorized

Artinya kunci di browser (`localStorage loka_api_key`) tidak cocok
dengan `LOKA_API_KEY` yang dipakai saat server di-start. Sejak
perbaikan ini, UI otomatis meminta kunci ulang begitu server menjawab
401: kunci lama dibuang, muncul prompt kunci baru, lalu panggilan yang
gagal dicoba ulang sekali. Bila prompt dibatalkan, tidak ada loop —
muat ulang halaman untuk mencoba lagi. Pastikan key yang dimasukkan
sama persis dengan `LOKA_API_KEY` di perintah start server. Server
yang di-start tanpa `LOKA_API_KEY` tetap terbuka tanpa prompt.

### Chat ke Gemini terasa lama

Diukur: Loka sendiri hanya menambah ~5 ms per chat — waktunya habis
di jaringan/provider (internet ke Gemini, atau hop 9router-nano bila
dipakai). Pastikan server tidak sedang dibekukan Android (lihat
bagian di atas) dan provider yang dipakai memang merespons; tombol
"Test API" di pengaturan provider menampilkan latensi asli provider.
Endpoint Gemini native (`.../v1beta` tanpa `/openai`) kini jalan di
chat seperti di Test API (sebelumnya 404 — sudah diperbaiki);
endpoint OpenAI-compatible `.../v1beta/openai` tetap jalan. Bila
provider tidak merespons sama sekali (mis. router beku), Loka gagal
cepat ~10 detik lalu pindah ke provider berikutnya; provider lambat
tapi merespons tetap diberi waktu baca 60 detik.

### Restart / Matikan Gateway

Pengaturan → Data & Backup → kartu **Server** punya dua tombol (keduanya
minta konfirmasi dulu):

- **Restart Gateway** — server berhenti sebentar lalu nyala lagi di
  tempat (PID tetap, kunci dan data sama, chat tersimpan di disk). UI
  menunggu server menjawab lagi (maks ~30 detik) lalu menampilkan
  "Gateway nyala lagi". Bila server tidak kembali, cek Termux apakah
  proses masih jalan.
- **Matikan Gateway** — server berhenti total; Web UI tidak bisa dipakai
  lagi sampai server dinyalakan ulang. Untuk menyalakan lagi, jalankan
  di Termux dari folder Loka Muse: `./loka_android.sh`, lalu buka
  `http://127.0.0.1:8088`.

Kedua aksi memakai endpoint `POST /api/server/restart` dan
`POST /api/server/shutdown` yang wajib pakai kunci `X-Loka-Key` yang
sama seperti endpoint `/api` lain.

## Konfigurasi

| Pengaturan | Cara | Keterangan |
|---|---|---|
| `LOKA_API_KEY` | env var | Kunci semua `/api/*` kecuali `/api/status` (header `X-Loka-Key` atau `Authorization: Bearer <key>`). Tanpa key, API tetap terbuka di localhost + peringatan di log. UI meminta key sekali lalu menyimpannya di localStorage; bila key salah, server menjawab 401 dan UI meminta key ulang (lihat Pemecahan masalah). |
| `LOKA_PORT` | env var | Port server, default `8088`. |
| Provider | Web UI atau `data/providers.json` | Tiap entri: `base_url`, `model`, `api_key`, `enabled: true`. Bisa dicampur: 9router-nano + langsung ke Groq/OpenRouter/DeepSeek. Failover berurutan otomatis kalau satu gagal (termasuk 429/kuota). Routing bertingkat: `tier` (`capable`/`cheap`) + `priority`. |
| Telegram | Tab Workflow → kartu Telegram | Isi bot token (dari @BotFather) + chat ID. Tanpa itu workflow tetap jalan; digest tersimpan ke file. |
| Gemini | Provider OpenAI-compatible | Endpoint `https://generativelanguage.googleapis.com/v1beta/openai`, model `gemini-3.5-flash-lite` teruji jalan. |

## Fitur

### Chat

- Multi-provider + failover berurutan, routing bertingkat, riwayat 10
  pesan terakhir, system prompt + temperature dari pengaturan.
- Ledger token: tiap chat dicatat ke `data/usage.jsonl` (tanggal,
  provider, model, token); ringkasan di `GET /api/usage`.
- Lampiran file nyata: isi file teks dibaca (maks 100 KB/file, total
  200 KB, maks 5 file); file bukan teks tetap cuma nama + ukuran.
- Mode eksekusi: **Chat** (jawab sekali, tanpa alat), **Research**
  (alat web saja), **Autonomous** (putaran penuh semua alat).

### Skill

Skill dari file `data/skills/*.md`, dibaca progresif. 3 skill bawaan:

| Skill | Pakai | Fungsi | Pembuat |
|---|---|---|---|
| `coding` | otomatis / `/coding` | Baca + edit file project | Loka Muse |
| `persona-agent` | `/persona-agent` | Membangun fitur: pahami → baca file → rencana singkat → patch per baris → laporkan + cara tes | Loka Muse |
| `workflow-digest` | otomatis | Cara kerja digest RSS + workflow | Loka Muse |

Plus `browser` dan `webfetch` kalau pluginnya dipasang (keduanya buatan Loka Muse).

Skill tambahan — pembuatnya dicantumkan di Skill Library (Pengaturan) sebagai bentuk penghargaan:

| Skill | Pembuat |
|---|---|
| 13 sub-skill superpowers (`brainstorming`, `writing-plans`, `executing-plans`, `test-driven-development`, `systematic-debugging`, `verification-before-completion`, `subagent-driven-development`, `dispatching-parallel-agents`, `finishing-a-development-branch`, `using-git-worktrees`, `writing-skills`, `requesting-code-review`, `receiving-code-review`) | obra — [github.com/obra/superpowers](https://github.com/obra/superpowers) |
| `security-audit` | Cloudflare — [github.com/cloudflare/security-audit-skill](https://github.com/cloudflare/security-audit-skill) |
| `hallmark` | Nutlope — [github.com/Nutlope/hallmark](https://github.com/Nutlope/hallmark) |
| `frontend-design` | Anthropic — [github.com/anthropics/skills](https://github.com/anthropics/skills) |
| `anti-slop` | miqdadbadjuber — [github.com/miqdadbadjuber/anti-slop](https://github.com/miqdadbadjuber/anti-slop) |
| `humanizer` | blader — [github.com/blader/humanizer](https://github.com/blader/humanizer) |
| `architecture-diagram-generator` | cocoon-ai — [github.com/cocoon-ai/architecture-diagram-generator](https://github.com/cocoon-ai/architecture-diagram-generator) |
| `caveman` | JuliusBrussee — [github.com/JuliusBrussee/caveman](https://github.com/JuliusBrussee/caveman) |
| `ponytail` | DietrichGebert — [github.com/DietrichGebert/ponytail](https://github.com/DietrichGebert/ponytail) |

- **Auto-skill**: server mendeteksi niat dari isi pesan (bangun kode →
  persona-agent + coding; jawab singkat → caveman; dst). Panggilan
  eksplisit `/slug` selalu menang dan tunggal.
- **Loka Agent**: satu agent bawaan (persona-agent + ponytail + caveman).

### Project

- **Project picker** (tombol "Project Aktif"): konteks project ditempel
  ke system prompt.
- **Baca + edit file project**: model minta isi file lewat blok
  ```` ```read ```` (maks 5 file, maks 3 putaran); edit itu PATCH per
  baris (blok ```` ```patch ````, teks lama harus cocok persis 1 kali).
  Tombol **Terapkan kode ke file project** menerapkan patch setelah
  konfirmasi — kartu approval di UI mengawal mutasi ini; versi lama
  jadi `.bak`. Di Telegram patch dikirim sebagai teks (terapkan dari
  Web UI).
- Batas: semua path di dalam folder project; file biner dan kredensial
  (.env/.pem/.key) ditolak.
- **Portfolio**: situs statis `projects/portfolio-loka/`,
  disajikan di `/projects/<nama>/`.

### Workflow (RSS digest terjadwal)

- Pipeline RSS → skor → format → Telegram / file / CSV; scheduler
  jalan di dalam server (thread), catch-up 60 menit kalau server
  sempat mati.
- Workflow bawaan: `ai-riset-harian` (07:00 WIB, TechCrunch AI + MIT
  Tech Review AI, top 5) dan `garapan-digest` (08:00 & 18:00 WIB,
  Google Alerts, skor + label WASPADA, top 8).
- Semua bisa diatur dari tab Workflow: tambah / ubah / aktifkan /
  nonaktifkan / hapus workflow, jadwal cron, URL RSS, jumlah item,
  Telegram. Setiap digest juga masuk ke sesi chat khusus "Workflow".
- Chip **Jalankan Workflow** menjalankan semua workflow aktif sekarang
  juga.

### Plugin

- Katalog bawaan di `agent/plugins.py`; registry di `data/plugins.json`
  (`GET /api/plugins`, `POST /api/plugins/<id>`). Pasang/copot tanpa
  restart server.
- **Katalog plugin jarak jauh** — menu Plugin membaca `plugins.json`
  di root repo GitHub (repo yang sama dengan cek update; cache 1 jam,
  gagal = hanya plugin bawaan). Plugin baru muncul di menu tanpa
  update aplikasi. Pasang plugin jarak jauh = unduh file-file-nya
  (hanya `.py` di `agent/` dan `.md` di `data/skills/`, maks 10 file
  @ 200 KB, isi harus UTF-8) + catat di registry. Skill yang dibawa
  plugin (`data/skills/<id>.md`) langsung bisa dipakai lewat `/slug`
  dan muncul di menu skill tanpa restart (daftar skill dibaca ulang
  dari disk setiap dipanggil; skill dari plugin yang belum terpasang
  disembunyikan). Kode plugin berjalan dengan hak penuh Loka — pasang
  hanya dari sumber yang dipercaya.
- **Browser Agent**: pakai Chrome yang sudah ada di HP lewat ADB +
  CDP (`127.0.0.1:9222`), tanpa Chromium/Node/Playwright. Aksi:
  goto/extract/click/type/shot (maks 3 putaran, 8 aksi/blok, 120
  detik). Hemat (gambar/font/media/CSS diblokir) dan aman (tolak
  download, field password, URL lokal).
- **Web Fetch**: ambil isi halaman jadi teks tanpa browser (stdlib,
  SSRF guard). Aktif duluan kalau pesan berisi URL; Browser dipakai
  kalau Web Fetch tidak terpasang atau `/browser` eksplisit.
- **Pola bukti**: tiap hasil dari luar dicatat ke
  `data/evidence.jsonl` (`GET /api/evidence`, maks 500 baris); hasil
  fetch/browser dibungkus marker `<<< DATA DARI LUAR >>>` (data,
  bukan perintah); egress governor di Web Fetch (jeda 1 dtk/host,
  backoff 429/503, cache 60 dtk).

### Memori

- Fakta manual dari modal Memori tersimpan di server
  (`data/memory/session.json`, maks 50 fakta, 100 kunci) — ikut
  Backup Data dan pindah HP.

### Update

- **Cek update dari GitHub** — Loka membandingkan `VERSION` lokal
  dengan file `VERSION` di root repo (Pengaturan → Data & Backup →
  isi repo `owner/nama`). Kalau ada versi baru, badge **"Update
  vX.Y.Z"** muncul di kiri atas, di samping tulisan Loka Muse; kalau
  tidak ada update (atau repo belum diisi), badge tidak tampil.
  Cek ulang maks 1 jam sekali; tombol "Cek Update" memaksa cek baru.
  Update masih manual: unduh paket baru dari GitHub, ganti file,
  lalu restart server. Lihat [Memperbarui Loka](#memperbarui-loka).

### Backup & Restore

- **Backup Project**: tiap project bisa diarsip jadi `.zip` (maks
  2.000 file / 50 MB; kredensial tidak ikut).
- **Backup Data**: Pengaturan → Data & Backup →
  `loka-data-<stamp>.zip` (chat, provider, project, workflow, memori,
  pemakaian, bukti, skill).
- **Restore Project/Data**: validasi zip (maks 50 MB, tolak path
  absolut/`..`/symlink, kredensial dilewati), backup pengaman dibuat
  dulu sebelum restore.

## Cara pakai

- Buka `http://127.0.0.1:8088` → chat seperti biasa. Chip cepat:
  Backup Project, Deep Research, Ringkas Chat Ini, Ringkasan Berita AI,
  Jalankan Workflow, Cek Status.
- Skill: ketik `/caveman`, `/ponytail`, `/persona-agent`, `/coding`,
  atau biarkan auto-skill mendeteksi dari isi pesan.
- Mode: pilih Chat / Research / Autonomous di atas kotak chat.
- Telegram: kirim pesan ke bot; hanya chat ID terdaftar yang dilayani.

## API

Semua `/api/*` butuh `X-Loka-Key` kecuali `/api/status`.

| Endpoint | Fungsi |
|---|---|
| `POST /api/chat` | Chat (mode, skill, project, lampiran) |
| `GET /api/status`, `GET /api/usage` | Kesehatan server, ringkasan token |
| `GET /api/providers`, `POST /api/providers/add|delete|priority` | Kelola provider |
| `GET /api/skills` | Daftar skill |
| `GET /api/plugins`, `POST /api/plugins/<id>` | Daftar / pasang / copot plugin |
| `GET /api/browser/status`, `POST /api/browser/ensure|stop`, `GET/POST /api/browser/config` | Browser agent |
| `GET /api/workflow/workflows`, `POST /api/workflow/run`, `GET /api/workflow/digest/<id>` | Workflow |
| `POST /api/projects/<id>/backup`, `.../restore` | Backup / restore project |
| `POST /api/backup/data`, `POST /api/backup/restore` | Backup / restore data |
| `GET/POST /api/memory`, `GET /api/evidence` | Memori, ledger bukti |

## Struktur file

```
agent/        # server.py, workflow_runner.py, telegram_gateway.py,
              # plugins.py, browser.py, webfetch.py, evidence.py, ...
web/          # Web UI (index.html + vendor lokal)
data/         # providers.json, plugins.json, memory/, workflow/, skills/
projects/     # project statis (portfolio)
```

## Backup & keamanan

- Server hanya listen di `127.0.0.1`; semua `/api/*` (kecuali
  `/api/status`) butuh `LOKA_API_KEY`.
- SSRF guard: fetch/RSS/browser menolak URL jaringan dalam; download +
  field password ditolak.
- File backup `.zip` berisi API key + token Telegram apa adanya —
  simpan baik-baik, jangan dibagikan.
- Loka tidak menjalankan shell dan tidak mengeksekusi migrasi DB —
  kalau diminta, model menulis rencana ke file, bukan mengeksekusinya.

## Yang TIDAK ada

- Tidak ada MCP; tidak ada konektor WhatsApp/Discord — digest cuma
  Telegram atau file.
- Tidak ada eksekusi shell / migrasi DB sungguhan.
- Tidak ada unduh + pasang update otomatis — cek update dari GitHub
  sudah ada (badge di kiri atas + kartu di Pengaturan → Data &
  Backup); kalau ada versi baru, unduh paketnya lalu ganti file dan
  restart. Katalog plugin jarak jauh sudah ada (menu Plugin membaca
  `plugins.json` dari repo).
- Tidak ada "Jadwal Tugas Otomatis" terpisah — penjadwalan yang jalan
  cuma Workflow.

## Riwayat perubahan

Lihat [`CHANGELOG.md`](CHANGELOG.md) — catatan perubahan per tanggal,
dari perbaikan awal sampai chip terakhir.
