//! One notification per matching, observed acquisition turn (port of alerts.py).
use crate::core::{Engine, GameState};
use std::collections::{HashSet, VecDeque};

type Key = (u64, u32, usize, i32, i32, String);
const HISTORY: usize = 512;
/// var_213 during card acquisition.
pub const ACQUISITION_PHASE: i32 = 21;

#[derive(Default)]
pub struct FavoriteAlert {
    fired: HashSet<Key>,
    history: VecDeque<Key>,
}

impl FavoriteAlert {
    pub fn should_notify(&mut self, engine: &Engine, state: &GameState, player_id: Option<usize>,
                         monster: &str, enabled: bool, generation: u64) -> bool {
        let Some(player_id) = player_id else { return false };
        if !enabled || state.remaining <= 0 || state.current_id != player_id as i32
            || state.phase != Some(ACQUISITION_PHASE) {
            return false;
        }
        let Ok(prediction) = engine.predict_live(state, player_id) else { return false };
        if prediction.monsters.first().map(String::as_str) != Some(monster) {
            return false;
        }
        let key = (generation, state.pid, player_id, state.stage, state.remaining, monster.to_owned());
        if !self.fired.insert(key.clone()) {
            return false;
        }
        self.history.push_back(key);
        if self.history.len() > HISTORY && let Some(old) = self.history.pop_front() {
            self.fired.remove(&old);
        }
        true
    }
}

/// Play the embedded WAV directly (asynchronously), independent of the Windows sound scheme.
#[cfg(windows)]
pub fn play_alert_sound() -> Result<(), String> {
    use windows_sys::Win32::Media::Audio::{PlaySoundW, SND_ASYNC, SND_MEMORY, SND_NODEFAULT};
    let wav: &'static [u8] = crate::assets::ALERT_WAV;
    // SAFETY: the WAV is static, so it stays valid while the asynchronous playback reads it.
    let ok = unsafe { PlaySoundW(wav.as_ptr().cast(), std::ptr::null_mut(), SND_MEMORY | SND_ASYNC | SND_NODEFAULT) };
    if ok == 0 {
        return Err("通知音を再生できません。Windowsの出力先と音量ミキサーを確認してください。".into());
    }
    Ok(())
}

#[cfg(not(windows))]
pub fn play_alert_sound() -> Result<(), String> {
    Err("通知音はWindowsで再生できます".into())
}
