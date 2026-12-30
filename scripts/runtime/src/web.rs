// SPDX-License-Identifier: MIT
use super::{env, fs, io, snapshot, Duration, Path, Read, Write, STATE};
use std::{net::TcpStream, os::unix::process::CommandExt, process::Command};

#[derive(Debug)]
struct Policy {
    mic: bool,
    dual: bool,
    tls: bool,
    auth: bool,
}
fn invalid() -> io::Error {
    io::ErrorKind::InvalidInput.into()
}
fn flag(raw: &str) -> io::Result<bool> {
    match raw.to_ascii_lowercase().as_str() {
        "1" | "true" | "on" | "yes" => Ok(true),
        "0" | "false" | "off" | "no" => Ok(false),
        _ => Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "Invalid web authentication or secure connection flag",
        )),
    }
}
fn policy(mic: &str, mode: &str, auth: &str, secure: &str) -> io::Result<Policy> {
    if !matches!(mode, "auto" | "dual" | "secure" | "proxy") {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "BUZZ_WEB_MODE must be auto, dual, proxy or secure",
        ));
    }
    let enabled = matches!(mic, "on" | "proxy" | "https");
    let auth = flag(auth)?;
    let tls = flag(secure)? || auth || mode == "secure" || mic == "https";
    let dual = !tls && (mode == "dual" || (mode == "auto" && enabled && mic != "proxy"));
    Ok(Policy {
        mic: enabled,
        dual,
        tls,
        auth,
    })
}
fn setting(name: &str, default: &str) -> io::Result<String> {
    match env::var(name) {
        Ok(v) => Ok(v),
        Err(env::VarError::NotPresent) => Ok(default.into()),
        Err(_) => Err(invalid()),
    }
}
fn settings() -> io::Result<Policy> {
    policy(
        &setting("BUZZ_MICROPHONE", "on")?,
        &setting("BUZZ_WEB_MODE", "auto")?,
        &setting("WEB_AUTHENTICATION", "0")?,
        &setting("SECURE_CONNECTION", "0")?,
    )
}
pub fn init() -> io::Result<()> {
    let p = settings()?;
    let mut cmd = Command::new("/init");
    // Preserve the operator's switch for Buzz, never run the legacy service.
    cmd.env("BUZZ_FILES_ENABLED", setting("WEB_FILE_MANAGER", "1")?);
    cmd.env("WEB_FILE_MANAGER", "0");
    for (name, value) in [
        ("WEB_MICROPHONE", p.mic),
        ("BUZZ_MICROPHONE_MANAGED", p.mic),
        ("BUZZ_DUAL_WEB", p.dual),
        ("SECURE_CONNECTION", p.tls),
        ("WEB_AUTHENTICATION", p.auth),
        ("WEB_AUTHENTICATION_ALLOW_INSECURE", false),
    ] {
        cmd.env(name, if value { "1" } else { "0" });
    }
    Err(cmd.args(env::args_os().skip(2)).exec())
}
fn ok(mut response: impl Read) -> io::Result<()> {
    let mut status = [0; 13];
    response.read_exact(&mut status)?;
    if &status == b"HTTP/1.1 200 " || &status == b"HTTP/1.0 200 " {
        Ok(())
    } else {
        Err(invalid())
    }
}
fn buzz(path: &Path) -> bool {
    let mut data = Vec::new();
    let Ok(file) = fs::File::open(path) else {
        return false;
    };
    if file.take(65536).read_to_end(&mut data).is_err() {
        return false;
    }
    let mut prev = false;
    for arg in data.split(|b| *b == 0) {
        if prev && arg == b"buzz" {
            return true;
        }
        prev = arg == b"-m";
    }
    false
}
fn desktop(root: &Path, proc: &Path, required: bool) -> io::Result<()> {
    if required {
        let pid = snapshot(&root.join("heartbeat.json"), true)?["pid"]
            .as_u64()
            .and_then(|n| u32::try_from(n).ok())
            .filter(|n| *n != 0)
            .ok_or_else(invalid)?;
        if buzz(&proc.join(pid.to_string()).join("cmdline")) {
            return Ok(());
        }
    } else if fs::read_dir(proc)?.flatten().any(|p| {
        p.file_name()
            .as_encoded_bytes()
            .iter()
            .all(u8::is_ascii_digit)
            && buzz(&p.path().join("cmdline"))
    }) {
        return Ok(());
    }
    Err(invalid())
}
pub fn health() -> io::Result<()> {
    let port = setting("WEB_LISTENING_PORT", "5800")?
        .parse::<u16>()
        .map_err(|_| invalid())?;
    if settings()?.tls {
        // Only the fixed loopback endpoint uses the self-signed base cert.
        // No shell, proxy, redirect or external certificate lookup.
        use std::process::Stdio;
        let mut tls = Command::new("/usr/bin/timeout")
            .args(["5", "/usr/bin/openssl", "s_client", "-quiet", "-connect",
                   &format!("127.0.0.1:{port}")])
            .env_clear()
            .stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null())
            .spawn()?;
        let result = (|| {
            let mut input = tls.stdin.take().ok_or_else(invalid)?;
            write!(input, "GET / HTTP/1.0\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n")?;
            drop(input);
            let mut output = tls.stdout.take().ok_or_else(invalid)?;
            ok(&mut output)?;
            io::copy(&mut output.take(4 << 20), &mut io::sink())?;
            Ok::<(), io::Error>(())
        })();
        let status = tls.wait()?;
        result?;
        if !status.success() { return Err(invalid()); }
    } else {
        let timeout = Duration::from_secs(4);
        let mut web = TcpStream::connect_timeout(&([127, 0, 0, 1], port).into(), timeout)?;
        web.set_read_timeout(Some(timeout))?;
        web.set_write_timeout(Some(timeout))?;
        write!(
            web,
            "GET / HTTP/1.0\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n"
        )?;
        ok(web)?;
    }
    desktop(
        Path::new(STATE),
        Path::new("/proc"),
        setting("BUZZ_CONTAINER_READINESS", "1")? == "1",
    )
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn modes() {
        for (mic, mode, secure, expected) in [
            ("on", "auto", "0", (true, true, false)),
            ("https", "auto", "0", (true, false, true)),
            ("proxy", "auto", "0", (true, false, false)),
            ("off", "auto", "0", (false, false, false)),
            ("oops", "auto", "0", (false, false, false)),
            ("off", "dual", "0", (false, true, false)),
            ("off", "secure", "0", (false, false, true)),
            ("on", "proxy", "1", (true, false, true)),
        ] {
            let p = policy(mic, mode, "0", secure).unwrap();
            assert_eq!((p.mic, p.dual, p.tls), expected);
        }
    }
    #[test]
    fn authentication_and_invalid_flags() {
        for mode in ["auto", "dual", "proxy", "secure"] {
            let p = policy("on", mode, "1", "off").unwrap();
            assert!(p.auth && p.tls && !p.dual);
        }
        assert!(policy("on", "bad", "1", "0").is_err());
        assert!(policy("on", "auto", "bad", "0").is_err());
        assert!(policy("on", "auto", "1", "bad").is_err());
    }
    #[test]
    fn status() {
        assert!(ok(&b"HTTP/1.1 200 OK"[..]).is_ok());
        assert!(ok(&b"HTTP/1.1 503 Unavailable"[..]).is_err());
        assert!(ok(&b"HTTP/1.0 20"[..]).is_err());
    }
    #[test]
    fn desktop_identity() {
        let tmp = crate::tests::Temp::new("web");
        let root = &tmp.0;
        fs::create_dir(root.join("1")).unwrap();
        fs::create_dir(root.join("2")).unwrap();
        let cmd = root.join("2/cmdline");
        fs::write(&cmd, b"nginx\0").unwrap();
        assert!(desktop(root, root, false).is_err());
        fs::write(&cmd, b"python\0-m\0buzz\0").unwrap();
        assert!(desktop(root, root, false).is_ok());
        assert!(desktop(root, root, true).is_err());
        fs::write(root.join("heartbeat.json"), br#"{"pid":2}"#).unwrap();
        assert!(desktop(root, root, true).is_ok());
        fs::remove_file(cmd).unwrap();
        assert!(desktop(root, root, true).is_err());
    }
}
