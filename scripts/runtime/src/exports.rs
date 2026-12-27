// SPDX-License-Identifier: MIT
use rustix::{
    fs::{linkat, AtFlags, CWD},
    io::Errno,
};
use std::{
    env,
    fs::{self, File, OpenOptions},
    io::{self, Read},
    os::unix::fs::MetadataExt,
    path::{Path, PathBuf},
};

fn fd(index: usize) -> io::Result<PathBuf> {
    let n = env::args()
        .nth(index)
        .and_then(|n| n.parse::<u32>().ok())
        .filter(|n| *n >= 3)
        .ok_or(io::ErrorKind::InvalidInput)?;
    Ok(PathBuf::from(format!("/proc/self/fd/{n}")))
}
fn copy_new(src: &mut File, dest: &Path) -> io::Result<()> {
    let mut out = OpenOptions::new().create_new(true).write(true).open(dest)?;
    let id = out.metadata()?;
    let result = (|| {
        let len = src.metadata()?.len();
        if io::copy(&mut src.take(len), &mut out)? != len || src.metadata()?.len() != len {
            return Err(io::ErrorKind::UnexpectedEof.into());
        }
        out.sync_all()
    })();
    if result.is_err()
        && dest
            .symlink_metadata()
            .is_ok_and(|m| m.dev() == id.dev() && m.ino() == id.ino())
    {
        let _ = fs::remove_file(dest);
    }
    result
}
// Only the desktop may supply the two descriptors. No paths are accepted
// from a browser or included in argv. Never truncate an existing export.
fn install(
    source: &Path,
    parent: &Path,
    name: &str,
    link: impl Fn(&Path, &Path) -> rustix::io::Result<()>,
) -> io::Result<String> {
    let path = Path::new(name);
    if path.file_name().and_then(|n| n.to_str()) != Some(name) || name.contains('\0') {
        return Err(io::ErrorKind::InvalidInput.into());
    }
    let mut src = File::open(source)?;
    if !src.metadata()?.is_file() || !parent.is_dir() {
        return Err(io::ErrorKind::InvalidInput.into());
    }
    src.sync_all()?;
    let stem = path.file_stem().unwrap().to_string_lossy();
    let ext = path
        .extension()
        .map(|s| format!(".{}", s.to_string_lossy()))
        .unwrap_or_default();
    let mut fallback = false;
    for i in 1..=10000 {
        let candidate = if i == 1 {
            name.to_owned()
        } else {
            format!("{stem} ({i}){ext}")
        };
        let dest = parent.join(&candidate);
        if !fallback {
            match link(source, &dest) {
                Ok(()) => return Ok(candidate),
                Err(Errno::EXIST) => continue,
                Err(
                    Errno::OPNOTSUPP
                    | Errno::PERM
                    | Errno::ACCESS
                    | Errno::XDEV
                    | Errno::NOSYS
                    | Errno::INVAL,
                ) => fallback = true,
                Err(e) => return Err(e.into()),
            }
        }
        match copy_new(&mut src, &dest) {
            Ok(()) => return Ok(candidate),
            Err(e) if e.kind() == io::ErrorKind::AlreadyExists => continue,
            Err(e) => return Err(e),
        }
    }
    Err(io::ErrorKind::AlreadyExists.into())
}
pub fn run() -> io::Result<()> {
    let mut name = String::new();
    io::stdin().take(256).read_to_string(&mut name)?;
    if name.len() > 255 {
        return Err(io::ErrorKind::InvalidInput.into());
    }
    let name = install(&fd(2)?, &fd(3)?, &name, |src, dst| {
        linkat(CWD, src, CWD, dst, AtFlags::SYMLINK_FOLLOW)
    })?;
    print!("{name}");
    Ok(())
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn fallback_preserves_previous() {
        let dir = crate::tests::Temp::new("exports");
        let stage = dir.0.join("stage");
        fs::write(&stage, "new").unwrap();
        fs::write(dir.0.join("lecture.txt"), "original").unwrap();
        let reject = |_: &Path, _: &Path| Err(Errno::OPNOTSUPP);
        for bad in ["", ".", "..", "../outside", "/tmp/out", "folder/name"] {
            assert!(install(&stage, &dir.0, bad, reject).is_err());
        }
        let name = install(&stage, &dir.0, "lecture.txt", reject).unwrap();
        assert_eq!(name, "lecture (2).txt");
        assert_eq!(fs::read(dir.0.join(name)).unwrap(), b"new");
        assert_eq!(fs::read(dir.0.join("lecture.txt")).unwrap(), b"original");
    }
}
