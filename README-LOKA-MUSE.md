# Loka Muse

Salinan Loka Gateway (dari Hunters-z/android-offline-agent, subdir
`loka-gateway`) yang sudah diperbaiki Muse — **bukan** repo GitHub-nya.
Salinan ini yang dipakai sehari-hari; repo GitHub di
`~/workspace/loka-gateway-src/loka-gateway` jangan disentuh.

## Yang sudah diperbaiki di salinan ini (vs GitHub)

1. **Bug provider Web UI (4 lapis)** — `agent/providers_api.py` +
   `web/index.html`: provider dari UI sekarang tersimpan lengkap
   (`base_url` + `endpoint` + `model` + `enabled: true`), tidak crash
   kalau `providers.json` format dict, dan tombol tambah provider di UI
   benar-benar POST ke `/api/providers/add`.
2. **Chat bawa history + timeout 60 detik** — `agent/server.py`:
   `/api/chat` mengirim 10 pesan terakhir (dulu cuma 1), timeout 10 → 60 dtk.
3. **Bind localhost** — server hanya listen di `127.0.0.1:8088`
   (dulu `0.0.0.0`, siapa pun satu WiFi bisa pakai).
4. **API key** — set `LOKA_API_KEY` sebelum start; semua `/api/*`
   kecuali `/api/status` wajib kirim header `X-Loka-Key`
   (atau `Authorization: Bearer <key>`). UI meminta key sekali lalu
   menyimpannya di localStorage. Tanpa key, API tetap terbuka
   (localhost saja) + peringatan di log.
5. **Workflow terintegrasi (tab Workflow)** — logika runner workflow
    tinggal di `agent/workflow_runner.py`,
   workflow-nya di `data/workflow/workflows/*.json`. Tab Workflow di
   Web UI yang tadinya cuma pajangan (tombol Run cuma munculin
   notifikasi) sekarang benar-benar jalan: daftar workflow dari
   backend, node-node-nya, jadwal & run terakhir, tombol Jalankan,
   tombol Ubah (jadwal cron + URL RSS), dan lihat digest terakhir.
   Scheduler-nya jalan di dalam server loka sendiri (thread), jadi
   tidak perlu daemon terpisah. Detail di bawah.

Patch aslinya tersimpan di `~/workspace/loka-9router-test/`:
`loka-fix.patch`, `loka-auth.patch`, plus `loka-fix-README.md`,
`loka-auth-README.md`, dan laporan tes `RESULTS.md`,
`RESULTS-patched.md`, `RESULTS-loka-muse.md`.

## Cara jalan di Termux

```bash
# 1. Buat key (sekali saja)
python3 -c "import secrets; print(secrets.token_urlsafe(24))"

# 2. Isi provider 9router-nano di data/providers.json, contoh:
# {"providers": [{"id": "nano", "name": "9router-nano",
#   "base_url": "http://127.0.0.1:20128/v1",
#   "model": "NAMA_PROVIDER/MODEL", "enabled": true,
#   "api_key": "KEY_9ROUTER_NANO"}], "failover_strategy": "sequential"}

# 3. Jalankan (9router-nano harus sudah jalan di :20128)
LOKA_API_KEY='key-dari-langkah-1' LOKA_PORT=8088 python3 agent/server.py

# 4. Buka http://127.0.0.1:8088, masukkan key yang sama saat diminta
```

Catatan: `data/providers.json` bawaan salinan ini kosong (`[]`).

## Endpoint langsung tanpa 9router-nano (bisa dicampur)

Loka Muse tidak wajib lewat 9router-nano. Setiap entri di
`data/providers.json` bisa menunjuk langsung ke API mana pun yang
formatnya OpenAI-compatible (`POST {base_url}/chat/completions`),
dengan `api_key`-nya sendiri. Beberapa entri bisa hidup berdampingan
— loka mencoba provider yang `enabled: true` secara berurutan, dan
kalau yang pertama gagal, otomatis pindah ke berikutnya (failover).

