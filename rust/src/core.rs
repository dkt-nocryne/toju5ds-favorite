//! Shared, UI-independent Favorite rotation engine (port of favorite_app/core.py).
use crate::assets;
use crate::game_ids::{monster_name, RACE_NAMES};
use std::collections::{BTreeMap, HashMap};
use std::fmt;

pub const MIN_STAGE: u32 = 1;
/// The supported co-op mode clears at STAGE 30 (start.hsp: var_202 == 30 & var_201 == 1),
/// confirmed in game by the user.
pub const MAX_STAGE: u32 = 30;
const LAPS_FIRST: i32 = 16;
const LAPS_OTHER: i32 = 12;

/// Display race name -> favlist.csv row name. Explicit; never depends on CSV row order.
pub const RACES: [(&str, &str); 16] = [
    ("スライム", "スライム"), ("死者", "ゾンデット"), ("ワンワン", "ワンワン"),
    ("シルフ", "シルフ"), ("リザードマン", "リザードマン"), ("悪魔", "ガーゴイル"),
    ("こうもり", "バット"), ("コボルト", "コボルト"), ("海洋生物", "ゼリーフィッシュ"),
    ("スネーク", "サーペント"), ("亡霊", "ファントム"), ("鳥", "カラス"),
    ("竜", "ドラゴン"), ("植物", "マンドラゴラ"), ("ダルマン", "ダルマン"), ("精霊", "精霊"),
];

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FavError(pub String);

impl fmt::Display for FavError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.0)
    }
}

impl std::error::Error for FavError {}

fn err<T>(message: impl Into<String>) -> Result<T, FavError> {
    Err(FavError(message.into()))
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Prediction {
    pub stage: u32,
    pub monsters: Vec<String>,
}

pub fn race_index(name: &str) -> Option<usize> {
    RACES.iter().position(|(display, _)| *display == name)
}

/// Decode UTF-8 (with or without BOM) or Shift_JIS, like the Python reader.
fn decode(raw: &[u8], file: &str) -> Result<String, FavError> {
    let raw = raw.strip_prefix(b"\xEF\xBB\xBF").unwrap_or(raw);
    if let Ok(text) = std::str::from_utf8(raw) {
        return Ok(text.to_owned());
    }
    encoding_rs::SHIFT_JIS
        .decode_without_bom_handling_and_without_replacement(raw)
        .map(|text| text.into_owned())
        .ok_or_else(|| FavError(format!("文字コードを確認してください: {file}")))
}

/// Minimal RFC 4180 reader (quoted fields, doubled quotes). Skips blank and "name" rows.
pub fn read_rows(raw: &[u8], file: &str) -> Result<Vec<Vec<String>>, FavError> {
    let text = decode(raw, file)?;
    let mut rows = Vec::new();
    let (mut row, mut field) = (Vec::new(), String::new());
    let mut chars = text.chars().peekable();
    let mut quoted = false;
    let finish_row = |row: &mut Vec<String>, field: &mut String, rows: &mut Vec<Vec<String>>| {
        row.push(std::mem::take(field));
        let done = std::mem::take(row);
        if done.first().is_some_and(|first| !first.trim().is_empty() && first != "name") {
            rows.push(done);
        }
    };
    while let Some(c) = chars.next() {
        match (quoted, c) {
            (true, '"') if chars.peek() == Some(&'"') => {
                chars.next();
                field.push('"');
            }
            (true, '"') => quoted = false,
            (true, c) => field.push(c),
            (false, '"') if field.is_empty() => quoted = true,
            (false, '"') => return err(format!("CSVの形式を確認してください: {file}")),
            (false, ',') => row.push(std::mem::take(&mut field)),
            (false, '\r') => {}
            (false, '\n') => finish_row(&mut row, &mut field, &mut rows),
            (false, c) => field.push(c),
        }
    }
    if quoted {
        return err(format!("CSVの形式を確認してください: {file}"));
    }
    if !field.is_empty() || !row.is_empty() {
        finish_row(&mut row, &mut field, &mut rows);
    }
    Ok(rows)
}

/// Observed game state (port of game_memory.GameState).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct GameState {
    pub pid: u32,
    pub stage: i32,
    pub counter: i32,
    pub local_id: i32,
    pub player_count: i32,
    pub remaining: i32,
    pub current_id: i32,
    pub anchor_id: i32,
    pub connected: Vec<i32>,
    pub teams: Vec<i32>,
    pub ranks: Vec<i32>,
    /// First 16 left, then 16 right (HSP first index contiguous).
    pub races: Vec<i32>,
    pub order: Vec<i32>,
    /// 31 entries per race; actual runtime data.
    pub table: Vec<i32>,
    pub normal_mode: bool,
    /// var_213: 21 acquisition, 20 battle/transition.
    pub phase: Option<i32>,
}

