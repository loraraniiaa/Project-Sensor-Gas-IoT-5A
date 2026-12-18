//! Modul Telemetri — Kontrak Topik dan Muatan MQTT v1.0 (Lampiran A).

use serde::Serialize;
use std::collections::BTreeMap;

pub const SCHEMA_VERSION: &str = "1.0";

/// Pola topik: iot5/{tenant}/{device_id}/{kategori}/{subtopik}
pub fn topik(tenant: &str, device_id: &str, kategori: &str, subtopik: &str) -> String {
    format!("iot5/{}/{}/{}/{}", tenant, device_id, kategori, subtopik)
}

/// Penanda waktu UTC ISO 8601 + status sinkronisasi SNTP (`ts_sync`) + uptime_ms.
pub fn waktu_utc_iso8601() -> (String, bool, u64) {
    let uptime_ms = unsafe { (esp_idf_svc::sys::esp_timer_get_time() / 1000) as u64 };
    let mut tv = esp_idf_svc::sys::timeval {
        tv_sec: 0,
        tv_usec: 0,
    };
    unsafe {
        esp_idf_svc::sys::gettimeofday(&mut tv, std::ptr::null_mut());
    }
    // Tahun >= 2025 (~1735689600) menandakan SNTP sudah tersinkronisasi
    let ts_sync = tv.tv_sec >= 1_735_689_600;
    if !ts_sync {
        return ("1970-01-01T00:00:00Z".to_string(), false, uptime_ms);
    }

    let mut tm: esp_idf_svc::sys::tm = unsafe { std::mem::zeroed() };
    unsafe {
        esp_idf_svc::sys::gmtime_r(&tv.tv_sec, &mut tm);
    }
    let iso = format!(
        "{:04}-{:02}-{:02}T{:02}:{:02}:{:02}Z",
        tm.tm_year + 1900,
        tm.tm_mon + 1,
        tm.tm_mday,
        tm.tm_hour,
        tm.tm_min,
        tm.tm_sec
    );
    (iso, true, uptime_ms)
}

/// Generator msg_id unik per perangkat dan per boot (anti-duplikat V7 lintas reboot).
pub fn buat_msg_id(device_id: &str, boot_cnt: u32, jenis: &str, seq: u64) -> String {
    if jenis.is_empty() {
        format!("{}-b{}-{:09}", device_id, boot_cnt, seq)
    } else {
        format!("{}-b{}-{}-{:09}", device_id, boot_cnt, jenis, seq)
    }
}

/// A.3.1 telemetry/inference (QoS 1) — Tugas Regresi P3
#[derive(Serialize, Debug)]
pub struct TelemetryInference {
    pub schema_version: &'static str,
    pub device_id: String,
    pub msg_id: String,
    pub ts: String,
    pub ts_sync: bool,
    pub uptime_ms: u64,
    pub fw_version: &'static str,
    pub mode: &'static str,
    pub synthetic: bool,
    pub model_id: &'static str,
    pub model_sha256: &'static str,
    pub tugas: &'static str,
    pub label: Option<String>,
    pub label_idx: Option<usize>,
    pub skor: Option<Vec<f32>>,
    pub nilai: Option<f32>,
    pub nilai_detail: BTreeMap<String, f32>,
    pub nilai_satuan: &'static str,
    pub latensi_inferensi_us: u64,
    pub sumber_cuplikan: String,
}

/// A.3.2 telemetry/raw (QoS 0, laju dibatasi)
#[derive(Serialize, Debug)]
pub struct TelemetryRaw {
    pub schema_version: &'static str,
    pub device_id: String,
    pub msg_id: String,
    pub ts: String,
    pub ts_sync: bool,
    pub uptime_ms: u64,
    pub fw_version: &'static str,
    pub mode: &'static str,
    pub synthetic: bool,
    pub kanal: Vec<&'static str>,
    pub nilai_adc: Vec<i32>,
    pub nilai_satuan: &'static str,
    pub resistansi_kohm: Vec<f32>,
    pub suhu_c: Option<f32>,
    pub kelembapan_rh: Option<f32>,
    pub catatan: &'static str,
}

/// A.3.3 telemetry/health (QoS 1, 1/menit)
#[derive(Serialize, Debug)]
pub struct TelemetryHealth {
    pub schema_version: &'static str,
    pub device_id: String,
    pub msg_id: String,
    pub ts: String,
    pub ts_sync: bool,
    pub uptime_ms: u64,
    pub fw_version: &'static str,
    pub mode: &'static str,
    pub synthetic: bool,
    pub heap_bebas_byte: u32,
    pub rssi_dbm: i32,
    pub reconnect_count: u32,
    pub publish_gagal_count: u32,
    pub reset_reason: &'static str,
    pub slot_aktif: &'static str,
}

/// A.3.4 event/alarm (QoS 1)
#[derive(Serialize, Debug)]
pub struct EventAlarm {
    pub schema_version: &'static str,
    pub device_id: String,
    pub msg_id: String,
    pub ts: String,
    pub ts_sync: bool,
    pub uptime_ms: u64,
    pub fw_version: &'static str,
    pub mode: &'static str,
    pub synthetic: bool,
    pub jenis: &'static str,
    pub tingkat: &'static str,
    pub nilai_pemicu: f32,
    pub ambang: f32,
    pub pesan: String,
}

/// A.3.5 state/online (QoS 1, retained + Last Will)
#[derive(Serialize, Debug)]
pub struct StateOnline {
    pub schema_version: &'static str,
    pub device_id: String,
    pub msg_id: String,
    pub ts: String,
    pub ts_sync: bool,
    pub uptime_ms: u64,
    pub fw_version: &'static str,
    pub mode: &'static str,
    pub synthetic: bool,
    pub status: &'static str,
    pub alasan: &'static str,
    pub slot_aktif: &'static str,
}

/// Muatan datar untuk pemantauan paralel ThingsBoard Cloud (`v1/devices/me/telemetry`).
#[derive(Serialize, Debug)]
pub struct ThingsBoardTelemetry {
    pub device_id: String,
    pub fw_version: &'static str,
    pub mode: &'static str,
    pub slot_aktif: &'static str,
    pub uptime_ms: u64,
    pub ethylene_ppm: f32,
    pub co_ppm: f32,
    pub latensi_inferensi_us: u64,
    pub heap_bebas_byte: u32,
    pub s00_kohm: f32,
    pub s01_kohm: f32,
    pub s02_kohm: f32,
    pub s03_kohm: f32,
    pub s04_kohm: f32,
    pub s05_kohm: f32,
    pub s06_kohm: f32,
    pub s07_kohm: f32,
    pub s08_kohm: f32,
    pub s09_kohm: f32,
    pub s10_kohm: f32,
    pub s11_kohm: f32,
    pub s12_kohm: f32,
    pub s13_kohm: f32,
    pub s14_kohm: f32,
    pub s15_kohm: f32,
}
