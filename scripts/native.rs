// SPDX-License-Identifier: MIT
// One-shot helpers. No background service, network listener or third-party crates.
#![forbid(unsafe_code)]
use std::{env, fs::File, io::{self, Read, Write}, net::TcpStream,
          os::unix::process::CommandExt, process::Command, time::Duration};

fn invalid() -> io::Error { io::ErrorKind::InvalidData.into() }

fn health() -> io::Result<()> {
    // Leave managed TLS, auth and nonstandard configurations to the existing checker.
    for (name, default) in [("BUZZ_WEB_MODE","auto"), ("SECURE_CONNECTION","0"),
                            ("WEB_AUTHENTICATION","0"), ("BUZZ_MICROPHONE","on"),
                            ("BUZZ_CONTAINER_READINESS","1")] {
        if env::var(name).map_or(false, |v| v != default) {
            return Err(Command::new("/opt/venv/bin/python")
                       .arg("/opt/buzz/healthcheck.py").exec());
        }
    }
    let port: u16 = env::var("WEB_LISTENING_PORT").unwrap_or_else(|_| "5800".into())
        .parse().map_err(|_| invalid())?;
    let timeout = Duration::from_secs(4);
    let mut web = TcpStream::connect_timeout(&([127,0,0,1],port).into(),timeout)?;
    web.set_read_timeout(Some(timeout))?;
    web.set_write_timeout(Some(timeout))?;
    write!(web,"GET / HTTP/1.0\r\nHost: 127.0.0.1:{}\r\nConnection: close\r\n\r\n",port)?;
    let mut status = [0;13];
    web.read_exact(&mut status)?;
    if &status != b"HTTP/1.1 200 " && &status != b"HTTP/1.0 200 " { return Err(invalid()); }
    let beat = File::open("/dev/shm/buzz-status/heartbeat.json")?;
    if beat.metadata()?.modified()?.elapsed().map_err(|_|invalid())?.as_secs() >= 20 {
        return Err(io::Error::new(io::ErrorKind::TimedOut,"stale desktop heartbeat"));
    }
    // The private Qt heartbeat writer always emits pid first. Reject schema drift.
    let mut prefix = [0;32];
    beat.take(32).read_exact(&mut prefix)?;
    let pid = std::str::from_utf8(&prefix).ok()
        .and_then(|v|v.strip_prefix("{\"pid\": ")).and_then(|s|s.split_once(','))
        .and_then(|(p,_)|p.parse::<u32>().ok()).ok_or_else(invalid)?;
    let mut cmd = Vec::new();
    File::open(format!("/proc/{pid}/cmdline"))?.take(65536).read_to_end(&mut cmd)?;
    if !cmd.split(|&c|c==0).zip(cmd.split(|&c|c==0).skip(1))
        .any(|(a,b)|a==b"-m" && b==b"buzz") { return Err(invalid()); }
    Ok(())
}

// ZIP uses IEEE CRC-32. Each successive slice includes one more zero byte.
const fn crc_tables() -> [[u32; 256]; 8] {
    let mut tables = [[0; 256]; 8];
    let mut i = 0;
    while i < 256 {
        let mut n = i as u32;
        let mut bit = 0;
        while bit < 64 {
            n = (n >> 1) ^ if n & 1 == 1 { 0xedb88320 } else { 0 };
            tables[bit / 8][i] = n;
            bit += 1;
        }
        i += 1;
    }
    tables
}

static CRC: [[u32; 256]; 8] = crc_tables();

fn update_crc(mut crc: u32, bytes: &[u8]) -> u32 {
    let mut blocks = bytes.chunks_exact(8);
    for b in &mut blocks {
        let low = (crc ^ u32::from_le_bytes([b[0], b[1], b[2], b[3]])).to_le_bytes();
        crc = CRC[7][low[0] as usize] ^ CRC[6][low[1] as usize]
            ^ CRC[5][low[2] as usize] ^ CRC[4][low[3] as usize]
            ^ CRC[3][b[4] as usize] ^ CRC[2][b[5] as usize]
            ^ CRC[1][b[6] as usize] ^ CRC[0][b[7] as usize];
    }
    for &byte in blocks.remainder() {
        crc = CRC[0][((crc as u8) ^ byte) as usize] ^ (crc >> 8);
    }
    crc
}

