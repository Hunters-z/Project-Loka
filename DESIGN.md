# DESIGN.md — Loka Muse

Catatan arah desain (skill awwwards, 19 Des 2026). Skor internal
sebelum pass ini 66,8 (Design 6,9 / Usability 6,8 / Creativity 6,4 /
Content 6,0); penahan utama: empty state kosong 60% layar tanpa CTA.

## Konsep
**Ruang kerja di saku.** Agen tinggal di HP pengguna — bukan layanan
awan. Signature moment: empty state sesi kosong sebagai poster —
mark robot garis besar, display type "Agen AI yang tinggal di HP
kamu.", cap status mono berisi angka nyata (skill aktif, Workflow,
provider), satu CTA utama (Hubungkan provider, hanya bila belum ada
provider), dan chip perintah asli (/gambar, /suara, Workflow, skill)
yang mengisi composer tanpa mengirim.

## Sistem
- Warna tema sendiri: ground `#F8FAFC`, ink `#0F172A`, muted
  `#64748B`, line `#E2E8F0`, accent biru `#2563EB`. Grid biru sangat
  tipis (44px) bermasker radial hanya di belakang poster.
- Tipografi: Plus Jakarta Sans (display, weight 800, tracking
  -0.035em), Inter/Plus Jakarta untuk UI, JetBrains Mono untuk cap
  status dan perintah. Semua self-hosted, offline penuh.
- Gerak (motion premium): ease-out `cubic-bezier(0.22,1,0.36,1)`
  untuk masuk/berubah, spring `cubic-bezier(0.34,1.56,0.64,1)`
  khusus lepas-tekan tombol, durasi 200–300ms, stagger 50ms
  (poster, nav, chip, isi modal, entrance GSAP/Motion). Tombol
  ditekan skala 0,96. Modal/popover muncul dari tombol yang
  diklik (origin di tombol + circular clip 280ms), sekeluarga
  circular reveal tema 300ms. Hanya transform/opacity/clip-path,
  mati total saat `prefers-reduced-motion` (termasuk skala tekan).
- Aturan: logika tidak diubah demi tampilan; status yang ditampilkan
  selalu nyata (tidak ada aktivitas simulasi); nama brand lain tidak
  masuk kecuali nama provider; kreator skill hanya di Skill Library.

## Pass semua halaman (19 Des 2026)
Bahasa visual poster diteruskan ke chat berisi, provider, Skill
Library, Workflow, pengaturan, inspector, dan semua modal:
judul modal display type 800, kartu modal radius 24 + animasi
rise satu easing, empty state grid tipis berbingkai putus-putus
dengan CTA nyata (Skill, Workflow, log inspector), cap status
mono, aksen biru 3px di kartu balasan agent. Duplikasi dibuang:
cap status hero (sudah ada di header/sub-bar) dan chip project
kedua di baris composer.

Mode gelap baru: ground `#0B1220`, surface `#111C30`, line
`#24334D`, aksen biru tema sendiri (bukan ungu). Toggle
matahari/bulan di header + kartu Tema Tampilan di Pengaturan →
Perilaku agent; tersimpan `localStorage` `loka_theme`, awal
mengikuti `prefers-color-scheme`, anti-kilat sebelum render.
Skor internal sesudah pass ini 75,0 (Design 7,7 / Usability 7,6 /
Creativity 7,2 / Content 7,0); penahan sisa: tiga bar atas
mobile masih ramai, interior diagram Workflow belum sekelas
poster, aria masih sedikit.
