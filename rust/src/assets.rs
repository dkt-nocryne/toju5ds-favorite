//! Assets embedded at build time from `../favorite_app` (see build.rs).
include!(concat!(env!("OUT_DIR"), "/assets.rs"));

pub fn image(file: &str) -> Option<&'static [u8]> {
    IMAGES.iter().find(|(name, _)| *name == file).map(|(_, bytes)| *bytes)
}
