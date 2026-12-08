//! Screen state, independent of egui (the behaviour of gui.py, minus drawing).
//! All rotation decisions are delegated to `core::Engine`.
use crate::alerts::FavoriteAlert;
use crate::connection::Event;
use crate::core::{Engine, GameState, Prediction, MAX_STAGE, MIN_STAGE, RACES};

pub const PREVIEW_LABEL: &str = "次1巡目(仮)";

#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct CardView {
    pub label: String,
    pub monster: Option<String>,
    /// The current lap: drawn with the red frame.
    pub current: bool,
}

pub struct AppModel {
    pub engine: Engine,
    pub left: &'static str,
    pub right: &'static str,
    pub stage: u32,
    pub auto_enabled: bool,
    pub live_state: Option<GameState>,
    /// None: the local player; Some(1..=4): spectator target.
    pub target_rank: Option<i32>,
    pub connection_message: String,
    pub status_short: String,
    pub cards: [CardView; 4],
    pub upcoming: Vec<Prediction>,
    pub alert_choices: Vec<String>,
    pub alert_monster: String,
    pub alert_enabled: bool,
    alert: FavoriteAlert,
    /// Generation of the current game connection (alert de-duplication key).
    pub generation: u64,
    /// Sounds requested by the alert logic, played and reset by the frontend.
    pub sound_requests: u32,
}

impl AppModel {
    pub fn new(engine: Engine) -> Self {
        let mut model = Self {
            engine,
            left: RACES[0].0,
            right: RACES[0].0,
            stage: MIN_STAGE,
            auto_enabled: false,
            live_state: None,
            target_rank: None,
            connection_message: "未接続です".into(),
            status_short: "手動".into(),
            cards: Default::default(),
            upcoming: Vec::new(),
            alert_choices: Vec::new(),
            alert_monster: String::new(),
            alert_enabled: false,
            alert: FavoriteAlert::default(),
            generation: 0,
            sound_requests: 0,
        };
        model.refresh();
        model
    }

    pub fn set_left(&mut self, race: &'static str) {
        if !self.auto_enabled {
            self.left = race;
            self.refresh();
        }
    }

    pub fn set_right(&mut self, race: &'static str) {
        if !self.auto_enabled {
            self.right = race;
            self.refresh();
        }
    }

    pub fn set_stage(&mut self, stage: u32) {
        if !self.auto_enabled {
            self.stage = stage.clamp(MIN_STAGE, MAX_STAGE);
            self.refresh();
        }
    }

    pub fn move_stage(&mut self, delta: i32) {
        self.set_stage(self.stage.saturating_add_signed(delta));
    }

    pub fn can_move(&self, delta: i32) -> bool {
        !self.auto_enabled && if delta < 0 { self.stage > MIN_STAGE } else { self.stage < MAX_STAGE }
    }

    pub fn refresh(&mut self) {
        if self.auto_enabled {
            self.refresh_live();
            return;
        }
        let (left, right, stage) = (self.left, self.right, self.stage);
        let result = self.engine.predict(stage, left, right).expect("manual input is validated");
        let preview = self.engine.next_stage_preview(stage, left, right).expect("validated");
        self.update_alert_choices(None);
        self.render(&result.monsters, false, None, preview);
        self.upcoming = self.engine.upcoming_stages(stage, left, right).expect("validated");
    }

    fn set_message(&mut self, message: impl Into<String>, short: impl Into<String>) {
        self.connection_message = message.into();
        self.status_short = short.into();
    }

    fn clear_live(&mut self) {
        self.render(&[], true, None, None);
        self.upcoming.clear();
    }

    /// Entering automatic mode, before the connection reports anything.
    pub fn begin_auto(&mut self, generation: u64) {
        self.auto_enabled = true;
        self.generation = generation;
        self.live_state = None;
        self.clear_live();
        self.set_message("ゲームを確認しています…", "接続確認中");
    }

    pub fn end_auto(&mut self, generation: u64) {
        self.auto_enabled = false;
        self.generation = generation;
        self.live_state = None;
        self.stage = self.stage.clamp(MIN_STAGE, MAX_STAGE);
        self.set_message("手動入力に戻しました", "手動");
        self.refresh();
    }

