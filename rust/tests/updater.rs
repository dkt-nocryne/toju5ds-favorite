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
fn only_older_sibling_release_exe_is_deleted() {
    let folder = temp_dir("cleanup");
    let current = folder.join("5ds_FAV_1.3.exe");
    let old = folder.join("5ds_FAV_1.2.exe");
    std::fs::write(&old, b"old").unwrap();
    let args = |p: &PathBuf| vec!["app".to_owned(), updater::REPLACE_FLAG.to_owned(), p.display().to_string()];
    assert_eq!(updater::old_exe_from_args(&args(&old), Some(&current)), Some(old.clone()));
    std::fs::create_dir_all(folder.join("sub")).unwrap();
    for bad in [current.clone(), folder.join("5ds_FAV_1.4.exe"), folder.join("other.exe"), folder.join("sub").join("5ds_FAV_1.2.exe")] {
        assert_eq!(updater::old_exe_from_args(&args(&bad), Some(&current)), None, "{bad:?}");
    }
    assert_eq!(updater::old_exe_from_args(&args(&old), None), None);
    assert_eq!(updater::old_exe_from_args(&["app".into(), updater::REPLACE_FLAG.into()], Some(&current)), None);
    assert!(updater::remove_old_exe(&old, 3, Duration::from_millis(1)));
    assert!(!old.exists());
    std::fs::remove_dir_all(folder).unwrap();
}
