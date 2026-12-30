// SPDX-License-Identifier: MIT
//! Private nginx upstream. One bounded request per connection, never TCP.
use super::*;
use std::{
    collections::HashMap,
    fs::Permissions,
    io::BufReader,
    os::unix::{fs::PermissionsExt, net::{UnixListener, UnixStream}},
    sync::{Arc, atomic::{AtomicUsize, Ordering}},
    thread,
    time::Duration,
};

// Reserve at least two workers for interactive requests during bulk transfers.
static STREAMS: AtomicUsize = AtomicUsize::new(0);
struct StreamSlot;
impl StreamSlot {
    fn acquire() -> Option<Self> {
        STREAMS.fetch_update(Ordering::Relaxed, Ordering::Relaxed,
            |n| (n < 4).then_some(n + 1)).ok().map(|_| Self)
    }
}
impl Drop for StreamSlot {
    fn drop(&mut self) {
        STREAMS.fetch_sub(1, Ordering::Relaxed);
    }
}

fn bad() -> io::Error { io::ErrorKind::InvalidData.into() }

fn headers(out: &mut UnixStream, status: u16, size: u64, kind: &str) -> io::Result<()> {
    write!(out, "HTTP/1.1 {status} Response\r\nContent-Type: {kind}\r\nContent-Length: {size}\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\nConnection: close\r\n\r\n")
}

fn reply(out: &mut UnixStream, status: u16, value: Value) -> io::Result<()> {
    let data = serde_json::to_vec(&value)?;
    headers(out, status, data.len() as u64, "application/json")?;
    out.write_all(&data)
}

fn upload(roots: &Value, name: &str, size: u64, input: impl Read) -> Result<()> {
    let dir = Dir::open(Path::new(roots["uploads"].as_str().ok_or(Message(NAME))?))?;
    let dst = dir.path().join(component(name)?);
    let tmp = dir.path().join(format!(".buzz-copy-{}", unique()?));
    let mut file = OpenOptions::new().write(true).create_new(true).mode(0o660).open(&tmp)?;
    let identity = file.metadata()?;
    let result = (|| {
        if io::copy(&mut input.take(size), &mut file)? != size {
            return Err(Message("Incomplete upload."));
        }
        file.sync_all()?;
        if !same(&identity, &tmp.symlink_metadata()?) { return Err(Message(CHANGED)); }
        move_new(&tmp, &dst)
    })();
    if result.is_err() && tmp.symlink_metadata().is_ok_and(|m| same(&identity, &m)) {
        let _ = fs::remove_file(tmp);
    }
    result
}

fn transfer(out: &mut UnixStream, items: &Value, mut files: Vec<File>, zip: bool) -> io::Result<()> {
    let mut manifest = Vec::new();
    let mut total = if zip { 22 } else { 0 };
    for (i, file) in files.iter().enumerate() {
        let item = &items[i];
        let name = item["name"].as_str().ok_or_else(bad)?.as_bytes();
        let size = item["size"].as_u64().ok_or_else(bad)?;
        total += size;
        if zip {
            total += 92 + 2 * name.len() as u64;
            manifest.push(name.len() as u8);
            manifest.extend_from_slice(&file.as_raw_fd().to_le_bytes());
            manifest.extend_from_slice(&(size as u32).to_le_bytes());
            manifest.extend_from_slice(name);
        }
    }
    headers(out, 200, total, "application/octet-stream")?;
    if zip {
        crate::archive::archive(&manifest[..], io::BufWriter::new(out))
    } else {
        io::copy(&mut Read::by_ref(&mut files[0]).take(total), out).map(|_| ())
    }
}

