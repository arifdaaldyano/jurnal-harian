# Jurnal Harian Energi ⚡

Proyek otomasi harian untuk mahasiswa dan praktisi energi: setiap hari mengambil **satu artikel ilmiah akses terbuka (Open Access)** seputar topik energi, menganalisisnya secara mendalam dalam Bahasa Indonesia, mempublikasikannya ke situs statis [GitHub Pages](docs/), dan mengirimkan intisari eksekutif melalui email Gmail.

Sistem dirancang modular dan tangguh: **dapat berjalan sepenuhnya tanpa kunci API atau kredensial email terlebih dahulu** berkat mode `--mock` dan `--no-ai`.

---

## 📅 Jadwal Topik Harian

Topik harian ditentukan otomatis di [`config.yaml`](config.yaml) berdasarkan hari dalam seminggu:

| Hari | Topik | Fokus Kata Kunci Riset |
| :--- | :--- | :--- |
| **Senin** | *Renewable Energy* | PLTS, turbin angin, hidrogen hijau, biomassa, geotermal |
| **Selasa** | *Oil, Gas & LNG* | Pencairan LNG, refrigeran, sweetening gas, subsea pipeline |
| **Rabu** | *Power Plant & Thermal* | Siklus kombinasi gas (CCGT), sCO2, waste heat Rankine, boiler |
| **Kamis** | *Machine Learning for Energy* | Surrogate model, peramalan beban, neural network, kontrol baterai |
| **Jumat** | *Techno-Economics* | Analisis LCOE, NPV transisi energi, keekonomian CCUS & BESS |
| **Sabtu** | *Offshore Engineering* | Floating offshore wind, integritas jacket platform, riser laut |
| **Minggu** | *Bebas / Emerging Tech* | Smart grid, reaktor nuklir modular (SMR), solid-state battery |

Untuk mengubah atau menambah kata kunci, cukup sunting daftar di [`config.yaml`](config.yaml).

---

## 🛠️ Panduan Penyiapan (Setup)

### 1. Kloning & Penyiapan Lingkungan Lokal

```bash
# Masuk ke folder proyek
cd "jurnal-harian"

# Buat berkas konfigurasi lokal dari contoh
copy .env.example .env     # Windows PowerShell / CMD
# atau: cp .env.example .env (Linux / macOS)

# Pasang pustaka Python yang dibutuhkan
pip install -r requirements.txt
```

### 2. Pilihan Mode Eksekusi

Pipeline mendukung 4 mode operasi yang fleksibel:

- `--mock`: Menghasilkan data sampel realistis tanpa panggil API dan tanpa kuota.
- `--no-ai`: Melewati AI; menyusun ringkasan dari metadata resmi dan teks abstrak asli penerbit OpenAlex dengan label *"Ringkasan AI belum aktif"*.
- `--live`: Menjalankan analisis naskah menggunakan model Claude API (`claude-sonnet-5-5`). **Hanya aktif jika `ANTHROPIC_API_KEY` terisi di `.env`**. Jika kunci belum diatur, sistem otomatis dialihkan ke mode `--no-ai` tanpa error.
- `--dry-run`: Menjalankan alur secara lokal, mencetak hasil, menulis file pratinjau (`data/email_preview.html` dan `data/preview_summary.json`), tanpa mengubah riwayat paper (`data/seen.json`) dan tanpa mengirim email SMTP.

Contoh perintah lokal:
```bash
# 1. Uji coba pengambilan paper OpenAlex
python scripts/fetch_paper.py --dry-run --topic ml_energy

# 2. Uji coba peringkasan contoh realistis
python scripts/summarize.py --mock --dry-run

# 3. Uji coba peringkasan tanpa API AI
python scripts/summarize.py --no-ai --input data/latest_paper.json --dry-run

# 4. Pratinjau email HTML lokal
python scripts/send_email.py --dry-run
```

---

### 3. Mengaktifkan GitHub Pages (Website Publik)

Situs web statis disimpan di dalam folder [`docs/`](docs/). Untuk mengaktifkannya:

1. Buka repositori proyek Anda di GitHub.
2. Masuk ke menu **Settings** > **Pages**.
3. Pada bagian **Build and deployment**:
   - **Source**: Pilih `Deploy from a branch`.
   - **Branch**: Pilih `main` dan folder `/docs`.
4. Klik **Save**. Dalam 1-2 menit situs Anda akan aktif di alamat:  
   `https://<username>.github.io/<nama-repo>/`

---

### 4. Membuat Sandi Aplikasi Gmail (Gmail App Password)

Untuk mengirimkan email harian tanpa membagikan kata sandi akun utama:

