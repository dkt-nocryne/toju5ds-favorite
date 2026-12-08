//! Release parsing, verified download and safe cleanup (port of test_updater.py).
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::io::{Cursor, Read};
use std::path::PathBuf;
use std::time::Duration;
use toju5ds_fav::updater::{self, Http, Release, REPOSITORY};

const PAYLOAD: &[u8] = b"MZ new exe MZ new exe MZ new exe";

fn release_json(tag: &str, payload: &[u8], change: impl FnOnce(&mut Value)) -> Value {
    let name = format!("5ds_FAV_{}.exe", tag.trim_start_matches('v'));
    let mut asset = json!({
        "name": name, "size": payload.len(),
        "digest": format!("sha256:{}", toju5ds_fav::hex(&Sha256::digest(payload))),
        "browser_download_url": format!("https://github.com/{REPOSITORY}/releases/download/{tag}/{name}"),
    });
    change(&mut asset);
    json!({"tag_name": tag, "draft": false, "prerelease": false, "body": "変更点", "assets": [asset]})
}

struct FakeHttp(Vec<u8>, std::cell::RefCell<Vec<String>>);
impl Http for FakeHttp {
    fn get(&self, url: &str, _: Option<&str>, _: Duration) -> Result<Box<dyn Read>, String> {
        self.1.borrow_mut().push(url.to_owned());
        Ok(Box::new(Cursor::new(self.0.clone())))
    }
}
struct Offline;
impl Http for Offline {
    fn get(&self, _: &str, _: Option<&str>, _: Duration) -> Result<Box<dyn Read>, String> {
        Err("offline".into())
    }
}

