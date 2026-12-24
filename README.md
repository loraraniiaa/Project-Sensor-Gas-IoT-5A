# Sistem IoT Terintegrasi untuk Inferensi Sensor Gas — Kelas 5A (Tugas P3 / Dataset D3)

Proyek ini dibangun bersih mengikuti dokumen panduan kolaboratif Mata Kuliah Teknologi IoT (Kelas 5A & 5C), Departemen Teknik Instrumentasi, ITS Surabaya.

## 1. Identitas Kelompok
- **Kelas:** 5A (Sisi *Edge*, Embedded Rust, TinyML)
- **Kelompok / Tenant:** `g09` / integrasi aktif 5C: tenant `uji`, `device_id` `g00-b02` (`mqtt://roundhouse.proxy.rlwy.net:43571`)
- **Tugas & Dataset:** **P3 — D3** (*Gas Sensor Array Under Dynamic Gas Mixtures*, UCI #322, DOI: `10.24432/C5WP4C`, Lisensi: CC BY 4.0)
- **Anggota & Pembagian Kerja:**
  - Lora Rania Sondi (NRP 2042241096) — program sisi tepi (pelatihan/kuantisasi model, firmware Rust ESP32-S3, klien OTA) dan program pendukung
  - Azkia Safadina Nuha (NRP 2042241110) — pembuatan dan pemantauan dashboard ThingsBoard P3/D3; penyusunan laporan bersama Lora Rania Sondi

## 2. Perintah Tunggal Build, Training, & Kompilasi Laporan
- **Menyiapkan kartu data & checksum (M1):**
  ```powershell
  python tools/buat_kartu_data.py
  ```
- **Alur Python (M3–M4):**
  ```powershell
  python src/muat.py
  python src/praproses.py --uji-unit --bekukan
  python src/latih.py
  python tools/buat_vektor_acuan.py
  python tools/ekspor_bobot.py
  python src/evaluasi.py
  ```
- **Build & Flash Firmware Rust ESP32-S3 (M4–M6):**
  ```powershell
  cd firmware
  cargo build
  espflash flash --port COM10 --bootloader C:\t5p3\xtensa-esp32s3-espidf\debug\bootloader.bin --partition-table partisi.csv --flash-size 16mb --erase-parts otadata C:\t5p3\xtensa-esp32s3-espidf\debug\iot5-p3-d3 --monitor
  ```
- **Kompilasi Laporan LaTeX (`dok/laporan.tex`):**
  ```powershell
  cd dok
  pdflatex --disable-installer -interaction=nonstopmode -no-shell-escape laporan.tex
  bibtex laporan
  pdflatex --disable-installer -interaction=nonstopmode -no-shell-escape laporan.tex
  pdflatex --disable-installer -interaction=nonstopmode -no-shell-escape laporan.tex
  ```

## 3. Daftar Versi Alat & Pustaka
- **Python & Pustaka:** lihat `hasil/lingkungan.txt` (`Python 3.13.3`, `numpy`, `pandas`, `scikit-learn`, `pyyaml`, `paho-mqtt`)
- **Rust & ESP-IDF:** `rustc` toolchain `esp`, ESP-IDF `v5.3.2`, crate tercatat di `firmware/Cargo.lock` (`esp-idf-svc 0.51`, `embedded-svc 0.28`, `serde 1.0`, `sha2 0.10`)
- **Broker MQTT Integrasi:** Broker Mosquitto Railway Kelas 5C (`roundhouse.proxy.rlwy.net:43571`, MQTT TCP non-TLS), paralel dengan pemantauan ThingsBoard Cloud (`mqtt.thingsboard.cloud:1883`) & uji lokal EMQX Cloud TLS (`8883`)
- **Distribusi TeX:** MiKTeX (`pdflatex`, `bibtex`)
- **gnuplot:** `gnuplot 6.0 patchlevel 4` (sudah terpasang dan merender grafik di `dok/gbr/*.pdf`)

## 4. Peta Berkas Keluaran ke Angka & Gambar di Laporan
- Kartu data & selisih baris UCI: `data/kartu_data_D3.md`, `data/checksums.sha256`, `hasil/ringkasan_muat.json`
- Pembekuan himpunan uji: `hasil/manifes_uji.json`, `hasil/manifes_uji.json.sha256`
- Metrik 5-fold CV & garis dasar: `hasil/metrik_P3.json`, `hasil/skor_per_lipatan.csv`, `dok/dat/skor_per_lipatan.dat`
- Sebaran prediksi & residu: `hasil/residu_P3.csv`, `dok/dat/residu_P3.dat`
- Kuantisasi & kesetaraan papan: `hasil/ekspor_ringkasan.json`, `hasil/vektor_acuan.csv`, `hasil/uji_acuan_papan.csv`, `hasil/waktu_inferensi.csv`

## 5. Daftar Butir yang Belum Selesai (Status Terbuka)
- Pengujian OTA terintegrasi dari Panel D4 Kelas 5C (`I3`, `I4`), uji ketahanan putus daya (`I6`), papan kedua (`g00-b03`), pembangkitan laporan PDF gabungan 5C (`I5`), dan penandatanganan final `kontrak/berita_acara_integrasi_I1.md` (`I1` & streaming kontinu `I2` pada `g00-b02` sudah aktif dengan `ditolak=0`).
- Perekaman mode `live` dengan sensor fisik & ADS1115 (`hasil/live_rekaman.csv`) dan ekspor diagram `dok/skema_pengkondisian.pdf`.

## 6. Daftar Pernyataan `[PERLU VERIFIKASI]`
- **Kinerja perangkat keras mode `live` (`dok/catatan_kalibrasi.md`):** `[PERLU VERIFIKASI]` karena papan belum direkam bersama larik sensor gas & ADS1115 fisik (mode fallback D3 menandai `hw_ok=false`).

## 7. Pernyataan Bebas Kredensial
Seluruh berkas sumber, konfigurasi contoh (`.env.contoh`, `src/konfigurasi.contoh.yaml`), dan riwayat commit Git di repositori ini **tidak memuat** kata sandi, token akses, maupun kunci privat. Rahasia lokal disimpan hanya di `.env` yang dikecualikan melalui `.gitignore`.
