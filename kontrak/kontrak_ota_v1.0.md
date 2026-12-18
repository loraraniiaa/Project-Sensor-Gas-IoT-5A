# Kontrak Manifes dan Protokol OTA v1.0 (Milestone M2)

- **Tenant:** `uji` | **Device ID:** `g00-b02` | **Broker 5C:** `mqtt://roundhouse.proxy.rlwy.net:43571`
- **Tata Letak Partisi (`firmware/partisi.csv`):**
  - `nvs`: `0x9000` (20 KB) — menyimpan `campaign_id`, `fw_version_sasaran`, status prareboot OTA
  - `otadata`: `0xE000` (8 KB) — pointer slot aktif ESP-IDF
  - `ota_0` (Slot A): `0x10000` (3 MB = `3.145.728` byte)
  - `ota_1` (Slot B): `0x310000` (3 MB = `3.145.728` byte)

## B.1 Mesin Keadaan (10 State pada `ota/status`)
`IDLE` -> `OFFERED` -> `DOWNLOADING` -> `VERIFYING` -> `READY_TO_BOOT` -> `REBOOTING` -> `SELF_TEST` -> `CONFIRMED` | `FAILED` | `ROLLED_BACK`.

## B.2 Aturan Wajib
1. **Validasi Manifes (`B.1`):** Perangkat memeriksa `schema_version`, `device_id`, `chunk_encoding == "base64"`, `fw_version_code > berjalan` (kecuali `allow_downgrade == true`), `berjalan >= min_fw_version_code`, dan `fw_size_byte <= ukuran_partisi_pasif`.
2. **Penulisan Idempoten (`T-OTA-07`):** Setiap `ota/chunk` diverifikasi `chunk_sha256` dan ditulis ke slot pasif pada offset `seq * chunk_size_byte`. Potongan duplikat/tak berurutan tetap mengirim `ota/ack` tanpa merusak flash.
3. **Verifikasi Sebelum Boot (`O2`):** Baca ulang seluruh `fw_size_byte` dari flash pasif, cocokkan SHA-256 terhadap `fw_sha256` manifes sebelum `esp_ota_set_boot_partition`.
4. **Uji Mandiri Pasca-Boot (`B.4`):** Cek ADC/perangkat keras, uji `inferensi(&VEKTOR_ACUAN[0])` terhadap `KELUARAN_ACUAN[0]`, dan pastikan sambungan Wi-Fi/MQTT berhasil dalam batas `timeout_self_test_s`. Lulus -> `esp_ota_mark_app_valid_cancel_rollback()` + `CONFIRMED`; gagal -> `ROLLED_BACK` (`self_test_gagal` / `self_test_timeout` / `boot_gagal_watchdog`) + kembali ke slot lama.

## B.3 Riwayat Versi Kontrak

| Versi | Tanggal | Disetujui oleh | Perubahan |
|---|---|---|---|
| 1.0 | 2026-12-17 | 5A (Kelompok g09) / `[MENUNGGU TTD 5C]` | Versi awal M2 dengan 10 state dan persistensi NVS |
