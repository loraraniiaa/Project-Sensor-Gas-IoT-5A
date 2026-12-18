# Skema Rangkaian & Pengkondisian Sinyal (Mode `live`)

- **Bus I2C ESP32-S3:**
  - `SDA`: `GPIO8`
  - `SCL`: `GPIO9`
  - Kecepatan bus: `100 kHz`
- **Pengubah Analog ke Digital (`ADS1115`):**
  - Alamat dasar: `0x48` (`ADDR` ke `GND`) untuk kanal `s00..s03` (`AIN0..AIN3`).
  - Alamat opsional kedua: `0x49` (`ADDR` ke `VDD`) untuk kanal `s04..s07` (`AIN0..AIN3`).
  - Mode pembacaan di [akuisisi.rs](../firmware/src/akuisisi.rs): *single-shot* per kanal (`PGA = +/-4.096 V`, `128 SPS`), lalu dikonversi dengan rumus `kOhm = 40000 / S_i`.
- **Catatan Pembuatan Diagram PDF (`skema_pengkondisian.pdf`):** `[PERLU VERIFIKASI — ekspor gambar rangkaian listrik pembagi tegangan sensor TGS ke skema_pengkondisian.pdf sebelum penyerahan M7/M8]`.
