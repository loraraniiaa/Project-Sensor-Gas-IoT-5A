#!/usr/bin/env python3
"""
Validasi luring kontrak muatan MQTT/OTA Kelas 5C (V1-V6, V8) terhadap contoh JSON
dari firmware `telemetri.rs` dan `ota.rs`, sebelum dihubungkan ke broker Railway 5C.
"""

import json
import re
from datetime import datetime


REQUIRED_GLOBAL = [
    "schema_version",
    "device_id",
    "msg_id",
    "ts",
    "ts_sync",
    "uptime_ms",
    "fw_version",
    "mode",
    "synthetic",
]

REQUIRED_PER_TOPIC = {
    "telemetry/inference": ["model_id", "tugas", "latensi_inferensi_us"],
    "telemetry/raw": ["kanal", "nilai_adc", "nilai_satuan"],
    "telemetry/health": [
        "heap_bebas_byte",
        "rssi_dbm",
        "reconnect_count",
        "publish_gagal_count",
        "reset_reason",
        "slot_aktif",
    ],
    "event/alarm": ["jenis", "tingkat", "pesan"],
    "state/online": ["status", "alasan", "slot_aktif"],
    "ota/status": ["state"],
    "ota/ack": ["campaign_id", "seq", "diterima", "chunk_hash_cocok"],
}

ALLOWED_OTA_STATES = {
    "IDLE",
    "OFFERED",
    "DOWNLOADING",
    "VERIFYING",
    "READY_TO_BOOT",
    "REBOOTING",
    "SELF_TEST",
    "CONFIRMED",
    "FAILED",
    "ROLLED_BACK",
}

ALLOWED_OTA_REASONS = {
    None,
    "kampanye_selesai",
    "kampanye_dibatalkan",
    "rollback_selesai",
    "manifes_tidak_sah",
    "versi_turun",
    "ukuran_melebihi_slot",
    "unduh_tidak_lengkap",
    "hash_tidak_cocok",
    "tulis_flash_gagal",
    "self_test_gagal",
    "self_test_timeout",
    "boot_gagal_watchdog",
}


def validate_payload(subtopik: str, device_id: str, obj: dict):
    raw = json.dumps(obj, separators=(",", ":")).encode("utf-8")
    assert len(raw) <= 4096, f"{subtopik} terlalu besar: {len(raw)} B"
    for f in REQUIRED_GLOBAL:
        assert f in obj, f"{subtopik} kehilangan medan wajib {f}"
    assert obj["schema_version"] == "1.0"
    assert re.fullmatch(r"[a-z0-9-]+", obj["device_id"]) and obj["device_id"] == device_id
    assert 1 <= len(obj["msg_id"]) <= 128
    datetime.fromisoformat(obj["ts"].replace("Z", "+00:00"))
    assert isinstance(obj["ts_sync"], bool)
    assert isinstance(obj["uptime_ms"], int) and obj["uptime_ms"] >= 0
    assert isinstance(obj["fw_version"], str) and len(obj["fw_version"]) >= 1
    assert obj["mode"] in ("replay", "live")
    assert isinstance(obj["synthetic"], bool)

    for f in REQUIRED_PER_TOPIC[subtopik]:
        assert f in obj, f"{subtopik} kehilangan medan topik {f}"

    if subtopik == "telemetry/inference":
        assert obj["tugas"] in ("klasifikasi", "regresi")
        assert obj["nilai"] is None or isinstance(obj["nilai"], (int, float))
        assert obj["label"] is None or isinstance(obj["label"], str)
        assert obj["skor"] is None or isinstance(obj["skor"], list)
    elif subtopik == "state/online":
        assert obj["status"] in ("online", "offline")
        assert obj["alasan"] in ("boot", "reconnect", "shutdown", "will")
    elif subtopik == "event/alarm":
        assert obj["tingkat"] in ("info", "peringatan", "kritis")
    elif subtopik == "ota/status":
        assert obj["state"] in ALLOWED_OTA_STATES
        assert obj.get("alasan") in ALLOWED_OTA_REASONS
    elif subtopik == "ota/ack":
        assert re.fullmatch(r"[A-Za-z0-9._-]{1,64}", obj["campaign_id"])
        assert isinstance(obj["seq"], int) and obj["seq"] >= 0
        assert isinstance(obj["diterima"], bool) and isinstance(obj["chunk_hash_cocok"], bool)
    return len(raw)


def main():
    dev = "g00-b02"
    ts = "2026-12-18T05:00:00Z"
    base = {
        "schema_version": "1.0",
        "device_id": dev,
        "ts": ts,
        "ts_sync": True,
        "uptime_ms": 15000,
        "fw_version": "1.0.0",
        "mode": "replay",
        "synthetic": False,
    }
    cases = {
        "state/online": {**base, "msg_id": f"{dev}-b1-state-000000001", "status": "online", "alasan": "boot", "slot_aktif": "A"},
        "telemetry/inference": {
            **base,
            "msg_id": f"{dev}-b1-inf-000000001",
            "model_id": "P3-ethylene_CO-ridge-i8-v1",
            "model_sha256": "99f7ee14293dd2e74a8209d849f955b145cb3a058a664098ced59e791a3d43ec",
            "tugas": "regresi",
            "label": None,
            "label_idx": None,
            "skor": None,
            "nilai": 11.1118,
            "nilai_detail": {"ethylene": 11.1118, "co": 114.5265},
            "nilai_satuan": "ppm",
            "latensi_inferensi_us": 51,
            "sumber_cuplikan": "D3:cuplikan_mentah:01",
        },
        "telemetry/raw": {
            **base,
            "msg_id": f"{dev}-b1-raw-000000001",
            "kanal": [f"s{i:02d}" for i in range(16)],
            "nilai_adc": [2500] * 16,
            "nilai_satuan": "LSB",
            "resistansi_kohm": [16.0] * 16,
            "suhu_c": None,
            "kelembapan_rh": None,
            "catatan": "D3 16 kanal Figaro TGS (40000/S_i).",
        },
        "telemetry/health": {
            **base,
            "msg_id": f"{dev}-b1-hlt-000000001",
            "heap_bebas_byte": 180000,
            "rssi_dbm": -52,
            "reconnect_count": 0,
            "publish_gagal_count": 0,
            "reset_reason": "power_on",
            "slot_aktif": "A",
        },
        "event/alarm": {
            **base,
            "msg_id": f"{dev}-b1-alm-000000001",
            "jenis": "konsentrasi_ethylene_tinggi",
            "tingkat": "peringatan",
            "nilai_pemicu": 18.33,
            "ambang": 15.0,
            "pesan": "konsentrasi_ethylene_tinggi=18.33 ppm melewati ambang 15.0 ppm",
        },
        "ota/status": {
            **base,
            "msg_id": f"{dev}-b1-ota-000000001",
            "campaign_id": "ota-000001",
            "state": "DOWNLOADING",
            "state_sebelumnya": "OFFERED",
            "alasan": None,
            "chunk_diterima": 1,
            "chunk_total": 100,
            "fw_version_berjalan": "1.0.0",
            "fw_version_sasaran": "1.0.1",
            "slot_aktif": "A",
            "slot_sasaran": "B",
        },
        "ota/ack": {
            **base,
            "msg_id": f"{dev}-b1-ack-000000002",
            "campaign_id": "ota-000001",
            "seq": 0,
            "diterima": True,
            "chunk_hash_cocok": True,
            "ok": True,
        },
    }
    for top, obj in cases.items():
        sz = validate_payload(top, dev, obj)
        print(f"OK {top}: {sz} bytes (<= 4096)")


if __name__ == "__main__":
    main()
