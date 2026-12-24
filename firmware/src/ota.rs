//! Modul Klien OTA — Mesin Keadaan 10 State + Persistensi NVS + Rollback Watchdog (Lampiran B).

use crate::telemetri::{buat_msg_id, topik, waktu_utc_iso8601, SCHEMA_VERSION};
use base64::{engine::general_purpose::STANDARD as B64, Engine as _};
use esp_idf_svc::mqtt::client::{EspMqttClient, QoS};
use esp_idf_svc::nvs::{EspNvs, NvsDefault};
use esp_idf_svc::sys;
use log::{error, info, warn};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum OtaState {
    Idle,
    Offered,
    Downloading,
    Verifying,
    ReadyToBoot,
    Rebooting,
    SelfTest,
    Confirmed,
    Failed,
    RolledBack,
}

impl OtaState {
    pub fn as_str(&self) -> &'static str {
        match self {
            OtaState::Idle => "IDLE",
            OtaState::Offered => "OFFERED",
            OtaState::Downloading => "DOWNLOADING",
            OtaState::Verifying => "VERIFYING",
            OtaState::ReadyToBoot => "READY_TO_BOOT",
            OtaState::Rebooting => "REBOOTING",
            OtaState::SelfTest => "SELF_TEST",
            OtaState::Confirmed => "CONFIRMED",
            OtaState::Failed => "FAILED",
            OtaState::RolledBack => "ROLLED_BACK",
        }
    }
}

/// B.1 Manifes OTA dari topik ota/offer
#[derive(Deserialize, Debug, Clone)]
pub struct OtaManifest {
    pub schema_version: String,
    pub campaign_id: String,
    pub device_id: String,
    #[serde(default)]
    pub ts: String,
    pub fw_version: String,
    pub fw_version_code: u32,
    pub fw_sha256: String,
    pub fw_size_byte: u32,
    pub chunk_size_byte: u32,
    pub chunk_count: u32,
    pub chunk_encoding: String,
    pub min_fw_version_code: u32,
    pub allow_downgrade: bool,
    pub timeout_unduh_s: u32,
    pub timeout_self_test_s: u32,
}

/// B.2 Muatan potongan dari topik ota/chunk
#[derive(Deserialize, Debug, Clone)]
pub struct OtaChunk {
    pub schema_version: String,
    pub campaign_id: String,
    pub device_id: String,
    pub seq: u32,
    pub total: u32,
    pub data: String,
    pub chunk_sha256: String,
}

/// B.3 Muatan status ke topik ota/status (memenuhi 9 medan wajib A.3 + skema B.3)
#[derive(Serialize, Debug)]
pub struct OtaStatusPayload {
    pub schema_version: &'static str,
    pub device_id: String,
    pub msg_id: String,
    pub ts: String,
    pub ts_sync: bool,
    pub uptime_ms: u64,
    pub fw_version: &'static str,
    pub mode: &'static str,
    pub synthetic: bool,
    pub campaign_id: String,
    pub state: &'static str,
    pub state_sebelumnya: &'static str,
    pub alasan: Option<&'static str>,
    pub chunk_diterima: u32,
    pub chunk_total: u32,
    pub fw_version_berjalan: &'static str,
    pub fw_version_sasaran: String,
    pub slot_aktif: &'static str,
    pub slot_sasaran: &'static str,
}

/// B.3 Muatan konfirmasi potongan ke topik ota/ack (memenuhi 9 medan wajib A.3 + skema B.3)
#[derive(Serialize, Debug)]
pub struct OtaAckPayload {
    pub schema_version: &'static str,
    pub device_id: String,
    pub msg_id: String,
    pub ts: String,
    pub ts_sync: bool,
    pub uptime_ms: u64,
    pub fw_version: &'static str,
    pub mode: &'static str,
    pub synthetic: bool,
    pub campaign_id: String,
    pub seq: u32,
    pub diterima: bool,
    pub chunk_hash_cocok: bool,
    pub ok: bool,
}

pub enum OtaEvent {
    Offer(OtaManifest),
    InvalidOffer(String),
    Chunk(OtaChunk),
}

pub fn slot_aktif_str() -> &'static str {
    unsafe {
        let part = sys::esp_ota_get_running_partition();
        if part.is_null() {
            return "A";
        }
        if (*part).subtype == sys::esp_partition_subtype_t_ESP_PARTITION_SUBTYPE_APP_OTA_0 {
            "A"
        } else {
            "B"
        }
    }
}