impl GameState {
    fn is_player(&self, i: usize) -> bool {
        self.connected[i] != 0 && self.teams[i] <= 1 && self.ranks[i] > 0
    }

    /// The local player (rank None) or the player with `rank` (spectator target).
    pub fn player_id(&self, rank: Option<i32>) -> Option<usize> {
        match rank {
            None => usize::try_from(self.local_id).ok().filter(|&i| i < 16 && self.is_player(i)),
            Some(rank) => (0..16).find(|&i| self.is_player(i) && self.ranks[i] == rank),
        }
    }

    pub fn race_names(&self, player_id: usize) -> Result<(&'static str, &'static str), FavError> {
        let (left, right) = (self.races[player_id], self.races[player_id + 16]);
        if !(0..16).contains(&left) || !(0..16).contains(&right) {
            return err("種族情報を確認できません");
        }
        Ok((RACE_NAMES[left as usize], RACE_NAMES[right as usize]))
    }

    /// rank (1..=4) -> connection ID. Later IDs win on duplicate ranks, as in Python.
    fn active(&self) -> BTreeMap<i32, i32> {
        (0..16).filter(|&i| self.is_player(i)).map(|i| (self.ranks[i], i as i32)).collect()
    }
}

/// Connection ID whose turn it is at `remaining` (order holds ranks).
fn turn(active: &BTreeMap<i32, i32>, order: &[i32], remaining: i32) -> i32 {
    active[&order[((remaining - 1).rem_euclid(4)) as usize]]
}

pub struct Engine {
    rotations: HashMap<String, Vec<Vec<String>>>,
    images: HashMap<String, String>,
}

impl Engine {
    /// Load the embedded CSVs.
    pub fn new() -> Result<Self, FavError> {
        Self::from_data(assets::FAVLIST_CSV, assets::IMAGEFILE_CSV, |file| assets::image(file).is_some())
    }

    pub fn from_data(favlist: &[u8], imagefile: &[u8], image_exists: impl Fn(&str) -> bool)
        -> Result<Self, FavError> {
        let mut rotations = HashMap::new();
        for row in read_rows(favlist, "favlist.csv")? {
            if row.len() != 32 || row.iter().any(|v| v.trim().is_empty()) {
                return err("favlist.csv: 各行は名前と31件のモンスター名が必要です。");
            }
            // First block contains four entries; the other nine contain three.
            let mut blocks = vec![row[1..5].to_vec()];
            blocks.extend((0..9).map(|i| row[5 + i * 3..8 + i * 3].to_vec()));
            if rotations.insert(row[0].clone(), blocks).is_some() {
                return err(format!("favlist.csv: 名前が重複しています: {}", row[0]));
            }
        }
        let mut missing: Vec<&str> = RACES.iter().map(|(_, csv)| *csv)
            .filter(|csv| !rotations.contains_key(*csv)).collect();
        if !missing.is_empty() {
            missing.sort();
            return err(format!("favlist.csv: 種族データがありません: {}", missing.join("、")));
        }
        let mut images = HashMap::new();
        for row in read_rows(imagefile, "imagefile.csv")? {
            if row.len() != 2 || row[1].trim().is_empty() {
                return err("imagefile.csv: 名前と画像ファイル名が必要です。");
            }
            if row[1].contains('/') || row[1].contains('\\') {
                return err("imagefile.csv: 画像ファイル名にフォルダは指定できません。");
            }
            if !image_exists(&row[1]) {
                return err(format!("画像ファイルがありません: {}", row[1]));
            }
            if images.insert(row[0].clone(), row[1].clone()).is_some() {
                return err(format!("imagefile.csv: 名前が重複しています: {}", row[0]));
            }
        }
        let mut missing: Vec<&String> = rotations.values().flatten().flatten()
            .filter(|m| !images.contains_key(*m)).collect();
        if !missing.is_empty() {
            missing.sort();
            missing.dedup();
            let names: Vec<&str> = missing.iter().map(|s| s.as_str()).collect();
            return err(format!("画像の対応表にありません: {}", names.join("、")));
        }
        Ok(Self { rotations, images })
    }

