# Loka Muse — Agen AI Ringan (Python Stdlib)

**Versi 1.2.0** (7 Desember 2026).

> English version: [README.en.md](README.en.md)

Loka Muse adalah agen AI ringan yang jalan di Termux (Android), VPS Linux,
atau server lokal. Tanpa model lokal bawaan dan tanpa dependensi: Loka
meneruskan chat ke provider API yang OpenAI-compatible — langsung ke
Groq, OpenRouter, Gemini, DeepSeek, dan sejenisnya, atau lewat
9router-nano (opsional, untuk multi-provider). Semua pengaturan lewat
Web UI di `http://127.0.0.1:8088`.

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

### 2. Buat API key (sekali saja)

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(24))"
```

### 3. Jalankan server

```bash
LOKA_API_KEY='key-dari-langkah-2' LOKA_PORT=8088 python3 agent/server.py
```

Server hanya listen di `127.0.0.1:8088` — akses dari luar butuh SSH
tunnel atau reverse proxy sendiri.

> Di Termux (HP Android) maupun VPS/Linux, perintahnya sama; yang
> beda hanya tempat menjalankannya.

> Di Termux, jalankan lewat `bash loka_android.sh` supaya server
> tetap jalan di latar belakang (memasang wake lock otomatis) — lihat
> "Pemecahan masalah" di bawah.

### 4. Buka Web UI

Buka `http://127.0.0.1:8088` dan masukkan key yang sama saat diminta.

### 5. Tambah provider langsung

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
tanpa nano (cukup langkah 5 di atas).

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
GitHub — repo diisi di Pengaturan → Data & backup → kartu "Update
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
di Termux) lalu jalankan lagi lewat script (supaya wake lock aktif):

```bash
LOKA_API_KEY='key-yang-sama' bash loka_android.sh
```

### Verifikasi

Footer Web UI menampilkan versi baru ("Loka Muse vX.Y.Z …") dan badge
update hilang setelah cek ulang.

### Catatan

Perubahan sejak 1.1.0 (workflow v2, /gambar + /video + /suara, chip
baru, perbaikan audit, konektor ADB `/buka`, ADB jadi plug-in yang
bisa dicopot, whitelist `adb`) kini dirilis sebagai versi 1.2.0, jadi
badge update MUNCUL untuk pengguna 1.1.0 — update via `git pull` seperti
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
"Tes API" di pengaturan provider menampilkan latensi asli provider.
Endpoint Gemini native (`.../v1beta` tanpa `/openai`) kini jalan di
chat seperti di Tes API (sebelumnya 404 — sudah diperbaiki);
endpoint OpenAI-compatible `.../v1beta/openai` tetap jalan. Bila
provider tidak merespons sama sekali (mis. router beku), Loka gagal
cepat ~10 detik lalu pindah ke provider berikutnya; provider lambat
tapi merespons tetap diberi waktu baca 60 detik.

### Restart / Matikan Gateway