pub fn slot_sasaran_str() -> &'static str {
    if slot_aktif_str() == "A" {
        "B"
    } else {
        "A"
    }
}

pub fn apakah_pending_verify() -> bool {
    unsafe {
        let part = sys::esp_ota_get_running_partition();
        if part.is_null() {
            return false;
        }
        let mut state: sys::esp_ota_img_states_t = 0;
        let err = sys::esp_ota_get_state_partition(part, &mut state);
        err == sys::ESP_OK && state == sys::esp_ota_img_states_t_ESP_OTA_IMG_PENDING_VERIFY
    }
}

pub fn apakah_slot_pasif_aborted() -> bool {
    unsafe {
        let passive = sys::esp_ota_get_next_update_partition(std::ptr::null());
        if passive.is_null() {
            return false;
        }
        let mut state: sys::esp_ota_img_states_t = 0;
        let err = sys::esp_ota_get_state_partition(passive, &mut state);
        err == sys::ESP_OK
            && (state == sys::esp_ota_img_states_t_ESP_OTA_IMG_ABORTED
                || state == sys::esp_ota_img_states_t_ESP_OTA_IMG_INVALID)
    }
}

pub fn konfirmasi_slot_valid() -> Result<(), i32> {
    let err = unsafe { sys::esp_ota_mark_app_valid_cancel_rollback() };
    if err == sys::ESP_OK {
        Ok(())
    } else {
        Err(err)
    }
}

pub fn picu_rollback_dan_reboot() -> ! {
    unsafe {
        sys::esp_ota_mark_app_invalid_rollback_and_reboot();
        sys::esp_restart();
    }
}

/// Metadata kampanye OTA yang disimpan ke NVS agar tetap tersedia setelah reboot (T-OTA-01/04/05).
#[derive(Clone, Debug, Default)]
pub struct OtaNvsKonteks {
    pub campaign_id: String,
    pub fw_version_sasaran: String,
    pub timeout_self_test_s: u32,
    pub phase: String,
}

pub fn simpan_konteks_ota_nvs(nvs: &mut EspNvs<NvsDefault>, ctx: &OtaNvsKonteks) {
    let _ = nvs.set_str("ota_cid", &ctx.campaign_id);
    let _ = nvs.set_str("ota_fw", &ctx.fw_version_sasaran);
    let _ = nvs.set_u32("ota_st_to", ctx.timeout_self_test_s);
    let _ = nvs.set_str("ota_phase", &ctx.phase);
}

pub fn muat_konteks_ota_nvs(nvs: &EspNvs<NvsDefault>) -> Option<OtaNvsKonteks> {
    let mut b1 = [0u8; 64];
    let mut b2 = [0u8; 32];
    let mut b3 = [0u8; 32];
    let cid = nvs.get_str("ota_cid", &mut b1).ok().flatten()?.to_string();
    let fw = nvs.get_str("ota_fw", &mut b2).ok().flatten().unwrap_or("").to_string();
    let phase = nvs.get_str("ota_phase", &mut b3).ok().flatten().unwrap_or("").to_string();
    let st_to = nvs.get_u32("ota_st_to").ok().flatten().unwrap_or(30);
    Some(OtaNvsKonteks {
        campaign_id: cid,
        fw_version_sasaran: fw,
        timeout_self_test_s: st_to,
        phase,
    })
}

pub fn hapus_konteks_ota_nvs(nvs: &mut EspNvs<NvsDefault>) {
    let _ = nvs.remove("ota_cid");
    let _ = nvs.remove("ota_fw");
    let _ = nvs.remove("ota_st_to");
    let _ = nvs.remove("ota_phase");
}

pub struct OtaClient {
    pub tenant: String,
    pub device_id: String,
    pub fw_version: &'static str,
    pub fw_version_code: u32,
    pub mode: &'static str,
    pub boot_cnt: u32,
    pub state: OtaState,
    pub manifest: Option<OtaManifest>,
    pub campaign_id_persisted: Option<String>,
    pub fw_target_persisted: Option<String>,
    pub received: Vec<bool>,
    pub erased_sectors: Vec<bool>,
    pub received_count: u32,
    pub download_start_ms: u64,
    pub last_chunk_ms: u64,
    pub passive_part: *const sys::esp_partition_t,
    pub seq_msg: u64,
    pub ota_active: std::sync::Arc<std::sync::atomic::AtomicBool>,
}

