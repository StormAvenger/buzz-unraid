// SPDX-License-Identifier: MIT
#![forbid(unsafe_code)]
mod archive;
mod exports;
mod files;
mod history;
mod launch;
mod probe;
mod web;
use rustix::fs::{access, statvfs, Access, OFlags};
use serde_json::{json, Value};
use std::{
    env,
    fs::{self, OpenOptions},
    io::{self, Read, Write},
    os::unix::fs::OpenOptionsExt,
    path::Path,
    process,
    sync::{Arc, Mutex},
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

const STATE: &str = "/dev/shm/buzz-status";
fn utc() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs()
}
fn snapshot(path: &Path, fresh: bool) -> io::Result<Value> {
    let file = OpenOptions::new()
        .read(true)
        .custom_flags((OFlags::NOFOLLOW | OFlags::NONBLOCK).bits() as i32)
        .open(path)?;
    let md = file.metadata()?;
    if !md.is_file() || md.len() > 65536 {
        return Err(io::ErrorKind::InvalidData.into());
    }
    if fresh && !matches!(md.modified()?.elapsed(), Ok(age) if age.as_secs()<20) {
        return Err(io::ErrorKind::TimedOut.into());
    }
    let mut buf = Vec::new();
    file.take(65537).read_to_end(&mut buf)?;
    if buf.len() > 65536 {
        return Err(io::ErrorKind::InvalidData.into());
    }
    Ok(serde_json::from_slice(&buf)?)
}
fn read_json(path: &Path, pid: Option<u32>) -> io::Result<Value> {
    let value = snapshot(path, pid.is_some())?;
    if let Some(p) = pid {
        if value["pid"].as_u64() != Some(p.into()) {
            return Err(io::ErrorKind::InvalidData.into());
        }
    }
    Ok(value)
}
// Never follow or truncate an existing temp file. Only history is persistent.
fn publish(path: &Path, value: &Value, persistent: bool) -> io::Result<()> {
    let tmp = path.with_extension(format!(
        "{}.{}.tmp",
        process::id(),
        SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap_or_default()
            .as_nanos()
    ));
    let mut out = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(if persistent { 0o600 } else { 0o644 })
        .open(&tmp)?;
    let result = (|| {
        out.write_all(&serde_json::to_vec(value)?)?;
        if persistent {
            out.sync_all()?
        }
        drop(out);
        fs::rename(&tmp, path)
    })();
    if result.is_err() {
        let _ = fs::remove_file(tmp);
    }
    result
}
fn jobs(data: &Value) -> Value {
    let phase = match data["phase"].as_str() {
        Some(p @ ("starting" | "downloading" | "transcribing")) => p,
        _ => "idle",
    };
    let mut output = json!({"phase":phase,"percent":data["percent"].as_u64().filter(|n|*n<=100)});
    for key in [
        "queued",
        "finished",
        "failed",
        "cancelled",
        "skipped",
        "export_warnings",
        "elapsed",
    ] {
        output[key] = json!(data[key].as_u64().filter(|n| *n <= 9999999).unwrap_or(0));
    }
    output
}
fn storage(path: &str, readonly: bool) -> &'static str {
    let mode = if readonly {
        Access::READ_OK
    } else {
        Access::WRITE_OK
    };
    if !Path::new(path).is_dir() || access(path, mode | Access::EXEC_OK).is_err() {
        return "check";
    }
    if readonly {
        return "ok";
    }
    match statvfs(path) {
        Ok(s) if s.f_bavail.saturating_mul(s.f_frsize) < 1 << 30 => "low",
        Ok(_) => "ok",
        Err(_) => "check",
    }
}
fn monitor(pid: u32) {
    let mounts = Arc::new(Mutex::new(json!({})));
    let shared = Arc::clone(&mounts);
    // Never hold the snapshot lock during a slow network share operation.
    thread::spawn(move || loop {
        let mut value = json!({});
        for name in ["input", "uploads", "output", "config"] {
            value[name] = json!(storage(&format!("/{}", name), name == "input"));
        }
        *shared.lock().unwrap() = value;
        thread::sleep(Duration::from_secs(60));
    });
    let raw = fs::read_to_string("/usr/share/buzz-container/VERSION").unwrap_or_default();
    let v = raw.trim();
    let version = if (1..=48).contains(&v.len())
        && v.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b".+-".contains(&b))
    {
        v
    } else {
        "unknown"
    };
    let start = Instant::now();
    let mut history = history::History::new(
        Path::new("/config"),
        &env::var("BUZZ_HISTORY")
            .unwrap_or_else(|_| "normal".into())
            .to_ascii_lowercase(),
    );
    let mut probe = probe::Probe::new();
    let mut events = std::collections::VecDeque::new();
    let mut prev = Value::Null;
    let root = Path::new(STATE);
    let proc = std::path::PathBuf::from(format!("/proc/{pid}"));
    loop {
        let elapsed = start.elapsed().as_secs();
        let alive = proc.exists();
        let beat = read_json(&root.join("heartbeat.json"), Some(pid)).unwrap_or_default();
        let desktop = if !alive {
            "stopped"
        } else if !beat.is_null() {
            "ready"
        } else if elapsed < 120 {
            "starting"
        } else {
            "delayed"
        };
        let cpu = beat["cpu_mode"] == true;
        let jobs = jobs(&beat["jobs"]);
        let idle = desktop == "ready" && jobs["phase"] == "idle" && jobs["queued"] == 0;
        if alive {
            probe.tick(start.elapsed(), idle);
        }
        let gpu = &probe.result;
        let storage = mounts.lock().unwrap().clone();
        let state = json!({"desktop":desktop,"gpu":gpu["state"],"cpu_mode":cpu});
        if state != prev {
            prev = state.clone();
            let mut row = state;
            row["seconds"] = json!(elapsed);
            if events.len() == 40 {
                events.pop_front();
            }
            events.push_back(row);
        }
        history.observe(
            elapsed,
            &prev,
            probe.backend,
            &jobs,
            &storage,
            probe.running(),
        );
        let snapshot = json!({"schema":1,"image_version":version,"buzz_version":"1.4.5","desktop":desktop,"gpu":gpu,
 "cpu_mode":cpu,"uptime_seconds":elapsed,"updated_at":utc(),"history":history.public(),"events":events,"jobs":jobs,"storage":storage});
        let _ = publish(&root.join("public.json"), &snapshot, false);
        if !alive {
            return;
        }
        thread::sleep(Duration::from_secs(2));
    }
}
fn main() -> io::Result<()> {
    match env::args().nth(1).as_deref() {
        Some("serve") => return files::service::run(),
        Some("zip") => return archive::archive(io::stdin().lock(), io::BufWriter::new(io::stdout().lock())),
        Some("mcp") => return files::mcp::run(),
        Some("files") => return files::run(),
        Some("export") => return exports::run(),
        Some("health") => return web::health(),
        Some("init") => return web::init(),
        Some("launch") => return launch::launch(false),
        Some("vulkan-check") => return launch::launch(true),
        _ => {}
    }
    let pid = env::args()
        .nth(1)
        .and_then(|v| v.parse::<u32>().ok())
        .filter(|p| *p > 0)
        .ok_or(io::ErrorKind::InvalidInput)?;
    monitor(pid);
    Ok(())
}
#[cfg(test)]
mod tests;
