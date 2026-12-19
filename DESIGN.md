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
- Gerak: satu easing `cubic-bezier(0.22,1,0.36,1)`; poster masuk
  stagger fade-rise 14px (60/140/220/300ms), hanya transform/opacity,
  mati total saat `prefers-reduced-motion`.
- Aturan: logika tidak diubah demi tampilan; status yang ditampilkan
  selalu nyata (tidak ada aktivitas simulasi); nama brand lain tidak
  masuk kecuali nama provider; kreator skill hanya di Skill Library.
