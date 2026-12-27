// SPDX-License-Identifier: MIT
use super::*;
use crate::tests::Temp;
use std::os::unix::fs::symlink;
#[test]
fn partial_copy_and_size_changes() {
    let dir = Temp::new("partial");
    let src = dir.0.join("original");
    let data: Vec<_> = (0..=255u8).cycle().take(256 * 1025).collect();
    fs::write(&src, &data).unwrap();
    let dest = dir.0.join("copy");
    let mut first = true;
    transfer(
        &mut File::open(&src).unwrap(),
        &mut File::create(&dest).unwrap(),
        data.len() as u64,
        |mut input, mut output, _| {
            if !first {
                return Err(Errno::XDEV);
            }
            first = false;
            let mut buf = [0; 37];
            input.read_exact(&mut buf).unwrap();
            output.write_all(&buf).unwrap();
            Ok(37)
        },
    )
    .unwrap();
    assert_eq!(fs::read(&dest).unwrap(), data);
    for n in [data.len() - 1, data.len() + 1] {
        assert!(transfer(
            &mut File::open(&src).unwrap(),
            &mut File::create(&dest).unwrap(),
            n as u64,
            |_, _, _| Err(Errno::OPNOTSUPP)
        )
        .is_err());
    }
}
#[test]
fn no_unsafe_retry() {
    for e in [Errno::ACCESS, Errno::ROFS, Errno::XDEV, Errno::NOSPC] {
        assert!(!unsupported(e));
    }
    for e in [Errno::INVAL, Errno::NOSYS, Errno::OPNOTSUPP] {
        assert!(unsupported(e));
    }
}
#[test]
fn share_link_failures() {
    let dir = Temp::new("links");
    let a = dir.0.join("original");
    let b = dir.0.join("backup");
    fs::write(&a, b"keep").unwrap();
    let failure = link_move(&a, &b, |_, _| Err(Errno::PERM.into()), |_| panic!()).unwrap_err();
    assert!(matches!(failure,Message(s) if s.contains("hard links")));
    let failure = link_move(
        &a,
        &b,
        |a, b| fs::hard_link(a, b),
        |_| Err(Errno::ACCESS.into()),
    )
    .unwrap_err();
    assert!(matches!(failure,Message(s) if s.contains("both locations")));
    assert!(link_move(&a, &b, |a, b| fs::hard_link(a, b), |_| panic!()).is_err());
    for p in [&a, &b] {
        assert_eq!(fs::read(p).unwrap(), b"keep")
    }
}
#[test]
fn fallback_batch() {
    let root = Temp::new("batch");
    for n in 0..22 {
        let a = root.0.join(format!("clip{n}"));
        let b = root.0.join(format!("trash{n}"));
        fs::write(&a, [n]).unwrap();
        for (src, dst) in [(&a, &b), (&b, &a)] {
            link_move(src, dst, |a, b| fs::hard_link(a, b), |p| fs::remove_file(p)).unwrap();
            assert!(!src.exists());
            assert_eq!(fs::read(dst).unwrap(), [n]);
        }
    }
}
#[test]
fn reject_escapes() {
    let root = Temp::new("escape");
    for bad in [
        "",
        ".",
        "..",
        "a/../b",
        "a\\b",
        "x:",
        "x.",
        " x",
        "x\n",
        ".buzz-trash",
    ] {
        assert!(component(bad).is_err())
    }
    symlink(&root.0, root.0.join(TRASH)).unwrap();
    assert!(list(&root.0, true).is_err());
    let item = json!({"key":"../outside","stamp":"xyz"});
    for op in ["purge", "copy", "rename", "restore", "trash", "move"] {
        assert!(change(&root.0, &root.0, &json!({"op":op,"item":item})).is_err());
    }
}