    /// Monster name -> embedded image file name.
    pub fn image_file(&self, monster: &str) -> Option<&str> {
        self.images.get(monster).map(String::as_str)
    }

    pub fn monster_names(&self) -> impl Iterator<Item = &str> {
        self.images.keys().map(String::as_str)
    }

    fn rows(&self, race: &str) -> &[Vec<String>] {
        let csv = RACES.iter().find(|(display, _)| *display == race).map(|(_, csv)| *csv)
            .expect("validated race");
        &self.rotations[csv]
    }

    fn check_races(left: &str, right: &str) -> Result<(), FavError> {
        if race_index(left).is_none() || race_index(right).is_none() {
            return err("左F・右Fは一覧にある種族から選択してください。");
        }
        Ok(())
    }

    pub fn predict(&self, stage: u32, left: &str, right: &str) -> Result<Prediction, FavError> {
        if !(MIN_STAGE..=MAX_STAGE).contains(&stage) {
            return err(format!("ステージは{MIN_STAGE}～{MAX_STAGE}の整数で指定してください。"));
        }
        Self::check_races(left, right)?;
        Ok(self.rotation(stage, left, right))
    }

    fn rotation(&self, stage: u32, left: &str, right: &str) -> Prediction {
        let block = ((stage - 1) % 10) as usize;
        let mut left_block = self.rows(left)[block].as_slice();
        let mut right_block = self.rows(right)[block].as_slice();
        if stage != 1 && block == 0 {
            left_block = &left_block[1..];
            right_block = &right_block[1..];
        }
        let starts_left = stage % 2 == 1 && stage != 1;
        let monsters = (0..left_block.len())
            .map(|i| if (i % 2 == 0) == starts_left { &left_block[i] } else { &right_block[i] }.clone())
            .collect();
        Prediction { stage, monsters }
    }

    /// Tentative first draw of the next stage; none at STAGE 1 or the final stage.
    pub fn next_stage_preview(&self, stage: u32, left: &str, right: &str)
        -> Result<Option<String>, FavError> {
        self.predict(stage, left, right)?;
        if !(2..MAX_STAGE).contains(&stage) {
            return Ok(None);
        }
        Ok(Some(self.rotation(stage + 1, left, right).monsters[0].clone()))
    }

    /// Up to eight following stages in the standard rotation, without order corrections.
    /// Stops at MAX_STAGE; nothing follows the final stage or post-clear stages.
    pub fn upcoming_stages(&self, stage: u32, left: &str, right: &str) -> Result<Vec<Prediction>, FavError> {
        if stage < 1 {
            return err("ステージと種族を確認してください");
        }
        Self::check_races(left, right)?;
        let last = (stage + 8).min(MAX_STAGE);
        Ok((stage + 1..=last).map(|s| self.rotation(s, left, right)).collect())
    }

    /// Monsters the two races can produce, without duplicates, in table order.
    pub fn available_monsters(&self, left: &str, right: &str, table: Option<&[i32]>)
        -> Result<Vec<String>, FavError> {
        Self::check_races(left, right)?;
        let mut names: Vec<String> = Vec::new();
        for race in [left, right] {
            match table {
                Some(table) => {
                    if table.len() != 31 * 16 {
                        return err("Favoriteテーブルを確認できません");
                    }
                    let index = RACE_NAMES.iter().position(|r| *r == race).expect("validated race");
                    for id in &table[31 * index..31 * index + 31] {
                        let name = monster_name(*id).ok_or_else(|| FavError("Favoriteテーブルを確認できません".into()))?;
                        names.push(name.to_owned());
                    }
                }
                None => names.extend(self.rows(race).iter().flatten().cloned()),
            }
        }
        let mut seen = std::collections::HashSet::new();
        names.retain(|n| seen.insert(n.clone()));
        Ok(names)
    }

