//! Modul Jaringan — Wi-Fi, SNTP, EMQX MQTTS (TLS + LWT), dan ThingsBoard paralel opsional.

use crate::ota::{slot_aktif_str, OtaChunk, OtaEvent, OtaManifest};
use crate::telemetri::{buat_msg_id, topik, waktu_utc_iso8601, StateOnline, SCHEMA_VERSION};
use esp_idf_svc::eventloop::EspSystemEventLoop;
use esp_idf_svc::hal::delay::FreeRtos;
use esp_idf_svc::hal::modem::Modem;
use esp_idf_svc::mqtt::client::{
    Details, EspMqttClient, EventPayload, LwtConfiguration, MqttClientConfiguration, QoS,
};
use esp_idf_svc::nvs::EspDefaultNvsPartition;
use esp_idf_svc::sntp::EspSntp;
use esp_idf_svc::sys;
use esp_idf_svc::wifi::{BlockingWifi, ClientConfiguration, Configuration, EspWifi};
use log::{error, info, warn};
use std::sync::atomic::{AtomicBool, AtomicU32, Ordering};
use std::sync::mpsc::{self, Receiver};
use std::sync::{Arc, Mutex};
use std::time::Duration;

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

fn dispatch_ota_payload(
    topic_name: &str,
    bytes: &[u8],
    offer_topic: &str,
    chunk_topic: &str,
    ota_tx: &mpsc::SyncSender<OtaEvent>,
) {
    if topic_name == offer_topic {
        let ev = match serde_json::from_slice::<OtaManifest>(bytes) {
            Ok(m) => OtaEvent::Offer(m),
            Err(e) => OtaEvent::InvalidOffer(format!("{}", e)),
        };
        if let Err(e) = ota_tx.try_send(ev) {
            warn!("OTA queue penuh/tutup saat offer: {:?}", e);
        }
    } else if topic_name == chunk_topic {
        match serde_json::from_slice::<OtaChunk>(bytes) {
            Ok(c) => {
                let seq = c.seq;
                if let Err(e) = ota_tx.try_send(OtaEvent::Chunk(c)) {
                    warn!("OTA queue penuh/tutup saat chunk seq={}: {:?}", seq, e);
                }
            }
            Err(e) => {
                warn!("Gagal urai JSON ota/chunk ({} B): {}", bytes.len(), e);
            }
        }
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
    reconnect_counter: Arc<AtomicU32>,
) -> anyhow::Result<(Arc<Mutex<EspMqttClient<'static>>>, Receiver<OtaEvent>)> {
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
        keep_alive_interval: Some(Duration::from_secs(25)),
        reconnect_timeout: Some(Duration::from_secs(5)),
        network_timeout: Duration::from_secs(15),
        buffer_size: 8192,
        out_buffer_size: 4096,
        disable_clean_session: false,
        lwt: Some(LwtConfiguration {
            topic: &online_topic,
            payload: will_json.as_bytes(),
            qos: QoS::AtLeastOnce,
            retain: true,
        }),
        ..Default::default()
    };

    let (ota_tx, ota_rx) = mpsc::sync_channel::<OtaEvent>(64);
    let (conn_tx, conn_rx) = mpsc::sync_channel::<bool>(16);

    let offer_cb = offer_topic.clone();
    let chunk_cb = chunk_topic.clone();
    let ota_tx_cb = ota_tx;

    let mut rx_topic: Option<String> = None;
    let mut rx_buf: Vec<u8> = Vec::with_capacity(4096);
    let mut rx_expected: usize = 0;

    let client = EspMqttClient::new_cb(&broker_url, &mqtt_config, move |event| {
        match event.payload() {
            EventPayload::Connected(_) => {
                let _ = conn_tx.try_send(true);
            }
            EventPayload::Disconnected => {
                // K2: Jangan membatalkan sesi OTA atau reset ota_active saat putus sementara
                let _ = conn_tx.try_send(false);
            }
            EventPayload::Received { topic, data, details, .. } => {
                match details {
                    Details::Complete => {
                        rx_topic = None;
                        rx_buf.clear();
                        if let Some(t) = topic {
                            dispatch_ota_payload(t, data, &offer_cb, &chunk_cb, &ota_tx_cb);
                        }
                    }
                    Details::InitialChunk(init) => {
                        rx_buf.clear();
                        rx_buf.extend_from_slice(data);
                        rx_expected = init.total_data_size;
                        rx_topic = topic.map(|s| s.to_string());
                        if rx_buf.len() >= rx_expected {
                            if let Some(t) = rx_topic.take() {
                                dispatch_ota_payload(&t, &rx_buf, &offer_cb, &chunk_cb, &ota_tx_cb);
                            }
                            rx_buf.clear();
                        }
                    }
                    Details::SubsequentChunk(_) => {
                        rx_buf.extend_from_slice(data);
                        if rx_buf.len() >= rx_expected {
                            if let Some(t) = rx_topic.take() {
                                dispatch_ota_payload(&t, &rx_buf, &offer_cb, &chunk_cb, &ota_tx_cb);
                            }
                            rx_buf.clear();
                        }
                    }
                }
            }
            EventPayload::Error(e) => {
                warn!("MQTT event error: {:?}", e);
            }
            _ => {}
        }
    })?;

    let client_arc = Arc::new(Mutex::new(client));
    let client_ev = client_arc.clone();
    let rc_ev = reconnect_counter.clone();
    let broker_ev = broker_url.clone();
    let dev_ev = device_id.to_string();
    let offer_ev = offer_topic;
    let chunk_ev = chunk_topic;
    let online_ev = online_topic;

    std::thread::Builder::new()
        .name("mqtt_conn".to_string())
        .stack_size(6144)
        .spawn(move || {
            let mut already_connected = false;
            let mut online_seq: u64 = 0;

            while let Ok(is_conn) = conn_rx.recv() {
                if !is_conn {
                    warn!("MQTT terputus sementara; mempertahankan sesi OTA jika aktif");
                    continue;
                }

                // K1: WAJIB subscribe ulang & terbit state/online di SETIAP Connected
                let alasan = if already_connected { "reconnect" } else { "boot" };
                already_connected = true;
                online_seq += 1;

                let (ts2, ts_sync2, uptime_ms2) = waktu_utc_iso8601();
                let boot_online = StateOnline {
                    schema_version: SCHEMA_VERSION,
                    device_id: dev_ev.clone(),
                    msg_id: buat_msg_id(&dev_ev, boot_cnt, "state", online_seq),
                    ts: ts2,
                    ts_sync: ts_sync2,
                    uptime_ms: uptime_ms2,
                    fw_version,
                    mode,
                    synthetic: false,
                    status: "online",
                    alasan,
                    slot_aktif: slot_aktif_str(),
                };
                let boot_json = serde_json::to_string(&boot_online).unwrap_or_default();

                if let Ok(mut c) = client_ev.lock() {
                    if let Err(e) = c.subscribe(&offer_ev, QoS::AtLeastOnce) {
                        warn!("Gagal subscribe ota/offer: {:?}", e);
                    }
                    if let Err(e) = c.subscribe(&chunk_ev, QoS::AtLeastOnce) {
                        warn!("Gagal subscribe ota/chunk: {:?}", e);
                    }
                    if let Err(e) = c.publish(&online_ev, QoS::AtLeastOnce, true, boot_json.as_bytes()) {
                        warn!("Gagal terbit state/online ({}): {:?}", alasan, e);
                    } else {
                        info!(
                            "MQTT Connected ({}) ke {} -> re-subscribe OTA & state/online ({})",
                            alasan, broker_ev, alasan
                        );
                    }
                }
                rc_ev.fetch_add(1, Ordering::SeqCst);
            }
        })?;

    // Tunggu sambungan awal maksimal 15 detik
    let mut connected = false;
    for _ in 0..150 {
        if reconnect_counter.load(Ordering::SeqCst) >= 1 {
            connected = true;
            break;
        }
        FreeRtos::delay_ms(100);
    }
    if !connected {
        anyhow::bail!("Timeout menunggu MQTT Connected ke {}", broker_url);
    }

    Ok((client_arc, ota_rx))
}