unsafe impl Send for OtaClient {}

impl OtaClient {
    pub fn new(
        tenant: &str,
        device_id: &str,
        fw_version: &'static str,
        fw_version_code: u32,
        mode: &'static str,
        boot_cnt: u32,
        ota_active: std::sync::Arc<std::sync::atomic::AtomicBool>,
    ) -> Self {
        Self {
            tenant: tenant.to_string(),
            device_id: device_id.to_string(),
            fw_version,
            fw_version_code,
            mode,
            boot_cnt,
            state: OtaState::Idle,
            manifest: None,
            campaign_id_persisted: None,
            fw_target_persisted: None,
            received: Vec::new(),
            erased_sectors: Vec::new(),
            received_count: 0,
            download_start_ms: 0,
            last_chunk_ms: 0,
            passive_part: std::ptr::null(),
            seq_msg: 0,
            ota_active,
        }
    }

    fn terbit_mqtt(
        mqtt: &std::sync::Arc<std::sync::Mutex<EspMqttClient<'_>>>,
        topic: &str,
        qos: QoS,
        retain: bool,
        payload: &[u8],
    ) -> Result<(), esp_idf_svc::sys::EspError> {
        let mut guard = mqtt.lock().map_err(|_| {
            esp_idf_svc::sys::EspError::from_infallible::<{ esp_idf_svc::sys::ESP_FAIL }>()
        })?;
        guard.publish(topic, qos, retain, payload).map(|_| ())
    }

    pub fn atur_konteks_pasca_boot(&mut self, cid: String, fw_target: String) {
        self.campaign_id_persisted = Some(cid);
        self.fw_target_persisted = Some(fw_target);
    }

    pub fn bersihkan_konteks_pasca_boot(&mut self) {
        self.campaign_id_persisted = None;
        self.fw_target_persisted = None;
    }

    pub fn publish_status(
        &mut self,
        mqtt: &std::sync::Arc<std::sync::Mutex<EspMqttClient<'_>>>,
        prev: OtaState,
        new_state: OtaState,
        alasan: Option<&'static str>,
    ) {
        self.state = new_state;
        self.seq_msg += 1;
        let (ts, ts_sync, uptime_ms) = waktu_utc_iso8601();
        let (campaign_id, chunk_total, fw_target) = match &self.manifest {
            Some(m) => (m.campaign_id.clone(), m.chunk_count, m.fw_version.clone()),
            None => (
                self.campaign_id_persisted.clone().unwrap_or_else(|| "none".to_string()),
                0,
                self.fw_target_persisted.clone().unwrap_or_else(|| self.fw_version.to_string()),
            ),
        };

        let payload = OtaStatusPayload {
            schema_version: SCHEMA_VERSION,
            device_id: self.device_id.clone(),
            msg_id: buat_msg_id(&self.device_id, self.boot_cnt, "ota", self.seq_msg),
            ts,
            ts_sync,
            uptime_ms,
            fw_version: self.fw_version,
            mode: self.mode,
            synthetic: false,
            campaign_id,
            state: new_state.as_str(),
            state_sebelumnya: prev.as_str(),
            alasan,
            chunk_diterima: self.received_count,
            chunk_total,
            fw_version_berjalan: self.fw_version,
            fw_version_sasaran: fw_target,
            slot_aktif: slot_aktif_str(),
            slot_sasaran: slot_sasaran_str(),
        };

        if let Ok(json_str) = serde_json::to_string(&payload) {
            let t = topik(&self.tenant, &self.device_id, "ota", "status");
            if let Err(e) = Self::terbit_mqtt(mqtt, &t, QoS::AtLeastOnce, false, json_str.as_bytes()) {
                error!("Gagal terbit ota/status: {:?}", e);
            }
        }
    }