    /// Remaining normal card draws, using the observed counter and the NEXT rule.
    /// Only the normal four-player mode has been corroborated on the user's game.
    /// Future BATTLE orders and shop purchases are deliberately not projected.
    pub fn predict_live(&self, state: &GameState, player_id: usize) -> Result<Prediction, FavError> {
        if !state.normal_mode || state.player_count != 4 {
            return err("自動予測は通常の4人プレイに対応しています");
        }
        if state.stage < 1 || !(0..30).contains(&state.counter) {
            return err("ゲーム開始を待っています");
        }
        let active = state.active();
        let ids: Vec<i32> = active.values().copied().collect();
        let order_ok = state.order == [1, 2, 3, 4] || state.order == [4, 3, 2, 1];
        if active.len() != 4 || active.keys().copied().ne(1..=4) || !order_ok
            || !ids.contains(&state.anchor_id) || !ids.contains(&(player_id as i32)) {
            return err("プレイヤー情報の更新を待っています");
        }
        let stage = state.stage as u32;
        if state.remaining == 0 {
            return Ok(Prediction { stage, monsters: Vec::new() });
        }
        let total = if state.stage == 1 { LAPS_FIRST } else { LAPS_OTHER };
        if !(1..=total).contains(&state.remaining) {
            return err("カード取得情報の更新を待っています");
        }
        if turn(&active, &state.order, state.remaining) != state.current_id {
            return err("手番情報の更新を待っています");
        }
        let (left, right) = (state.races[player_id], state.races[player_id + 16]);
        if !(0..16).contains(&left) || !(0..16).contains(&right) || state.table.len() != 31 * 16 {
            return err("種族情報を確認できません");
        }
        let mut counter = state.counter;
        let mut monsters = Vec::new();
        for remaining in (1..=state.remaining).rev() {
            if turn(&active, &state.order, remaining) == player_id as i32 {
                let race = if counter % 2 == 0 { left } else { right };
                let id = state.table[(31 * race + counter % 30) as usize];
                match monster_name(id).filter(|name| self.images.contains_key(*name)) {
                    Some(name) => monsters.push(name.to_owned()),
                    None => return err("対応するカード画像を確認できません"),
                }
            }
            if remaining > 1 && turn(&active, &state.order, remaining - 1) == state.anchor_id {
                counter = (counter + 1) % 30;
            }
        }
        Ok(Prediction { stage, monsters })
    }

    /// Restore the start of this stage using only the reversible NEXT updates, so every lap
    /// stays visible when attaching midway. Returns (full stage, zero-based current lap).
    pub fn predict_live_stage(&self, state: &GameState, player_id: usize)
        -> Result<(Prediction, Option<usize>), FavError> {
        self.predict_live(state, player_id)?;
        let active = state.active();
        let total = if state.stage == 1 { LAPS_FIRST } else { LAPS_OTHER };
        let elapsed = total - state.remaining;
        // The final draw sends COUNT, not NEXT: no extra crossing at remaining=0.
        let crossed = (state.remaining.max(1)..total)
            .filter(|&r| turn(&active, &state.order, r) == state.anchor_id).count() as i32;
        let start = GameState {
            counter: (state.counter - crossed).rem_euclid(30),
            remaining: total,
            current_id: turn(&active, &state.order, total),
            ..state.clone()
        };
        let result = self.predict_live(&start, player_id)?;
        let lap = (state.remaining > 0).then_some((elapsed / 4) as usize);
        Ok((result, lap))
    }

    /// Tentative first draw next stage, assuming this stage's order continues.
    pub fn next_live_stage_preview(&self, state: &GameState, player_id: usize)
        -> Result<Option<String>, FavError> {
        self.predict_live(state, player_id)?;
        if !(2..MAX_STAGE as i32).contains(&state.stage) {
            return Ok(None);
        }
        let active = state.active();
        let crossings = (1..state.remaining)
            .filter(|&r| turn(&active, &state.order, r) == state.anchor_id).count() as i32;
        let last_id = turn(&active, &state.order, 1);
        let counter = (state.counter + crossings + i32::from(last_id != state.anchor_id)) % 30;
        let next = GameState {
            stage: state.stage + 1,
            remaining: LAPS_OTHER,
            counter,
            current_id: turn(&active, &state.order, LAPS_OTHER),
            ..state.clone()
        };
        Ok(self.predict_live(&next, player_id)?.monsters.into_iter().next())
    }
}
