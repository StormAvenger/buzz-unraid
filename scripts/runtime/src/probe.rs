// SPDX-License-Identifier: MIT
use super::{env, json, Duration, Value};
use rustix::fs::{fcntl_setfl, OFlags};
use std::{
    io::Read,
    process::{Child, Command, Stdio},
    thread,
};

fn display(data: &Value) -> Value {
    let state = match data["state"].as_str() {
        Some(s @ ("available" | "failed" | "vulkan" | "cpu" | "unavailable" | "fallback")) => s,
        _ => return json!({"state":"failed"}),
    };
    let mut value = json!({"state":state});
    if matches!(state, "available" | "failed" | "vulkan") {
        if let Some(model) = data["model"].as_str() {
            let known = [
                "NVIDIA",
                "GeForce",
                "Tesla",
                "Quadro",
                "AMD",
                "Radeon",
                "Intel",
                "Mesa Intel",
            ]
            .iter()
            .any(|p| {
                model
                    .strip_prefix(*p)
                    .is_some_and(|s| (1..=86).contains(&s.len()))
            });
            if known
                && model
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b" ()+.,_-".contains(&b))
            {
                value["model"] = json!(model)
            }
        }
        if state != "vulkan" {
            if let Some(n @ 1..=1048576) = data["memory_mib"].as_u64() {
                value["memory_mib"] = json!(n)
            }
        }
    }
    value
}
pub struct Probe {
    pub backend: &'static str,
    pub result: Value,
    idle: Option<Duration>,
    child: Option<(Child, Duration)>,
    command: Command,
}
fn stop(mut child: Child) {
    let _ = child.kill();
    // A wedged driver can delay exit. Never block status on waitpid.
    let _ = thread::Builder::new().spawn(move || child.wait());
}
impl Drop for Probe {
    fn drop(&mut self) {
        if let Some((child, _)) = self.child.take() {
            stop(child)
        }
    }
}
impl Probe {
    pub fn new() -> Self {
        Self::configured(|k| {
            if k == "BUZZ_FORCE_CPU" {
                return (env::var(k).unwrap_or_else(|_| "false".into()) != "false").to_string();
            }
            env::var(k).unwrap_or_default()
        })
    }
    pub(super) fn configured(get: impl Fn(&str) -> String) -> Self {
        let backend = match get("BUZZ_VULKAN").as_str() {
            "intel" => "intel",
            "amd" => "amd",
            _ => "cuda",
        };
        let mut command = Command::new("/opt/venv/bin/python");
        command.args(["/opt/buzz/buzz_observability.py", "--probe"]);
        for key in ["OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"] {
            command.env(key, "1");
        }
        let mut probe = Self {
            backend,
            result: json!({"state":"checking"}),
            idle: None,
            child: None,
            command,
        };
        if backend != "cuda" {
            let state = get("BUZZ_PROBE_STATE");
            let state = match state.as_str() {
                "vulkan" => "vulkan",
                "fallback" => "fallback",
                _ => "cpu",
            };
            probe.complete(display(
                &json!({"state":state,"model":get("BUZZ_PROBE_MODEL")}),
            ));
        } else if get("BUZZ_FORCE_CPU").eq_ignore_ascii_case("true") {
            probe.complete(json!({"state":"cpu"}))
        } else if get("BUZZ_CUDA_PROBE").eq_ignore_ascii_case("off") {
            probe.complete(json!({"state":"disabled"}))
        }
        probe
    }
    pub fn running(&self) -> bool {
        self.child.is_some()
    }
    fn complete(&mut self, mut data: Value) {
        if data["state"] != "cpu" {
            data["backend"] = json!(self.backend)
        }
        self.result = data;
    }
    pub fn tick(&mut self, now: Duration, idle: bool) {
        if self.result["state"] != "checking" {
            return;
        }
        if let Some((mut child, start)) = self.child.take() {
            match child.try_wait() {
                Ok(None) if now - start < Duration::from_secs(45) => {
                    self.child = Some((child, start))
                }
                Ok(Some(status)) if status.success() => {
                    // Don't block if a grandchild inherited the diagnostic pipe.
                    let mut bytes = Vec::new();
                    let mut pipe = child.stdout.take().unwrap();
                    let data = if fcntl_setfl(&pipe, OFlags::NONBLOCK).is_ok()
                        && pipe.by_ref().take(4097).read_to_end(&mut bytes).is_ok()
                        && bytes.len() <= 4096
                    {
                        serde_json::from_slice(&bytes).unwrap_or_default()
                    } else {
                        Value::Null
                    };
                    self.complete(display(&data));
                }
                Ok(Some(_)) => self.complete(json!({"state":"failed"})),
                _ => {
                    stop(child);
                    self.complete(json!({"state":"timeout"}))
                }
            }
            return;
        }
        if !idle {
            self.idle = None;
            return;
        }
        if now - *self.idle.get_or_insert(now) < Duration::from_secs(4) {
            return;
        }
        match self
            .command
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
        {
            Ok(child) => self.child = Some((child, now)),
            Err(_) => self.complete(json!({"state":"failed"})),
        }
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn privacy() {
        for model in [
            "NVIDIA GeForce GTX 1080",
            "Intel(R) Arc(tm) A380 Graphics",
            "AMD Radeon RX 6600",
        ] {
            assert_eq!(
                display(
                    &json!({"state":"available","model":model,"memory_mib":8192,"uuid":"private","serial":"private"})
                ),
                json!({"state":"available","model":model,"memory_mib":8192})
            );
        }
        for row in [
            json!(null),
            json!({"state":"checking","token":"private"}),
            json!({"state":"available","model":"NVIDIA /private","memory_mib":-1}),
        ] {
            assert_eq!(display(&row).as_object().unwrap().len(), 1);
        }
    }
    #[test]
    fn skip_child() {
        for (key, val, state) in [
            ("BUZZ_FORCE_CPU", "true", "cpu"),
            ("BUZZ_CUDA_PROBE", "off", "disabled"),
            ("BUZZ_VULKAN", "intel", "vulkan"),
            ("BUZZ_VULKAN", "amd", "fallback"),
        ] {
            let mut p = Probe::configured(|k| {
                if k == key {
                    val.into()
                } else if k == "BUZZ_PROBE_STATE" {
                    state.into()
                } else {
                    String::new()
                }
            });
            for t in [0, 5, 60] {
                p.tick(Duration::from_secs(t), true);
                assert!(!p.running());
                assert_eq!(p.result["state"], state)
            }
        }
    }
    #[test]
    fn idle_timeout() {
        let mut p = Probe::configured(|_| String::new());
        assert_eq!(
            p.command
                .get_envs()
                .filter(|(_, v)| v.is_some_and(|v| v == "1"))
                .count(),
            3
        );
        p.command = Command::new("/bin/sleep");
        p.command.arg("10");
        for (t, idle) in [(0, false), (10, true), (13, false), (14, true), (17, true)] {
            p.tick(Duration::from_secs(t), idle);
            assert!(!p.running());
        }
        p.tick(Duration::from_secs(18), true);
        assert!(p.running());
        p.tick(Duration::from_secs(63), true);
        assert!(!p.running());
        assert_eq!(p.result["state"], "timeout");
    }
    #[test]
    fn no_retry() {
        let mut p = Probe::configured(|_| String::new());
        p.command = Command::new("/nonexistent/buzz-probe");
        for t in [0, 4, 10, 20] {
            p.tick(Duration::from_secs(t), true)
        }
        assert_eq!(p.result["state"], "failed");
    }
}