    fn publish_ack(
        &mut self,
        mqtt: &std::sync::Arc<std::sync::Mutex<EspMqttClient<'_>>>,
        campaign_id: &str,
        seq: u32,
        diterima: bool,
        chunk_hash_cocok: bool,
    ) {
        self.seq_msg += 1;
        let (ts, ts_sync, uptime_ms) = waktu_utc_iso8601();
        let ack = OtaAckPayload {
            schema_version: SCHEMA_VERSION,
            device_id: self.device_id.clone(),
            msg_id: buat_msg_id(&self.device_id, self.boot_cnt, "ack", self.seq_msg),
            ts,
            ts_sync,
            uptime_ms,
            fw_version: self.fw_version,
            mode: self.mode,
            synthetic: false,
            campaign_id: campaign_id.to_string(),
            seq,
            diterima,
            chunk_hash_cocok,
            ok: diterima && chunk_hash_cocok,
        };
        if let Ok(json_str) = serde_json::to_string(&ack) {
            let t = topik(&self.tenant, &self.device_id, "ota", "ack");
            let _ = Self::terbit_mqtt(mqtt, &t, QoS::AtLeastOnce, false, json_str.as_bytes());
        }
    }

    pub fn cek_timeout(&mut self, mqtt: &std::sync::Arc<std::sync::Mutex<EspMqttClient<'_>>>) {
        if self.state != OtaState::Downloading {
            return;
        }
        if let Some(ref m) = self.manifest {
            let now_ms = unsafe { (sys::esp_timer_get_time() / 1000) as u64 };
            let timeout_ms = (m.timeout_unduh_s.max(10) as u64) * 1000;
            if now_ms.saturating_sub(self.last_chunk_ms) > timeout_ms {
                warn!("OTA: Tenggat tidak ada potongan baru habis ({} s)", m.timeout_unduh_s);
                self.publish_status(
                    mqtt,
                    OtaState::Downloading,
                    OtaState::Failed,
                    Some("unduh_tidak_lengkap"),
                );
                self.reset_idle(mqtt, Some("kampanye_dibatalkan"));
            }
        }
    }

    fn reset_idle(
        &mut self,
        mqtt: &std::sync::Arc<std::sync::Mutex<EspMqttClient<'_>>>,
        alasan: Option<&'static str>,
    ) {
        let prev = self.state;
        self.manifest = None;
        self.received.clear();
        self.erased_sectors.clear();
        self.received_count = 0;
        self.passive_part = std::ptr::null();
        self.ota_active.store(false, std::sync::atomic::Ordering::SeqCst);
        self.publish_status(mqtt, prev, OtaState::Idle, alasan);
    }

    pub fn tangani_event(
        &mut self,
        mqtt: &std::sync::Arc<std::sync::Mutex<EspMqttClient<'_>>>,
        nvs: &mut EspNvs<NvsDefault>,
        ev: OtaEvent,
    ) {
        match ev {
            OtaEvent::Offer(m) => self.tangani_offer(mqtt, m),
            OtaEvent::InvalidOffer(reason) => {
                warn!("OTA: Manifes tidak dapat diurai ({})", reason);
                let prev = self.state;
                self.publish_status(mqtt, prev, OtaState::Offered, None);
                self.publish_status(mqtt, OtaState::Offered, OtaState::Failed, Some("manifes_tidak_sah"));
                self.reset_idle(mqtt, Some("kampanye_dibatalkan"));
            }
            OtaEvent::Chunk(c) => self.tangani_chunk(mqtt, nvs, c),
        }
    }

