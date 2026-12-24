//! Firmware ESP32-S3 (Rust ESP-IDF) — Tugas P3 (D3 Dynamic Gas Mixtures)
//! Memenuhi Kontrak MQTT v1.0 (Lampiran A) dan Kontrak OTA v1.0 (Lampiran B).

mod akuisisi;
mod inferensi;
mod jaringan;
mod model;
mod ota;
mod telemetri;

use akuisisi::{
    ambil_cuplikan_replay, baca_ads1115_atau_simulasi, ekstrak_fitur_jendela, NAMA_KANAL,
};
use esp_idf_svc::eventloop::EspSystemEventLoop;
use esp_idf_svc::hal::delay::FreeRtos;
use esp_idf_svc::hal::i2c::{I2cConfig, I2cDriver};
use esp_idf_svc::hal::prelude::*;
use esp_idf_svc::mqtt::client::QoS;
use esp_idf_svc::nvs::{EspDefaultNvsPartition, EspNvs};
use log::{error, info, warn};
use ota::{
    apakah_pending_verify, apakah_slot_pasif_aborted, hapus_konteks_ota_nvs, konfirmasi_slot_valid,
    muat_konteks_ota_nvs, picu_rollback_dan_reboot, slot_aktif_str, OtaClient, OtaState,
};
use std::collections::BTreeMap;
use std::sync::atomic::{AtomicBool, AtomicU32, Ordering};
use std::sync::mpsc::RecvTimeoutError;
use std::sync::Arc;
use std::time::Duration;
use telemetri::{
    buat_msg_id, topik, waktu_utc_iso8601, EventAlarm, TelemetryHealth, TelemetryInference,
    TelemetryRaw, ThingsBoardTelemetry, SCHEMA_VERSION,
};

const FW_VERSION: &str = match option_env!("FW_VERSION_OVERRIDE") {
    Some(v) => v,
    None => env!("CARGO_PKG_VERSION"),
};
const FW_VERSION_CODE: u32 = match option_env!("FW_VERSION_CODE") {
    Some(v) => match u32::from_str_radix(v, 10) {
        Ok(n) => n,
        Err(_) => 10020,
    },
    None => 10020,
};
const FAILTEST_MODE: &str = match option_env!("FAILTEST_MODE") {
    Some(v) => v,
    None => "",
};

// Kredensial disuntikkan saat build dari ../.env (tidak ditulis di sumber kode)
const WIFI_SSID: &str = match option_env!("WIFI_SSID") { Some(v) => v, None => "" };
const WIFI_PASS: &str = match option_env!("WIFI_PASS") { Some(v) => v, None => "" };
const EMQX_HOST: &str = match option_env!("EMQX_HOST") { Some(v) => v, None => "" };
const EMQX_USER: &str = match option_env!("EMQX_USER") { Some(v) => v, None => "" };
const EMQX_PASS: &str = match option_env!("EMQX_PASS") { Some(v) => v, None => "" };
const TENANT_ID: &str = match option_env!("TENANT_ID") { Some(v) => v, None => "g09" };
const DEVICE_ID: &str = match option_env!("DEVICE_ID") { Some(v) => v, None => "g09-b01" };
const APP_MODE: &str = match option_env!("APP_MODE") { Some(v) => v, None => "replay" };
const TB_HOST: &str = match option_env!("TB_HOST") { Some(v) => v, None => "" };
const TB_ACCESS_TOKEN: &str = match option_env!("TB_ACCESS_TOKEN") { Some(v) => v, None => "" };

const AMBANG_KESETARAAN_PPM: f32 = 0.05;
const AMBANG_ETHYLENE_PPM: f32 = 15.0;
const AMBANG_CO_PPM: f32 = 450.0;

