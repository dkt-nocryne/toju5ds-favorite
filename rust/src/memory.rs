//! Read-only adapter for the measured Windows x86 game build (port of game_memory.py).
//!
//! No write, injection, debug privilege, or remote execution APIs are used. Addresses are
//! rediscovered after every connection, never reused across processes.
use crate::core::{FavError, GameState};
use crate::game_ids::{monster_name, TABLE_PREFIX};
use std::collections::{BTreeMap, BTreeSet};
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::{Duration, Instant};

pub const EXE_SHA256: &str = "4aef15d7c31e5951c8fec6989531f8cccfc6e9ac565f96e160fbfc2d14670709";
pub const PROCESS_NAME_PART: &str = "闘獣王";
const INDICES: [usize; 16] = [39, 143, 173, 175, 178, 183, 201, 202, 205, 207, 213, 215, 222, 223, 224, 228];
const VARIABLES: usize = 361;
const DESCRIPTOR: u64 = 48;
const SCAN_LIMIT: usize = 256 * 1024 * 1024;
const SCAN_TIME: Duration = Duration::from_secs(40);
const CHUNK: u64 = 1024 * 1024;

fn read_error<T>(message: &str) -> Result<T, FavError> {
    Err(FavError(message.to_owned()))
}

/// What the reader needs from a process; WindowsProcess in production, fakes in tests.
pub trait ProcessMemory {
    fn pid(&self) -> u32;
    fn read(&self, address: u64, size: usize) -> Result<Vec<u8>, FavError>;
    fn regions(&self) -> Vec<(u64, u64)>;
    fn alive(&self) -> bool;
}

fn u32s(bytes: &[u8]) -> Vec<u32> {
    bytes.as_chunks::<4>().0.iter().map(|c| u32::from_le_bytes(*c)).collect()
}

fn i32_at(bytes: &[u8], offset: usize) -> i32 {
    i32::from_le_bytes(bytes[offset..offset + 4].try_into().unwrap())
}

fn i16_at(bytes: &[u8], offset: usize) -> i16 {
    i16::from_le_bytes(bytes[offset..offset + 2].try_into().unwrap())
}

fn find_all<'a>(haystack: &'a [u8], needle: &'a [u8]) -> impl Iterator<Item = usize> + 'a {
    haystack.windows(needle.len()).enumerate().filter(move |(_, w)| *w == needle).map(|(i, _)| i)
}

pub fn valid_descriptor(data: &[u8], offset: usize) -> bool {
    let (flag, mode) = (i16_at(data, offset), i16_at(data, offset + 2));
    let dims_ok = (0..5).all(|i| (0..=100_000_000).contains(&i32_at(data, offset + 4 + i * 4)));
    let size = i32_at(data, offset + 24);
    let ptr = u32::from_le_bytes(data[offset + 28..offset + 32].try_into().unwrap());
    (1..=8).contains(&flag) && (-1..=2).contains(&mode) && dims_ok
        && (0..=128 * 1024 * 1024).contains(&size) && ptr >= 0x10000
}

pub struct GameReader<P: ProcessMemory> {
    pub process: P,
    header: u64,
    context: u64,
    table: u64,
}

impl<P: ProcessMemory> GameReader<P> {
    pub fn new(process: P) -> Self {
        Self { process, header: 0, context: 0, table: 0 }
    }