1. Buka [Google Account Security](https://myaccount.google.com/security).
2. Pastikan **Verifikasi 2 Langkah (2-Step Verification)** sudah aktif.
3. Cari menu **Sandi Aplikasi (App Passwords)**.
4. Masukkan nama aplikasi (misal: `Jurnal Harian`) lalu klik **Buat (Create)**.
5. Salin 16 karakter sandi yang dihasilkan (misal: `abcd efgh ijkl mnop`).
6. Masukkan ke file `.env` lokal Anda:
   ```env
   EMAIL_ADDRESS=email_anda@gmail.com
   EMAIL_APP_PASSWORD=abcdefghijklmnop
   EMAIL_TO=tujuan_email@gmail.com
   ```
7. Uji koneksi email:
   ```bash
   python scripts/send_email.py --test
   ```

---

### 5. Menambahkan GitHub Secrets

Agar GitHub Actions dapat menjalankan pipeline otomatis:

1. Buka repositori GitHub Anda > **Settings** > **Secrets and variables** > **Actions**.
2. Klik tombol **New repository secret** untuk masing-masing variabel:
   - `ANTHROPIC_API_KEY`: Kunci API Claude dari console.anthropic.com (bila sudah punya).
   - `EMAIL_ADDRESS`: Alamat Gmail pengirim.
   - `EMAIL_APP_PASSWORD`: 16 digit Sandi Aplikasi Gmail.
   - `EMAIL_TO`: Alamat email tujuan penerima ringkasan.

> **PENTING**: Berkas `.env` telah didaftarkan ke [`.gitignore`](.gitignore). Jangan pernah memasukkan kunci API atau kata sandi ke dalam commit Git atau percakapan chat.

---

### 6. Menjalankan Uji Coba Pertama `--live` Secara Lokal

Jika Anda sudah mengisi `ANTHROPIC_API_KEY` di `.env`:

```bash
# Ambil paper hari ini
python scripts/fetch_paper.py --output data/latest_paper.json

# Jalankan ekstraksi PDF & ringkasan Claude API (mode live)
python scripts/summarize.py --live --input data/latest_paper.json --dry-run

# Buka file data/email_preview.html di browser untuk melihat hasilnya
```

---

### 7. Mengaktifkan Jadwal Otomatis GitHub Actions

Secara bawaan, jadwal otomatis dinonaktifkan agar aman saat repositori pertama kali diunggah.  
Ketika seluruh *Secrets* telah disetel di GitHub:

1. Buka berkas [`.github/workflows/daily.yml`](.github/workflows/daily.yml).
2. Temukan baris pemicu jadwal:
   ```yaml
   # schedule:
   #   - cron: "0 23 * * *"
   ```
3. Hapus tanda `#` sehingga menjadi:
   ```yaml
   schedule:
     - cron: "0 23 * * *"
   ```
4. Lakukan commit dan push ke branch `main`. Pipeline kini akan berjalan otomatis setiap hari pukul **06:00 WIB** (23:00 UTC hari sebelumnya). Anda juga dapat memicunya kapan saja melalui tombol **Run workflow** di tab **Actions**.

---

## 📂 Struktur Berkas Proyek

```text
jurnal-harian/
├── .github/
│   └── workflows/
│       └── daily.yml          # Otomasi GitHub Actions (fetch, summarize, email, commit)
├── config.yaml                # Konfigurasi topik harian, kata kunci, & pool polite OpenAlex
├── data/
│   ├── seen.json              # Riwayat ID/DOI paper yang sudah diproses (anti-duplikasi)
│   ├── latest_paper.json      # Metadata paper terakhir yang diunduh
│   ├── preview_summary.json   # Output ringkasan sementara (mode dry-run)
│   └── email_preview.html     # Pratinjau visual HTML email
├── docs/                      # Situs web statis GitHub Pages
│   ├── index.html             # Tampilan utama paper hari ini + panel tab interaktif
│   ├── archive.html           # Halaman arsip naskah ilmiah lengkap & filter
│   ├── manifest.json          # Konfigurasi PWA (instalasi layar utama HP)
│   ├── sw.js                  # Service Worker untuk akses luring (offline)
│   ├── icon-192.png           # Ikon aplikasi web
│   ├── icon-512.png
│   └── data/
│       ├── index.json         # Katalog indeks seluruh naskah
│       ├── sample-1.json      # Naskah contoh 1 (ML LNG)
│       ├── sample-2.json      # Naskah contoh 2 (PLTS Baterai)
│       └── sample-3.json      # Naskah contoh 3 (Offshore Jacket)
├── scripts/
│   ├── fetch_paper.py         # Pengambil naskah OpenAlex + verifikasi HTTP HEAD
│   ├── summarize.py           # Ekstraksi PDF (pypdf) + 2x Claude API / fallback no-ai
│   └── send_email.py          # Pengirim email Gmail SMTP SSL port 465
├── .env.example               # Template variabel lingkungan aman
├── .gitignore                 # Mencegah .env dan berkas privat terunggah ke Git
├── requirements.txt           # Daftar dependensi Python
└── README.md                  # Dokumentasi panduan lengkap
```

---

## 💡 Fitur Kunci untuk Mahasiswa

1. **Panel Baca Kritis**: Memisahkan secara tegas antara *Asumsi & Keterbatasan yang Dinyatakan Penulis* vs *Bahan Berpikir Kritis dari AI (opini, bukan fakta)*.
2. **Kuis Interaktif & Spaced Repetition**: Pertanyaan kuis yang salah dijawab disimpan di `localStorage` dan dijadwalkan ulang untuk diuji kembali pada H+1, H+3, dan H+7.
3. **Catatan Pribadi**: Kolom catatan per naskah yang dapat diekspor menjadi berkas Markdown (`.md`) atau JSON untuk bahan skripsi, laporan proyek, atau catatan Obsidian/Notion.
4. **Sitasi Standar APA 7**: Sitasi ilmiah dibuat langsung dari metadata penerbit dengan satu tombol salin.
5. **Mobile First & PWA**: Tampilan responsif nyaman dibaca dari ponsel dan dapat dipasang ke layar utama ponsel (Add to Home Screen).
