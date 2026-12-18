# Kontrak Topik dan Muatan MQTT v1.0 (Milestone M2)

- **Tenant:** `uji`
- **Device ID:** `g00-b02` (`username` MQTT wajib sama dengan `device_id`)
- **Broker Integrasi 5C (Kelompok 7):** `roundhouse.proxy.rlwy.net:43571` (MQTT TCP biasa tanpa TLS, `EMQX_TLS=false`)
- **Dasbor Web 5C:** `https://iot5c-platform-production.up.railway.app`
- **Tugas:** P3 — Dataset D3 (*Gas Sensor Array Under Dynamic Gas Mixtures*, DOI: `10.24432/C5WP4C`, Lisensi: CC BY 4.0)
- **Batas Ukuran Muatan Maksimum (V6):** `4096` byte UTF-8 JSON

## A.1 Pola Topik
`iot5/{tenant}/{device_id}/{kategori}/{subtopik}`

## A.2 Daftar Topik Lengkap

| Subtopik | Terbit | QoS | Retained | Laju Maksimum |
|---|---|---|---|---|
| `telemetry/inference` | 5A | 1 | tidak | `1/detik` |
| `telemetry/raw` | 5A | 0 | tidak | `1/detik` (batas atas `10/detik`) |
| `telemetry/health` | 5A | 1 | tidak | `1/menit` |
| `event/alarm` | 5A | 1 | tidak | dipicu kejadian, jeda minimum `15 detik` |
| `ota/status` | 5A | 1 | tidak | dipicu transisi keadaan |
| `ota/ack` | 5A | 1 | tidak | satu per potongan (tanpa pengumpulan) |
| `ota/offer` | 5C | 1 | tidak | dipicu kampanye |
| `ota/chunk` | 5C | 1 | tidak | `10/detik` (mengikuti laju `ota/ack`) |
| `state/online` | 5A | 1 | ya | saat sambung (`boot`), `shutdown`, dan `will` |

## A.3 Medan Wajib Bersama (`schema_version: "1.0"`)
`schema_version`, `device_id`, `msg_id` (`{device_id}-b{boot}-{tag}-{seq}`), `ts` (UTC ISO 8601 `YYYY-MM-DDTHH:MM:SSZ`), `ts_sync` (`boolean`), `uptime_ms` (`integer`), `fw_version` (`string`), `mode` (`"replay"` | `"live"`), `synthetic` (`false` di papan, `true` pada `tools/penerbit_tiruan.py`). Seluruh topik (`ota/status` dan `ota/ack` termasuk) membawa 9 medan wajib ini.

## A.4 Tugas Regresi (`telemetry/inference`)
- `tugas`: `"regresi"`
- `label`: `null`, `label_idx`: `null`, `skor`: `null`
- `nilai`: `<f32>` (skalar angka utama konsentrasi etilena ppm sesuai skema `muatan_v1.0.json`)
- `nilai_detail`: `{"ethylene": <f32>, "co": <f32>}` (rincian kedua target P3)
- `nilai_satuan`: `"ppm"`
- `latensi_inferensi_us`: `integer`
- `sumber_cuplikan`: `string` (mis. `"D3:jendela:00001"` atau `"live:ads1115"`)

## A.5 Sensor Mentah (`telemetry/raw`)
- `kanal`: `["s00".."s15"]` (16 kanal Figaro TGS urutan D3: `TGS2602, TGS2600, TGS2610, TGS2620`)
- `nilai_adc`: `integer[16]`, `nilai_satuan`: `"LSB"`
- `resistansi_kohm`: `f32[16]` (`40000.0 / S_i`)
- `suhu_c`: `f32 | null`, `kelembapan_rh`: `f32 | null`

## A.6 Kejadian Alarm (`event/alarm`)
- `jenis` yang diizinkan: `"konsentrasi_ethylene_tinggi"`, `"konsentrasi_co_tinggi"`
- `tingkat`: `"info"` | `"peringatan"` | `"kritis"`
- `nilai_pemicu`, `ambang`, `pesan` (teks pendek aman dari karakter templat)

## A.7 Catatan Opsional Pemetaan ThingsBoard (Bagian 9.5)
Bila dasbor pemantauan tambahan ThingsBoard Cloud digunakan secara paralel oleh Kelompok 5A, topik baku ThingsBoard adalah `v1/devices/me/telemetry` dan `v1/devices/me/attributes` (di luar broker integrasi utama Kelas 5C).

## A.8 Riwayat Versi Kontrak

| Versi | Tanggal | Disetujui oleh | Perubahan |
|---|---|---|---|
| 1.0 | 2026-12-17 | 5A (Kelompok g09) | Versi awal M2 untuk Tugas P3 (D3) |
| 1.0.1 | 2026-12-18 | 5A (G09) & 5C (Kelompok 7) | Penyelarasan broker Railway `roundhouse.proxy.rlwy.net:43571` (tanpa TLS), `msg_id` per-boot, `nilai` skalar + `nilai_detail`, serta 9 medan wajib pada `ota/status` & `ota/ack` |
