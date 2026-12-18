# Kartu Data D3 — Gas Sensor Array Under Dynamic Gas Mixtures

## K1. Identitas Resmi Himpunan Data
- **Nama resmi:** Gas Sensor Array Under Dynamic Gas Mixtures
- **Donatur:** Jordi Fonollosa (tanggal donasi UCI: `2015-03-19`)
- **Tautan UCI:** https://archive.ics.uci.edu/dataset/322/gas+sensor+array+under+dynamic+gas+mixtures
- **DOI:** `10.24432/C5WP4C`
- **Lisensi:** CC BY 4.0
- **Sitasi artikel asal:** J. Fonollosa, S. Sheik, R. Huerta, dan S. Marco, "Reservoir computing compensates slow response of chemosensor arrays exposed to fast varying gas concentrations in continuous monitoring," *Sensors and Actuators B: Chemical*, vol. 215, pp. 618–629, 2015.
- **Tanggal unduh & audit lokal:** `2026-12-17`

## K2. Daftar Berkas, Ukuran, dan Hash SHA-256 (`data/checksums.sha256`)

| Berkas | Ukuran (byte) | SHA-256 (terverifikasi 2x pada `T-DAT-01`) |
|---|---|---|
| `d3_uci322.zip` | `369,001,314` | `8b6323b801363e11343ba1a5a7718e76666b715e753b3a40dbdfd1838d953fe7` |
| `ethylene_CO.txt` | `642,945,087` | `eb979ebf40f22bb7206b4fdd335fad6da51ad0289d2a37fdb1fff2f6e425487e` |
| `ethylene_methane.txt` | `638,311,247` | `a00f383f2734850cf61370dc687cb09e9b400648549567a2f6a43e5c6a99aaf2` |

## K3. Jumlah Baris Hasil Hitungan Sendiri (Pembacaan *Chunked*)
- **`ethylene_CO.txt`** (kampanye utama yang dimodelkan pada Tugas P3):
  - Header 1 baris: `Time (seconds), CO conc (ppm), Ethylene conc (ppm), sensor readings (16 channels)`
  - Total baris data terbaca: **`4,208,261`** baris (`t = 4.42 s` s.d. `42087.54 s`, ~11,69 jam pada 100 Hz)
  - Baris lolos penyaringan fisik (`S_i in [100, 100000]`): **`1,389,002`** baris
  - Baris dibuang total: **`2,819,259`** baris
- **`ethylene_methane.txt`** (kampanye kedua, didokumentasikan sebagai referensi pembanding):
  - Total baris data terbaca: **`4,178,504`** baris (`t = 2.18 s` s.d. `41790.19 s`)
  - Baris lolos penyaringan fisik: **`4,178,286`** baris
  - Baris dibuang total: **`218`** baris

## K4. Daftar Kolom, Satuan, dan Peran
Setiap berkas berisi **19 kolom**:
- Kolom `0`: `Time` (detik, `s`) — **pengenal urutan waktu** untuk pembagian blok waktu & penjagaan celah jendela.
- Kolom `1`: `CO_conc` atau `Methane_conc` (`ppm`) — **target regresi #2**.
- Kolom `2`: `Ethylene_conc` (`ppm`) — **target regresi #1**.
- Kolom `3..18`: `s00..s15` (16 kanal sensor Figaro TGS: 4 tipe × 4 unit `TGS-2600`, `TGS-2602`, `TGS-2610`, `TGS-2620`) — **masukan**, dikonversi sesuai laman UCI menjadi resistansi `kOhm = 40000.0 / S_i`.

## K5. Sebaran Target (Setelah Penyaringan Valid)

| Berkas | Target | Min (ppm) | P25 (ppm) | Median (ppm) | P75 (ppm) | Maks (ppm) | Proporsi 0 ppm |
|---|---|---|---|---|---|---|---|
| `ethylene_CO.txt` | `ethylene` | 0.00 | 0.00 | 0.00 | 10.00 | 20.00 | 53.81% |
| `ethylene_CO.txt` | `co` | 0.00 | 0.00 | 0.00 | 266.67 | 533.33 | 65.18% |
| `ethylene_methane.txt` | `ethylene` | 0.00 | 0.00 | 0.00 | 8.33 | 20.00 | 56.85% |
| `ethylene_methane.txt` | `methane` | 0.00 | 0.00 | 0.00 | 100.00 | 296.67 | 55.73% |

## K6. Nilai Hilang, Di Luar Rentang, dan Baris Dibuang Beserta Alasannya
Pada `ethylene_CO.txt`:
- Baris non-finit (`NaN`/`Inf`): `0`
- Baris dengan nilai `S_i <= 0`: **`834,550`** (tidak sah secara fisik karena pembagi `40000 / S_i` menghasilkan resistansi negatif atau tak hingga; jumlah per kanal: `[161, 834334, 264, 17, 60, 170, 165, 67, 0, 0, 0, 0, 0, 0, 0, 0]`)
- Baris dengan `0 < S_i < 100`: **`1,984,709`** (dibuang karena nilai `S_i` mendekati nol menyebabkan lonjakan artifisial `kOhm > 400 kOhm` yang mendistorsi penskalaan dan kuantisasi; jumlah per kanal: `[64, 1984621, 182, 356, 206, 80, 242, 302, 0, 0, 0, 0, 0, 0, 0, 0]`)
- Baris dengan `S_i > 100000`: `0`

Pada `ethylene_methane.txt`:
- Baris non-finit: `0` | `S_i <= 0`: `162` | `0 < S_i < 100`: `56` | `S_i > 100000`: `0`

## K7. Variabel Pengelompokan Pembagian Data & Pembenaran
- **Kampanye terpisah (Bagian 6.2.3):** Kami melatih dan menguji di dalam satu kampanye (`ethylene_CO.txt`) dan tidak menggabungkannya dengan `ethylene_methane.txt`.
- **Satuan pembagian:** **Blok waktu berurutan** pada kolom `Time` dengan jendela tak bertumpang-tindih `100` cuplikan (`1,0 s` pada 100 Hz) dan **jeda wajib `2` jendela penuh (`>= 1` jendela)** di setiap batas latih-uji, serta membuang jendela yang melintasi celah waktu (`dt > 0,05 s`) akibat penyaringan baris rusak. Pembagian acak per baris ditolak karena korelasi temporal tinggi pada 100 Hz akan membocorkan data latih ke sisi uji.

## K8. Penjelasan Selisih Terhadap Metadata Laman UCI (Tabel 4.2 Panduan)
- Tabel 4.2 dokumen panduan mencantumkan jumlah instans D3 sebagai `4.178.504` baris.
- Hitungan langsung kami pada arsip UCI yang diunduh (`DOI: 10.24432/C5WP4C`) menghasilkan **`4,208,261`** baris data pada `ethylene_CO.txt` dan **`4,178,504`** baris data pada `ethylene_methane.txt` (total `8,386,765` baris data di kedua berkas).
- Selisih pada `ethylene_CO.txt` terhadap angka referensi `4.178.504` terjadi karena berkas mentah memuat rekaman kontinu penuh (~11,69 jam) termasuk bagian awal/transien dengan pembacaan sensor bernilai negatif (`s01` saja menyumbang `834,334` baris `<= 0`) yang belum disaring pada berkas teks mentah UCI.