Contoh (template lengkap di `~/workspace/loka-9router-test/providers-direct-example.json`):
- Groq: `https://api.groq.com/openai/v1`, model misal
  `llama-3.3-70b-versatile`, key dari console.groq.com
- OpenRouter: `https://openrouter.ai/api/v1`, model misal
  `meta-llama/llama-3.3-70b-instruct`, key dari openrouter.ai/keys
- DeepSeek: `https://api.deepseek.com/v1`, model `deepseek-chat`,
  key dari platform.deepseek.com

Caranya: tambah entri baru di `data/providers.json` (atau lewat
tombol tambah provider di Web UI — sudah diperbaiki), isi `base_url`,
`model`, `api_key`, dan set `enabled: true`. Entri 9router-nano boleh
tetap ada di file yang sama sebagai cadangan.

Batasan: endpoint harus OpenAI-compatible. API yang formatnya
beda (misal Anthropic native, Gemini native) tidak bisa langsung —
harus lewat gateway yang menyediakan format OpenAI, seperti
9router-nano.

## Workflow di dalam Loka (tab Workflow)

Workflow itu runner, Python
stdlib saja. Sekarang hidup di dalam Loka Muse — tidak perlu jalanin
program lain, cukup jalankan loka seperti biasa, scheduler-nya ikut
jalan di dalam server.

Workflow bawaan (di `data/workflow/workflows/`):
- **ai-riset-harian** — jam 07:00 WIB, RSS TechCrunch AI + MIT Tech Review AI,
  top 5 berita terbaru.
- **garapan-digest** — jam 08:00 & 18:00 WIB, RSS Google Alerts (2 link
  sudah terisi sejak 27 Nov 2026),
  skor + label WASPADA, top 8.

Yang masih perlu diisi (semuanya bisa dari Web UI, tanpa edit file):
- **Telegram** — buka tab Workflow, kartu "Telegram — Kirim Digest",
  tombol **Atur Telegram**: isi bot token (dari @BotFather) + chat ID.
  Tanpa itu pun workflow tetap jalan, digest-nya tersimpan ke file di
  `data/workflow/data/` dan bisa dibaca dari tab Workflow.
