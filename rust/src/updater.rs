//! Self-update from GitHub Releases (port of updater.py; same release format).
//!
//! Fetch the latest release, pick `5ds_FAV_<version>.exe`, download it next to the running
//! exe, verify size and the SHA-256 digest GitHub publishes for the asset, then swap it in as
//! `5ds_FAV.exe` (the running exe is renamed to `<name>.old`, which Windows allows), start it
//! with `--replace-old <old>`, and exit. The new exe deletes the old one, so one exe remains
//! under a fixed name. Nothing is replaced unless the digest matches. Unrelated to the
//! read-only game connection.
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::fs;
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::time::Duration;

pub const REPOSITORY: &str = "dkt-nocryne/toju5ds-favorite";
pub const REPLACE_FLAG: &str = "--replace-old";
/// The single exe name every update installs to (shortcuts keep working).
pub const FIXED_NAME: &str = "5ds_FAV.exe";
const OLD_SUFFIX: &str = ".old";
const USER_AGENT: &str = "5ds-FAV-updater";
const MAX_ASSET_SIZE: u64 = 200 * 1024 * 1024;
const API_TIMEOUT: Duration = Duration::from_secs(5);
const DOWNLOAD_TIMEOUT: Duration = Duration::from_secs(300);

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Release {
    pub version: String,
    pub asset_name: String,
    pub url: String,
    pub size: u64,
    pub sha256: String,
    pub notes: String,
}

/// "v1.2.0" -> [1, 2]; trailing zeros are dropped so 1.2 == 1.2.0.
pub fn parse_version(text: &str) -> Result<Vec<u64>, String> {
    let text = text.trim();
    let digits = text.strip_prefix(['v', 'V']).unwrap_or(text);
    let mut parts = digits.split('.')
        .map(|p| if !p.is_empty() && p.bytes().all(|b| b.is_ascii_digit()) { p.parse().ok() } else { None })
        .collect::<Option<Vec<u64>>>()
        .ok_or_else(|| format!("バージョン表記を確認できません: {text}"))?;
    while parts.len() > 1 && parts.last() == Some(&0) {
        parts.pop();
    }
    Ok(parts)
}

pub fn version_label(version: &[u64]) -> String {
    version.iter().map(u64::to_string).collect::<Vec<_>>().join(".")
}

/// The asset name of a version: `5ds_FAV_<version>.exe`.
pub fn asset_version(name: &str) -> Option<Vec<u64>> {
    let middle = name.strip_prefix("5ds_FAV_")?.strip_suffix(".exe")?;
    parse_version(middle).ok().filter(|_| !middle.starts_with(['v', 'V']))
}

