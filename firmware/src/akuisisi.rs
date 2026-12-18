//! Modul Akuisisi — Pembacaan sensor (mode live via I2C ADS1115) dan
//! pemutaran ulang cuplikan mentah D3 (mode replay), dengan pra-pemrosesan identik Python.

use crate::model::{
    CUPLIKAN_REPLAY_MENTAH, JUMLAH_CUPLIKAN_REPLAY, JUMLAH_FITUR, JUMLAH_KANAL, PANJANG_JENDELA,
    TARGET_REPLAY_ASLI,
};
use esp_idf_svc::hal::delay::FreeRtos;
use esp_idf_svc::hal::i2c::I2cDriver;
use log::warn;

/// Nama kanal D3 sesuai urutan dataset UCI: 4 tipe Figaro TGS x 4 unit.
pub const NAMA_KANAL: [&str; JUMLAH_KANAL] = [
    "s00", "s01", "s02", "s03", "s04", "s05", "s06", "s07",
    "s08", "s09", "s10", "s11", "s12", "s13", "s14", "s15",
];

/// Konversi pembacaan sensor D3 menjadi resistansi dalam kOhm:
/// Rumus resmi laman UCI D3: kOhm = 40000 / S_i
#[inline]
pub fn konversi_s_ke_kohm(s_val: f32) -> f32 {
    if s_val >= 100.0 {
        40000.0 / s_val
    } else {
        400.0
    }
}

/// Ekstrak 64 fitur [mean(16), std(16), min(16), max(16)] dari jendela resistansi kOhm.
/// Identik dengan ekstraksi fitur pada `src/muat.py`.
pub fn ekstrak_fitur_jendela(jendela: &[[f32; JUMLAH_KANAL]]) -> [f32; JUMLAH_FITUR] {
    let mut fitur = [0.0f32; JUMLAH_FITUR];
    let n = jendela.len().max(1) as f32;

    for ch in 0..JUMLAH_KANAL {
        let mut sum = 0.0f32;
        let mut min_v = f32::MAX;
        let mut max_v = f32::MIN;
        for row in jendela {
            let v = row[ch];
            sum += v;
            if v < min_v {
                min_v = v;
            }
            if v > max_v {
                max_v = v;
            }
        }
        let mean = sum / n;

        let mut var_sum = 0.0f32;
        for row in jendela {
            let d = row[ch] - mean;
            var_sum += d * d;
        }
        let std_v = (var_sum / n).sqrt();

        fitur[ch] = mean;
        fitur[JUMLAH_KANAL + ch] = std_v;
        fitur[2 * JUMLAH_KANAL + ch] = min_v;
        fitur[3 * JUMLAH_KANAL + ch] = max_v;
    }
    fitur
}

/// Jalankan mode replay penuh atas cuplikan mentah D3 (100x16 S_i):
/// mengonversi S_i -> kOhm -> ekstrak 64 fitur jendela langsung di papan (Gambar 8.1).
pub fn ambil_cuplikan_replay(
    indeks: usize,
) -> (
    [f32; JUMLAH_FITUR],
    [i32; JUMLAH_KANAL],
    [f32; JUMLAH_KANAL],
    String,
    [f32; 2],
) {
    let idx = indeks % JUMLAH_CUPLIKAN_REPLAY;
    let raw_win = &CUPLIKAN_REPLAY_MENTAH[idx];
    let mut kohm_win = vec![[0.0f32; JUMLAH_KANAL]; PANJANG_JENDELA];

    for t in 0..PANJANG_JENDELA {
        for ch in 0..JUMLAH_KANAL {
            kohm_win[t][ch] = konversi_s_ke_kohm(raw_win[t][ch]);
        }
    }

    let fitur = ekstrak_fitur_jendela(&kohm_win);
    let last_t = PANJANG_JENDELA - 1;
    let mut adc_akhir = [0i32; JUMLAH_KANAL];
    let kohm_akhir = kohm_win[last_t];
    for ch in 0..JUMLAH_KANAL {
        adc_akhir[ch] = raw_win[last_t][ch].round() as i32;
    }
    let sumber = format!("D3:cuplikan_mentah:{:02}", idx);
    (fitur, adc_akhir, kohm_akhir, sumber, TARGET_REPLAY_ASLI[idx])
}

/// Baca 1 kanal single-ended ADS1115 (AIN0..AIN3) melalui register konfigurasi 0x01
/// dan register konversi 0x00.
fn baca_satu_kanal_ads1115(bus: &mut I2cDriver<'_>, addr: u8, ch: u8) -> Option<i16> {
    // Bit OS=1 (single-shot), MUX=100+ch (AINx vs GND), PGA=001 (+/-4.096V), MODE=1 (single-shot)
    let mux = 0x04u8 + (ch & 0x03);
    let cfg_msb = 0x80u8 | (mux << 4) | 0x02 | 0x01;
    let cfg_lsb = 0x83u8; // 128 SPS, comparator disabled
    if bus.write(addr, &[0x01, cfg_msb, cfg_lsb], 50).is_err() {
        return None;
    }
    FreeRtos::delay_ms(10);
    let mut buf = [0u8; 2];
    if bus.write_read(addr, &[0x00], &mut buf, 50).is_err() {
        return None;
    }
    Some(i16::from_be_bytes(buf))
}

/// Baca ADS1115 pada bus I2C untuk mode live (hingga 2 chip @ 0x48 & 0x49 = 8 kanal fisik).
/// Bila perangkat keras ADS1115 tidak tersedia, gunakan cuplikan mentah D3 sebagai fallback
/// agar rantai ekstraksi fitur & inferensi tetap teruji (tetap ditandai `hw_ok = false`).
pub fn baca_ads1115_atau_simulasi(
    i2c: Option<&mut I2cDriver<'_>>,
    seq_idx: usize,
) -> ([i32; JUMLAH_KANAL], [f32; JUMLAH_KANAL], bool) {
    let mut adc = [0i32; JUMLAH_KANAL];
    let mut kohm = [0.0f32; JUMLAH_KANAL];
    let mut hardware_ok = false;

    if let Some(bus) = i2c {
        for ch in 0..4u8 {
            if let Some(raw) = baca_satu_kanal_ads1115(bus, 0x48, ch) {
                hardware_ok = true;
                let s_val = (raw as i32).max(100);
                adc[ch as usize] = s_val;
                kohm[ch as usize] = konversi_s_ke_kohm(s_val as f32);
            }
        }
        for ch in 0..4u8 {
            if let Some(raw) = baca_satu_kanal_ads1115(bus, 0x49, ch) {
                hardware_ok = true;
                let s_val = (raw as i32).max(100);
                adc[4 + ch as usize] = s_val;
                kohm[4 + ch as usize] = konversi_s_ke_kohm(s_val as f32);
            }
        }
        if !hardware_ok {
            warn!("ADS1115 @ 0x48/0x49 tidak terdeteksi; menggunakan cuplikan fallback D3 (hw_ok=false).");
        }
    }

    if !hardware_ok {
        let win_idx = (seq_idx / PANJANG_JENDELA) % JUMLAH_CUPLIKAN_REPLAY;
        let step_idx = seq_idx % PANJANG_JENDELA;
        let row = &CUPLIKAN_REPLAY_MENTAH[win_idx][step_idx];
        for ch in 0..JUMLAH_KANAL {
            let s_val = row[ch].round() as i32;
            adc[ch] = s_val;
            kohm[ch] = konversi_s_ke_kohm(row[ch]);
        }
    }

    (adc, kohm, hardware_ok)
}
