//! Modul Jaringan — Wi-Fi, SNTP, EMQX MQTTS (TLS + LWT), dan ThingsBoard paralel opsional.

use crate::ota::{slot_aktif_str, OtaChunk, OtaEvent, OtaManifest};
use crate::telemetri::{buat_msg_id, topik, waktu_utc_iso8601, StateOnline, SCHEMA_VERSION};
use esp_idf_svc::eventloop::EspSystemEventLoop;
use esp_idf_svc::hal::delay::FreeRtos;
use esp_idf_svc::hal::modem::Modem;
use esp_idf_svc::mqtt::client::{
    EspMqttClient, EventPayload, LwtConfiguration, MqttClientConfiguration, QoS,
};
use esp_idf_svc::nvs::EspDefaultNvsPartition;
use esp_idf_svc::sntp::EspSntp;
use esp_idf_svc::sys;
use esp_idf_svc::wifi::{BlockingWifi, ClientConfiguration, Configuration, EspWifi};
use log::{error, info, warn};
use std::collections::VecDeque;
use std::sync::atomic::{AtomicU32, Ordering};
use std::sync::{Arc, Mutex};

const MAX_OTA_QUEUE: usize = 128;

pub fn hubungkan_wifi(
    modem: Modem,
    sysloop: EspSystemEventLoop,
    nvs: EspDefaultNvsPartition,
    ssid: &str,
    pass: &str,
) -> anyhow::Result<BlockingWifi<EspWifi<'static>>> {
    let mut wifi = BlockingWifi::wrap(EspWifi::new(modem, sysloop.clone(), Some(nvs))?, sysloop)?;
    wifi.set_configuration(&Configuration::Client(ClientConfiguration {
        ssid: ssid.try_into().map_err(|_| anyhow::anyhow!("SSID terlalu panjang"))?,
        password: pass.try_into().map_err(|_| anyhow::anyhow!("Password terlalu panjang"))?,
        ..Default::default()
    }))?;
    wifi.start()?;

    for attempt in 1..=5 {
        info!("Wi-Fi connect attempt {}/5...", attempt);
        match wifi.connect() {
            Ok(_) => break,
            Err(e) => {
                error!("Wi-Fi connect failed: {:?}", e);
                if attempt == 5 {
                    anyhow::bail!("Wi-Fi gagal konek setelah 5x percobaan");
                }
                FreeRtos::delay_ms(2_500);
            }
        }
    }
    wifi.wait_netif_up()?;
    info!("Wi-Fi terhubung!");
    Ok(wifi)
}

pub fn mulai_sntp() -> anyhow::Result<EspSntp<'static>> {
    let sntp = EspSntp::new_default()?;
    info!("SNTP sinkronisasi dimulai");
    Ok(sntp)
}

/// Baca RSSI Wi-Fi nyata dari driver ESP-IDF (dalam dBm).
pub fn baca_rssi_dbm() -> i32 {
    let mut ap_info: sys::wifi_ap_record_t = unsafe { std::mem::zeroed() };
    let err = unsafe { sys::esp_wifi_sta_get_ap_info(&mut ap_info) };
    if err == sys::ESP_OK {
        ap_info.rssi as i32
    } else {
        -127
    }
}

/// Baca alasan reset terakhir dari ESP-IDF.
pub fn alasan_reset_str() -> &'static str {
    let r = unsafe { sys::esp_reset_reason() };
    match r {
        sys::esp_reset_reason_t_ESP_RST_POWERON => "power_on",
        sys::esp_reset_reason_t_ESP_RST_SW => "software_reset",
        sys::esp_reset_reason_t_ESP_RST_PANIC => "panic",
        sys::esp_reset_reason_t_ESP_RST_INT_WDT | sys::esp_reset_reason_t_ESP_RST_TASK_WDT | sys::esp_reset_reason_t_ESP_RST_WDT => "watchdog",
        sys::esp_reset_reason_t_ESP_RST_BROWNOUT => "brownout",
        _ => "lainnya",
    }
}

