---
name: workflow-digest
description: Digest RSS terjadwal (berita AI harian & garapan) — sumber, template, dan cara tambah workflow baru.
creator: Loka Muse
source: 
---

# Workflow Digest

Skill ini menjelaskan cara kerja digest RSS terjadwal di Loka Muse
(tab Workflow di Web UI, runner `agent/workflow_runner.py`).

## Cara kerja

Workflow = JSON berisi langkah (node) yang dieksekusi berurutan:
`schedule` (cron WIB) -> `rss` (ambil feed) -> `merge` -> `dedupe_top`
(buang duplikat, urutkan terbaru, ambil N teratas) -> `format`
(template `ai` atau `garapan`) -> `telegram` (opsional) -> `csv` (backlog)
-> `file` (simpan digest). Hasil tiap run masuk juga ke sesi chat
"Workflow" di Web UI.

## Sumber RSS aktif

- AI harian: TechCrunch AI + MIT Technology Review AI (pengganti
  The Verge AI yang sudah 404 sejak 26 Nov 2026).
- Garapan: 2 link RSS Google Alerts sudah terisi (sejak 27 Nov 2026).

## Batasan (jujur)

- RSS saja — tidak bisa data API (harga crypto live, cuaca, dsb).
- Digest berupa template, bukan ringkasan AI.
- Kirim hanya ke Telegram atau file — tidak pernah ke Instagram.
- Fetch RSS dilindungi anti-SSRF: URL ke jaringan dalam (localhost,
  IP privat, metadata cloud) ditolak; tiap redirect ikut divalidasi.
- Jadwal yang terlewat (server mati) di-catch-up sekali kalau masih
  dalam 60 menit; lebih dari itu hangus, tidak numpuk.

## Tambah workflow baru

Dari Web UI: tab Workflow -> "+ Workflow Baru" (nama, cron, URL RSS,
jumlah item, template). Atau via API `POST /api/workflow/workflows`.
Format cron: `menit jam tanggal bulan hari-minggu` (WIB).
Contoh sumber RSS lain yang bisa dipakai: release GitHub
(`https://github.com/OWNER/REPO/releases.atom`), channel YouTube,
subreddit, blog apa pun yang punya feed.