Pengaturan → Data & backup → kartu **Server** punya dua tombol (keduanya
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
| `LOKA_ALLOWED_HOSTS` | env var | Host tambahan yang boleh mengakses server, dipisah koma, tanpa port (mis. `loka.contoh.com`). Default hanya loopback (`127.0.0.1`/`localhost`/`::1`): request dengan `Host`/`Origin` lain ditolak 403 (anti DNS-rebinding + CSRF ke server lokal). Isi ini hanya bila Loka di belakang reverse proxy/tunnel dengan nama host sendiri. |
| Provider | Web UI atau `data/providers.json` | Tiap entri: `base_url`, `model`, `api_key`, `enabled: true`. Bisa dicampur: 9router-nano + langsung ke Groq/OpenRouter/DeepSeek. Failover berurutan otomatis kalau satu gagal (termasuk 429/kuota). Routing bertingkat: `tier` (`capable`/`cheap`) + `priority`. |
| Telegram | Tab Workflow → kartu Telegram | Isi bot token (dari @BotFather) + chat ID. Tanpa itu workflow tetap jalan; digest tersimpan ke file. Gateway membaca ulang config secara berkala, jadi mengisi token tidak perlu restart server. |
| Gemini | Provider OpenAI-compatible | Endpoint `https://generativelanguage.googleapis.com/v1beta/openai`, model `gemini-3.5-flash-lite` teruji jalan. |

## Fitur

### Chat

- Multi-provider + failover berurutan, routing bertingkat, riwayat 10
  pesan terakhir, system prompt + temperature dari pengaturan.
- Ledger token: tiap chat dicatat ke `data/usage.jsonl` (tanggal,
  provider, model, token); ringkasan di `GET /api/usage`.
- Lampiran file nyata: isi file teks dibaca (maks 100 KB/file, total
  200 KB, maks 5 file); file bukan teks tetap cuma nama + ukuran.
- Mode eksekusi: **Chat** (jawab sekali, tanpa alat), **Riset**
  (alat web saja), **Otonom** (putaran penuh semua alat).
- Provider diatur dari Pengaturan → API Provider: nama, model, dan
  endpoint tiap provider tampil dan bisa diedit lalu disimpan ke
  server tanpa edit JSON. Status "terhubung" hanya tampil sesudah
  tombol Tes API berhasil pada sesi itu; provider yang belum dites
  ditandai apa adanya.
- Panel Artifact di Inspector hanya muncul bila balasan agent berisi
  blok kode nyata; tidak ada artifact contoh statis.

### Tema Tampilan (Terang / Gelap)

- Ganti tema lewat tombol matahari/bulan di header atau
  **Pengaturan → Perilaku agent → Tema Tampilan** — berlaku untuk
  semua halaman (chat, provider, Skill Library, Workflow,
  pengaturan, modal), tanpa reload. Tema baru menyebar sebagai
  lingkaran dari tombol yang diklik (circular reveal, View
  Transitions API, animasi clip-path murni CSS): desktop 300ms,
  mobile (≤640px) 550ms dengan ease-out yang lebih landai supaya
  mulus di GPU HP — selama reveal di mobile blur backdrop modal
  dimatikan sesaat dan animasi berulang dijeda. Bila browser tidak
  mendukungnya atau `prefers-reduced-motion` aktif, tema berganti
  seketika tanpa animasi.
- Pilihan tersimpan di browser (`localStorage` `loka_theme`);
  sebelum pernah memilih, tema mengikuti preferensi sistem.

### Bahasa Antarmuka (Indonesia / English)

- Ganti bahasa di **Pengaturan → Perilaku agent → Bahasa
  Antarmuka** (tombol "ID" / "EN") — seketika, tanpa reload. Pilihan
  tersimpan di browser (`localStorage` `loka_lang`) dan bertahan setelah
  reload.
- Yang diterjemahkan: menu, tombol, label, placeholder, pesan toast,
  dialog konfirmasi/pertanyaan Web UI, dan tab Workflow. Yang TIDAK diterjemahkan
  (sengaja): isi chat dari model, deskripsi skill, digest workflow, serta
  nama project, workflow, dan provider.

### Skill

Skill dari file `data/skills/*.md`, dibaca progresif. 7 skill bawaan (selama plug-in ADB terpasang):

| Skill | Pakai | Fungsi | Pembuat |
|---|---|---|---|
| `coding` | otomatis / `/coding` | Baca + edit file project | Loka Muse |
| `persona-agent` | `/persona-agent` | Membangun fitur: pahami → baca file → rencana singkat → patch per baris → laporkan + cara tes | Loka Muse |
| `workflow-digest` | otomatis | Cara kerja digest RSS + workflow | Loka Muse |
| `gambar` | `/gambar <prompt>` | Buat gambar dari teks (OpenRouter/Gemini, fallback Pollinations gratis) | Loka Muse |
| `video` | `/video <prompt>` | Buat video pendek dari teks (Gemini Veo/OpenRouter) | Loka Muse |
| `voice-generation` | `/suara <teks>` | Bacakan teks jadi suara (Gemini/OpenRouter/Groq, fallback Microsoft Edge TTS gratis) | Loka Muse |
| `adb` | `/buka <nama aplikasi>` | Buka aplikasi yang diizinkan di HP lewat ADB | Loka Muse |

`adb`, `browser`, dan `webfetch` adalah skill dari plugin (ketiganya buatan Loka Muse). `adb` terpasang bawaan — bisa dicopot dari menu Plugin; `browser` dan `webfetch` harus dipasang dulu.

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
- **Loka Muse**: satu agent bawaan (persona-agent + ponytail + caveman).

### Gambar (`/gambar`)

- Buat gambar dari teks: `/gambar <prompt> [--ukuran 1024x1024]` — ditangani server tanpa LLM dan tanpa kuota token chat. Hasil tampil di chat (Web UI + Telegram) dan tersimpan di `data/images/<tanggal>/`.
- Backend berurutan: **OpenRouter** (model default `google/gemini-2.5-flash-image`) → **Gemini** via endpoint OpenAI-compatible (model default `gemini-2.5-flash-image`) → **Pollinations** gratis (model `flux`, tanpa key) kalau keduanya tidak tersedia/gagal. Watermark kecil Pollinations tetap muncul di hasil gratis. Backend yang dipakai selalu dilaporkan di balasan.
- Batas: hasil PNG/JPG; tidak bisa mengedit gambar yang sudah ada; wajah orang nyata jangan dibuat/diedit tanpa foto referensi. Prompt maks 1000 karakter (lebih dari itu ditolak, bukan dipotong); maks 1 gambar per 30 detik per chat dan maks 2 gambar dibuat bersamaan. Kalau hasilnya dari Pollinations gratis, balasan menuliskan itu secara eksplisit (prompt terkirim ke pihak ketiga). Chip **Gambar** di bawah kotak chat mengisi `/gambar ` ke kotak chat — tinggal ketik deskripsi lalu kirim. Gambar di `data/images/` dihapus otomatis setelah 30 hari. Satu `/gambar` dibatasi total 300 detik (semua backend + retry + fallback); timeout gateway Telegram menyesuaikan ke 330 detik. Di Telegram, disclosure Pollinations dipertahankan di caption meski prompt panjang.

### Video (`/video`)

- Buat video pendek dari teks: `/video <prompt>` — ditangani server tanpa LLM. Video dibuat di background (1–6 menit). Begitu selesai, hasilnya muncul sebagai pesan baru di chat Web UI (Web UI menanyakan status job tiap 10 detik, sampai ~7 menit) dan dikirim juga lewat Telegram. Durasi `--durasi 4|6|8` detik (default 8), rasio `--rasio 16:9|9:16` (default landscape).
- Backend berurutan: **Gemini Veo** (model default `veo-3.1-fast-generate-preview`, dipakai dulu — key Gemini paduka sudah ada) → **OpenRouter** (model default `google/veo-3.1-fast`) kalau Gemini gagal. Butuh key provider yang mendukung video; tidak ada jalur gratis. Hasil tersimpan di `data/videos/<tanggal>/`.
- Batas: `--model` divalidasi ketat (Gemini hanya ID Veo `veo-...`, OpenRouter hanya format `provider/model`); maksimal 2 video dibuat bersamaan — perintah ketiga ditolak sampai ada slot kosong. Prompt maks 1000 karakter (lebih dari itu ditolak sebelum job dimulai). Video lama di `data/videos/` dihapus otomatis setelah 30 hari. Web UI berhenti menunggu setelah ~7 menit atau kalau pengguna pindah sesi — video yang jadi sesudah itu tetap dikirim lewat Telegram. Chip **Video** di bawah kotak chat mengisi `/video ` ke kotak chat — tinggal ketik deskripsi lalu kirim.

### Suara (`/suara`)

- Bacakan teks jadi suara: `/suara <teks> [--suara ardi|gadis]` — ditangani server tanpa LLM dan tanpa kuota token chat. Hasil tampil sebagai pemutar audio di chat (Web UI + Telegram) dan tersimpan di `data/audio/<tanggal>/`.
- Suara: `ardi` (laki-laki, default) atau `gadis` (perempuan); bisa juga nama voice provider langsung (mis. `alloy`, `Fritz-PlayAI`, `Kore`, `id-ID-ArdiNeural`).
- Backend berurutan: **Gemini** native TTS (model default `gemini-2.5-flash-preview-tts`, dipakai dulu — key Gemini paduka sudah ada) → **OpenRouter** (model default `openai/gpt-4o-mini-tts-2025-12-15`) → **Groq** (model default `playai-tts`) → **Microsoft Edge TTS** gratis (voice default `id-ID-ArdiNeural`, tanpa key) kalau ketiganya tidak tersedia/gagal. Endpoint OpenAI-compatible Gemini TIDAK mendukung TTS, jadi jalur Gemini memakai endpoint native. Backend yang dipakai selalu dilaporkan di balasan.
- Batas: teks maks 1000 karakter per perintah; hanya teks-ke-suara — BUKAN transkripsi suara-ke-teks dan BUKAN kloning suara orang. Nama voice hanya huruf, angka, `-`, `_`, `.` (maks 80 karakter); satu perintah suara dibatasi total 180 detik (semua backend + retry); maks 2 sintesis bersamaan dan jeda min. 5 detik per chat. Chip **Suara** di bawah kotak chat mengisi `/suara ` ke kotak chat — tinggal ketik teks lalu kirim. Audio di `data/audio/` dihapus otomatis setelah 30 hari. Edge TTS hanya mendapat jatah maks 60 detik dari sisa anggaran 180 detik.

### Buka Aplikasi HP (`/buka`)

- Buka aplikasi yang sudah diizinkan di HP lewat ADB (debug nirkabel): `/buka <nama aplikasi>` — ditangani server tanpa LLM dan tanpa kuota token chat. Daftar aplikasi dikelola dari Web UI (Pengaturan → Aplikasi HP yang Boleh Dibuka (ADB)): nama + nama paket Android (mis. `com.spotify.music`).
- **Plugin yang bisa dicopot.** `/buka` adalah plugin (menu Plugin → Buka Aplikasi (ADB)), terpasang bawaan. Kalau dicopot: perintah `/buka` diteruskan ke chat LLM biasa (pakai token, tidak membuka apa-apa), endpoint `/api/adb/*` menolak 404, seksi Pengaturan dan kunci whitelist `adb` hilang; pasang ulang mengembalikan semuanya, kecuali pilihan whitelist sesi yang harus diatur ulang. Daftar aplikasi yang diizinkan (`data/adb_apps.json`) tetap tersimpan saat dicopot.
- **Persetujuan dulu, baru dibuka.** Perintah `/buka` tidak langsung meluncurkan — Web UI menampilkan kartu persetujuan (tool `adb`, High Risk) dan aplikasi baru dibuka setelah user menyetujui di kartu itu. Blok ```` ```adb-launch ```` dari model menampilkan tombol **Buka di HP** dengan alur yang sama. Kunci whitelist `adb` di Pengaturan membuat peluncuran berikutnya langsung jalan tanpa kartu (pilihan user sendiri).
- Prasyarat di HP (sama seperti konektor Browser): `android-tools` terpasang (`pkg install android-tools`), Debug Nirkabel menyala, sudah `adb pair` + `adb connect 127.0.0.1:<port>` sekali. Status ADB (terpasang/terhubung) terlihat di bagian yang sama di Pengaturan.
- Batas: hanya aplikasi dari daftar yang diizinkan — id/nama di luar daftar ditolak dengan balasan teks (tanpa peluncuran; HTTP 400 hanya di `POST /api/adb/launch` untuk id tak dikenal); nama sebagian diterima kalau cuma satu yang cocok, kalau beberapa yang cocok server meminta nama lengkapnya. Peluncuran dijeda min. 10 detik per chat + kunci API — stempel jeda hanya ditulis kalau peluncuran berhasil; yang gagal boleh dicoba lagi langsung. Plus batas maks 6 peluncuran per menit per kunci API — ganti chat tidak menambah jatah. Di Telegram, `/buka` hanya membalas teks — peluncuran harus disetujui dari Web UI Loka.
- Keamanan: modul `agent/adb_apps.py` TIDAK menyediakan shell umum — hanya dua sub-perintah `adb shell` yang tetap (`pm list packages <paket>` untuk cek terpasang, `monkey -p <paket> -c android.intent.category.LAUNCHER 1` untuk meluncurkan), dengan paket yang lolos regex Android dan argumen list (tanpa `shell=True`). Ini satu-satunya pengecualian dari "Loka tidak menjalankan shell" (lihat Keamanan).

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

- Pipeline RSS → filter → skor → ambil isi → ringkas AI → kondisi →
  format → Telegram / file / CSV; scheduler jalan di dalam server
  (thread), catch-up 60 menit kalau server sempat mati.
- Node yang didukung: `schedule`, `rss`, `merge`, `filter` (saring
  kata kunci include/exclude + skor minimum), `dedupe_top`, `score`,
  `webfetch` (ambil isi artikel, maks 1 MB, jadi teks polos), `http`
  (ambil JSON dari URL API, GET/POST + header custom, jadi item lewat
  `items_path`), `llm` (ringkas tiap item lewat provider yang aktif),
  `condition` (hitung flag dari skor / ringkasan / kata kunci),
  `format` (template `"ai"`, `"garapan"`, atau `"daftar"`),
  `telegram`, `csv`, `file`.
- Step boleh membawa `"if": "<flag>"` atau `"unless": "<flag>"` —
  step dilewati kalau kondisinya tidak terpenuhi. Flag `has_items`
  selalu tersedia; flag lain dibuat node `condition`.
- Workflow bawaan: `ai-riset-harian` (07:00 WIB, TechCrunch AI + MIT
  Tech Review AI, top 5), `garapan-digest` (08:00 & 18:00 WIB,
  Google Alerts, skor + label WASPADA, top 8), `riset-ai-pintar`
  (07:30 WIB: RSS → filter topik non-AI → skor top 5 → ambil isi →
  ringkas AI → kirim Telegram hanya kalau ada ringkasan), dan
  `pantau-harga-kripto` (08:00 & 20:00 WIB: harga bitcoin/ethereum/
  solana dari CoinGecko lewat node `http` → format `"daftar"` →
  Telegram).
- Tab Workflow menampilkan diagram alur tiap workflow (kotak node +
  panah penghubung, cabang kondisi berlabel): alur utama
  ke samping, sumber RSS paralel dan cabang kondisi turun ke lane
  bawah; geser ke samping untuk melihat seluruh alur. Node bisa
  digeser (posisi tersimpan di server) dan disambung lewat handle
  output untuk menyusun ulang urutan step; tombol "Atur Ulang
  Posisi" mengembalikan layout otomatis.
- Provider LLM untuk node `llm`: provider yang dipilih di step,
  lalu `llm.provider` di `data/workflow/config.json`, lalu provider
  enabled pertama di Pengaturan. Kalau tidak ada provider aktif,
  step `llm` dilewati dan workflow tetap jalan.
- Semua bisa diatur dari tab Workflow: tambah / ubah / aktifkan /
  nonaktifkan / hapus workflow, jadwal cron, URL RSS, jumlah item,
  filter, provider/model LLM, kondisi, Telegram. Setiap digest juga
  masuk ke sesi chat khusus "Workflow".
- Menjalankan workflow: tombol **Jalankan** di tiap workflow pada tab Workflow (atau tunggu jadwal cron).
- Pengaman: node `llm` memakai system prompt default yang mengabaikan
  instruksi di dalam artikel dan isi artikel dibungkus delimiter;
  respons provider node `llm` dibatasi 1 MB; URL di ringkasan yang
  bukan link item dibuang (termasuk domain telanjang dan URL ber-skema
  huruf besar); judul/snippet/link dari sumber luar dinormalisasi
  satu baris supaya tidak bisa menyamar jadi baris digest; nilai CSV
  yang diawali formula (`=`, `+`, `-`, `@`, `|`, `%`, setelah spasi
  atau `\x0b`/`\x0c`/nbsp/BOM) dinetralisasi; URL di log daemon
  disamarkan query string-nya (juga userinfo/fragment/token di path);
  `min_score` diklem 0–13 di runner (bukan hanya di endpoint); cron
  divalidasi per kolom (nilai di luar rentang ditolak saat dibuat);
  posisi node di diagram diklem maks 10000; redirect 307/308
  lintas-host yang membawa body ditolak; header sensitif (termasuk
  `X-Auth-Token` dkk) dibuang saat redirect lintas-host.
- Kontrak `order` + `layout` (POST `/api/workflow/workflows/<id>`):
  bila satu request mengirim `order` dan `layout` bersamaan, server
  me-remap layout **tersimpan** sendiri mengikuti `order` dan
  mengabaikan `layout` dari body (hasil remap dibersihkan/diklem
  ulang). `layout` dari body hanya dipakai bila tanpa `order` (geser
  node / reset posisi). Jadi klien tidak perlu menghitung ulang
  posisi node ke indeks baru — server yang melakukannya; klien yang
  mengirim layout berindeks lama bersama `order` tetap mendapat
  posisi node yang benar.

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
  hanya dari sumber yang dipercaya. File plugin hanya diunduh dari
  host katalog resmi (`raw.githubusercontent.com`); URL absolut ke
  host lain ditolak, redirect ke host lain juga ditolak, dan plugin
  jarak jauh tidak boleh menimpa modul inti Loka (`agent/server.py`
  dan kawan-kawannya) — plugin membawa modulnya sendiri.
- **Browser Agent**: pakai Chrome yang sudah ada di HP lewat ADB +
  CDP (`127.0.0.1:9222`), tanpa Chromium/Node/Playwright. Aksi:
  goto/extract/click/type/shot (maks 3 putaran, 8 aksi/blok, 120
  detik). Hemat (gambar/font/media/CSS diblokir) dan aman (tolak
  download, field password, URL lokal).
- **Web Fetch**: ambil isi halaman jadi teks tanpa browser (stdlib,
  SSRF guard). Aktif duluan kalau pesan berisi URL; Browser dipakai
  kalau Web Fetch tidak terpasang atau `/browser` eksplisit.
- **Buka Aplikasi (ADB)**: buka aplikasi yang diizinkan di HP lewat
  ADB (perintah `/buka`, lihat [Buka Aplikasi HP](#buka-aplikasi-hp-buka)).
  Terpasang bawaan — plugin ini dulu built-in, jadi tetap aktif kecuali
  dicopot dari menu Plugin. Kalau dicopot, `/buka` + endpoint
  `/api/adb/*` + seksi Pengaturannya + kunci whitelist `adb` tidak
  aktif; file plugin tetap tersimpan di project dan pasang ulang
  mengembalikan semuanya, kecuali pilihan whitelist sesi yang harus
  diatur ulang.
- **Pola bukti**: tiap hasil dari luar dicatat ke
  `data/evidence.jsonl` (`GET /api/evidence`, maks 500 baris); hasil
  fetch/browser dibungkus marker `<<< DATA DARI LUAR >>>` (data,
  bukan perintah); egress governor di Web Fetch (jeda 1 dtk/host,
  backoff 429/503, cache 60 dtk).

### Memori

- Fakta manual dari modal Memori tersimpan di server
  (`data/memory/session.json`, maks 50 fakta, 100 kunci) — ikut
  Backup Data dan pindah HP.

### Backup & Restore

- **Backup Project**: tiap project bisa diarsip jadi `.zip` (maks
  2.000 file / 50 MB; kredensial tidak ikut).
- **Backup Data**: Pengaturan → Data & backup →
  `loka-data-<stamp>.zip` (chat, provider, project, workflow, memori,
  pemakaian, bukti, skill). API key provider serta token/chat ID
  Telegram diredaksi dari arsip — isi ulang di Pengaturan setelah
  restore.
- **Restore Project/Data**: validasi zip (maks 50 MB, tolak path
  absolut/`..`/symlink, kredensial dilewati), backup pengaman dibuat
  dulu sebelum restore.

## Cara pakai

- Buka `http://127.0.0.1:8088` → chat seperti biasa. Chip cepat:
  Backup Project, Cek Status, Gambar, Suara, Video.
- Skill: ketik `/caveman`, `/ponytail`, `/persona-agent`, `/coding`,
  atau biarkan auto-skill mendeteksi dari isi pesan.
- Mode: pilih Chat / Riset / Otonom di atas kotak chat.
- Skill Library punya pencarian nama/perintah/isi; nama kreator skill
  hanya ditampilkan di Library.
- Telegram: kirim pesan ke bot; hanya chat ID terdaftar yang dilayani.

## API

Semua `/api/*` butuh `X-Loka-Key` kecuali `/api/status`.

| Endpoint | Fungsi |
|---|---|
| `POST /api/chat` | Chat (mode, skill, project, lampiran) |
| `GET /api/video/job/<id>` | Status job video (dipakai Web UI untuk menampilkan hasil) |
| `GET /api/status`, `GET /api/usage` | Kesehatan server, ringkasan token |
| `GET /api/providers`, `POST /api/providers/add|delete|priority` | Kelola provider |
| `GET /api/skills` | Daftar skill |
| `GET /api/plugins`, `POST /api/plugins/<id>` | Daftar / pasang / copot plugin |
| `GET /api/browser/status`, `POST /api/browser/ensure|stop`, `GET/POST /api/browser/config` | Browser agent |
| `GET /api/adb/status`, `GET/POST /api/adb/apps`, `POST /api/adb/launch` | Buka aplikasi HP via ADB (404 kalau plugin ADB dicopot) |
| `GET /api/workflow/workflows`, `POST /api/workflow/run`, `GET /api/workflow/digest/<id>` | Workflow |
| `POST /api/server/restart`, `POST /api/server/shutdown` | Restart / matikan gateway |
| `POST /api/projects/<id>/backup`, `.../restore` | Backup / restore project |
| `POST /api/backup/data`, `POST /api/backup/restore` | Backup / restore data |
| `GET/POST /api/memory`, `GET /api/evidence` | Memori, ledger bukti |

## Struktur file

```
agent/        # server.py, workflow_runner.py, telegram_gateway.py,
              # plugins.py, plugin_catalog.py, browser.py, webfetch.py,
              # adb_apps.py, evidence.py, image_gen.py, video_gen.py,
              # voice_gen.py, providers_api.py, projects_api.py,
              # files_api.py, skills.py, mem.py, models.py,
              # chrome_android.py, update_check.py
web/          # Web UI (index.html + vendor lokal: Alpine, Tailwind,
              # Lucide, font, GSAP, Motion, Lenis — semua offline)
data/         # providers.json, plugins.json, adb_apps.json, memory/, workflow/, skills/
projects/     # project statis (portfolio)
plugins.json  # katalog plugin jarak jauh
```

Animasi Web UI memakai GSAP 3.15.1 (lisensi standar GSAP),
Motion 15.0.3 (MIT), dan Lenis 1.3.32 (MIT), disalin dari paket
npm resmi ke `web/vendor/` (tanpa CDN, tetap jalan offline).
Satu sistem motion premium untuk semua gerak: ease-out
`cubic-bezier(0.22, 1, 0.36, 1)`, durasi 200–300ms, stagger 50ms
antar elemen (poster empty state, nav sidebar, chip, isi modal,
entrance GSAP header/sidebar/composer dock, kartu composer via
Motion). Semua tombol mengecil ke skala 0,96 saat ditekan dan
kembali dengan easing spring `cubic-bezier(0.34, 1.56, 0.64, 1)`
260ms saat dilepas; tombol nonaktif tidak bergerak. Modal dan
popover (provider, lampiran, menu `/skill`) muncul dari tombol
yang diklik — titik asal di tombol itu, circular clip membesar
dari sana selama 280ms — sekeluarga dengan circular reveal ganti
tema (desktop 300ms, mobile 550ms dari tombol toggle, lihat Tema
Tampilan). Semua
gerak itu, termasuk skala tekan tombol, mati total saat
`prefers-reduced-motion`. Layout Loka fixed `h-dvh` dengan scroll
internal (chat/sidebar/inspector) sehingga window tidak scroll:
Lenis dan ScrollTrigger terpasang tetapi hanya aktif bila window
benar-benar bisa scroll, dan container chat ditandai
`data-lenis-prevent` agar tidak pernah di-hijack.

## Backup & keamanan

- Server hanya listen di `127.0.0.1` dan hanya menerima request
  dengan `Host` loopback (atau host di `LOKA_ALLOWED_HOSTS`);
  `Origin` browser dari situs lain ditolak. Semua `/api/*` (kecuali
  `/api/status`) butuh `LOKA_API_KEY`, dan unduhan `/backups/` juga
  butuh kunci yang sama (Web UI mengunduhnya lewat fetch + kunci,
  bukan tautan polos).
- **LOKA_API_KEY wajib.** Tanpa kunci, semua endpoint `/api/*` dan
  unduhan `/backups/` terbuka untuk siapa pun yang bisa mencapai port
  server (mis. lewat port-forward). Selalu set `LOKA_API_KEY` sebelum
  menjalankan server, lalu kirim header `X-Loka-Key: <kunci>` di tiap
  panggilan API (Web UI menyimpannya di `localStorage` dan
  mengirimkannya otomatis). Tanpa kunci, server mencetak peringatan
  keras saat start — jangan abaikan bila port diteruskan ke luar.
- Pesan chat dibatasi 10.000 karakter (lebih dari itu ditolak sebelum
  disimpan); nama file media baru memakai token acak supaya URL-nya
  tidak bisa ditebak.
- Semua respons membawa security header (X-Frame-Options DENY,
  X-Content-Type-Options nosniff, Referrer-Policy no-referrer,
  Permissions-Policy, CSP, X-Permitted-Cross-Domain-Policies, COOP,
  dan CORP). CSP memakai `unsafe-inline` + `unsafe-eval` secara sadar
  karena Alpine mengevaluasi ekspresi lewat `new AsyncFunction`
  (tanpa `unsafe-eval`, UI melempar 291 EvalError); jalan keluar
  jangka panjang adalah build CSP Alpine (`@alpinejs/csp`). HSTS
  tidak dipakai karena server hanya HTTP loopback; COEP tidak dipakai
  karena `require-corp` akan memblokir font lintas-origin dan media
  `blob:` yang masih diizinkan CSP. Header `Server` hanya berisi
  `Loka` (tanpa versi Python); `HEAD /` didukung. Font Web UI
  di-self-host dari `web/vendor/fonts/` — tidak ada lagi font
  eksternal.
- SSRF guard: fetch/RSS/browser menolak URL jaringan dalam; download +
  field password ditolak.
- Backup Data `.zip` menghapus (redaksi) API key provider, token +
  chat ID Telegram, dan field rahasia JSON lain sebelum diarsip —
  isi ulang di Pengaturan setelah restore. Isi chat ikut apa adanya,
  jadi arsip tetap jangan dibagikan ke siapa pun.
- Loka tidak menjalankan shell dan tidak mengeksekusi migrasi DB —
  kalau diminta, model menulis rencana ke file, bukan mengeksekusinya.
  Pengecualian satu-satunya: konektor ADB (`/buka`) menjalankan dua
  sub-perintah `adb shell` yang tetap (`pm list packages` + `monkey`
  untuk meluncurkan aplikasi dari daftar) — bukan shell umum.

## Yang TIDAK ada

- Tidak ada MCP; tidak ada konektor WhatsApp/Discord — digest cuma
  Telegram atau file.
- Tidak ada eksekusi shell umum / migrasi DB sungguhan (pengecualian:
  dua sub-perintah `adb shell` tetap pada konektor `/buka`).
- Tidak ada unduh + pasang update otomatis — cek update dari GitHub
  sudah ada (badge di kiri atas + kartu di Pengaturan → Data &
  Backup); kalau ada versi baru, unduh paketnya lalu ganti file dan
  restart.
- Tidak ada "Jadwal Tugas Otomatis" terpisah — penjadwalan yang jalan
  cuma Workflow.

## Riwayat perubahan

Lihat [`CHANGELOG.md`](CHANGELOG.md) — catatan perubahan per rilis.