fn agent(out: &mut UnixStream, roots: &Value, control: &Path, verify: bool,
         fields: &HashMap<String, &str>, input: &mut impl Read) -> io::Result<()> {
    let h = |k: &str| fields.get(k).copied().unwrap_or("");
    if fields.contains_key("origin") || fields.contains_key("transfer-encoding") {
        return reply(out, 403, Value::Null);
    }
    if !control.with_file_name("mcp.enabled").exists() { return reply(out, 404, Value::Null); }
    let unauthorized = |out: &mut UnixStream| out.write_all(
        b"HTTP/1.1 401 Unauthorized\r\nWWW-Authenticate: Bearer\r\nCache-Control: no-store\r\nContent-Length: 0\r\nConnection: close\r\n\r\n");
    let auth = h("authorization");
    if auth.len() != 71 || !auth.is_ascii() || auth.bytes().any(|b| b < 32) {
        return unauthorized(out);
    }
    let Ok(mut conn) = UnixStream::connect(control.with_file_name("mcp.sock")) else {
        return reply(out, 404, Value::Null);
    };
    conn.set_read_timeout(Some(Duration::from_secs(9)))?;
    conn.set_write_timeout(Some(Duration::from_secs(3)))?;
    writeln!(conn, "{auth}")?;
    let mut policy = BufReader::new(conn);
    let mut line = String::new();
    policy.by_ref().take(2048).read_line(&mut line)?;
    if !line.ends_with('\n') { return unauthorized(out); }
    if verify { return headers(out, 204, 0, "application/json"); }
    let mut ctx: Value = serde_json::from_str(&line)?;
    ctx["roots"] = roots.clone();
    if h("content-type").split(';').next() != Some("application/json") {
        return reply(out, 415, Value::Null);
    }
    if let Some(v) = fields.get("mcp-protocol-version") {
        if !mcp::VERSIONS.contains(v) { return reply(out, 400, Value::Null); }
    }
    let size = h("content-length").parse::<usize>().unwrap_or(0);
    if !(1..=16384).contains(&size) { return reply(out, 413, Value::Null); }
    let mut body = vec![0; size];
    input.read_exact(&mut body)?;
    let mut result = match serde_json::from_slice(&body) {
        Ok(request) => mcp::dispatch(&ctx, &request),
        Err(_) => json!({"jsonrpc":"2.0","id":null,"error":{"code":-32700,"message":"Parse error"}}),
    };
    // Policy identity is rechecked in Qt before dispatch and before release.
    writeln!(policy.get_mut(), "{}", result["qt"])?;
    line.clear();
    policy.take(65536).read_line(&mut line)?;
    if !line.ends_with('\n') { return reply(out, 403, Value::Null); }
    if result.get("qt").is_some() {
        let answer: Value = serde_json::from_str(&line)?;
        result = json!({"jsonrpc":"2.0","id":result["id"],"result":answer});
    }
    if result.is_null() { return headers(out, 202, 0, "application/json"); }
    reply(out, 200, result)
}