    pub fn discover(&mut self, stop: &AtomicBool) -> Result<(), FavError> {
        let cancelled = || stop.load(Ordering::Relaxed);
        let started = Instant::now();
        let (mut chunks, mut total, mut incomplete) = (Vec::new(), 0usize, false);
        'regions: for (base, size) in self.process.regions() {
            let mut offset = 0;
            while offset < size {
                if cancelled() {
                    return read_error("接続を中止しました");
                }
                if total >= SCAN_LIMIT || started.elapsed() > SCAN_TIME {
                    incomplete = true;
                    break 'regions;
                }
                let amount = (CHUNK + 128).min(size - offset).min((SCAN_LIMIT - total) as u64) as usize;
                total += amount;
                if let Ok(raw) = self.process.read(base + offset, amount) {
                    chunks.push((base + offset, raw));
                }
                offset += CHUNK;
            }
        }
        let mut headers = BTreeMap::new();
        for (base, raw) in &chunks {
            for pos in find_all(raw, b"HSP3") {
                let address = base + pos as u64;
                let Ok(bytes) = self.process.read(address, 112) else { continue };
                let v = u32s(&bytes);
                if v[2] != 361 || v[3] != 661_655 || v[5] != 581_494 || v[7] != 74_083 {
                    continue;
                }
                if (4..=18).step_by(2).any(|i| v[i] > v[3] || v[i + 1] > v[3] - v[i]) {
                    continue;
                }
                headers.insert(address, v);
            }
        }
        let mut candidates = BTreeSet::new();
        for (&header, v) in &headers {
            let Ok(needle) = u32::try_from(header).map(u32::to_le_bytes) else { continue };
            for (base, raw) in &chunks {
                if cancelled() {
                    return read_error("接続を中止しました");
                }
                for pos in find_all(raw, &needle) {
                    let address = base + pos as u64;
                    if !address.is_multiple_of(4) {
                        continue;
                    }
                    // Measured layout, cross-checked by data-segment pointer, every
                    // descriptor, dimensions and the Favorite table fingerprint.
                    let Ok(bytes) = self.process.read(address, 48) else { continue };
                    let ctx = u32s(&bytes);
                    if u64::from(ctx[3]) != header + u64::from(v[6]) {
                        continue;
                    }
                    let table = u64::from(ctx[11]);
                    let Ok(descriptors) = self.process.read(table, VARIABLES * DESCRIPTOR as usize) else { continue };
                    if !(0..VARIABLES).all(|i| valid_descriptor(&descriptors, i * DESCRIPTOR as usize)) {
                        continue;
                    }
                    (self.header, self.context, self.table) = (header, address, table);
                    if self.validate_shapes().is_ok() {
                        candidates.insert((header, address, table));
                    }
                }
            }
        }
        if incomplete {
            return read_error("探索範囲の上限に達しました。ゲームを再起動して再接続してください");
        }
        if candidates.len() != 1 {
            return read_error("ゲームの変数領域を一意に確認できません。再接続してください");
        }
        (self.header, self.context, self.table) = candidates.pop_first().unwrap();
        self.validate_shapes()
    }

    pub fn integers(&self, index: usize, expected_shape: Option<&[i32]>) -> Result<Vec<i32>, FavError> {
        let at = self.table + index as u64 * DESCRIPTOR;
        let descriptor = self.process.read(at, DESCRIPTOR as usize)?;
        let (flag, mode) = (i16_at(&descriptor, 0), i16_at(&descriptor, 2));
        let size = i32_at(&descriptor, 24);
        let ptr = u32::from_le_bytes(descriptor[28..32].try_into().unwrap());
        if flag != 4 || !(0..=2).contains(&mode) || !(4..=4096).contains(&size) || size % 4 != 0 {
            return read_error("変数の形式が変化しました");
        }
        let shape: Vec<i32> = (1..5).map(|i| i32_at(&descriptor, 4 + i * 4)).filter(|d| *d != 0).collect();
        if expected_shape.is_some_and(|expected| shape != expected) {
            return read_error("変数の配列サイズが一致しません");
        }
        let count: i64 = shape.iter().map(|d| i64::from(*d)).product();
        if i64::from(size) != count * 4 {
            return read_error("変数のサイズが一致しません");
        }
        let raw = self.process.read(u64::from(ptr), size as usize)?;
        // Ignore transient index/array offsets, but detect reallocation/type changes.
        if self.process.read(at, 36)? != descriptor[..36] {
            return read_error("状態更新中です");
        }
        Ok(raw.as_chunks::<4>().0.iter().map(|c| i32::from_le_bytes(*c)).collect())
    }

    fn validate_shapes(&self) -> Result<(), FavError> {
        for i in [39, 175, 178] {
            self.integers(i, Some(&[16]))?;
        }
        self.integers(183, Some(&[16, 2]))?;
        let table = self.integers(148, Some(&[31, 16]))?;
        if table[..31] != TABLE_PREFIX || table.iter().any(|id| monster_name(*id).is_none()) {
            return read_error("Favoriteテーブルが検証済みの形式と一致しません");
        }
        Ok(())
    }

    pub fn snapshot(&self) -> Result<GameState, FavError> {
        if !self.process.alive() {
            return read_error("ゲームが終了しました");
        }
        let ctx = u32s(&self.process.read(self.context, 48)?);
        if u64::from(ctx[0]) != self.header || u64::from(ctx[11]) != self.table
            || self.process.read(self.header, 4)? != b"HSP3" {
            return read_error("ゲームの管理情報が変わりました。再接続してください");
        }
        for _ in 0..3 {
            let mut data = BTreeMap::new();
            for i in INDICES {
                data.insert(i, self.integers(i, None)?);
            }
            let table = self.integers(148, Some(&[31, 16]))?;
            let mut changed = false;
            for i in [143, 173, 202, 213, 222, 223, 228] {
                changed |= self.integers(i, None)? != data[&i];
            }
            if changed {
                continue;
            }
            if [39, 175, 178].iter().any(|i| data[i].len() != 16) || data[&183].len() != 32 {
                return read_error("プレイヤー情報の形式が変わりました");
            }
            let scalars = [173, 201, 202, 205, 207, 213, 215, 222, 223, 224];
            if scalars.iter().any(|i| data[i].len() != 1) || data[&143].is_empty() {
                return read_error("ゲーム情報の形式が変わりました");
            }
            let first = |i: usize| data[&i][0];
            if !(0..30).contains(&first(173)) || !(0..16).contains(&first(207)) {
                return read_error("ゲーム情報の範囲を確認できません");
            }
            return Ok(GameState {
                pid: self.process.pid(),
                stage: first(202),
                counter: first(173),
                local_id: first(207),
                player_count: first(223),
                remaining: first(222),
                current_id: first(143),
                anchor_id: first(224),
                connected: data[&39].clone(),
                teams: data[&175].clone(),
                ranks: data[&178].clone(),
                races: data[&183].clone(),
                order: data[&228].clone(),
                table,
                normal_mode: first(201) == 1 && first(205) == 0 && first(215) == 0,
                phase: Some(first(213)),
            });
        }
        read_error("ゲームの状態更新中です")
    }
}

