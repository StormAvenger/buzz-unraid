// SPDX-License-Identifier: MIT
use super::{env, fs, io, process, Path, Read};
use std::{
    os::unix::process::CommandExt,
    path::PathBuf,
    process::{Command, Stdio},
};
const PYTHON: &str = "/opt/venv/bin/python";
fn device(summary: &str) -> Option<String> {
    let mut model = String::new();
    let mut hardware = false;
    for line in summary.lines() {
        let line = line.trim();
        if line
            .strip_prefix("GPU")
            .and_then(|r| r.split_once(':'))
            .is_some_and(|(n, _)| n.trim().parse::<usize>().is_ok())
        {
            if hardware {
                return Some(model);
            }
            model.clear();
        }
        if let Some((field, value)) = line.split_once('=') {
            match field.trim() {
                "deviceType" => {
                    hardware = value.contains("DISCRETE_GPU") || value.contains("INTEGRATED_GPU")
                }
                "deviceName" => model = value.trim().chars().take(96).collect(),
                _ => {}
            }
        }
    }
    hardware.then_some(model)
}
fn driver(dir: &Path, vendor: &str) -> io::Result<Option<PathBuf>> {
    let prefix = match vendor {
        "intel" => "intel_icd",
        "amd" => "radeon_icd",
        _ => {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "BUZZ_VULKAN must be off, intel or amd",
            ))
        }
    };
    let mut files = fs::read_dir(dir)?.filter_map(Result::ok).filter(|e| {
        let n = e.file_name();
        let s = n.to_string_lossy();
        s.starts_with(prefix) && s.ends_with(".json")
    });
    Ok(files
        .next()
        .filter(|_| files.next().is_none())
        .map(|f| f.path()))
}
fn detect(path: &Path) -> Option<String> {
    let mut child = Command::new("/usr/bin/timeout")
        .args(["-k", "1", "15", "/usr/bin/vulkaninfo", "--summary"])
        .env("VK_DRIVER_FILES", path)
        .env("VK_ICD_FILENAMES", path)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .ok()?;
    let mut summary = Vec::new();
    let read = child
        .stdout
        .take()
        .unwrap()
        .take(262145)
        .read_to_end(&mut summary);
    if !child.wait().ok()?.success() || read.is_err() || summary.len() > 262144 {
        return None;
    }
    device(&String::from_utf8_lossy(&summary))
}
pub fn launch(check: bool) -> io::Result<()> {
    let vendor = env::var("BUZZ_VULKAN").unwrap_or_else(|_| "off".into());
    let cpu = env::var("BUZZ_FORCE_CPU").unwrap_or_else(|_| "false".into()) != "false";
    let mut app = Command::new(PYTHON);
    let mut monitor = Command::new("/opt/buzz/buzz-runtime");
    let mut state = "cpu";
    let mut model = String::new();
    if vendor != "off" && !cpu {
        let dir = Path::new("/usr/share/vulkan/icd.d");
        let path = match driver(dir, &vendor) {
            Err(e) if e.kind() == io::ErrorKind::InvalidInput => return Err(e),
            other => other.unwrap_or(None),
        };
        if let Some((path, name)) = path.and_then(|p| detect(&p).map(|n| (p, n))) {
            app.env("VK_DRIVER_FILES", &path)
                .env("VK_ICD_FILENAMES", &path);
            state = "vulkan";
            model = name;
            println!("[Buzz] {vendor} Vulkan device detected. Select Whisper.cpp for files.");
        } else {
            state = "fallback";
            app.env("BUZZ_FORCE_CPU", "true")
                .env("BUZZ_VULKAN_FALLBACK", "1");
            println!("[Buzz] Vulkan unavailable. Check render node and SUP_GROUP_IDS. Using CPU.");
        }
    }
    if check {
        if state != "vulkan" {
            return Err(io::Error::new(
                io::ErrorKind::NotFound,
                "CPU mode active. Vulkan inference was not tested.",
            ));
        }
        return Err(app
            .arg("/opt/buzz/vulkan-check.py")
            .args(env::args_os().skip(2))
            .env("BUZZ_VULKAN_CHECK_READY", "1")
            .exec());
    }
    if vendor != "off" {
        monitor
            .env("BUZZ_PROBE_STATE", state)
            .env("BUZZ_PROBE_MODEL", model);
    }
    monitor.arg(process::id().to_string()).spawn()?;
    Err(app.args(["-m", "buzz"]).exec())
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn select_hardware() {
        assert_eq!(device("GPU0:\ndeviceType = CPU\ndeviceName = software\nGPU1:\ndeviceType = PHYSICAL_DEVICE_TYPE_DISCRETE_GPU\ndeviceName = Intel Arc A380\ndeviceUUID = PRIVATE\nGPU2:\ndeviceName = other"),Some("Intel Arc A380".into()));
        assert_eq!(device("deviceType = CPU"), None);
        assert_eq!(device("deviceType = INTEGRATED_GPU"), Some(String::new()));
    }
    #[test]
    fn unique_icd() {
        let dir = crate::tests::Temp::new("icd");
        for (vendor, name) in [("amd", "radeon"), ("intel", "intel")] {
            let file = dir.0.join(format!("{name}_icd.json"));
            fs::write(&file, "{}").unwrap();
            assert_eq!(driver(&dir.0, vendor).unwrap(), Some(file));
            fs::write(dir.0.join(format!("{name}_icd.extra.json")), "{}").unwrap();
            assert!(driver(&dir.0, vendor).unwrap().is_none());
        }
        assert!(driver(&dir.0, "unknown").is_err());
    }
}
