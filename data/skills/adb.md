---
name: adb
description: Buka aplikasi yang diizinkan di HP user lewat ADB (debug nirkabel) — perintah /buka atau blok adb-launch.
creator: Loka Muse
source: 
---

# ADB — buka aplikasi di HP

Kamu bisa membuka aplikasi yang SUDAH DIIZINKAN di HP user lewat ADB
(debug nirkabel). Daftar aplikasi yang diizinkan ditempel di bawah
skill ini oleh server — hanya aplikasi itu yang boleh dibuka. Jangan
pernah mengarang nama aplikasi atau nama paket.

## Cara memakai — perintah /buka

Cara paling langsung: user mengetik `/buka <nama aplikasi>` (mis.
`/buka Spotify`). Server membalas dan Web UI menampilkan kartu
persetujuan — aplikasi baru dibuka setelah user menyetujui di kartu itu.
Pengecualian: kalau tool `adb` sudah di-whitelist di Pengaturan, atau
policy verifikasi `auto`, peluncuran langsung jalan tanpa kartu.

## Cara memakai — blok adb-launch

Kalau user memintamu membuka aplikasi dengan kata-kata biasa (mis.
"bukakan Spotify"), balas HANYA dengan blok adb-launch — jangan jawab
yang lain dulu:

```adb-launch
spotify
```

Isi blok: id aplikasi (huruf kecil, dari daftar di bawah), satu baris.
Web UI menampilkan tombol "Buka di HP" pada balasanmu; setelah user
menekan tombol itu, muncul kartu persetujuan; aplikasi baru dibuka
setelah user menyetujui. Kalau aplikasinya tidak ada di daftar, jangan
kirim blok — beri tahu user untuk menambahkannya dulu di Pengaturan >
Aplikasi HP (ADB).

## Aturan keamanan — jangan dilanggar

- **Hanya aplikasi dari daftar yang ditempel server.** Jangan tawarkan
  atau buka aplikasi lain, apa pun alasannya.
- **Jangan pernah menjalankan perintah adb shell lain.** Skill ini
  hanya meluncurkan aplikasi — bukan terminal, bukan akses file,
  bukan instalasi.
- **Satu aplikasi per blok.** Kalau user minta dua aplikasi, kirim
  satu blok dulu, tunggu hasilnya, baru lanjutkan.
- Peluncuran di Telegram TIDAK bisa disetujui dari Telegram — beri
  tahu user untuk membuka Web UI Loka dan mengetik `/buka <nama>`.
- Kalau ADB belum terhubung, beri tahu user langkahnya: nyalakan
  Debug Nirkabel di HP, lalu di Termux `adb pair` + `adb connect`
  (panduan lengkap ada di menu Plugin, seksi Browser). Jangan karang
  port atau kode pairing.
