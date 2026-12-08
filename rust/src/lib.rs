//! 闘獣王5d's FAVツール (Rust). Shared logic lives in `core`; frontends only display it.
pub mod alerts;
pub mod assets;
pub mod connection;
pub mod core;
pub mod game_ids;
pub mod memory;
pub mod model;
pub mod passwords;
pub mod updater;

/// Lower-case hex of a digest (sha2 0.11 output has no LowerHex).
pub fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

/// "1.3.0" -> "1.3": the form used in release tags and exe names.
pub fn app_version() -> String {
    updater::version_label(&updater::parse_version(env!("CARGO_PKG_VERSION"))
        .expect("Cargo.toml のバージョン"))
}