/// The release when it is newer than `current` and has a verifiable exe.
pub fn parse_release(data: &Value, current: &str) -> Result<Option<Release>, String> {
    if data["draft"].as_bool() == Some(true) || data["prerelease"].as_bool() == Some(true) {
        return Ok(None);
    }
    let tag = data["tag_name"].as_str().unwrap_or_default();
    let version = parse_version(tag)?;
    if version <= parse_version(current)? {
        return Ok(None);
    }
    let label = version_label(&version);
    let expected = format!("5ds_FAV_{label}.exe");
    let assets: Vec<&Value> = data["assets"].as_array().into_iter().flatten()
        .filter(|a| a["name"].as_str() == Some(&expected)).collect();
    let [asset] = assets.as_slice() else {
        return Err(format!("リリース {tag} に {expected} がありません"));
    };
    let digest = asset["digest"].as_str().unwrap_or_default();
    let sha256 = digest.strip_prefix("sha256:")
        .filter(|h| h.len() == 64 && h.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f')))
        .ok_or("更新ファイルのSHA-256を確認できません")?;
    let url = asset["browser_download_url"].as_str().unwrap_or_default();
    if !url.starts_with(&format!("https://github.com/{REPOSITORY}/releases/download/")) {
        return Err("更新ファイルの取得先を確認できません".into());
    }
    let size = asset["size"].as_u64().unwrap_or(0);
    if !(1..=MAX_ASSET_SIZE).contains(&size) {
        return Err("更新ファイルのサイズを確認できません".into());
    }
    Ok(Some(Release {
        version: label,
        asset_name: expected,
        url: url.to_owned(),
        size,
        sha256: sha256.to_owned(),
        notes: data["body"].as_str().unwrap_or_default().trim().to_owned(),
    }))
}

/// HTTP GET as a stream; replaced by a fake in tests.
pub trait Http {
    fn get(&self, url: &str, accept: Option<&str>, timeout: Duration) -> Result<Box<dyn Read>, String>;
}

pub struct UreqHttp;

impl Http for UreqHttp {
    fn get(&self, url: &str, accept: Option<&str>, timeout: Duration) -> Result<Box<dyn Read>, String> {
        let agent: ureq::Agent = ureq::Agent::config_builder().timeout_global(Some(timeout)).build().into();
        let mut request = agent.get(url).header("User-Agent", USER_AGENT);
        if let Some(accept) = accept {
            request = request.header("Accept", accept);
        }
        let response = request.call().map_err(|e| e.to_string())?;
        Ok(Box::new(response.into_body().into_reader()))
    }
}

pub fn fetch_latest(http: &dyn Http, current: &str) -> Result<Option<Release>, String> {
    let url = format!("https://api.github.com/repos/{REPOSITORY}/releases/latest");
    let reader = http.get(&url, Some("application/vnd.github+json"), API_TIMEOUT)
        .map_err(|_| "更新情報を取得できません".to_owned())?;
    let mut body = Vec::new();
    reader.take(1024 * 1024).read_to_end(&mut body).map_err(|_| "更新情報を取得できません".to_owned())?;
    let data: Value = serde_json::from_slice(&body).map_err(|_| "更新情報の形式を確認できません".to_owned())?;
    if !data.is_object() {
        return Err("更新情報の形式を確認できません".into());
    }
    parse_release(&data, current)
}

/// Download to `<name>.download`, verify, then move to `<name>`. Never leaves a bad exe.
pub fn download(http: &dyn Http, release: &Release, folder: &Path,
                mut progress: impl FnMut(u64, u64)) -> Result<PathBuf, String> {
    let target = folder.join(&release.asset_name);
    let partial = folder.join(format!("{}.download", release.asset_name));
    let result = (|| -> Result<(), String> {
        let save_error = |_| "更新ファイルを保存できません。フォルダーの書き込み権限を確認してください".to_owned();
        let mut reader = http.get(&release.url, None, DOWNLOAD_TIMEOUT)
            .map_err(|_| "更新ファイルをダウンロードできません".to_owned())?;
        let mut out = fs::File::create(&partial).map_err(save_error)?;
        let (mut digest, mut received, mut buffer) = (Sha256::new(), 0u64, vec![0u8; 64 * 1024]);
        loop {
            let n = reader.read(&mut buffer).map_err(|_| "更新ファイルをダウンロードできません".to_owned())?;
            if n == 0 {
                break;
            }
            received += n as u64;
            if received > release.size {
                return Err("更新ファイルのサイズが一致しません".into());
            }
            digest.update(&buffer[..n]);
            out.write_all(&buffer[..n]).map_err(save_error)?;
            progress(received, release.size);
        }
        out.sync_all().map_err(save_error)?;
        drop(out);
        if received != release.size {
            return Err("更新ファイルのサイズが一致しません".into());
        }
        if crate::hex(&digest.finalize()) != release.sha256 {
            return Err("更新ファイルのSHA-256が一致しません".into());
        }
        fs::rename(&partial, &target).map_err(save_error)
    })();
    if result.is_err() {
        let _ = fs::remove_file(&partial);
    }
    result.map(|_| target)
}

pub fn running_exe() -> Option<PathBuf> {
    std::env::current_exe().ok().and_then(|p| p.canonicalize().ok())
}

pub fn launch_replacement(new_exe: &Path, old_exe: &Path) -> std::io::Result<()> {
    let mut command = std::process::Command::new(new_exe);
    command.arg(REPLACE_FLAG).arg(old_exe).current_dir(new_exe.parent().unwrap_or(Path::new(".")));
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const DETACHED_PROCESS: u32 = 0x8;
        const CREATE_NEW_PROCESS_GROUP: u32 = 0x200;
        command.creation_flags(DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP);
    }
    command.spawn().map(|_| ())
}

/// Released builds are the fixed name or a downloaded `5ds_FAV_<version>.exe`;
/// development builds (other names) never update.
pub fn is_release_name(name: &str) -> bool {
    name.eq_ignore_ascii_case(FIXED_NAME) || asset_version(name).is_some()
}

fn same_name(a: &Path, b: &Path) -> bool {
    let name = |p: &Path| p.file_name().map(|n| n.to_string_lossy().to_lowercase());
    name(a).is_some() && name(a) == name(b)
}