- Tombol **+ Workflow Baru** di tab Workflow buat nambah workflow
  sendiri (nama, jadwal cron, URL RSS, jumlah item, jenis digest);
  tombol **Nonaktifkan**/**Aktifkan** dan **Hapus** ada di tiap kartu.

Dari tab Workflow di Web UI bisa: lihat jadwal & run terakhir,
pencet Jalankan, ubah jadwal cron + URL RSS + jumlah item (tombol Ubah),
aktifkan/nonaktifkan dan hapus workflow, tambah workflow baru, atur
Telegram, dan baca digest terakhir. **Setiap digest juga otomatis
masuk ke sesi chat khusus "Workflow"** di daftar chat kiri Web UI —
terpisah dari chat biasa, dengan badge "Workflow • <nama workflow>"
di tiap pesannya. Jadi digest bisa dibaca seperti chat, tanpa buka
Telegram atau tab Workflow. Riwayatnya tersimpan di
`data/messages.json` (chat `workflow`, 20 digest terakhir). Endpoint API-nya (butuh `X-Loka-Key`):
- `GET /api/workflow/workflows` — daftar workflow + node + digest
- `POST /api/workflow/workflows` — buat workflow baru
- `POST /api/workflow/run` `{"id": "..."}` — jalankan sekali
- `GET /api/workflow/digest/<id>` — digest terakhir (teks penuh)
- `POST /api/workflow/workflows/<id>` `{"cron": "...", "rss": {...}, "limit": N, "active": true/false, "delete": true}` — ubah
- `GET /api/workflow/config` / `POST /api/workflow/config` — status & isi Telegram (token tidak pernah dikembalikan ke UI)

Catatan: feed RSS The Verge AI (`.../ai-artificial-intelligence/rss/index.xml`)
mati (404) sejak 26 Nov 2026 — sejak malam 26 Nov diganti dengan
MIT Technology Review AI (`technologyreview.com/topic/artificial-intelligence/feed/`,
terverifikasi 200 + 10 item + tanggal ter-parse). Salinan standalone runner-nya
tetap ada di `~/workspace/workflow-runner/` (sumber pengembangan); yang aktif
dipakai loka adalah salinan di `agent/workflow_runner.py`.

## Perbaikan 26 Nov 2026 (malam) — hasil "Gas" paduka
- **Aset UI lokal:** Tailwind/Lucide/Alpine kini di `web/vendor/`
  (server melayani `/vendor/*.js`) — Web UI tetap jalan meski internet
  HP jelek / CDN diblokir. Satu-satunya CDN yang tersisa: Google Fonts
  (cuma font, fallback ke font sistem kalau gagal).
- **Ledger token:** tiap chat dicatat ke `data/usage.jsonl`
  (tanggal, provider, model, prompt/completion/total token);
  ringkasan di `GET /api/usage` (hari ini + sepanjang waktu + per provider).
- **Catch-up workflow:** kalau Loka sempat mati saat jadwal lewat,
  workflow jalan sekali begitu nyala lagi — asal masih dalam 60 menit.
  Lebih dari 60 menit hangus, tidak numpuk. Fungsi `prev_runs()` di
  `agent/workflow_runner.py` (juga di salinan standalone).
- **RSS MIT Tech Review AI** menggantikan The Verge (lihat catatan di atas).

## Perbaikan 27 Nov 2026 (dini hari) — lanjutan "Gas" paduka
- **Routing model bertingkat:** provider bisa punya `tier`
  (`capable`/`cheap`) + `priority` di `data/providers.json`. Chat biasa
  pakai capable dulu (tier menang atas priority); body `{"tier": "cheap"}`
  minta yang murah. Gagal di satu provider (termasuk 429/kuota) dicatat
  di log lalu failover ke berikutnya; tier tercatat di ledger.
- **Memori berkap:** `agent/mem.py` memangkas saat simpan — max 100 kunci
  (kunci dilindungi + yang terbaru dipertahankan), daftar max 50 item,
  string max 4000 karakter.
- **Penjaga anti-SSRF:** `fetch_rss` menolak URL ke jaringan dalam
  (loopback, RFC1918, link-local, metadata cloud) dan memvalidasi tiap
  hop redirect. Daftar jaringan berbahaya eksplisit (bukan `is_private`
  — itu ikut memblokir 198.18.0.0/15 yang dipakai CDN TechCrunch).
- **Skill SKILL.md:** `agent/skills.py` kini memuat juga skill dari file
  `data/skills/*.md` (frontmatter name/description, isi lengkap dibaca
  saat dipakai). Skill pertama: `workflow-digest` (cara kerja digest,
  sumber, batasan, cara tambah workflow). UI kini menampilkan 6 skill.
- **Gateway Telegram:** `agent/telegram_gateway.py` — thread polling di
  dalam server, aktif hanya kalau bot token + chat ID sudah diisi di
  config Workflow. Hanya chat ID itu yang dilayani (deny-all pairing,
  pesan asing diabaikan tanpa balasan). Dites dengan mock Telegram:
  chat resmi dibalas lewat /api/chat, chat asing diabaikan.
- **Parser Atom namespace (27 Nov 00:15):** `fetch_rss` kini cocokkan
  nama lokal tag, bukan `iter("entry")` mentah — feed Atom ber-namespace
  (Google Alerts, GitHub releases) sebelumnya terbaca 0 item. Link
  redirect `google.com/url` juga dibuka ke URL artikel aslinya.
  Workflow garapan kini terisi 2 Google Alerts asli paduka (bukan
  placeholder) dan sudah dites jalan: 2 item airdrop masuk digest.
