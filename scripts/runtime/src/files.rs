// SPDX-License-Identifier: MIT
use super::{env, fs, io, json, OFlags, OpenOptions, OpenOptionsExt, Path, Read, Value, Write};
use rustix::{
    fs::{copy_file_range, renameat_with, RenameFlags, CWD},
    io::Errno,
};
use sha2::{Digest, Sha256};
use std::{
    fs::{File, Metadata},
    io::BufRead,
    os::unix::{
        fs::{DirBuilderExt, MetadataExt},
        io::AsRawFd,
    },
    path::PathBuf,
};

const NAME: &str = "Choose a visible file or folder name without path separators.";
const CHANGED: &str = "Selection changed. Refresh before continuing.";
const UNSAFE: &str = "Only ordinary files and directories are supported.";
const TRASH: &str = ".buzz-trash";
const MAX: u64 = 4 << 30;
type Result<T> = std::result::Result<T, Failure>;
#[derive(Debug)]
enum Failure {
    Message(&'static str),
    Os(io::Error),
}
use Failure::Message;
impl From<io::Error> for Failure {
    fn from(e: io::Error) -> Self {
        Self::Os(e)
    }
}
impl Failure {
    fn response(self) -> Value {
        match self {
            Self::Os(e) => json!({"errno":e.raw_os_error().unwrap_or(5)}),
            Message(m) => json!({"error":m}),
        }
    }
}
fn component(s: &str) -> Result<&str> {
    if s.is_empty()
        || s.starts_with('.')
        || s.ends_with('.')
        || s.trim() != s
        || s.len() > 255
        || s.bytes()
            .any(|b| b < 32 || b == 127 || b"/\\:".contains(&b))
    {
        return Err(Message(NAME));
    }
    Ok(s)
}
fn key(v: &Value) -> Result<&str> {
    component(v["key"].as_str().ok_or(Message(NAME))?)
}
fn stamp(name: &str, m: &Metadata) -> String {
    let fields = format!(
        "{}:{}:{}:{}:{}:{}:{}:{}",
        m.dev(),
        m.ino(),
        m.len(),
        m.mtime(),
        m.mtime_nsec(),
        m.ctime(),
        m.ctime_nsec(),
        name
    );
    format!("{:x}", Sha256::digest(fields.as_bytes()))
}
fn describe(path: &Path, key: &str) -> Result<Value> {
    let name = component(
        path.file_name()
            .and_then(|s| s.to_str())
            .ok_or(Message(NAME))?,
    )?;
    let m = path.symlink_metadata()?;
    if !m.is_dir() && !m.is_file() {
        return Err(Message(UNSAFE));
    }
    let ext = if m.is_dir() {
        String::new()
    } else {
        path.extension()
            .unwrap_or_default()
            .to_string_lossy()
            .to_lowercase()
    };
    let media = "wav flac mp3 aac m4a oga ogg opus wma mp4 webm mkv mov avi mpeg mpg m4v"
        .split_whitespace()
        .any(|e| e == ext);
    let preview = "txt srt vtt md csv json wav mp3 flac ogg opus m4a aac"
        .split_whitespace()
        .any(|e| e == ext);
    Ok(
        json!({"name":name,"key":key,"stamp":stamp(name,&m),"folder":m.is_dir(),"size":if m.is_dir(){0}else{m.len()},"modified":m.mtime(),"ext":ext,"media":media,"preview":preview}),
    )
}
// Keep every ancestor open while operating on its child. Never resolve user paths
// through symlinks, including the hidden trash directory and individual slots.
struct Dir(File);
impl Dir {
    fn open(path: &Path) -> io::Result<Self> {
        OpenOptions::new()
            .read(true)
            .custom_flags((OFlags::DIRECTORY | OFlags::NOFOLLOW).bits() as i32)
            .open(path)
            .map(Self)
    }
    fn path(&self) -> PathBuf {
        PathBuf::from(format!("/proc/self/fd/{}", self.0.as_raw_fd()))
    }
    fn sole(&self) -> Result<PathBuf> {
        let mut iter = fs::read_dir(self.path())?;
        let path = iter.next().transpose()?.ok_or(Message(CHANGED))?.path();
        if iter.next().is_some() {
            return Err(Message("Trash entry needs manual review."));
        }
        Ok(path)
    }
}
fn slot(base: &Path, key: &str) -> Result<Dir> {
    if key.len() != 32
        || !key
            .bytes()
            .all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
    {
        return Err(Message("Invalid trash entry."));
    }
    Ok(Dir::open(&base.join(key))?)
}
fn list(parent: &Path, trash: bool) -> Result<Value> {
    let bin;
    let base = if trash {
        bin = match Dir::open(&parent.join(TRASH)) {
            Ok(d) => d,
            Err(e) if e.kind() == io::ErrorKind::NotFound => {
                return Ok(json!({"rows":[],"skipped":0}))
            }
            Err(e) => return Err(e.into()),
        };
        bin.path()
    } else {
        parent.to_owned()
    };
    let mut rows = Vec::new();
    let mut skipped = 0;
    for entry in fs::read_dir(&base)? {
        let entry = entry?;
        let raw = entry.file_name();
        if raw.as_encoded_bytes().first() == Some(&b'.') {
            continue;
        }
        if rows.len() + skipped >= 10000 {
            return Err(Message(
                "This folder exceeds 10,000 entries. Use the desktop file manager.",
            ));
        }
        let Some(k) = raw.to_str() else {
            skipped += 1;
            continue;
        };
        let row = if trash {
            slot(&base, k).and_then(|s| describe(&s.sole()?, k))
        } else {
            describe(&entry.path(), k)
        };
        match row {
            Ok(value) => rows.push(value),
            Err(_) => skipped += 1,
        }
    }
    Ok(json!({"rows":rows,"skipped":skipped}))
}
fn unique() -> io::Result<String> {
    let mut bytes = [0u8; 16];
    File::open("/dev/urandom")?.read_exact(&mut bytes)?;
    Ok(format!("{:032x}", u128::from_le_bytes(bytes)))
}
fn same(a: &Metadata, b: &Metadata) -> bool {
    a.dev() == b.dev() && a.ino() == b.ino()
}
fn unsupported(e: Errno) -> bool {
    matches!(e, Errno::INVAL | Errno::NOSYS | Errno::OPNOTSUPP)
}
fn move_new(from: &Path, to: &Path) -> Result<()> {
    let result = renameat_with(CWD, from, CWD, to, RenameFlags::NOREPLACE);
    match result {
        Ok(()) => Ok(()),
        Err(e) if unsupported(e) => {
            link_move(from, to, |a, b| fs::hard_link(a, b), |a| fs::remove_file(a))
        }
        Err(e) => Err(io::Error::from(e).into()),
    }
}
fn link_move(
    from: &Path,
    to: &Path,
    link: impl FnOnce(&Path, &Path) -> io::Result<()>,
    unlink: impl FnOnce(&Path) -> io::Result<()>,
) -> Result<()> {
    let before = from.symlink_metadata()?;
    if !before.is_file() {
        return Err(Message(
            "This share cannot safely move folders. Use the host file manager.",
        ));
    }
    if let Err(e) = link(from, to) {
        if e.raw_os_error().is_some_and(|n| {
            let e = Errno::from_raw_os_error(n);
            unsupported(e) || e == Errno::PERM
        }) {
            return Err(Message(
                "Share rejected safe rename and hard links. Use the host file manager.",
            ));
        }
        return Err(e.into());
    }
    // An external writer may have replaced either name. Never roll back the destination.
    if ![from, to]
        .iter()
        .all(|p| p.symlink_metadata().is_ok_and(|m| same(&before, &m)))
    {
        return Err(Message(
            "File identity changed. Check both locations before retrying.",
        ));
    }
    unlink(from).map_err(|_| {
        Message("Linked but could not finish moving. Check both locations before retrying.")
    })
}
fn transfer(
    src: &mut File,
    out: &mut File,
    size: u64,
    mut fast: impl FnMut(&File, &File, usize) -> rustix::io::Result<usize>,
) -> Result<()> {
    let mut left = size;
    while left != 0 {
        match fast(src, out, left.min(8 << 20) as usize) {
            Ok(0) => break,
            Ok(n) => left -= n as u64,
            Err(e) if unsupported(e) || matches!(e, Errno::XDEV | Errno::PERM) => break,
            Err(e) => return Err(io::Error::from(e).into()),
        }
    }
    if left > 0 {
        let mut buf = vec![0; left.min(128 << 10) as usize];
        while left > 0 {
            let limit = buf.len().min(left as usize);
            let count = src.read(&mut buf[..limit])?;
            if count == 0 {
                return Err(Message(CHANGED));
            }
            out.write_all(&buf[..count])?;
            left -= count as u64;
        }
    }
    if src.read(&mut [0])? != 0 {
        return Err(Message(CHANGED));
    }
    Ok(())
}
fn copy(from: &Path, target: &Path, name: &str, expected: &Value) -> Result<()> {
    let mut src = OpenOptions::new()
        .read(true)
        .custom_flags((OFlags::NOFOLLOW | OFlags::NONBLOCK).bits() as i32)
        .open(from)?;
    let m = src.metadata()?;
    if !m.is_file() || m.len() > MAX {
        return Err(Message("Copy individual files up to 4 GiB each."));
    }
    if expected != &stamp(name, &m) || !same(&m, &from.symlink_metadata()?) {
        return Err(Message(CHANGED));
    }
    let tmp = target.join(format!(".buzz-copy-{}", unique()?));
    let mut out = OpenOptions::new().create_new(true).write(true).open(&tmp)?;
    let identity = out.metadata()?;
    let result = (|| {
        transfer(&mut src, &mut out, m.len(), |s, d, n| {
            copy_file_range(s, None, d, None, n)
        })?;
        out.sync_all()?;
        drop(out);
        if !same(&identity, &tmp.symlink_metadata()?) || expected != &stamp(name, &src.metadata()?)
        {
            return Err(Message(CHANGED));
        }
        move_new(&tmp, &target.join(name))
    })();
    if tmp.symlink_metadata().is_ok_and(|m| same(&identity, &m)) {
        let _ = fs::remove_file(tmp);
    }
    result
}
fn change(parent: &Path, target: &Path, r: &Value) -> Result<Value> {
    let op = r["op"].as_str().ok_or(Message("Invalid request."))?;
    if op == "list" {
        return list(parent, r["trash"] == true);
    }
    if op == "mkdir" {
        fs::create_dir(parent.join(component(r["name"].as_str().unwrap_or(""))?))?;
        return Ok(json!({}));
    }
    let entry = &r["item"];
    let k = key(entry)?;
    let bin;
    let held;
    let restoring = matches!(op, "restore" | "purge");
    let from = if restoring {
        bin = Dir::open(&parent.join(TRASH))?;
        held = slot(&bin.path(), k)?;
        held.sole()?
    } else {
        parent.join(k)
    };
    let item = describe(&from, k)?;
    if item["stamp"] != entry["stamp"] {
        return Err(Message(CHANGED));
    }
    let name = item["name"].as_str().ok_or(Message(NAME))?;
    match op {
        "trash" => {
            let trash = parent.join(TRASH);
            let mut builder = fs::DirBuilder::new();
            builder.mode(0o700);
            if let Err(e) = builder.create(&trash) {
                if e.kind() != io::ErrorKind::AlreadyExists {
                    return Err(e.into());
                }
            }
            let root = Dir::open(&trash)?;
            let slot = root.path().join(unique()?);
            builder.create(&slot)?;
            let result = Dir::open(&slot)
                .map_err(Failure::from)
                .and_then(|dir| move_new(&from, &dir.path().join(name)));
            if result.is_err() {
                let _ = fs::remove_dir(&slot);
            }
            result?;
        }
        "restore" => move_new(&from, &parent.join(name))?,
        "purge" => {
            if item["folder"] == true {
                fs::remove_dir(&from)?
            } else {
                fs::remove_file(&from)?
            }
        }
        "copy" => copy(&from, target, name, &entry["stamp"])?,
        "move" => move_new(&from, &target.join(name))?,
        "rename" => move_new(
            &from,
            &target.join(component(r["name"].as_str().unwrap_or(""))?),
        )?,
        _ => return Err(Message("Unknown file action.")),
    }
    if restoring {
        if let Ok(root) = Dir::open(&parent.join(TRASH)) {
            let _ = fs::remove_dir(root.path().join(k));
        }
    }
    Ok(json!({}))
}
pub fn run() -> io::Result<()> {
    let dir = |i| {
        env::args()
            .nth(i)
            .and_then(|s| s.parse::<u32>().ok())
            .filter(|n| *n >= 3)
            .map(|n| PathBuf::from(format!("/proc/self/fd/{n}")))
            .ok_or(io::ErrorKind::InvalidInput)
    };
    let parent = dir(2)?;
    let target = dir(3)?;
    let mut stdin = io::stdin().lock();
    let mut stdout = io::BufWriter::new(io::stdout().lock());
    for _ in 0..200 {
        let mut buf = Vec::new();
        if stdin.by_ref().take(131073).read_until(b'\n', &mut buf)? == 0 {
            break;
        }
        if buf.len() > 131072 || buf.last() != Some(&b'\n') {
            return Err(io::ErrorKind::InvalidData.into());
        }
        let request: Value = serde_json::from_slice(&buf)?;
        let result = change(&parent, &target, &request).unwrap_or_else(Failure::response);
        serde_json::to_writer(&mut stdout, &result)?;
        stdout.write_all(b"\n")?;
        stdout.flush()?;
    }
    Ok(())
}

#[cfg(test)]
#[path = "file_tests.rs"]
mod tests;