#[cfg(windows)]
pub use windows_process::{game_processes, WindowsProcess};

#[cfg(windows)]
mod windows_process {
    use super::{read_error, ProcessMemory, EXE_SHA256, PROCESS_NAME_PART};
    use crate::core::FavError;
    use sha2::{Digest, Sha256};
    use std::ffi::c_void;
    use std::os::windows::ffi::OsStringExt;
    use std::path::PathBuf;
    use windows_sys::Win32::Foundation::{CloseHandle, GetLastError, HANDLE, INVALID_HANDLE_VALUE};
    use windows_sys::Win32::System::Diagnostics::Debug::ReadProcessMemory;
    use windows_sys::Win32::System::Diagnostics::ToolHelp::{
        CreateToolhelp32Snapshot, Process32FirstW, Process32NextW, PROCESSENTRY32W, TH32CS_SNAPPROCESS,
    };
    use windows_sys::Win32::System::Memory::{VirtualQueryEx, MEMORY_BASIC_INFORMATION};
    use windows_sys::Win32::System::Threading::{
        GetExitCodeProcess, OpenProcess, QueryFullProcessImageNameW,
    };

    /// PROCESS_QUERY_INFORMATION | PROCESS_VM_READ only.
    const READ_ONLY_ACCESS: u32 = 0x410;
    const STILL_ACTIVE: u32 = 259;

    pub struct WindowsProcess {
        pid: u32,
        handle: HANDLE,
    }

    // The handle is only used from the connection thread that owns this value.
    unsafe impl Send for WindowsProcess {}

    impl WindowsProcess {
        pub fn open(pid: u32) -> Result<Self, FavError> {
            // SAFETY: plain Win32 call; the handle is closed in Drop.
            let handle = unsafe { OpenProcess(READ_ONLY_ACCESS, 0, pid) };
            if handle.is_null() {
                let code = unsafe { GetLastError() };
                return Err(FavError(format!("PID {pid} に読み取り接続できません（エラー{code}）")));
            }
            let process = Self { pid, handle };
            let path = process.image_path()?;
            let data = std::fs::read(&path).map_err(|_| FavError("ゲームの実行ファイルを確認できません".into()))?;
            if crate::hex(&Sha256::digest(&data)) != EXE_SHA256 {
                return read_error("検証済みのゲームExeと一致しません");
            }
            let pe = data.get(60..64).map(|b| u32::from_le_bytes(b.try_into().unwrap()) as usize);
            let machine = pe.and_then(|pe| data.get(pe + 4..pe + 6)).map(|b| u16::from_le_bytes([b[0], b[1]]));
            if machine != Some(0x14c) {
                return read_error("検証済みの32bit版ゲームではありません");
            }
            Ok(process)
        }

