# Catatan Kalibrasi & Analisis Garis Dasar D3 (Bagian 8.3)

- **Sumber Acuan UCI D3:** 16 sensor Figaro TGS (4 tipe × 4 unit: `TGS-2600`, `TGS-2602`, `TGS-2610`, `TGS-2620`) dengan tegangan pemanas tetap 5 V dalam kamar gas terkendali (100 Hz, ~11,69 jam).
- **Perangkat Keras Tersedia pada Penugasan Ini:**
  - Mikrokontroler: ESP32-S3 (Flash 16 MB, CPU 160 MHz).
  - Keterbatasan fasilitas fisik: modul ADC `ADS1115` dan larik sensor gas fisik tidak disediakan, sehingga seluruh analisis garis dasar dan pengujian alur akuisisi dijalankan atas data kampanye D3 (`hasil/analisis_d3_lengkap.json` dan mode `replay`).
- **Hasil Analisis Garis Dasar & Hanyutan (*Baseline Drift*) dari Rekaman 0 ppm D3 (`ethylene_CO.txt`):**
  - Jumlah jendela udara bersih (`ethylene = 0 ppm` & `CO = 0 ppm`): **`5.071` jendela** pada rentang waktu `5,45 s` s.d. `42.084,73 s`.
  - Perbandingan rata-rata resistansi garis dasar awal vs akhir sesi (`s00..s07`, dalam `kOhm`):
    - `s00` (`TGS2602_1`): `21,369 -> 27,312 kOhm` (`+27,81%`)
    - `s01` (`TGS2602_2`): `16,500 -> 340,570 kOhm` (`+1964,00%`, kanal mengalami anomali/putus)
    - `s02` (`TGS2600_1`): `30,221 -> 18,325 kOhm` (`-39,36%`)
    - `s03` (`TGS2600_2`): `25,362 -> 16,549 kOhm` (`-34,75%`)
    - `s04` (`TGS2610_1`): `23,101 -> 32,272 kOhm` (`+39,70%`)
    - `s05` (`TGS2610_2`): `17,063 -> 25,146 kOhm` (`+47,38%`)
    - `s06` (`TGS2620_1`): `25,019 -> 17,485 kOhm` (`-30,11%`)
    - `s07` (`TGS2620_2`): `22,908 -> 16,228 kOhm` (`-29,16%`)
  - Deret waktu garis dasar tersimpan di [baseline_drift_d3.dat](../dok/dat/baseline_drift_d3.dat) dan diplot oleh [baseline_drift_d3.gp](../dok/gnuplot/baseline_drift_d3.gp).
- **Batas Klaim:** Model terlatih UCI D3 tidak dapat diklaim akurat untuk gas ruangan nyata tanpa kalibrasi ulang pada larik sensor fisik (`[PERLU VERIFIKASI]` untuk `T-LIV-01` apabila modul ADS1115 + sensor fisik ditambahkan di masa depan).
