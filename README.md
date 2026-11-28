# Loka Muse — Agen AI Ringan (Python Stdlib)

**Versi 1.1.0** (28 November 2026).

Loka Muse adalah agen AI ringan yang jalan di Termux (Android), VPS Linux,
atau server lokal. Tanpa model lokal bawaan dan tanpa dependensi: Loka
meneruskan chat ke provider API yang OpenAI-compatible — lewat
9router-nano, atau langsung ke Groq, OpenRouter, Gemini, DeepSeek, dan
sejenisnya. Semua pengaturan lewat Web UI di `http://127.0.0.1:8088`.

> Salinan Loka Gateway (Hunters-z/android-offline-agent, subdir
> `loka-gateway`) yang sudah diperbaiki — bukan repo upstream-nya.
> Panduan lengkap (instalasi Termux, provider, workflow, Telegram) ada
> di [`README-LOKA-MUSE.md`](README-LOKA-MUSE.md).

## Daftar isi

- [Persyaratan](#persyaratan)
- [Cara instalasi](#cara-instalasi)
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
- Provider API yang OpenAI-compatible (9router-nano, atau langsung)
- Opsional: Android 11+ dengan Chrome + Debug Nirkabel (plugin Browser),
  bot Telegram (digest workflow)

## Cara instalasi

### Termux (HP Android)

```bash
# 1. Buat API key (sekali saja)
python3 -c "import secrets; print(secrets.token_urlsafe(24))"

# 2. Jalankan (9router-nano harus sudah jalan di :20128 kalau dipakai)
LOKA_API_KEY='key-dari-langkah-1' LOKA_PORT=8088 python3 agent/server.py

# 3. Buka http://127.0.0.1:8088, masukkan key yang sama saat diminta
```

### Linux / VPS

Sama seperti di atas. Server hanya listen di `127.0.0.1` — akses dari
luar butuh SSH tunnel atau reverse proxy sendiri.

## Konfigurasi

| Pengaturan | Cara | Keterangan |
|---|---|---|
| `LOKA_API_KEY` | env var | Kunci semua `/api/*` kecuali `/api/status` (header `X-Loka-Key` atau `Authorization: Bearer <key>`). Tanpa key, API tetap terbuka di localhost + peringatan di log. UI meminta key sekali lalu menyimpannya di localStorage. |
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

Skill dari file `data/skills/*.md`, dibaca progresif. 5 skill bawaan:

| Skill | Pakai | Fungsi |
|---|---|---|
| `caveman` | `/caveman` | Jawaban singkat tanpa basa-basi |
| `ponytail` | `/ponytail` | Perubahan kode sekecil mungkin |
| `coding` | otomatis / `/coding` | Baca + edit file project |
| `persona-agent` | `/persona-agent` | Membangun fitur: pahami → baca file → rencana singkat → patch per baris → laporkan + cara tes |
| `workflow-digest` | otomatis | Cara kerja digest RSS + workflow |

Plus `browser` dan `webfetch` kalau pluginnya dipasang.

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
- **Portfolio**: situs statis `projects/portfolio-loka-muse/`,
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
  lalu restart server.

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
