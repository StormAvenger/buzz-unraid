// SPDX-License-Identifier: MIT
use super::*;
use rustix::net::{sendmsg, SendAncillaryBuffer, SendAncillaryMessage, SendFlags};
use std::{collections::HashSet, io::IoSlice, mem::MaybeUninit, os::fd::AsFd};
const FOLDER: &str = "Choose an available workspace folder.";
const BATCH: &str = "Select 1 to 200 distinct items.";
const LIMIT: u64 = 256 << 20;

struct Folder {
    handle: Dir,
    absolute: PathBuf,
    root: String,
}
impl Folder {
    fn open(roots: &Value, path: &Value) -> Result<Self> {
        let parts = path
            .as_array()
            .filter(|a| (1..=32).contains(&a.len()))
            .ok_or(Message(FOLDER))?;
        let root = parts[0]
            .as_str()
            .filter(|s| matches!(*s, "uploads" | "input" | "output"))
            .ok_or(Message(FOLDER))?;
        let mut absolute = PathBuf::from(roots[root].as_str().ok_or(Message(FOLDER))?);
        let mut handle = Dir::open(&absolute)?;
        for p in &parts[1..] {
            let part = existing(p.as_str().ok_or(Message(FOLDER))?)?;
            handle = Dir::open(&handle.path().join(part))?;
            absolute.push(part);
        }
        Ok(Self {
            handle,
            absolute,
            root: root.to_owned(),
        })
    }
}
fn selected(items: &Value) -> Result<&[Value]> {
    let items = items
        .as_array()
        .filter(|a| (1..=200).contains(&a.len()))
        .ok_or(Message(BATCH))?;
    let mut keys = HashSet::new();
    for item in items {
        let k = item["key"].as_str().ok_or(Message(BATCH))?;
        if !keys.insert(k) {
            return Err(Message(BATCH));
        }
    }
    Ok(items)
}
fn names<'a>(r: &'a Value, items: &[Value]) -> Result<Vec<&'a str>> {
    let names = if r.get("names").is_some() {
        r["names"].as_array().map(Vec::as_slice)
    } else {
        Some(std::slice::from_ref(&r["name"]))
    };
    let names = names
        .filter(|n| n.len() == items.len())
        .ok_or(Message("Provide a new name for every item."))?;
    let mut result = Vec::new();
    for n in names {
        let name = component(n.as_str().ok_or(Message(NAME))?)?;
        if result.contains(&name) {
            return Err(Message("Choose distinct destination names."));
        }
        if items.iter().any(|i| i["key"] == name) {
            return Err(Message("Use new names outside the original selection."));
        }
        result.push(name)
    }
    Ok(result)
}
fn read_batch(folder: &Folder, op: &str, items: &[Value], files: &mut Vec<File>) -> Result<Value> {
    if matches!(op, "preview" | "download") && items.len() != 1 {
        return Err(Message("Choose one supported file."));
    }
    let mut rows = Vec::new();
    let mut total = 0;
    for entry in items {
        let name = key(entry)?;
        if op == "zip" && component(name).is_err() {
            return Err(Message("Rename non-portable filenames before creating a ZIP."));
        }
        let path = folder.handle.path().join(name);
        let item = describe(&path, name)?;
        if item["stamp"] != entry["stamp"] {
            return Err(Message(CHANGED));
        }
        if item["folder"] == true {
            return Err(Message("Select files only."));
        }
        if op == "review" {
            if item["media"] != true {
                return Err(Message("Select supported recordings."));
            }
            rows.push(json!(folder.absolute.join(name)));
            continue;
        }
        let limit = if op == "preview" {
            if item["preview"] != true {
                return Err(Message("Choose one supported file."));
            }
            match item["ext"].as_str() {
                Some("txt" | "srt" | "vtt" | "md" | "csv" | "json") => 1 << 20,
                _ => 32 << 20,
            }
        } else if op == "download" {
            u64::MAX
        } else {
            LIMIT
        };
        let size = item["size"].as_u64().ok_or(Message(CHANGED))?;
        if size > limit - total {
            return Err(Message(if op == "zip" {
                "Select up to 256 MiB per ZIP."
            } else {
                "Too large for preview. Choose Download."
            }));
        }
        total += size;
        let file = OpenOptions::new()
            .read(true)
            .custom_flags((OFlags::NOFOLLOW | OFlags::NONBLOCK).bits() as i32)
            .open(&path)?;
        let md = file.metadata()?;
        if !md.is_file()
            || item["stamp"] != stamp(name, &md)
            || !same(&md, &path.symlink_metadata()?)
        {
            return Err(Message(CHANGED));
        }
        files.push(file);
        rows.push(json!({"name":name,"size":size}));
    }
    Ok(json!({"items":rows}))
}
pub(super) fn execute(
    roots: &Value,
    r: &Value,
    files: &mut Vec<File>,
    mut busy: impl FnMut() -> io::Result<bool>,
) -> Result<Value> {
    let folder = Folder::open(roots, &r["path"])?;
    let parent = folder.handle.path();
    let op = r["op"].as_str().ok_or(Message("Unknown file action."))?;
    if op == "list" {
        let mut result = list(&parent, r["trash"] == true)?;
        let space = rustix::fs::statvfs(&parent).map_err(io::Error::from)?;
        result["roots"] = Value::Array(
            ["input", "uploads", "output"]
                .iter()
                .filter(|key| roots.get(**key).is_some())
                .map(|k| json!(k))
                .collect(),
        );
        result["free"] = json!(space.f_bavail.saturating_mul(space.f_frsize));
        return Ok(result);
    }
    if folder.root == "input" && !matches!(op, "copy" | "preview" | "download" | "zip" | "review") {
        return Err(Message("Input is read-only."));
    }
    if op == "mkdir" {
        change(&parent, &parent, r)?;
        return Ok(json!({"done":1,"errors":[]}));
    }
    let items = selected(&r["items"])?;
    match op {
        "preview" | "download" | "zip" | "review" => return read_batch(&folder, op, items, files),
        "rename" | "move" | "copy" | "trash" | "restore" | "purge" => {}
        _ => return Err(Message("Unknown file action.")),
    }
    let names = if op == "rename" {
        names(r, items)?
    } else {
        Vec::new()
    };
    let dest;
    let target = if matches!(op, "move" | "copy") {
        dest = Folder::open(roots, &r["to"])?;
        if dest.root == "input" || (op == "move" && dest.root != folder.root) {
            return Err(Message("Move within a share or copy to a writable share."));
        }
        dest.handle.path()
    } else {
        parent.clone()
    };
    let mut errors = Vec::new();
    for (index, item) in items.iter().enumerate() {
        let result = if op != "copy" && busy()? {
            Err(Message("Wait for active and queued jobs to finish."))
        } else {
            change(
                &parent,
                &target,
                &json!({"op":op,"item":item,"name":names.get(index)}),
            )
        };
        if let Err(e) = result {
            errors.push(json!({"index":index,"failure":e.response()}))
        }
    }
    Ok(json!({"done":items.len()-errors.len(),"errors":errors}))
}
// Pass only already-opened regular files to the desktop. On error every held
// descriptor is dropped locally. No second pathname lookup in the HTTP handler.
pub fn run() -> io::Result<()> {
    let mut stdin = io::stdin().lock();
    let mut stdout = io::stdout().lock();
    let mut buf = Vec::new();
    stdin.by_ref().take(262145).read_until(b'\n', &mut buf)?;
    if buf.len() > 262144 || buf.last() != Some(&b'\n') {
        return Err(io::ErrorKind::InvalidData.into());
    }
    let envelope: Value = serde_json::from_slice(&buf)?;
    let mut files = Vec::new();
    let result = execute(&envelope["roots"], &envelope["request"], &mut files, || {
        stdout.write_all(b"?")?;
        stdout.flush()?;
        let mut b = [0];
        stdin.read_exact(&mut b)?;
        Ok(b[0] != b'0')
    })
    .unwrap_or_else(|e| {
        files.clear();
        e.response()
    });
    if result.get("rows").is_some() {
        // Avoid rebuilding a potentially 10,000-row object graph in Qt.
        stdout.write_all(b"L")?;
    } else if files.is_empty() {
        stdout.write_all(b"=")?;
    } else {
        let fds: Vec<_> = files.iter().map(AsFd::as_fd).collect();
        let mut space = [MaybeUninit::uninit(); rustix::cmsg_space!(ScmRights(200))];
        let mut cmsg = SendAncillaryBuffer::new(&mut space);
        if !cmsg.push(SendAncillaryMessage::ScmRights(&fds)) {
            return Err(io::ErrorKind::InvalidData.into());
        }
        sendmsg(
            &stdout,
            &[IoSlice::new(b"+")],
            &mut cmsg,
            SendFlags::NOSIGNAL,
        )?;
    }
    let mut out = io::BufWriter::new(stdout);
    serde_json::to_writer(&mut out, &result)?;
    out.write_all(b"\n")?;
    out.flush()
}
