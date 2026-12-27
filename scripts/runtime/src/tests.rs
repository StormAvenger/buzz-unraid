// SPDX-License-Identifier: MIT
use super::*;
pub(crate) struct Temp(pub(crate) std::path::PathBuf);
impl Temp {
    pub(crate) fn new(name: &str) -> Self {
        let root = env::temp_dir().join(format!("buzz-{}-{}", process::id(), name));
        fs::create_dir(&root).unwrap();
        Self(root)
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        fs::remove_dir_all(&self.0).unwrap()
    }
}
#[test]
fn private_jobs() {
    for v in [
        Value::Null,
        json!([]),
        json!({"phase":"private","queued":-1,"finished":true,"percent":500,"path":"private"}),
    ] {
        assert_eq!(
            jobs(&v),
            json!({"phase":"idle","percent":null,"elapsed":0,"finished":0,"queued":0,"failed":0,"export_warnings":0,"skipped":0,"cancelled":0})
        );
    }
    assert_eq!(storage("/nonexistent/buzz", true), "check");
    assert_eq!(storage("/tmp", true), "ok");
}
#[test]
fn snapshots() {
    let root = Temp::new("status");
    let path = root.0.join("heartbeat.json");
    publish(&path, &json!({"pid":5}), false).unwrap();
    assert!(read_json(&path, Some(6)).is_err());
    assert_eq!(read_json(&path, Some(5)).unwrap()["pid"], 5);
    fs::write(&path, vec![b' '; 65537]).unwrap();
    assert!(read_json(&path, None).is_err());
    fs::remove_file(&path).unwrap();
    std::os::unix::fs::symlink("/dev/null", &path).unwrap();
    assert!(read_json(&path, None).is_err());
    fs::remove_file(&path).unwrap();
    fs::create_dir(&path).unwrap();
    assert!(publish(&path, &json!(1), false).is_err());
    assert_eq!(fs::read_dir(&root.0).unwrap().count(), 1);
}
#[test]
fn history_restart() {
    let dir = Temp::new("history");
    let mut h = history::History::new(&dir.0, "normal");
    let state = json!({"gpu":"cpu","desktop":"ready","cpu_mode":true});
    for t in 0..=400 {
        let phase = if t < 100 || t % 2 == 1 {
            "idle"
        } else {
            "starting"
        };
        h.observe(
            t,
            &state,
            "cuda",
            &json!({"phase":phase,"path":"private"}),
            &Value::Null,
            false,
        );
        if t == 1 {
            assert_eq!(h.public()["pending"], false)
        }
        if t == 101 {
            assert_eq!(h.public()["pending"], true)
        }
    }
    let path = dir.0.join("buzz-history.json");
    assert_eq!(
        read_json(&path, None).unwrap().as_array().unwrap().len(),
        96
    );
    let restored = history::History::new(&dir.0, "normal").public();
    assert_eq!(restored["events"].as_array().unwrap().len(), 40);
    fs::write(&path, r#"[{"event":"private","utc":100,"path":"private"}]"#).unwrap();
    let public = history::History::new(&dir.0, "normal").public().to_string();
    assert!(!public.contains("private") && !public.contains("utc"));
}
#[test]
fn history_modes() {
    let dir = Temp::new("modes");
    let state = json!({"gpu":"cpu","desktop":"ready","cpu_mode":true});
    for (mode, expected) in [("off", "off"), ("normal", "write_failed")] {
        let mut h = history::History::new(&dir.0.join("missing"), mode);
        h.observe(0, &state, "cuda", &jobs(&Value::Null), &Value::Null, false);
        assert_eq!(h.public()["status"], expected);
    }
    let mut h = history::History::new(&dir.0, "errors");
    for t in 0..3 {
        h.observe(
            t,
            &state,
            "cuda",
            &json!({"phase":if t==0{"idle"}else{"starting"},"failed":u64::from(t==2)}),
            &Value::Null,
            false,
        );
    }
    assert_eq!(h.public()["events"].as_array().unwrap().len(), 2);
    assert_eq!(h.public()["events"][1]["event"], "job_failed");
}