    /// Events of the current connection (stale ones are already filtered out).
    pub fn handle_event(&mut self, event: Event) {
        if !self.auto_enabled {
            return;
        }
        match event {
            Event::Snapshot(state) => {
                self.live_state = Some(*state);
                self.refresh_live();
            }
            Event::Status(message) => {
                self.live_state = None;
                self.clear_live();
                self.set_message(message, "取得待ち");
            }
            Event::Error(message) => {
                self.live_state = None;
                self.clear_live();
                self.set_message(message, "接続エラー");
            }
        }
    }

    pub fn set_target(&mut self, rank: Option<i32>) {
        self.target_rank = rank;
        self.refresh_live();
    }

    pub fn refresh_live(&mut self) {
        if !self.auto_enabled {
            return;
        }
        let Some(state) = self.live_state.clone() else { return };
        if let Ok(stage @ 1..) = u32::try_from(state.stage) {
            self.stage = stage;
        }
        let Some(player_id) = state.player_id(self.target_rank) else {
            self.clear_live();
            self.set_message("観戦中またはゲーム開始前です。表示するプレイヤーを選択してください。", "プレイヤー待ち");
            return;
        };
        let outcome = state.race_names(player_id).and_then(|(left, right)| {
            self.left = left;
            self.right = right;
            let (result, lap) = self.engine.predict_live_stage(&state, player_id)?;
            let preview = self.engine.next_live_stage_preview(&state, player_id)?;
            Ok((result, lap, preview))
        });
        let (result, lap, preview) = match outcome {
            Ok(values) => values,
            Err(error) => {
                self.clear_live();
                self.set_message(error.0, "取得待ち");
                return;
            }
        };
        self.update_alert_choices(Some(&state.table));
        self.render(&result.monsters, true, lap, preview);
        self.upcoming = u32::try_from(state.stage).ok()
            .and_then(|stage| self.engine.upcoming_stages(stage, self.left, self.right).ok())
            .unwrap_or_default();
        self.check_alert();
        let rank = state.ranks[player_id];
        let order: String = state.order.iter().map(i32::to_string).collect();
        let lap_text = lap.map_or("取得終了".to_owned(), |lap| format!("現在{}巡目", lap + 1));
        self.set_message(
            format!("PID {} · プレイヤー{rank} · {}人\nSTAGE {} · 順番配列 {order} · カウンター {}\n全員の残り取得回数：{}回 · {lap_text}",
                    state.pid, state.player_count, state.stage, state.counter, state.remaining),
            format!("自動 P{rank} · {}人", state.player_count));
    }

    fn render(&mut self, monsters: &[String], automatic: bool, current_lap: Option<usize>, preview: Option<String>) {
        for (index, card) in self.cards.iter_mut().enumerate() {
            let is_preview = index == 3 && preview.is_some();
            *card = if is_preview {
                CardView { label: PREVIEW_LABEL.into(), monster: preview.clone(), current: false }
            } else if let Some(monster) = monsters.get(index) {
                CardView {
                    label: format!("{}巡目", index + 1),
                    monster: Some(monster.clone()),
                    current: automatic && current_lap == Some(index),
                }
            } else {
                CardView::default()
            };
        }
    }

    fn update_alert_choices(&mut self, table: Option<&[i32]>) {
        let Ok(values) = self.engine.available_monsters(self.left, self.right, table) else { return };
        if values == self.alert_choices {
            return;
        }
        if !values.contains(&self.alert_monster) {
            // The chosen monster left the candidates: switch notifications off.
            self.alert_monster = values.first().cloned().unwrap_or_default();
            self.alert_enabled = false;
        }
        self.alert_choices = values;
    }

    pub fn select_alert(&mut self, monster: String) {
        self.alert_monster = monster;
        self.check_alert();
    }

    pub fn toggle_alert(&mut self) {
        self.alert_enabled = !self.alert_enabled;
        self.check_alert();
    }

    fn check_alert(&mut self) {
        if !self.auto_enabled {
            return;
        }
        let Some(state) = &self.live_state else { return };
        if self.alert.should_notify(&self.engine, state, state.player_id(self.target_rank),
                                    &self.alert_monster, self.alert_enabled, self.generation) {
            self.sound_requests += 1;
        }
    }
}
