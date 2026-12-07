# CHANGELOG — Loka Muse

## 1.2.0 — 2026-12-07

- **Workflow v2** — node baru filter, webfetch, llm, dan condition +
  if/unless di semua step; diagram alur bercabang dengan drag-and-drop
  (posisi + urutan tersimpan); node `http` (ambil JSON dari API apa pun
  lewat SSRF guard) + template format `daftar`; workflow flagship Riset
  AI Pintar (07:30 WIB) dan Pantau Harga Kripto (08:00 & 20:00 WIB).
- **Perintah media** — `/gambar`, `/video`, dan `/suara` dari chat;
  `/video` dan `/suara` memakai Gemini dulu, OpenRouter/Groq/Edge TTS
  sebagai cadangan; hasil tersimpan di `data/images/`,
  `data/videos/`, `data/audio/` dan bisa dikirim ke Telegram.
- **ADB jadi plug-in** — perintah `/buka` + daftar aplikasi di
  Pengaturan kini plug-in bawaan yang bisa dicopot dari menu Plugin
  (copot = `/buka` jadi chat biasa, endpoint `/api/adb/*` 404);
  whitelist `adb` mengikuti status plug-in; kartu persetujuan yang
  diklik sebelum status plug-in dimuat ditunda sampai statusnya jelas.
- **Pengalih bahasa ID ⇄ EN** — hanya di Pengaturan (Bahasa Antarmuka),
  tombol ID/EN; menerjemahkan chrome UI, bukan isi chat model.
- **Chip baru** — Backup Project, Cek Status, Gambar, Suara, Video
  (chip mengisi perintah, tidak langsung mengirim).
- **Perbaikan audit loka-1 sampai loka-4** — 55 + 45 + 24 + 22 temuan
  diperbaiki dan terverifikasi; unit test 387/387.
- **Whitelist dirapikan** — hanya kunci yang benar-benar mengawal alur
  persetujuan (`file_patch`, `adb`); `memori` dihapus dari UI.

## 1.1.0 — 2026-11-28

- **Katalog plugin jarak jauh** — menu Plugin membaca `plugins.json`
  dari root repo GitHub (repo yang sama dengan cek update, cache 1
  jam, gagal = hanya plugin bawaan); plugin baru muncul tanpa update
  aplikasi. Pasang plugin jarak jauh mengunduh file-nya (hanya `.py`
  di `agent/` dan `.md` di `data/skills/`, maks 10 file @ 200 KB, isi
  harus UTF-8) + mencatat di registry; skill yang dibawa plugin
  langsung bisa dipakai lewat `/slug` tanpa restart server.
- **Daftar skill dibaca ulang dari disk** — `/api/skills` kini
  membaca `data/skills/*.md` setiap dipanggil (dulu dihitung sekali
  saat server nyala) dan aturan sembunyikan skill plugin
  digeneralisasi: skill yang namanya sama dengan id plugin yang belum
  terpasang disembunyikan.

## 1.0.0 — 2026-11-28

Rilis pertama.

- Agen AI ringan (Python stdlib, tanpa dependensi) — chat
  multi-provider OpenAI-compatible dengan failover + routing
  bertingkat.
- Workflow RSS digest terjadwal (Telegram / file / CSV) dengan
  scheduler di dalam server.
- Gateway Telegram, skill SKILL.md, project picker + baca/edit file
  project.
- Plugin: Browser Agent (Chrome Android via ADB + CDP) dan Web Fetch.
- Memori di server, backup & restore project/data, ledger token +
  ledger bukti.
- Cek update dari GitHub — badge "Update vX.Y.Z" di kiri atas (hanya
  muncul kalau ada versi baru) + kartu di Pengaturan → Data & Backup.
