//! Modul Inferensi — Murni Rust, TANPA ketergantungan jaringan (Gambar 7.1).
//! Dapat diuji kesetaraannya terhadap Python tanpa menyalakan Wi-Fi/MQTT.

use crate::model::{
    BIAS, BOBOT_Q, BOBOT_SKALA, FITUR_RERATA, FITUR_SKALA, JUMLAH_FITUR, JUMLAH_TARGET,
    JUMLAH_VEKTOR_ACUAN, KELUARAN_ACUAN, VEKTOR_ACUAN,
};
use log::info;

/// Jalankan inferensi regresi terkuantisasi i8 atas 1 vektor fitur (64 elemen).
/// Menghasilkan prediksi [ethylene_ppm, co_ppm] yang dibatasi non-negatif (>= 0.0).
pub fn inferensi(masukan: &[f32; JUMLAH_FITUR]) -> [f32; JUMLAH_TARGET] {
    let mut std_fitur = [0.0f32; JUMLAH_FITUR];
    for i in 0..JUMLAH_FITUR {
        let skala = if FITUR_SKALA[i].abs() > 1e-12 {
            FITUR_SKALA[i]
        } else {
            1.0
        };
        std_fitur[i] = (masukan[i] - FITUR_RERATA[i]) / skala;
    }

    let mut keluaran = [0.0f32; JUMLAH_TARGET];
    for t in 0..JUMLAH_TARGET {
        let mut acc = 0.0f32;
        for i in 0..JUMLAH_FITUR {
            acc += std_fitur[i] * (BOBOT_Q[t][i] as f32) * BOBOT_SKALA[t];
        }
        let val = acc + BIAS[t];
        keluaran[t] = if val < 0.0 { 0.0 } else { val };
    }
    keluaran
}

/// Uji kesetaraan terhadap 100 vektor acuan Python (T-INF-01 & T-INF-02).
/// Mencetak baris CSV `UJI_ACUAN_CSV,...` untuk direkam ke `hasil/uji_acuan_papan.csv`.
pub fn jalankan_uji_acuan(ambang_ppm: f32) -> (f32, f32, usize) {
    let mut selisih_maks = 0.0f32;
    let mut total_selisih = 0.0f32;
    let mut jumlah_lulus = 0usize;

    info!(
        "T-INF-01: Menguji {} vektor acuan (ambang <= {:.4} ppm)...",
        JUMLAH_VEKTOR_ACUAN, ambang_ppm
    );
    for idx in 0..JUMLAH_VEKTOR_ACUAN {
        let pred = inferensi(&VEKTOR_ACUAN[idx]);
        let acuan = KELUARAN_ACUAN[idx];
        let diff0 = (pred[0] - acuan[0].max(0.0)).abs();
        let diff1 = (pred[1] - acuan[1].max(0.0)).abs();
        let d_max = diff0.max(diff1);
        if d_max > selisih_maks {
            selisih_maks = d_max;
        }
        total_selisih += (diff0 + diff1) * 0.5;
        if d_max <= ambang_ppm {
            jumlah_lulus += 1;
        }
        info!(
            "UJI_ACUAN_CSV,{},{:.6},{:.6},{:.6},{:.6},{:.6},{:.6}",
            idx, pred[0], pred[1], acuan[0], acuan[1], diff0, diff1
        );
        if idx % 20 == 19 {
            esp_idf_svc::hal::delay::FreeRtos::delay_ms(5);
        }
    }
    let selisih_rerata = total_selisih / (JUMLAH_VEKTOR_ACUAN as f32);
    info!(
        "T-INF-01 SELESAI: lulus={}/{}, selisih_maks={:.6} ppm, selisih_rerata={:.6} ppm",
        jumlah_lulus, JUMLAH_VEKTOR_ACUAN, selisih_maks, selisih_rerata
    );
    (selisih_maks, selisih_rerata, jumlah_lulus)
}

/// Ukur waktu inferensi atas >= 1000 pengulangan (T-INF-03) dalam kondisi warm cache.
/// Mencetak baris CSV `WAKTU_INF_CSV,...` setelah pengukuran agar tidak mengganggu cache/USB.
pub fn ukur_waktu_inferensi(pengulangan: usize) -> (u64, u64, u64) {
    let n = pengulangan.max(1000);
    let mut durasi_us = Vec::with_capacity(n);

    // Pemanasan cache instruksi (warm cache: 10 iterasi)
    for i in 0..10 {
        let _ = core::hint::black_box(inferensi(&VEKTOR_ACUAN[i % JUMLAH_VEKTOR_ACUAN]));
    }

    for i in 0..n {
        let t0 = unsafe { esp_idf_svc::sys::esp_timer_get_time() };
        let _ = core::hint::black_box(inferensi(&VEKTOR_ACUAN[i % JUMLAH_VEKTOR_ACUAN]));
        let t1 = unsafe { esp_idf_svc::sys::esp_timer_get_time() };
        durasi_us.push((t1 - t0).max(0) as u64);
    }

    for (i, dt) in durasi_us.iter().enumerate() {
        info!("WAKTU_INF_CSV,{},{}", i, dt);
        if i % 25 == 24 {
            esp_idf_svc::hal::delay::FreeRtos::delay_ms(5);
        }
    }

    durasi_us.sort_unstable();
    let median = durasi_us[n / 2];
    let p95 = durasi_us[(n * 95) / 100];
    let maks = durasi_us[n - 1];
    info!(
        "T-INF-03 ({}x, warm-cache): median={} us | p95={} us | maks={} us",
        n, median, p95, maks
    );
    (median, p95, maks)
}

/// Uji mandiri inferensi untuk OTA SELF_TEST (Lampiran B.4 butir 2).
pub fn uji_mandiri_inferensi(ambang_ppm: f32) -> bool {
    let pred = inferensi(&VEKTOR_ACUAN[0]);
    let acuan = KELUARAN_ACUAN[0];
    let diff = (pred[0] - acuan[0].max(0.0))
        .abs()
        .max((pred[1] - acuan[1].max(0.0)).abs());
    diff <= ambang_ppm
}
