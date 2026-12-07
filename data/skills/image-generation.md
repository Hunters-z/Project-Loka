---
name: gambar
description: Buat gambar dari teks (ilustrasi, thumbnail, foto) lewat /gambar — pakai provider gambar (OpenRouter/Gemini) atau Pollinations gratis.
creator: Loka Muse
source: 
---
# Gambar — Buat Gambar dari Teks

Kamu bisa membuat gambar dari deskripsi teks. Perintahnya `/gambar`, ditangani langsung oleh server (tanpa memanggil model chat, tanpa memakai kuota token chat).

## Cara pakai

Ketik di chat (Web UI atau Telegram):

```
/gambar <prompt> [--ukuran 1024x1024]
```

Contoh:

```
/gambar kucing oranye duduk di atap rumah saat senja, gaya foto nyata
/gambar logo toko mainan, bebek kuning tersenyum, latar putih --ukuran 1024x1024
```

- Prompt wajib. Tanpa prompt, Loka membalas cara pakai.
- `--ukuran` opsional (format `LEBARxTINGGI`, 128–2048 tiap sisi, default `1024x1024`).
- Hasilnya tampil langsung di chat (Web UI dan Telegram), dan tersimpan di `data/images/<tanggal>/`.

## Backend yang dipakai (berurutan)

Server memilih backend pertama yang tersedia dan berhasil:

1. **OpenRouter** — provider yang enabled + punya API key, hostname base_url persis `openrouter.ai` (subdomain boleh), skema wajib `https`. Model default `google/gemini-2.5-flash-image`, lewat endpoint OpenAI-compatible `/images/generations`.
2. **Gemini (OpenAI-compatible)** — provider yang enabled + punya API key, hostname base_url persis `generativelanguage.googleapis.com` + `/openai`, skema wajib `https`. Model default `gemini-2.5-flash-image`.
3. **Pollinations (gratis, tanpa key)** — hanya dipakai kalau kedua backend di atas tidak tersedia atau gagal. Model `flux`, tanpa watermark. Hasil selalu melaporkan backend yang dipakai, jadi ketahuan kalau yang jalan adalah fallback gratis.

Kalau semua backend gagal, Loka membalas pesan error yang jelas (bukan crash) — mis. key ditolak, kuota habis, atau jaringan putus.

## Batas

- Format hasil PNG/JPG (ditentukan isi gambar yang dikembalikan provider).
- Tidak bisa mengedit gambar yang sudah ada — hanya membuat gambar baru dari teks.
- **Wajah orang nyata jangan dibuat/diedit tanpa foto referensi** (aturan paduka) — tolak permintaan membuat atau mengubah wajah orang nyata kalau tidak ada foto referensi yang diberikan.
- Prompt maks 1000 karakter — lebih dari itu DITOLAK dengan pesan jelas (tidak dipotong diam-diam); generate bisa memakan waktu sampai ~2 menit (timeout server 120 detik, satu retry untuk gangguan jaringan). URL gambar dari respons provider hanya diambil kalau https publik (redirect maks 5, ke host privat ditolak).
- Di Telegram, foto dikirim lewat `sendPhoto` (caption = balasan); kalau pengiriman foto gagal, Loka mengirim teks biasa berisi path gambar.
