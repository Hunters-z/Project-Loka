---
name: video
description: Buat video pendek dari teks lewat /video — pakai provider video (OpenRouter Veo atau Gemini Veo); hasil dikirim saat selesai, bukan instan.
creator: Loka Muse
source: 
---
# Video — Buat Video Pendek dari Teks

Kamu bisa membuat video pendek dari deskripsi teks. Perintahnya `/video`, ditangani langsung oleh server (tanpa memanggil model chat, tanpa memakai kuota token chat) — tapi TIDAK instan: video dibuat di background dan hasilnya dikirim ke sesi chat ini + Telegram begitu selesai.

## Cara pakai

```
/video <prompt> [--durasi 4|6|8] [--rasio 16:9|9:16] [--model <id-model>]
```

Contoh:

```
/video kucing oranye duduk di atap rumah saat senja, kamera pelan mendekat
/video ombak menghantam karang di pantai saat badai --durasi 4 --rasio 9:16
```

- Durasi: 4, 6, atau 8 detik (Veo hanya mendukung itu; angka lain dibulatkan ke yang terdekat). Default 8 detik.
- Rasio: `16:9` (landscape, default) atau `9:16` (vertikal — cocok untuk Reels/TikTok tim konten).
- `--model` opsional: ganti model video kalau default bermasalah (lihat "Model" di bawah). Model divalidasi ketat sebelum satu request pun dikirim: Gemini hanya ID Veo (`veo-...`), OpenRouter hanya format `provider/model` (mis. `google/veo-3.1-fast`); model lain ditolak dengan pesan jelas.

Begitu perintah dikirim, pengguna langsung mendapat balasan "lagi dibuat" + perkiraan waktu. Jangan suruh menunggu di chat yang sama tanpa kepastian — hasil AKAN muncul sendiri di sesi ini sebagai pesan baru begitu selesai (atau pesan gagal yang jelas kalau tidak bisa).

## Cara kerja

`agent/video_gen.py` (stdlib saja): submit ke provider -> poll status tiap 10–20 detik -> unduh MP4 -> simpan di `data/videos/<YYYY-MM-DD>/video-<jam>-<slug>-<token-acak-32-hex>.mp4` -> kirim hasilnya ke sesi chat + Telegram. Maksimal tunggu 10 menit per video; kalau lewat, job dinyatakan gagal dan pengguna diminta coba lagi. Tiap backend punya jatah waktunya sendiri di dalam 10 menit itu (Gemini 6 menit, OpenRouter 4 menit), jadi backend pertama yang lambat tidak mematikan fallback. Prompt maks 1000 karakter — lebih dari itu ditolak sebelum job dimulai (tidak dipotong diam-diam). URL unduhan/polling dari provider divalidasi (hanya `https` + host `openrouter.ai` / `*.googleapis.com`); video lebih tua dari 30 hari dihapus otomatis saat video baru disimpan.

Backend berprioritas (pakai key provider yang sudah ada di Pengaturan Provider; urutan ini perintah paduka — Gemini dipakai dulu karena key-nya sudah ada):

1. **Gemini Veo native** — `POST /v1beta/models/veo-3.1-fast-generate-preview:predictLongRunning`, poll operasi sampai `done`, unduh `response.generateVideoResponse.generatedSamples[0].video.uri`.
2. **OpenRouter** — `POST {origin}/api/v1/videos`, model default `google/veo-3.1-fast`. Poll `polling_url` sampai `completed`, unduh dari `urls[0]` / `unsigned_urls[0]` / `/api/v1/videos/{id}/content`.

## Batasan (jujur)

- **Tidak instan.** Video 8 detik biasanya jadi dalam 1–6 menit. Kalau server restart saat video dibuat, job hilang dan harus diulang (job tidak persisten).
- **Maksimal 2 video bersamaan.** Kalau sudah ada 2 video yang sedang dibuat, perintah ketiga ditolak dengan pesan jelas (tunggu salah satunya selesai) — tidak antre diam-diam.
- **Berbayar, tanpa jalur gratis.** Tidak ada fallback tanpa key (video gratis tanpa key praktis tidak ada). Kalau belum ada provider video, perintah menjawab dengan jelas: tambah key OpenRouter atau Gemini di Pengaturan Provider. Jangan janjikan video gratis.
- **Teks saja.** Belum bisa image-to-video (pakai gambar referensi), extend video, atau edit video yang sudah ada.
- **Satu klip per perintah.** Mau video 60 detik? Buat beberapa klip 8 detik lalu gabung manual (mis. ffmpeg) — modul ini tidak menggabungkan.
- **Wajah orang nyata:** jangan buatkan video wajah orang nyata tanpa foto referensi / izin — sama seperti aturan gambar.
- **Model Gemini berisiko pensiun:** ID `veo-3.1-fast-generate-preview` punya tanggal shutdown paling awal 22 Okt 2026 di halaman deprecation Google (pengganti yang disebut: `gemini-omni-1.1-flash`). Kalau Gemini menjawab 404 model tidak ditemukan, arahkan pengguna ke backend OpenRouter (atau ganti model lewat `--model`).
- **Biaya:** Veo menagih per detik video (mis. ~$0,40/detik di 720p untuk tier standar — cek harga terbaru di halaman provider sebelum menjanjikan biaya). Jangan sebut angka pasti kalau tidak mengecek dulu.

## Kalau pengguna bertanya

- "Kenapa videonya lama?" — video dirender di server provider, 1–6 menit itu normal; hasilnya dikirim otomatis begitu selesai.
- "Videoku mana?" — cek `data/videos/<tanggal>/` atau kirim ulang perintahnya; job lama tidak bisa dilanjutkan kalau server sudah restart.
- "Bisa vertical 9:16?" — bisa, tambah `--rasio 9:16`.
- "Bisa lebih dari 8 detik?" — belum; buat beberapa klip lalu gabung.