fn main() -> anyhow::Result<()> {
    esp_idf_svc::sys::link_patches();
    esp_idf_svc::log::EspLogger::initialize_default();

    let cpu_mhz = unsafe { esp_idf_svc::sys::esp_rom_get_cpu_ticks_per_us() };
    info!(
        "=== IoT5 P3 (D3) v{} (code {}) [{}] | Slot {} | CPU {} MHz ===",
        FW_VERSION,
        FW_VERSION_CODE,
        DEVICE_ID,
        slot_aktif_str(),
        cpu_mhz
    );

    if FAILTEST_MODE == "boot" {
        error!("FAILTEST_MODE=boot aktif: memicu reboot/watchdog sebelum konfirmasi OTA (T-OTA-05)!");
        FreeRtos::delay_ms(500);
        unsafe { esp_idf_svc::sys::esp_restart(); }
    }

    // ---- 1. Uji Kesetaraan & Waktu Inferensi TANPA Jaringan (M4: T-INF-01, T-INF-03) ----
    let (_, _, _) = inferensi::jalankan_uji_acuan(AMBANG_KESETARAAN_PPM);
    let (_, _, _) = inferensi::ukur_waktu_inferensi(1000);

    let peripherals = Peripherals::take()?;
    let sysloop = EspSystemEventLoop::take()?;
    let nvs_part = EspDefaultNvsPartition::take()?;
    let mut ota_nvs = EspNvs::new(nvs_part.clone(), "ota_ns", true)?;
    let boot_cnt = ota_nvs.get_u32("boot_cnt").ok().flatten().unwrap_or(0).saturating_add(1);
    let _ = ota_nvs.set_u32("boot_cnt", boot_cnt);

    let i2c_config = I2cConfig::new().baudrate(100.kHz().into());
    let mut i2c = I2cDriver::new(
        peripherals.i2c0,
        peripherals.pins.gpio8,
        peripherals.pins.gpio9,
        &i2c_config,
    )?;

    let pending_verify = apakah_pending_verify();
    let mode_awal: &'static str = if APP_MODE == "live" { "live" } else { "replay" };

    // ---- 2. Hubungkan Wi-Fi, SNTP, dan EMQX MQTTS ----
    let _wifi = match jaringan::hubungkan_wifi(
        peripherals.modem,
        sysloop,
        nvs_part,
        WIFI_SSID,
        WIFI_PASS,
    ) {
        Ok(w) => w,
        Err(e) => {
            error!("Wi-Fi gagal: {:?}", e);
            if pending_verify {
                warn!("OTA SELF_TEST gagal konek Wi-Fi -> memicu rollback!");
                picu_rollback_dan_reboot();
            }
            return Err(e);
        }
    };
    let _sntp = jaringan::mulai_sntp()?;

    let emqx_port: u16 = option_env!("EMQX_PORT")
        .and_then(|s| s.parse().ok())
        .unwrap_or(8883);
    let emqx_tls: bool = match option_env!("EMQX_TLS").or(option_env!("MQTT_TLS")) {
        Some("false") | Some("0") | Some("FALSE") => false,
        Some("true") | Some("1") | Some("TRUE") => true,
        _ => emqx_port != 43571 && emqx_port != 1883,
    };
    let reconnect_counter = Arc::new(AtomicU32::new(0));
    let ota_active = Arc::new(AtomicBool::new(false));

    let (mqtt, ota_rx) = match jaringan::hubungkan_mqtt(
        EMQX_HOST,
        emqx_port,
        emqx_tls,
        EMQX_USER,
        EMQX_PASS,
        TENANT_ID,
        DEVICE_ID,
        boot_cnt,
        FW_VERSION,
        mode_awal,
        reconnect_counter.clone(),
    ) {
        Ok(res) => res,
        Err(e) => {
            error!("MQTT gagal: {:?}", e);
            if pending_verify {
                warn!("OTA SELF_TEST gagal konek MQTT -> memicu rollback!");
                picu_rollback_dan_reboot();
            }
            return Err(e);
        }
    };

    let tb_port: u16 = option_env!("TB_PORT")
        .and_then(|s| s.parse().ok())
        .unwrap_or(1883);
    let mut tb_mqtt = jaringan::hubungkan_thingsboard(
        TB_HOST,
        tb_port,
        TB_ACCESS_TOKEN,
        DEVICE_ID,
        FW_VERSION,
    );

    let mut ota_client = OtaClient::new(
        TENANT_ID,
        DEVICE_ID,
        FW_VERSION,
        FW_VERSION_CODE,
        mode_awal,
        boot_cnt,
        ota_active.clone(),
    );
    let konteks_nvs = muat_konteks_ota_nvs(&ota_nvs);

    // ---- 3. Uji Mandiri & Pemulihan Pasca-Boot OTA (Lampiran B.4 & T-OTA-01/04/05) ----
    if pending_verify {
        let t_st_start = unsafe { (esp_idf_svc::sys::esp_timer_get_time() / 1000) as u64 };
        let timeout_st_ms = konteks_nvs
            .as_ref()
            .map(|k| (k.timeout_self_test_s as u64) * 1000)
            .unwrap_or(30_000);
        if let Some(ref k) = konteks_nvs {
            ota_client.atur_konteks_pasca_boot(k.campaign_id.clone(), k.fw_version_sasaran.clone());
        }

        ota_client.publish_status(&mqtt, OtaState::Rebooting, OtaState::SelfTest, None);
        let (_, _, hw_ok) = baca_ads1115_atau_simulasi(Some(&mut i2c), 0);
        let mut inf_ok = inferensi::uji_mandiri_inferensi(AMBANG_KESETARAAN_PPM);
        if FAILTEST_MODE == "selftest" {
            warn!("FAILTEST_MODE=selftest aktif: uji mandiri inferensi dipaksa gagal (T-OTA-04)!");
            inf_ok = false;
        }
        let t_st_elapsed = unsafe { (esp_idf_svc::sys::esp_timer_get_time() / 1000) as u64 }
            .saturating_sub(t_st_start);
        let timed_out = t_st_elapsed > timeout_st_ms;

        info!(
            "OTA SELF_TEST: hw_ok={} | inf_ok={} | elapsed={} ms (batas {} ms)",
            hw_ok, inf_ok, t_st_elapsed, timeout_st_ms
        );

        let lulus_self_test = inf_ok && !timed_out && (mode_awal == "replay" || hw_ok);
        if lulus_self_test {
            if let Err(e) = konfirmasi_slot_valid() {
                error!("Gagal konfirmasi slot valid: {}", e);
                ota_client.publish_status(
                    &mqtt,
                    OtaState::SelfTest,
                    OtaState::RolledBack,
                    Some("self_test_gagal"),
                );
                FreeRtos::delay_ms(500);
                picu_rollback_dan_reboot();
            }
            ota_client.publish_status(&mqtt, OtaState::SelfTest, OtaState::Confirmed, None);
            // K7 butir 3: perbarui state/online dengan fw_version & slot_aktif baru
            jaringan::terbit_state_online(
                &mqtt,
                TENANT_ID,
                DEVICE_ID,
                boot_cnt,
                FW_VERSION,
                mode_awal,
                "boot",
                2,
            );
            ota_client.publish_status(&mqtt, OtaState::Confirmed, OtaState::Idle, Some("kampanye_selesai"));
            hapus_konteks_ota_nvs(&mut ota_nvs);
            ota_client.bersihkan_konteks_pasca_boot();
        } else {
            let alasan = if timed_out {
                "self_test_timeout"
            } else {
                "self_test_gagal"
            };
            ota_client.publish_status(&mqtt, OtaState::SelfTest, OtaState::RolledBack, Some(alasan));
            FreeRtos::delay_ms(500);
            picu_rollback_dan_reboot();
        }
    } else if let Some(ref k) = konteks_nvs {
        // Deteksi bila perangkat hidup kembali di slot lama akibat rollback bootloader/watchdog (T-OTA-05)
        if k.phase == "rebooting" || apakah_slot_pasif_aborted() {
            ota_client.atur_konteks_pasca_boot(k.campaign_id.clone(), k.fw_version_sasaran.clone());
            ota_client.publish_status(
                &mqtt,
                OtaState::Rebooting,
                OtaState::RolledBack,
                Some("boot_gagal_watchdog"),
            );
            ota_client.publish_status(&mqtt, OtaState::RolledBack, OtaState::Idle, Some("rollback_selesai"));
            hapus_konteks_ota_nvs(&mut ota_nvs);
            ota_client.bersihkan_konteks_pasca_boot();
        } else {
            ota_client.publish_status(&mqtt, OtaState::Idle, OtaState::Idle, None);
        }
    } else {
        ota_client.publish_status(&mqtt, OtaState::Idle, OtaState::Idle, None);
    }

    // ---- 3b. Jalankan Worker Thread Khusus OTA (K3: tidak memblokir event MQTT / telemetri) ----
    let mqtt_ota = mqtt.clone();
    std::thread::Builder::new()
        .name("ota_worker".to_string())
        .stack_size(16384)
        .spawn(move || loop {
            match ota_rx.recv_timeout(Duration::from_millis(500)) {
                Ok(ev) => ota_client.tangani_event(&mqtt_ota, &mut ota_nvs, ev),
                Err(RecvTimeoutError::Timeout) => {}
                Err(RecvTimeoutError::Disconnected) => break,
            }
            ota_client.cek_timeout(&mqtt_ota);
        })?;

    // ---- 4. Lingkar Utama: Mode Replay / Live + Telemetri Kontrak v1.0 + OTA ----
    let mut seq: u64 = 0;
    let mut publish_gagal_count: u32 = 0;
    let mut last_health_ms: u64 = 0;
    let mut last_alarm_ms: u64 = 0;
    let mut last_tb_ms: u64 = 0;

    let mut live_jendela = vec![[400.0f32; model::JUMLAH_KANAL]; model::PANJANG_JENDELA];
    let mut live_idx: usize = 0;

    let topic_inf = topik(TENANT_ID, DEVICE_ID, "telemetry", "inference");
    let topic_raw = topik(TENANT_ID, DEVICE_ID, "telemetry", "raw");
    let topic_health = topik(TENANT_ID, DEVICE_ID, "telemetry", "health");
    let topic_alarm = topik(TENANT_ID, DEVICE_ID, "event", "alarm");

    loop {
        // K4: Jeda seluruh publikasi telemetri berkala saat OTA aktif agar Wi-Fi/TCP tidak berebut jalur
        if ota_active.load(Ordering::Relaxed) {
            FreeRtos::delay_ms(500);
            continue;
        }

        seq += 1;
        let t0 = unsafe { esp_idf_svc::sys::esp_timer_get_time() };
        let (fitur, adc, kohm, sumber, target_asli_opt, hw_ok) = if mode_awal == "live" {
            let (adc_l, kohm_l, hw) = baca_ads1115_atau_simulasi(Some(&mut i2c), seq as usize);
            live_jendela[live_idx % model::PANJANG_JENDELA] = kohm_l;
            live_idx += 1;
            let f = ekstrak_fitur_jendela(&live_jendela);
            (f, adc_l, kohm_l, "live:ads1115".to_string(), None, hw)
        } else {
            let (f, a, k, s, t_asli) = ambil_cuplikan_replay(seq as usize);
            (f, a, k, s, Some(t_asli), true)
        };
        let pred = inferensi::inferensi(&fitur);
        let t1 = unsafe { esp_idf_svc::sys::esp_timer_get_time() };
        let latensi_us = (t1 - t0).max(0) as u64;

        let (ts, ts_sync, uptime_ms) = waktu_utc_iso8601();

        if let Some(t_asli) = target_asli_opt {
            info!(
                "REPLAY_CSV,{},{},{:.4},{:.4},{:.4},{:.4},{}",
                seq, sumber, t_asli[0], pred[0], t_asli[1], pred[1], latensi_us
            );
        } else {
            info!(
                "LIVE_CSV,{},{},{},{:.4},{:.4},{:.3},{:.3},{:.3},{:.3}",
                seq, uptime_ms, hw_ok, pred[0], pred[1], kohm[0], kohm[1], kohm[2], kohm[3]
            );
        }

        // A.3.2 telemetry/raw (QoS 0, laju 1/detik)
        let raw_msg = TelemetryRaw {
            schema_version: SCHEMA_VERSION,
            device_id: DEVICE_ID.to_string(),
            msg_id: buat_msg_id(DEVICE_ID, boot_cnt, "raw", seq),
            ts: ts.clone(),
            ts_sync,
            uptime_ms,
            fw_version: FW_VERSION,
            mode: mode_awal,
            synthetic: false,
            kanal: NAMA_KANAL.to_vec(),
            nilai_adc: adc.to_vec(),
            nilai_satuan: "LSB",
            resistansi_kohm: kohm.to_vec(),
            suhu_c: None,
            kelembapan_rh: None,
            catatan: "D3 16 kanal Figaro TGS (40000/S_i).",
        };
        if let Ok(raw_json) = serde_json::to_string(&raw_msg) {
            let gagal = mqtt
                .lock()
                .map(|mut c| c.publish(&topic_raw, QoS::AtMostOnce, false, raw_json.as_bytes()).is_err())
                .unwrap_or(true);
            if gagal {
                publish_gagal_count += 1;
            }
        }

        // A.3.1 telemetry/inference (QoS 1, regresi ppm)
        let mut nilai_map = BTreeMap::new();
        nilai_map.insert(model::TARGET_NAMA[0].to_string(), pred[0]);
        nilai_map.insert(model::TARGET_NAMA[1].to_string(), pred[1]);

        let inf_msg = TelemetryInference {
            schema_version: SCHEMA_VERSION,
            device_id: DEVICE_ID.to_string(),
            msg_id: buat_msg_id(DEVICE_ID, boot_cnt, "inf", seq),
            ts: ts.clone(),
            ts_sync,
            uptime_ms,
            fw_version: FW_VERSION,
            mode: mode_awal,
            synthetic: false,
            model_id: model::MODEL_ID,
            model_sha256: model::MODEL_SHA256,
            tugas: "regresi",
            label: None,
            label_idx: None,
            skor: None,
            nilai: Some(pred[0]),
            nilai_detail: nilai_map,
            nilai_satuan: "ppm",
            latensi_inferensi_us: latensi_us,
            sumber_cuplikan: sumber,
        };
        if let Ok(inf_json) = serde_json::to_string(&inf_msg) {
            let gagal = mqtt
                .lock()
                .map(|mut c| c.publish(&topic_inf, QoS::AtLeastOnce, false, inf_json.as_bytes()).is_err())
                .unwrap_or(true);
            if gagal {
                publish_gagal_count += 1;
            }
        }

        // A.3.4 event/alarm (QoS 1, jeda minimum 15 detik)
        if (pred[0] > AMBANG_ETHYLENE_PPM || pred[1] > AMBANG_CO_PPM)
            && uptime_ms.saturating_sub(last_alarm_ms) >= 15_000
        {
            last_alarm_ms = uptime_ms;
            let (jenis, nilai_pemicu, ambang) = if pred[0] > AMBANG_ETHYLENE_PPM {
                ("konsentrasi_ethylene_tinggi", pred[0], AMBANG_ETHYLENE_PPM)
            } else {
                ("konsentrasi_co_tinggi", pred[1], AMBANG_CO_PPM)
            };
            let alarm = EventAlarm {
                schema_version: SCHEMA_VERSION,
                device_id: DEVICE_ID.to_string(),
                msg_id: buat_msg_id(DEVICE_ID, boot_cnt, "alm", seq),
                ts: ts.clone(),
                ts_sync,
                uptime_ms,
                fw_version: FW_VERSION,
                mode: mode_awal,
                synthetic: false,
                jenis,
                tingkat: "peringatan",
                nilai_pemicu,
                ambang,
                pesan: format!("{}={:.2} ppm melewati ambang {:.1} ppm", jenis, nilai_pemicu, ambang),
            };
            if let Ok(alm_json) = serde_json::to_string(&alarm) {
                if let Ok(mut c) = mqtt.lock() {
                    let _ = c.publish(&topic_alarm, QoS::AtLeastOnce, false, alm_json.as_bytes());
                }
            }
        }

        // A.3.3 telemetry/health setiap 60 detik (metrik nyata ESP-IDF)
        let heap = unsafe { esp_idf_svc::sys::esp_get_free_heap_size() };
        if uptime_ms.saturating_sub(last_health_ms) >= 60_000 || seq == 1 {
            last_health_ms = uptime_ms;
            let rssi_dbm = jaringan::baca_rssi_dbm();
            let rc_total = reconnect_counter.load(Ordering::Relaxed).saturating_sub(1);
            let health = TelemetryHealth {
                schema_version: SCHEMA_VERSION,
                device_id: DEVICE_ID.to_string(),
                msg_id: buat_msg_id(DEVICE_ID, boot_cnt, "hlt", seq),
                ts,
                ts_sync,
                uptime_ms,
                fw_version: FW_VERSION,
                mode: mode_awal,
                synthetic: false,
                heap_bebas_byte: heap,
                rssi_dbm,
                reconnect_count: rc_total,
                publish_gagal_count,
                reset_reason: jaringan::alasan_reset_str(),
                slot_aktif: slot_aktif_str(),
            };
            if let Ok(hlt_json) = serde_json::to_string(&health) {
                if let Ok(mut c) = mqtt.lock() {
                    let _ = c.publish(&topic_health, QoS::AtLeastOnce, false, hlt_json.as_bytes());
                }
            } else {
                warn!("Gagal serialisasi telemetry/health");
            }
        }

        // ThingsBoard paralel setiap 5 detik (opsional, non-fatal terhadap EMQX 5C)
        if uptime_ms.saturating_sub(last_tb_ms) >= 5_000 || seq == 1 {
            last_tb_ms = uptime_ms;
            if let Some(ref mut tb) = tb_mqtt {
                let tb_msg = ThingsBoardTelemetry {
                    device_id: DEVICE_ID.to_string(),
                    fw_version: FW_VERSION,
                    mode: mode_awal,
                    slot_aktif: slot_aktif_str(),
                    uptime_ms,
                    ethylene_ppm: pred[0],
                    co_ppm: pred[1],
                    latensi_inferensi_us: latensi_us,
                    heap_bebas_byte: heap,
                    s00_kohm: kohm[0],
                    s01_kohm: kohm[1],
                    s02_kohm: kohm[2],
                    s03_kohm: kohm[3],
                    s04_kohm: kohm[4],
                    s05_kohm: kohm[5],
                    s06_kohm: kohm[6],
                    s07_kohm: kohm[7],
                    s08_kohm: kohm[8],
                    s09_kohm: kohm[9],
                    s10_kohm: kohm[10],
                    s11_kohm: kohm[11],
                    s12_kohm: kohm[12],
                    s13_kohm: kohm[13],
                    s14_kohm: kohm[14],
                    s15_kohm: kohm[15],
                };
                if let Ok(tb_json) = serde_json::to_string(&tb_msg) {
                    if let Err(e) = tb.publish("v1/devices/me/telemetry", QoS::AtMostOnce, false, tb_json.as_bytes()) {
                        warn!("ThingsBoard publish gagal: {}", e);
                    }
                }
            }
        }

        FreeRtos::delay_ms(1_000);
    }
}