    fn tangani_offer(
        &mut self,
        mqtt: &std::sync::Arc<std::sync::Mutex<EspMqttClient<'_>>>,
        m: OtaManifest,
    ) {
        if m.device_id != self.device_id || m.schema_version != SCHEMA_VERSION {
            return;
        }
        if self.state != OtaState::Idle {
            if self.state == OtaState::Downloading
                && self.manifest.as_ref().map(|x| x.campaign_id == m.campaign_id).unwrap_or(false)
            {
                info!("OTA: Tawaran ulang untuk kampanye aktif {} -> laporkan DOWNLOADING", m.campaign_id);
                self.publish_status(mqtt, OtaState::Downloading, OtaState::Downloading, None);
            } else {
                warn!("OTA: Tawaran ditolak karena kampanye lain sedang aktif ({:?})", self.state);
            }
            return;
        }

        let prev = self.state;
        self.manifest = Some(m.clone());
        self.received_count = 0;
        self.publish_status(mqtt, prev, OtaState::Offered, None);

        if m.chunk_encoding != "base64" || m.chunk_size_byte == 0 || m.chunk_count == 0 || m.fw_size_byte == 0 {
            self.publish_status(mqtt, OtaState::Offered, OtaState::Failed, Some("manifes_tidak_sah"));
            self.reset_idle(mqtt, Some("kampanye_dibatalkan"));
            return;
        }
        if self.fw_version_code < m.min_fw_version_code {
            self.publish_status(mqtt, OtaState::Offered, OtaState::Failed, Some("manifes_tidak_sah"));
            self.reset_idle(mqtt, Some("kampanye_dibatalkan"));
            return;
        }
        if m.fw_version_code <= self.fw_version_code && !m.allow_downgrade {
            self.publish_status(mqtt, OtaState::Offered, OtaState::Failed, Some("versi_turun"));
            self.reset_idle(mqtt, Some("kampanye_dibatalkan"));
            return;
        }

        let passive = unsafe { sys::esp_ota_get_next_update_partition(std::ptr::null()) };
        if passive.is_null() {
            self.publish_status(mqtt, OtaState::Offered, OtaState::Failed, Some("tulis_flash_gagal"));
            self.reset_idle(mqtt, Some("kampanye_dibatalkan"));
            return;
        }
        let part_size = unsafe { (*passive).size };
        if m.fw_size_byte > part_size {
            self.publish_status(mqtt, OtaState::Offered, OtaState::Failed, Some("ukuran_melebihi_slot"));
            self.reset_idle(mqtt, Some("kampanye_dibatalkan"));
            return;
        }

        // Hapus sektor flash secara bertahap saat potongan tiba (mencegah blokir keepalive MQTT 10-18 detik!)
        let num_sectors = ((m.fw_size_byte as usize) + 4095) / 4096;
        self.passive_part = passive;
        self.received = vec![false; m.chunk_count as usize];
        self.erased_sectors = vec![false; num_sectors];
        let now_ms = unsafe { (sys::esp_timer_get_time() / 1000) as u64 };
        self.download_start_ms = now_ms;
        self.last_chunk_ms = now_ms;
        self.ota_active.store(true, std::sync::atomic::Ordering::SeqCst);
        self.publish_status(mqtt, OtaState::Offered, OtaState::Downloading, None);
        info!("OTA: Siap menerima {} potongan untuk {} (erase per-sektor aktif, telemetri dijeda)", m.chunk_count, m.campaign_id);
    }

    fn tangani_chunk(
        &mut self,
        mqtt: &std::sync::Arc<std::sync::Mutex<EspMqttClient<'_>>>,
        nvs: &mut EspNvs<NvsDefault>,
        c: OtaChunk,
    ) {
        if self.state != OtaState::Downloading || c.device_id != self.device_id || c.schema_version != SCHEMA_VERSION {
            return;
        }
        let m = match &self.manifest {
            Some(m) if m.campaign_id == c.campaign_id => m.clone(),
            _ => return,
        };
        if c.seq >= m.chunk_count || c.total != m.chunk_count || self.passive_part.is_null() {
            self.publish_ack(mqtt, &c.campaign_id, c.seq, false, false);
            return;
        }

        let decoded = match B64.decode(c.data.as_bytes()) {
            Ok(b) => b,
            Err(_) => {
                self.publish_ack(mqtt, &c.campaign_id, c.seq, false, false);
                return;
            }
        };

        let hash_hex = hex::encode(Sha256::digest(&decoded));
        if !hash_hex.eq_ignore_ascii_case(&c.chunk_sha256) {
            warn!("OTA: Hash potongan seq={} tidak cocok", c.seq);
            self.publish_ack(mqtt, &c.campaign_id, c.seq, false, false);
            return;
        }

        self.last_chunk_ms = unsafe { (sys::esp_timer_get_time() / 1000) as u64 };

        // Penulisan IDEMPOTEN berdasarkan offset seq * chunk_size_byte + erase 4KB per-sektor (K3 & K6)
        let offset = (c.seq as usize) * (m.chunk_size_byte as usize);
        if !self.received[c.seq as usize] && !decoded.is_empty() {
            let first_sec = offset / 4096;
            let last_sec = (offset + decoded.len() - 1) / 4096;
            for sec in first_sec..=last_sec {
                if sec < self.erased_sectors.len() && !self.erased_sectors[sec] {
                    let erase_err = unsafe {
                        sys::esp_partition_erase_range(self.passive_part, sec * 4096, 4096)
                    };
                    if erase_err != sys::ESP_OK {
                        error!("OTA: esp_partition_erase_range gagal di sektor {}: {}", sec, erase_err);
                        self.publish_status(mqtt, OtaState::Downloading, OtaState::Failed, Some("tulis_flash_gagal"));
                        self.reset_idle(mqtt, Some("kampanye_dibatalkan"));
                        return;
                    }
                    self.erased_sectors[sec] = true;
                }
            }

            let err = unsafe {
                sys::esp_partition_write(
                    self.passive_part,
                    offset,
                    decoded.as_ptr() as *const core::ffi::c_void,
                    decoded.len(),
                )
            };
            if err != sys::ESP_OK {
                error!("OTA: esp_partition_write gagal di offset {}: {}", offset, err);
                self.publish_status(mqtt, OtaState::Downloading, OtaState::Failed, Some("tulis_flash_gagal"));
                self.reset_idle(mqtt, Some("kampanye_dibatalkan"));
                return;
            }
            self.received[c.seq as usize] = true;
            self.received_count += 1;
            if self.received_count % 50 == 0 || self.received_count == m.chunk_count {
                info!(
                    "OTA: progres unduh {} / {} potongan ({})",
                    self.received_count, m.chunk_count, m.campaign_id
                );
            }
        }
        // Selalu kirim ACK untuk setiap potongan sah, termasuk duplikat (wajib untuk ota-ack-window-v6)
        self.publish_ack(mqtt, &c.campaign_id, c.seq, true, true);

        if self.received_count == m.chunk_count {
            self.verifikasi_dan_boot(mqtt, nvs, &m);
        }
    }

