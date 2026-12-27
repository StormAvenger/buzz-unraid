// SPDX-License-Identifier: MIT
use super::{json, publish, read_json, utc, Path, Value};
use std::{collections::VecDeque, io, path::PathBuf};

const COUNTS: [(&str, &str); 5] = [
    ("finished", "finished"),
    ("cancelled", "cancelled"),
    ("skipped", "skipped"),
    ("export_warnings", "export_warning"),
    ("failed", "job_failed"),
];

fn filtered(row: &Value) -> Value {
    let mut safe = json!({"cpu_mode":row["cpu_mode"]==true,"seconds":row["seconds"].as_u64().filter(|t|*t<=315360000).unwrap_or(0)});
    for (k,allowed) in [
 ("desktop","starting ready delayed stopped"),
 ("gpu","checking disabled cpu fallback vulkan available unavailable failed timeout"),
 ("backend","cuda intel amd cpu"),
 ("phase","idle starting downloading transcribing"),
 ("event","start change probe job_failed export_warning finished cancelled skipped storage_warning")]{
 safe[k]=json!(row[k].as_str().filter(|s|allowed.split_ascii_whitespace().any(|x|x==*s)).unwrap_or("unknown"));
 }
    safe
}
pub struct History {
    path: PathBuf,
    normal: bool,
    status: &'static str,
    dirty: bool,
    next: u64,
    urgent: u64,
    rows: VecDeque<Value>,
    events: VecDeque<Value>,
    last: Value,
    counts: [u64; 5],
}
impl History {
    pub fn new(root: &Path, mode: &str) -> Self {
        let mut h = Self {
            path: root.join("buzz-history.json"),
            normal: mode == "normal",
            status: "off",
            dirty: false,
            next: 0,
            urgent: 0,
            rows: VecDeque::new(),
            events: VecDeque::new(),
            last: Value::Null,
            counts: [0; 5],
        };
        if !h.normal && mode != "errors" {
            return h;
        }
        h.status = "pending";
        match read_json(&h.path, None) {
            Ok(Value::Array(rows)) => {
                for row in rows
                    .iter()
                    .skip(rows.len().saturating_sub(96))
                    .filter(|v| v.is_object())
                {
                    h.append(filtered(row), row["utc"].as_u64().unwrap_or(0));
                }
            }
            Err(e) if e.kind() == io::ErrorKind::NotFound => {}
            _ => h.status = "unreadable",
        }
        h
    }
    fn append(&mut self, mut row: Value, stamp: u64) {
        if self.events.len() == 40 {
            self.events.pop_front();
        }
        self.events.push_back(row.clone());
        row["utc"] = json!(stamp);
        if self.rows.len() == 96 {
            self.rows.pop_front();
        }
        self.rows.push_back(row);
    }
    pub fn public(&self) -> Value {
        json!({"status":self.status,"pending":self.dirty,"events":self.events})
    }
    pub fn observe(
        &mut self,
        t: u64,
        s: &Value,
        backend: &str,
        jobs: &Value,
        storage: &Value,
        probing: bool,
    ) {
        if self.status == "off" {
            return;
        }
        let warning = storage
            .as_object()
            .is_some_and(|m| m.values().any(|v| v == "low" || v == "check"));
        let state = json!({"desktop":s["desktop"],"gpu":s["gpu"],"backend":backend,"phase":jobs["phase"],"cpu_mode":s["cpu_mode"],"warning":warning,"probing":probing});
        let first = self.last.is_null();
        let mut event = if first {
            "start"
        } else if probing && self.last["probing"] != true {
            "probe"
        } else {
            "change"
        };
        if warning && self.last["warning"] != true {
            event = "storage_warning"
        }
        for ((key, label), count) in COUNTS.iter().zip(&mut self.counts) {
            let n = jobs[*key].as_u64().unwrap_or(0);
            if n > *count {
                *count = n;
                event = label
            }
        }
        let critical = matches!(event, "storage_warning" | "job_failed" | "export_warning")
            || matches!(s["desktop"].as_str(), Some("delayed" | "stopped"))
            || matches!(s["gpu"].as_str(), Some("failed" | "timeout"));
        if (first || critical || self.normal) && (self.last != state || event != "change") {
            let mut row = state.clone();
            row["seconds"] = json!(t);
            row["event"] = json!(event);
            self.append(filtered(&row), utc());
            self.dirty = true;
            if critical
                || event == "probe"
                || (jobs["phase"] == "transcribing" && self.last["phase"] != "transcribing")
            {
                self.next = self.next.min(self.urgent)
            }
        }
        self.last = state;
        if self.dirty && t >= self.next {
            self.next = t + 60;
            if publish(&self.path, &json!(self.rows), true).is_ok() {
                self.status = "saved";
                self.dirty = false;
                self.urgent = if first { t } else { t + 10 };
            } else {
                self.status = "write_failed";
                self.urgent = self.next
            }
        }
    }
}