fn serve(mut out: UnixStream, roots: &Value, control: &Path) -> io::Result<()> {
    let timeout = Some(Duration::from_secs(30));
    out.set_read_timeout(timeout)?;
    out.set_write_timeout(timeout)?;
    let mut input = BufReader::new(out.try_clone()?);
    let mut head = String::new();
    let mut bounded = input.by_ref().take(16384);
    while !head.ends_with("\r\n\r\n") {
        if bounded.read_line(&mut head)? == 0 { return Err(bad()); }
    }
    let mut lines = head.lines();
    let path = match lines.next().unwrap_or("").split_whitespace().collect::<Vec<_>>().as_slice() {
        ["POST", "/buzz-files", _] => 0,
        ["POST", "/buzz-upload", _] => 1,
        ["GET", "/verify", _] => 2,
        ["POST", "/mcp", _] => 3,
        _ => return Err(bad()),
    };
    let mut fields = HashMap::new();
    for line in lines.take_while(|s| !s.is_empty()) {
        let (key, val) = line.split_once(':').ok_or_else(bad)?;
        if fields.insert(key.to_ascii_lowercase(), val.trim()).is_some() { return Err(bad()); }
    }
    let h = |k: &str| fields.get(k).copied().unwrap_or("");
    if path >= 2 { return agent(&mut out, roots, control, path == 2, &fields, &mut input); }
    let host = h("host");
    if host.is_empty() || ![format!("http://{host}"),format!("https://{host}")].iter().any(|s| s == h("origin"))
        || !matches!(h("sec-fetch-site"), "" | "same-origin") || h("x-buzz-files") != "1"
        || fields.contains_key("transfer-encoding")
    {
        return reply(&mut out, 403, json!({"error":"Check browser origin."}));
    }
    let size: u64 = h("content-length").parse().map_err(|_| bad())?;
    if path == 1 {
        if size > 64 << 30 || h("content-type") != "application/octet-stream" { return Err(bad()); }
        let raw = h("x-buzz-name");
        if !raw.is_ascii() || raw.len() > 510 || raw.len() % 2 != 0 { return Err(bad()); }
        let bytes = (0..raw.len()).step_by(2).map(|i| u8::from_str_radix(&raw[i..i+2],16))
            .collect::<std::result::Result<Vec<_>,_>>().map_err(|_| bad())?;
        let name = std::str::from_utf8(&bytes).map_err(|_| bad())?;
        let Some(_slot) = StreamSlot::acquire() else {
            return reply(&mut out, 429, json!({"error":"Transfers busy. Retry shortly."}));
        };
        return match upload(roots, name, size, input) {
            Ok(()) => reply(&mut out, 201, json!({"done":1})),
            Err(_) => reply(&mut out, 409, json!({"error":"Upload failed. Check name, space and permissions. Existing files are never overwritten."})),
        };
    }
    if !(1..=131072).contains(&size) || h("content-type") != "application/json" {
        return reply(&mut out, 400, json!({"error":"Invalid file request."}));
    }
    let mut body = vec![0; size as usize];
    input.read_exact(&mut body)?;
    let r: Value = serde_json::from_slice(&body)?;
    let op = r["op"].as_str().unwrap_or("");
    if r["action"] == "mcp" || !matches!(op, "list" | "download" | "preview" | "zip") {
        // Qt owns job state, review dialogs and policy changes. Keep edits serial.
        let mut qt = UnixStream::connect(control)?;
        qt.set_read_timeout(Some(Duration::from_secs(180)))?;
        qt.set_write_timeout(timeout)?;
        qt.write_all(head.as_bytes())?;
        qt.write_all(&body)?;
        return io::copy(&mut qt, &mut out).map(|_| ());
    }
    let mut files = Vec::new();
    match workspace::execute(roots, &r, &mut files, || Ok(true)) {
        Ok(value) if files.is_empty() => reply(&mut out, 200, value),
        Ok(value) => {
            let Some(_slot) = StreamSlot::acquire() else {
                return reply(&mut out, 429, json!({"error":"Transfers busy. Retry shortly."}));
            };
            transfer(&mut out, &value["items"], files, op == "zip")
        }
        Err(Message(msg)) => reply(&mut out, 400, json!({"error":msg})),
        Err(_) => reply(&mut out, 400, json!({"error":"Check storage access and refresh."})),
    }
}

pub fn run() -> io::Result<()> {
    let state = PathBuf::from(std::env::args_os().nth(2).ok_or_else(bad)?);
    let roots: Value = serde_json::from_str(&std::env::args().nth(3).ok_or_else(bad)?)?;
    let sock = state.join("files.sock");
    let listener = Arc::new(UnixListener::bind(&sock)?);
    fs::set_permissions(&sock, Permissions::from_mode(0o666))?;
    for _ in 0..6 {
        let listener = listener.clone();
        let roots = roots.clone();
        let control = state.join("control.sock");
        thread::spawn(move || {
            for stream in listener.incoming().flatten() {
                let _ = serve(stream, &roots, &control);
            }
        });
    }
    // The Qt parent owns the only pipe writer. Exit even on an abrupt crash.
    io::copy(&mut io::stdin().lock(), &mut io::sink())?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn transfer_capacity_returns_after_disconnect() {
        let slots: Vec<_> = (0..4).map(|_| StreamSlot::acquire().unwrap()).collect();
        assert!(StreamSlot::acquire().is_none());
        drop(slots);
        assert!(StreamSlot::acquire().is_some());
    }

    #[test]
    fn upload_is_atomic() {
        let temp = crate::tests::Temp::new("upload");
        let roots = json!({"uploads":temp.0});
        let data = b"abc".as_slice();
        assert!(upload(&roots,"../bad",3,data).is_err());
        assert!(upload(&roots,"short",4,data).is_err());
        upload(&roots,"first.wav",3,data).unwrap();
        assert!(upload(&roots,"first.wav",2,data).is_err());
        assert_eq!(fs::read(temp.0.join("first.wav")).unwrap(), data);
        assert_eq!(fs::read_dir(&temp.0).unwrap().count(),1);
    }
}