    fn verifikasi_dan_boot(
        &mut self,
        mqtt: &std::sync::Arc<std::sync::Mutex<EspMqttClient<'_>>>,
        nvs: &mut EspNvs<NvsDefault>,
        m: &OtaManifest,
    ) {
        self.publish_status(mqtt, OtaState::Downloading, OtaState::Verifying, None);

        // Baca ulang seluruh biner dari flash pasif untuk hitung SHA-256 (Prinsip O2)
        let mut hasher = Sha256::new();
        let mut buf = vec![0u8; 4096];
        let mut offset = 0usize;
        let total = m.fw_size_byte as usize;

        while offset < total {
            let len = (total - offset).min(buf.len());
            let err = unsafe {
                sys::esp_partition_read(
                    self.passive_part,
                    offset,
                    buf.as_mut_ptr() as *mut core::ffi::c_void,
                    len,
                )
            };
            if err != sys::ESP_OK {
                self.publish_status(mqtt, OtaState::Verifying, OtaState::Failed, Some("tulis_flash_gagal"));
                self.reset_idle(mqtt, Some("kampanye_dibatalkan"));
                return;
            }
            hasher.update(&buf[..len]);
            offset += len;
            if offset % (64 * 1024) == 0 {
                esp_idf_svc::hal::delay::FreeRtos::delay_ms(5);
            }
        }

        let actual_sha = hex::encode(hasher.finalize());
        if !actual_sha.eq_ignore_ascii_case(&m.fw_sha256) {
            error!("OTA: SHA-256 biner tidak cocok! got={} expected={}", actual_sha, m.fw_sha256);
            self.publish_status(mqtt, OtaState::Verifying, OtaState::Failed, Some("hash_tidak_cocok"));
            self.reset_idle(mqtt, Some("kampanye_dibatalkan"));
            return;
        }

        // Simpan campaign_id & versi sasaran ke NVS sebelum menandai boot partisi baru
        simpan_konteks_ota_nvs(
            nvs,
            &OtaNvsKonteks {
                campaign_id: m.campaign_id.clone(),
                fw_version_sasaran: m.fw_version.clone(),
                timeout_self_test_s: m.timeout_self_test_s.max(10),
                phase: "rebooting".to_string(),
            },
        );

        let err = unsafe { sys::esp_ota_set_boot_partition(self.passive_part) };
        if err != sys::ESP_OK {
            hapus_konteks_ota_nvs(nvs);
            self.publish_status(mqtt, OtaState::Verifying, OtaState::Failed, Some("tulis_flash_gagal"));
            self.reset_idle(mqtt, Some("kampanye_dibatalkan"));
            return;
        }

        self.publish_status(mqtt, OtaState::Verifying, OtaState::ReadyToBoot, None);
        self.publish_status(mqtt, OtaState::ReadyToBoot, OtaState::Rebooting, None);
        esp_idf_svc::hal::delay::FreeRtos::delay_ms(1_000);
        unsafe {
            sys::esp_restart();
        }
    }
}