#[test]
fn crc_stream_boundaries() {
    assert_eq!(!update_crc(!0, b"123456789"), 0xcbf43926);
    let data: Vec<u8> = (0..=255).collect();
    let expected = data.iter().fold(!0u32, |c, &b| update_crc(c, &[b]));
    for split in 0..=data.len() {
        let first = update_crc(!0, &data[..split]);
        assert_eq!(update_crc(first, &data[split..]), expected);
    }
}

// Classic ZIP, stored entries only. The workspace caps total size at 256 MiB.
// Use data descriptors so we never seek or make a second pass to compute CRC.
fn u16le(w: &mut impl Write, n:u16) -> io::Result<()> { w.write_all(&n.to_le_bytes()) }
fn u32le(w: &mut impl Write, n:u32) -> io::Result<()> { w.write_all(&n.to_le_bytes()) }

fn archive(input: impl Read, mut out: impl Write) -> io::Result<()> {
    // Drain the bounded manifest before writing to prevent a full-pipe deadlock.
    let mut manifest = Vec::new();
    input.take(52801).read_to_end(&mut manifest)?;
    if manifest.len() > 52800 { return Err(invalid()); }
    let mut input = manifest.as_slice();
    let mut directory = Vec::new();
    let mut buf = vec![0;128*1024];
    let mut pos = 0u32;
    let mut total = 0u32;
    let mut count = 0u16;
    loop {
        let mut header = [0u8;9];
        if input.read(&mut header[..1])? == 0 { break; }
        input.read_exact(&mut header[1..])?;
        let len = header[0];
        let fd = u32::from_le_bytes(header[1..5].try_into().unwrap());
        let size = u32::from_le_bytes(header[5..9].try_into().unwrap());
        if fd < 3 || count >= 200 || len == 0 || size > 256*1024*1024-total {
            return Err(invalid());
        }
        let mut name = vec![0;len as usize];
        input.read_exact(&mut name)?;
        if name[0] == b'.' || name.iter().any(|b| *b < 32 || b"/\\:".contains(b)) {
            return Err(invalid());
        }
        // Only descriptors already opened and validated by the workspace are inherited.
        let mut file = File::open(format!("/proc/self/fd/{fd}"))?;
        let meta = file.metadata()?;
        if !meta.is_file() || meta.len() != size as u64 { return Err(invalid()); }
        u32le(&mut out,0x04034b50)?;
        u32le(&mut directory,0x02014b50)?;
        u16le(&mut directory,20)?;
        for value in [20,0x0808,0,0,33] {
            u16le(&mut out,value)?;
            u16le(&mut directory,value)?;
        }
        out.write_all(&[0;12])?;
        u16le(&mut out,len as u16)?;
        u16le(&mut out,0)?;
        out.write_all(&name)?;
        let mut crc = !0u32;
        let mut left = size as usize;
        while left > 0 {
            let n = left.min(buf.len());
            file.read_exact(&mut buf[..n])?;
            crc = update_crc(crc, &buf[..n]);
            out.write_all(&buf[..n])?;
            left -= n;
        }
        if file.read(&mut buf[..1])? != 0 { return Err(invalid()); }
        u32le(&mut out,0x08074b50)?;
        for v in [!crc,size,size] {
            u32le(&mut out,v)?;
            u32le(&mut directory,v)?;
        }
        u16le(&mut directory,len as u16)?;
        directory.extend_from_slice(&[0;12]);
        u32le(&mut directory,pos)?;
        directory.extend_from_slice(&name);
        pos += 46 + len as u32 + size;
        total += size;
        count += 1;
    }
    if count == 0 { return Err(invalid()); }
    out.write_all(&directory)?;
    u32le(&mut out,0x06054b50)?;
    u32le(&mut out,0)?;
    u16le(&mut out,count)?;
    u16le(&mut out,count)?;
    u32le(&mut out,directory.len() as u32)?;
    u32le(&mut out,pos)?;
    u16le(&mut out,0)?;
    out.flush()
}

fn main() -> io::Result<()> {
    match env::args().nth(1).as_deref() {
        Some("health") => health(),
        Some("zip") => archive(io::stdin().lock(), io::BufWriter::new(io::stdout().lock())),
        _ => Err(invalid()),
    }
}