#[allow(clippy::too_many_arguments)]
pub fn hubungkan_mqtt(
    host: &str,
    port: u16,
    use_tls: bool,
    user: &str,
    pass: &str,
    tenant: &str,
    device_id: &str,
    boot_cnt: u32,
    fw_version: &'static str,
    mode: &'static str,
    ota_queue: Arc<Mutex<VecDeque<OtaEvent>>>,
    reconnect_counter: Arc<AtomicU32>,
) -> anyhow::Result<EspMqttClient<'static>> {
    let scheme = if use_tls { "mqtts" } else { "mqtt" };
    let broker_url = format!("{}://{}:{}", scheme, host, port);
    let online_topic = topik(tenant, device_id, "state", "online");
    let offer_topic = topik(tenant, device_id, "ota", "offer");
    let chunk_topic = topik(tenant, device_id, "ota", "chunk");

    let (ts, ts_sync, uptime_ms) = waktu_utc_iso8601();
    let will_struct = StateOnline {
        schema_version: SCHEMA_VERSION,
        device_id: device_id.to_string(),
        msg_id: buat_msg_id(device_id, boot_cnt, "will", 0),
        ts,
        ts_sync,
        uptime_ms,
        fw_version,
        mode,
        synthetic: false,
        status: "offline",
        alasan: "will",
        slot_aktif: slot_aktif_str(),
    };
    let will_json = serde_json::to_string(&will_struct)?;

    let mqtt_config = MqttClientConfiguration {
        client_id: Some(device_id),
        username: Some(user),
        password: Some(pass),
        crt_bundle_attach: if use_tls { Some(sys::esp_crt_bundle_attach) } else { None },
        keep_alive_interval: Some(std::time::Duration::from_secs(30)),
        buffer_size: 8192,
        out_buffer_size: 4096,
        lwt: Some(LwtConfiguration {
            topic: &online_topic,
            payload: will_json.as_bytes(),
            qos: QoS::AtLeastOnce,
            retain: true,
        }),
        ..Default::default()
    };

    let offer_t = offer_topic.clone();
    let chunk_t = chunk_topic.clone();
    let rc_cb = reconnect_counter.clone();

    let mut client = EspMqttClient::new_cb(&broker_url, &mqtt_config, move |event| match event.payload() {
        EventPayload::Connected(_) => {
            rc_cb.fetch_add(1, Ordering::Relaxed);
        }
        EventPayload::Received { topic: Some(t), data, .. } => {
            if t == offer_t {
                if let Ok(mut q) = ota_queue.lock() {
                    if q.len() < MAX_OTA_QUEUE {
                        match serde_json::from_slice::<OtaManifest>(data) {
                            Ok(m) => q.push_back(OtaEvent::Offer(m)),
                            Err(e) => q.push_back(OtaEvent::InvalidOffer(format!("{}", e))),
                        }
                    }
                }
            } else if t == chunk_t {
                if let Ok(c) = serde_json::from_slice::<OtaChunk>(data) {
                    if let Ok(mut q) = ota_queue.lock() {
                        if q.len() < MAX_OTA_QUEUE {
                            q.push_back(OtaEvent::Chunk(c));
                        } else {
                            warn!("OTA queue penuh ({}), potongan seq={} dilewati", MAX_OTA_QUEUE, c.seq);
                        }
                    }
                }
            }
        }
        _ => {}
    })?;

    // Tunggu jabat tangan TLS + MQTT Connected maksimal 15 detik sebelum subscribe/publish
    let mut connected = false;
    for _ in 0..150 {
        if reconnect_counter.load(Ordering::Relaxed) >= 1 {
            connected = true;
            break;
        }
        FreeRtos::delay_ms(100);
    }
    if !connected {
        anyhow::bail!("Timeout menunggu MQTT Connected ke {}", broker_url);
    }
    client.subscribe(&offer_topic, QoS::AtLeastOnce)?;
    client.subscribe(&chunk_topic, QoS::AtLeastOnce)?;

    let (ts2, ts_sync2, uptime_ms2) = waktu_utc_iso8601();
    let boot_online = StateOnline {
        schema_version: SCHEMA_VERSION,
        device_id: device_id.to_string(),
        msg_id: buat_msg_id(device_id, boot_cnt, "state", 1),
        ts: ts2,
        ts_sync: ts_sync2,
        uptime_ms: uptime_ms2,
        fw_version,
        mode,
        synthetic: false,
        status: "online",
        alasan: "boot",
        slot_aktif: slot_aktif_str(),
    };
    let boot_json = serde_json::to_string(&boot_online)?;
    client.publish(&online_topic, QoS::AtLeastOnce, true, boot_json.as_bytes())?;
    info!("MQTT terhubung ke {} & state/online (retained) diterbitkan", broker_url);

    Ok(client)
}

/// Hubungkan client MQTT tambahan ke ThingsBoard Cloud (opsional, paralel di samping EMQX).
pub fn hubungkan_thingsboard(
    host: &str,
    port: u16,
    access_token: &str,
    device_id: &str,
    fw_version: &str,
) -> Option<EspMqttClient<'static>> {
    if host.trim().is_empty() || access_token.trim().is_empty() {
        return None;
    }

    let tb_url = format!("mqtt://{}:{}", host.trim(), port);
    let tb_client_id = format!("{}_tb", device_id);
    let tb_config = MqttClientConfiguration {
        client_id: Some(&tb_client_id),
        username: Some(access_token.trim()),
        keep_alive_interval: Some(std::time::Duration::from_secs(30)),
        ..Default::default()
    };

    let mut client = match EspMqttClient::new_cb(&tb_url, &tb_config, |event| {
        if let EventPayload::Error(e) = event.payload() {
            warn!("ThingsBoard event error: {:?}", e);
        }
    }) {
        Ok(c) => c,
        Err(e) => {
            warn!("Gagal inisialisasi ThingsBoard MQTT ({}): {}", tb_url, e);
            return None;
        }
    };

    FreeRtos::delay_ms(1_000);
    let fw_attr = format!(
        "{{\"current_fw_title\":\"iot5-p3-d3\",\"current_fw_version\":\"{}\",\"slot_aktif\":\"{}\"}}",
        fw_version,
        slot_aktif_str()
    );
    if let Err(e) = client.publish("v1/devices/me/attributes", QoS::AtLeastOnce, false, fw_attr.as_bytes()) {
        warn!("ThingsBoard gagal kirim attributes awal: {}", e);
    } else {
        info!("ThingsBoard terhubung ke {} & attributes FW diterbitkan", tb_url);
    }

    Some(client)
}