/// Terbitkan ulang state/online (mis. segera setelah SELF_TEST -> CONFIRMED memperbarui slot/fw).
pub fn terbit_state_online(
    mqtt: &Arc<Mutex<EspMqttClient<'static>>>,
    tenant: &str,
    device_id: &str,
    boot_cnt: u32,
    fw_version: &'static str,
    mode: &'static str,
    alasan: &'static str,
    seq: u64,
) {
    let online_topic = topik(tenant, device_id, "state", "online");
    let (ts, ts_sync, uptime_ms) = waktu_utc_iso8601();
    let st = StateOnline {
        schema_version: SCHEMA_VERSION,
        device_id: device_id.to_string(),
        msg_id: buat_msg_id(device_id, boot_cnt, "state", seq),
        ts,
        ts_sync,
        uptime_ms,
        fw_version,
        mode,
        synthetic: false,
        status: "online",
        alasan,
        slot_aktif: slot_aktif_str(),
    };
    if let Ok(json_str) = serde_json::to_string(&st) {
        if let Ok(mut c) = mqtt.lock() {
            let _ = c.publish(&online_topic, QoS::AtLeastOnce, true, json_str.as_bytes());
        }
    }
}

/// Keep AtomicBool available so networks can stay modular.
#[allow(dead_code)]
fn _unused_atomic(_: &AtomicBool) {}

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
