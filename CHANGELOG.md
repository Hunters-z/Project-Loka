# CHANGELOG — Loka Muse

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