fn temp_dir(name: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!("fav-updater-{name}-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    dir.canonicalize().unwrap()
}

#[test]
fn versions() {
    assert_eq!(updater::parse_version("v1.2.0").unwrap(), vec![1, 2]);
    assert!(updater::parse_version("1.10").unwrap() > updater::parse_version("1.9").unwrap());
    assert!(updater::parse_version("1.2-beta").is_err());
    // "1.3.0" in Cargo.toml is shown as "1.3"; "1.3.1" stays as is.
    let cargo = env!("CARGO_PKG_VERSION");
    let mut expected = cargo;
    while let Some(rest) = expected.strip_suffix(".0") {
        expected = rest;
    }
    assert_eq!(toju5ds_fav::app_version(), expected);
    assert_eq!(updater::asset_version("5ds_FAV_1.2.exe"), Some(vec![1, 2]));
    assert_eq!(updater::asset_version("other.exe"), None);
}

#[test]
fn newer_release_with_verified_asset_and_rejections() {
    let release = updater::parse_release(&release_json("v1.4", PAYLOAD, |_| {}), "1.3").unwrap().unwrap();
    assert_eq!((release.version.as_str(), release.asset_name.as_str()), ("1.4", "5ds_FAV_1.4.exe"));
    for data in [release_json("v1.3", PAYLOAD, |_| {}), release_json("v1.2", PAYLOAD, |_| {})] {
        assert_eq!(updater::parse_release(&data, "1.3").unwrap(), None);
    }
    let mut draft = release_json("v1.4", PAYLOAD, |_| {});
    draft["draft"] = json!(true);
    assert_eq!(updater::parse_release(&draft, "1.3").unwrap(), None);
    type Change = Box<dyn FnOnce(&mut Value)>;
    let bad: Vec<Change> = vec![
        Box::new(|a| a["digest"] = Value::Null),
        Box::new(|a| a["digest"] = json!("sha1:abc")),
        Box::new(|a| a["browser_download_url"] = json!("https://example.com/5ds_FAV_1.4.exe")),
        Box::new(|a| a["name"] = json!("other.exe")),
        Box::new(|a| a["size"] = json!(0)),
    ];
    for change in bad {
        assert!(updater::parse_release(&release_json("v1.4", PAYLOAD, change), "1.3").is_err());
    }
}

#[test]
fn fetch_uses_latest_release_api_and_reports_offline() {
    let http = FakeHttp(release_json("v99", PAYLOAD, |_| {}).to_string().into_bytes(), Default::default());
    assert_eq!(updater::fetch_latest(&http, "1.3").unwrap().unwrap().version, "99");
    assert_eq!(http.1.borrow()[0], format!("https://api.github.com/repos/{REPOSITORY}/releases/latest"));
    assert!(updater::fetch_latest(&Offline, "1.3").is_err());
}

#[test]
fn download_verifies_and_never_leaves_a_bad_exe() {
    let release: Release = updater::parse_release(&release_json("v1.4", PAYLOAD, |_| {}), "1.3").unwrap().unwrap();
    let folder = temp_dir("download");
    let mut seen = Vec::new();
    let path = updater::download(&FakeHttp(PAYLOAD.to_vec(), Default::default()), &release, &folder,
                                 |d, t| seen.push((d, t))).unwrap();
    assert_eq!(std::fs::read(&path).unwrap(), PAYLOAD);
    assert_eq!(seen.last(), Some(&(PAYLOAD.len() as u64, PAYLOAD.len() as u64)));
    std::fs::remove_file(path).unwrap();
    let mut tampered = PAYLOAD.to_vec();
    *tampered.last_mut().unwrap() = b'X';
    let longer = [PAYLOAD, b"extra"].concat();
    for body in [tampered, PAYLOAD[..PAYLOAD.len() - 5].to_vec(), longer] {
        assert!(updater::download(&FakeHttp(body, Default::default()), &release, &folder, |_, _| {}).is_err());
        assert_eq!(std::fs::read_dir(&folder).unwrap().count(), 0);
    }
    assert!(updater::download(&Offline, &release, &folder, |_, _| {}).is_err());
    std::fs::remove_dir_all(folder).unwrap();
}

#[test]
fn only_old_release_exes_beside_the_running_one_are_deleted() {
    let folder = temp_dir("cleanup");
    let current = folder.join(updater::FIXED_NAME);
    let args = |p: &PathBuf| vec!["app".to_owned(), updater::REPLACE_FLAG.to_owned(), p.display().to_string()];
    // Rust -> Rust: the renamed previous exe. Python 1.2 -> Rust: the older versioned exe.
    for good in ["5ds_FAV.exe.old", "5ds_FAV_1.3.1.exe.old", "5ds_FAV_1.2.exe"] {
        let old = folder.join(good);
        assert_eq!(updater::old_exe_from_args(&args(&old), Some(&current), "1.4"), Some(old), "{good}");
    }
    std::fs::create_dir_all(folder.join("sub")).unwrap();
    for bad in [current.clone(), folder.join("5ds_FAV_1.4.exe"), folder.join("5ds_FAV_1.5.exe"),
                folder.join("other.exe"), folder.join("other.exe.old"), folder.join("sub").join("5ds_FAV.exe.old")] {
        assert_eq!(updater::old_exe_from_args(&args(&bad), Some(&current), "1.4"), None, "{bad:?}");
    }
    let old = folder.join("5ds_FAV.exe.old");
    assert_eq!(updater::old_exe_from_args(&args(&old), None, "1.4"), None);
    assert_eq!(updater::old_exe_from_args(&["app".into(), updater::REPLACE_FLAG.into()], Some(&current), "1.4"), None);
    std::fs::write(&old, b"old").unwrap();
    std::fs::write(folder.join("other.exe.old"), b"keep").unwrap();
    assert_eq!(updater::leftover_old_exes(&folder), vec![old.clone()]);
    assert!(updater::remove_old_exe(&old, 3, Duration::from_millis(1)));
    assert!(!old.exists());
    std::fs::remove_dir_all(folder).unwrap();
}

#[test]
fn install_swaps_in_the_fixed_name_and_rolls_back() {
    for running_name in ["5ds_FAV.exe", "5ds_FAV_1.3.1.exe"] {
        let folder = temp_dir("install");
        let running = folder.join(running_name);
        let downloaded = folder.join("5ds_FAV_1.4.exe");
        std::fs::write(&running, b"old exe").unwrap();
        std::fs::write(&downloaded, b"new exe").unwrap();
        let (installed, old) = updater::install(&downloaded, &running).unwrap();
        assert_eq!(installed, folder.join(updater::FIXED_NAME));
        assert_eq!(old, folder.join(format!("{running_name}.old")));
        assert_eq!(std::fs::read(&installed).unwrap(), b"new exe");
        assert_eq!(std::fs::read(&old).unwrap(), b"old exe");
        assert!(!downloaded.exists());
        updater::rollback(&downloaded, &running, &installed, &old);
        assert_eq!(std::fs::read(&running).unwrap(), b"old exe");
        assert_eq!(std::fs::read(&downloaded).unwrap(), b"new exe");
        std::fs::remove_dir_all(folder).unwrap();
    }
}

#[test]
fn versioned_exe_takes_the_fixed_name_once() {
    let folder = temp_dir("adopt");
    let versioned = folder.join("5ds_FAV_1.4.exe");
    std::fs::write(&versioned, b"exe").unwrap();
    let fixed = updater::adopt_fixed_name(&versioned).unwrap();
    assert_eq!(fixed, folder.join(updater::FIXED_NAME));
    assert!(!versioned.exists());
    std::fs::write(&versioned, b"exe").unwrap();
    assert_eq!(updater::adopt_fixed_name(&versioned), None);
    assert_eq!(updater::adopt_fixed_name(&fixed), None);
    assert!(updater::is_release_name("5ds_FAV.exe") && !updater::is_release_name("toju5ds_fav.exe"));
    std::fs::remove_dir_all(folder).unwrap();
}
