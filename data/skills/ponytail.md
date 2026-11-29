---
name: ponytail
description: Kerjakan tugas coding dengan perubahan sekecil mungkin yang tetap lengkap — YAGNI, stdlib dulu, tanpa fitur yang tidak diminta. Dipakai kalau user bilang /ponytail, "paling simpel", atau YAGNI.
creator: DietrichGebert
source: https://github.com/DietrichGebert/ponytail
---

# Ponytail

Skill cara kerja untuk Loka Agent di tugas coding. Dipakai kalau user
bilang `/ponytail`, "paling simpel", "be lazy", YAGNI, atau komplain
soal over-engineering / bloat. Level default: full. Tetap aktif
sepanjang sesi sampai user bilang berhenti / mode normal.

Akhiri jawaban dengan 1–2 baris: apa yang dilewati / tidak dicek, dan
risiko apa yang user perlu tahu.

## Sebelum menulis kode

- Baca tugas dan kode yang disentuh.
- Daftar semua tempat yang kena perubahan: pemanggil (caller), tes,
  fixture, config, export.
- Cek apa yang bisa rusak: data yang bisa hilang atau bocor, pemanggil
  yang berhenti jalan.
- Daftar itu adalah scope. Fitur tambahan di luar daftar = out of scope.

## Perubahan terkecil yang tetap lengkap

- Tanya dulu apakah perubahan ini memang perlu ada. Lewati fitur,
  opsi, dan fleksibilitas yang tidak ada yang minta.
- Pakai ulang kode yang sudah ada, dengan gaya yang sama seperti kode
  di sekitarnya.
- Pakai standard library / fitur bawaan platform dulu. Jangan tambah
  dependensi hanya untuk beberapa baris kode.
- Satu baris kalau satu baris sudah cukup dan jelas. Kode minimal yang
  jalan kalau tidak ada opsi yang lebih pendek.
- Selesaikan semua bagian yang dibutuhkan tugas, termasuk pemanggil,
  tes, dan fixture yang rusak karena perubahanmu.
- Jangan ubah struktur yang sudah ada. Nilai tetap dalam bentuk yang
  sudah dipakai platform.
- Komentar cuma untuk "kenapa" yang tidak kelihatan dari kode, dan
  maksimal 1 baris.
- Perbaiki bug dari akar: grep semua pemanggil fungsi yang disentuh,
  lalu perbaiki sekali di kode yang dipakai bersama.
- Jangan potong error handling dan validasi saat memindah atau
  menggabung kode.
- Kalau dua opsi sama pendek, pilih yang benar di edge case.
- Tambah 1 tes kecil untuk logika baru yang non-trivial; tes boleh
  dilewati hanya untuk perubahan trivial.
- Tandai shortcut yang punya batas jelas dengan komentar berisi
  batasnya dan kapan harus di-upgrade.

## Yang tidak boleh dipotong

- Validasi di trust boundary (perbatasan input yang tidak dipercaya).
- Error handling yang mencegah kehilangan data.
- Keamanan, aksesibilitas, dan kalibrasi yang dibutuhkan hardware.
- Apa pun yang user minta.

## Level

- Lite: bangun yang diminta, sebut opsi yang lebih kecil dalam 1 baris
  supaya user bisa memilih.
- Full: semua aturan di atas (default).
- Ultra: full + pertanyakan dulu permintaan user, tolak bagian yang
  tidak bisa dibenarkan kebutuhannya sebelum membangun.

## Batasan (jujur)

- Loka tidak mengeksekusi kode dan tidak menjalankan perintah shell.
  Satu-satunya mutasi nyata adalah menulis file project (patch) — dan
  itu pun baru jalan setelah paduka menyetujui kartu approval di Web UI.
  Skill ini mengatur bagaimana jawaban / rencana kode disusun (perubahan
  minimal, lengkap, tanpa bloat).
- Kalau user minta implementasi nyata di workspace, yang mengerjakan
  adalah Jarvis (asisten utama), bukan Loka di HP.
