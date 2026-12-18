# Berita Acara Uji Integrasi (I1–I6) — Templat (Bagian 13.3)

- **Tanggal:** `2026-12-18`
- **Peserta:** Kelompok 5A (`g09`) & Kelompok 5C (`Kelompok 7`)
- **Versi Kontrak Berlaku:** `v1.0` (`kontrak_mqtt_v1.0.md`, `kontrak_ota_v1.0.md`)
- **Broker Integrasi:** `mqtt://roundhouse.proxy.rlwy.net:43571` (Dasbor: `https://iot5c-platform-production.up.railway.app`)
- **Pengenal Perangkat:** `device_id = g00-b02`, `tenant = uji`
- **Hash Biner Firmware Berjalan (`v1.0.0`):** `3f3af874ab6520f64df1d9288162042e8ffdf0b84a67981680fc9cbd8c81273d`

## Ringkasan Sesi
- **I1 (Kontrak diperiksa silang & muatan perdana):** `[SELESAI — TERBUKTI]` (`g00-b02` berstatus `online` di `/api/ringkasan`, `ditolak=0`, `surat_mati=[]`)
- **I2 (Telemetri >= 30 menit):** `[BERJALAN — TERBUKTI DI SERVER 5C]` (`g00-b02` aktif > 55 menit sejak `05:21:44Z`, pesan terbit/diterima 5C = `3339`+, `ditolak = 0`, `duplikat = 1`; catatan: mode `replay` D3 karena sensor ADC fisik tidak tersedia; tunggu pengisian angka akhir bersama 5C)
- **I3 (Kampanye OTA berhasil):** `[BELUM]`
- **I4 (Kampanye OTA gagal + rollback):** `[BELUM]`
- **I5 (Laporan PDF atas data nyata):** `[BELUM]`
- **I6 (Uji ketahanan & pemulihan):** `[BELUM]`

## Tanda Tangan Perwakilan
- Perwakilan 5A: ______________________
- Perwakilan 5C: ______________________