/// Swap the verified download in: `running` -> `<running>.old`, `downloaded` -> `5ds_FAV.exe`.
/// Returns (new exe, old exe). On failure everything is put back.
pub fn install(downloaded: &Path, running: &Path) -> Result<(PathBuf, PathBuf), String> {
    let folder = running.parent().ok_or("フォルダーを確認できません")?;
    let target = folder.join(FIXED_NAME);
    let mut old_name = running.file_name().ok_or("ファイル名を確認できません")?.to_os_string();
    old_name.push(OLD_SUFFIX);
    let old = folder.join(old_name);
    if old.exists() {
        fs::remove_file(&old).map_err(|_| format!("{} を削除できません", old.display()))?;
    }
    if !same_name(&target, running) && target.exists() {
        fs::remove_file(&target)
            .map_err(|_| format!("{FIXED_NAME} を閉じてから、もう一度アップデートしてください"))?;
    }
    fs::rename(running, &old).map_err(|_| "実行中のExeを置き換えられません".to_owned())?;
    if fs::rename(downloaded, &target).is_err() {
        let _ = fs::rename(&old, running);
        return Err("新しいExeを配置できません".into());
    }
    Ok((target, old))
}

/// Undo `install` when the new exe could not be started.
pub fn rollback(downloaded: &Path, running: &Path, installed: &Path, old: &Path) {
    let _ = fs::rename(installed, downloaded);
    let _ = fs::rename(old, running);
}

/// The exe to delete after an update: a sibling `<release name>.old`, or an older
/// `5ds_FAV_<version>.exe` (passed by the Python 1.2 updater). Nothing else.
pub fn old_exe_from_args(args: &[String], current: Option<&Path>, version: &str) -> Option<PathBuf> {
    let current = current?;
    let index = args.iter().position(|a| a == REPLACE_FLAG)?;
    let old = PathBuf::from(args.get(index + 1)?);
    let old = old.canonicalize().unwrap_or(old);
    if old == current || old.parent() != current.parent() {
        return None;
    }
    let name = old.file_name()?.to_str()?;
    let allowed = match name.strip_suffix(OLD_SUFFIX) {
        Some(stem) => is_release_name(stem),
        None => asset_version(name)? < parse_version(version).ok()?,
    };
    allowed.then_some(old)
}

/// The old process may still be exiting; retry. The Python 1.2 exe keeps its file
/// locked for several seconds after its window closes, so allow a generous wait.
pub fn remove_old_exe(old: &Path, attempts: u32, delay: Duration) -> bool {
    for _ in 0..attempts {
        match fs::remove_file(old) {
            Ok(()) => return true,
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => return true,
            Err(_) => std::thread::sleep(delay),
        }
    }
    false
}

/// After the update from 1.2 the new exe still has its versioned name: take the fixed name
/// unless that file already exists. Returns the new path when renamed.
pub fn adopt_fixed_name(current: &Path) -> Option<PathBuf> {
    asset_version(current.file_name()?.to_str()?)?;
    let target = current.parent()?.join(FIXED_NAME);
    if target.exists() {
        return None;
    }
    fs::rename(current, &target).ok().map(|_| target)
}

/// Leftover `*.old` release exes in `folder` (e.g. when a previous cleanup was cut short).
pub fn leftover_old_exes(folder: &Path) -> Vec<PathBuf> {
    let Ok(entries) = fs::read_dir(folder) else { return Vec::new() };
    entries.filter_map(Result::ok).map(|e| e.path())
        .filter(|p| p.file_name().and_then(|n| n.to_str())
            .and_then(|n| n.strip_suffix(OLD_SUFFIX)).is_some_and(is_release_name))
        .collect()
}

pub fn cleanup_after_update(args: &[String]) {
    let Some(mut current) = running_exe() else { return };
    let version = crate::app_version();
    let old = old_exe_from_args(args, Some(&current), &version);
    if old.is_some() && let Some(renamed) = adopt_fixed_name(&current) {
        current = renamed;
    }
    let mut targets: Vec<PathBuf> = current.parent().map(leftover_old_exes).unwrap_or_default();
    targets.extend(old);
    targets.retain(|p| p != &current);
    if !targets.is_empty() {
        std::thread::spawn(move || {
            for target in targets {
                remove_old_exe(&target, 240, Duration::from_millis(250));
            }
        });
    }
}
