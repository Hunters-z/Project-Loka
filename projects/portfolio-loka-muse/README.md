# Portfolio Loka Muse

Situs portofolio statis yang menampilkan project **Loka Muse** — agen AI
ringan yang jalan di HP lewat Termux. Ini adalah project kedua di Loka Muse
(menu Pilih Project), dibuat atas permintaan paduka 2026-11-27.

## Teknologi

Sengaja tanpa framework dan tanpa build step — sesuai filosofi Loka
(ringan, jalan di mana saja, tanpa dependensi):

| Bagian | Teknologi | Alasan |
| --- | --- | --- |
| Struktur | HTML5 semantik (`header`, `main`, `section`, `table`, `dl`) | Aksesibel + SEO |
| Gaya | CSS murni, custom properties | Tema gelap emerald, responsif mobile-first |
| Interaksi | JavaScript vanilla (`main.js`) | Reveal on scroll, count-up statistik, menu mobile, salin perintah — tanpa jQuery/Alpine |
| Aset | 0 dependensi eksternal | Tidak ada CDN, tidak ada font eksternal — jalan penuh offline |

## File

- `index.html` — struktur + konten (Indonesia)
- `styles.css` — semua gaya, termasuk responsif + `prefers-reduced-motion`
- `main.js` — reveal, count-up, menu mobile, clipboard (dengan fallback)
- `README.md` — file ini

## Cara lihat

**Dari Web UI Loka (di HP):** buka `http://127.0.0.1:8088/projects/portfolio-loka-muse/`
— disajikan langsung oleh server Loka (rute `/projects/`, hanya file
`.html/.css/.js`/gambar, path dibatasi di dalam folder `projects/`).

**Dari file biasa:** buka `index.html` di browser apa pun. Semua path
relatif, jadi tidak butuh server.

## Konten

Angka-angka di halaman ini diukur langsung, bukan klaim brosur:

- RAM Loka idle ~21 MB, router 9router-nano ~43 MB (diukur di mesin tes)
- 0 dependensi Python (stdlib saja)
- Perbandingan harness dari riset 2026-11-26 (Hermes ~2 GB, OpenClaw 2–4 GB)
- Jadwal workflow asli: berita AI 07:00, garapan 08:00 & 18:00 WIB