        fn image_path(&self) -> Result<PathBuf, FavError> {
            let mut buffer = vec![0u16; 32768];
            let mut length = buffer.len() as u32;
            // SAFETY: buffer and length describe a valid writable UTF-16 buffer.
            let ok = unsafe { QueryFullProcessImageNameW(self.handle, 0, buffer.as_mut_ptr(), &mut length) };
            if ok == 0 {
                return read_error("ゲームの実行ファイルを確認できません");
            }
            Ok(PathBuf::from(std::ffi::OsString::from_wide(&buffer[..length as usize])))
        }
    }

    impl Drop for WindowsProcess {
        fn drop(&mut self) {
            // SAFETY: handle came from OpenProcess and is closed exactly once.
            unsafe { CloseHandle(self.handle) };
        }
    }

    impl ProcessMemory for WindowsProcess {
        fn pid(&self) -> u32 {
            self.pid
        }

        fn read(&self, address: u64, size: usize) -> Result<Vec<u8>, FavError> {
            if !(0x10000..0x1_0000_0000).contains(&address) || !(1..=2 * 1024 * 1024).contains(&size) {
                return read_error("読み取り範囲を確認できません");
            }
            let mut data = vec![0u8; size];
            let mut got = 0usize;
            // SAFETY: data is a writable buffer of `size` bytes; only reads the target.
            let ok = unsafe {
                ReadProcessMemory(self.handle, address as *const c_void, data.as_mut_ptr().cast(), size, &mut got)
            };
            if ok == 0 || got != size {
                return read_error("ゲームの状態を読み取れません。再接続してください");
            }
            Ok(data)
        }

        fn regions(&self) -> Vec<(u64, u64)> {
            let mut found = Vec::new();
            let mut address: u64 = 0x10000;
            while address < 0x1_0000_0000 {
                // SAFETY: zeroed MEMORY_BASIC_INFORMATION is a valid out-parameter.
                let mut info: MEMORY_BASIC_INFORMATION = unsafe { std::mem::zeroed() };
                let n = unsafe {
                    VirtualQueryEx(self.handle, address as *const c_void, &mut info,
                                   std::mem::size_of::<MEMORY_BASIC_INFORMATION>())
                };
                if n == 0 {
                    break;
                }
                let base = if info.BaseAddress.is_null() { address } else { info.BaseAddress as u64 };
                let size = info.RegionSize as u64;
                if base + size <= address {
                    break;
                }
                let protect = info.Protect;
                let readable = info.State == 0x1000 && protect & 0x101 == 0
                    && [2, 4, 8, 0x20, 0x40, 0x80].contains(&(protect & 0xff));
                if readable && (info.Type == 0x20000 || (0x400000..0x440000).contains(&base)) {
                    found.push((base, size));
                }
                address = base + size;
            }
            found
        }

        fn alive(&self) -> bool {
            let mut status = 0u32;
            // SAFETY: valid handle and out-parameter.
            unsafe { GetExitCodeProcess(self.handle, &mut status) != 0 && status == STILL_ACTIVE }
        }
    }

    /// Candidates by name; connecting still verifies the full SHA-256.
    pub fn game_processes() -> Result<Vec<(u32, String)>, FavError> {
        // SAFETY: snapshot handle is closed below; entry is sized as required.
        unsafe {
            let snapshot = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
            if snapshot == INVALID_HANDLE_VALUE {
                return read_error("プロセス一覧を取得できません");
            }
            let mut found = Vec::new();
            let mut entry: PROCESSENTRY32W = std::mem::zeroed();
            entry.dwSize = std::mem::size_of::<PROCESSENTRY32W>() as u32;
            let mut ok = Process32FirstW(snapshot, &mut entry);
            while ok != 0 {
                let length = entry.szExeFile.iter().position(|c| *c == 0).unwrap_or(entry.szExeFile.len());
                let name = String::from_utf16_lossy(&entry.szExeFile[..length]);
                if name.contains(PROCESS_NAME_PART) {
                    found.push((entry.th32ProcessID, name));
                }
                ok = Process32NextW(snapshot, &mut entry);
            }
            CloseHandle(snapshot);
            Ok(found)
        }
    }
}
