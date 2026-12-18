use std::fs;
use std::path::Path;

fn main() {
    embuild::espidf::sysenv::output();

    // Kredensial dibaca dari ../.env (root C:\iot5p3\.env) agar tidak pernah masuk kode sumber
    let env_candidates = ["../.env", ".env"];
    for cand in env_candidates {
        let p = Path::new(cand);
        println!("cargo:rerun-if-changed={}", cand);
        if p.exists() {
            if let Ok(content) = fs::read_to_string(p) {
                for line in content.lines() {
                    let line = line.trim();
                    if line.is_empty() || line.starts_with('#') {
                        continue;
                    }
                    if let Some((k, v)) = line.split_once('=') {
                        println!("cargo:rustc-env={}={}", k.trim(), v.trim());
                    }
                }
            }
            break;
        }
    }
    println!("cargo:rerun-if-env-changed=EMQX_TLS");
    println!("cargo:rerun-if-env-changed=MQTT_TLS");
    println!("cargo:rerun-if-env-changed=FW_VERSION_CODE");
    println!("cargo:rerun-if-env-changed=FW_VERSION_OVERRIDE");
    println!("cargo:rerun-if-env-changed=FAILTEST_MODE");
}
