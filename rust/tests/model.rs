//! Screen behaviour and alerts without a window (port of the GUI/alert tests).
mod common;
use common::{captured_state, engine, names};
use toju5ds_fav::alerts::FavoriteAlert;
use toju5ds_fav::connection::Event;
use toju5ds_fav::core::GameState;
use toju5ds_fav::model::{AppModel, PREVIEW_LABEL};

fn with(state: &GameState, f: impl FnOnce(&mut GameState)) -> GameState {
    let mut s = state.clone();
    f(&mut s);
    s
}

fn live(model: &mut AppModel, state: GameState) {
    model.handle_event(Event::Snapshot(Box::new(state)));
}

fn labels(model: &AppModel) -> Vec<String> {
    model.cards.iter().map(|c| c.label.clone()).collect()
}

#[test]
fn manual_cards_preview_upcoming_and_bounds() {
    let mut m = AppModel::new(engine());
    assert_eq!(labels(&m), ["1巡目", "2巡目", "3巡目", "4巡目"]);
    assert!(!m.can_move(-1));
    m.set_right("精霊");
    assert_eq!(m.cards[0].monster.as_deref(), Some("紫精霊"));
    m.set_stage(11);
    assert_eq!(m.cards[1].monster.as_deref(), Some("赤精霊"));
    assert_eq!(m.cards[3].label, PREVIEW_LABEL);
    assert_eq!(m.cards[3].monster, m.engine.next_stage_preview(11, "スライム", "精霊").unwrap());
    assert!(m.cards.iter().all(|c| !c.current));
    assert_eq!(m.upcoming.iter().map(|p| p.stage).collect::<Vec<_>>(), (12..=19).collect::<Vec<_>>());
    m.set_stage(26);
    assert_eq!(m.upcoming.len(), 4);
    m.set_stage(30);
    assert!(m.upcoming.is_empty());
    assert_eq!((m.cards[3].label.as_str(), m.cards[3].monster.as_deref()), ("", None));
    assert!(!m.can_move(1));
    m.move_stage(1);
    assert_eq!(m.stage, 30);
    m.set_stage(99);
    assert_eq!(m.stage, 30);
}

#[test]
fn live_updates_disconnect_and_lap_marker() {
    let mut m = AppModel::new(engine());
    m.begin_auto(1);
    assert!(!m.can_move(1));
    assert!(m.cards.iter().all(|c| c.monster.is_none()));
    live(&mut m, captured_state());
    assert_eq!((m.stage, m.left, m.right), (2, "精霊", "スライム"));
    assert_eq!(m.cards[0].monster.as_deref(), Some("グリーンスライム"));
    assert_eq!(m.cards.iter().map(|c| c.current).collect::<Vec<_>>(), [true, false, false, false]);
    assert_eq!(m.cards[3].label, PREVIEW_LABEL);
    assert_eq!(m.cards[3].monster, m.engine.next_live_stage_preview(&captured_state(), 0).unwrap());
    assert_eq!(m.upcoming.first().map(|p| p.stage), Some(3));
    let first: Vec<_> = m.cards.iter().map(|c| c.monster.clone()).collect();
    live(&mut m, with(&captured_state(), |s| { s.remaining = 8; s.counter = 6; }));
    assert_eq!(m.cards.iter().map(|c| c.monster.clone()).collect::<Vec<_>>(), first);
    assert_eq!(m.cards.iter().map(|c| c.current).collect::<Vec<_>>(), [false, true, false, false]);
    // The lower list stays the standard rotation, whatever the order or counter.
    let upcoming = m.upcoming.clone();
    live(&mut m, with(&captured_state(), |s| { s.order = vec![4, 3, 2, 1]; s.counter = 14; s.current_id = 0; }));
    assert_eq!(m.upcoming, upcoming);
    m.handle_event(Event::Error("ゲームが終了しました".into()));
    assert!(m.cards.iter().all(|c| c.monster.is_none()) && m.upcoming.is_empty());
    assert_eq!(m.status_short, "接続エラー");
    m.end_auto(2);
    assert!(!m.auto_enabled && m.can_move(1));
    live(&mut m, with(&captured_state(), |s| s.stage = 7));
    assert_eq!(m.stage, 2);
}

#[test]
fn final_and_post_clear_stages_show_no_next_stage() {
    let mut m = AppModel::new(engine());
    m.begin_auto(1);
    for stage in [30, 101] {
        live(&mut m, with(&captured_state(), |s| s.stage = stage));
        assert_ne!(m.cards[3].label, PREVIEW_LABEL);
        assert!(m.upcoming.is_empty());
    }
    live(&mut m, with(&captured_state(), |s| s.stage = 29));
    assert_eq!(m.cards[3].label, PREVIEW_LABEL);
    assert_eq!(m.upcoming.iter().map(|p| p.stage).collect::<Vec<_>>(), [30]);
    m.end_auto(2);
    assert_eq!(m.stage, 29);
}

#[test]
fn spectator_target() {
    let mut m = AppModel::new(engine());
    m.begin_auto(1);
    live(&mut m, with(&captured_state(), |s| s.local_id = 4));
    assert!(m.connection_message.contains("観戦"));
    m.set_target(Some(1));
    assert!(m.connection_message.contains("プレイヤー1"));
    assert_eq!(m.left, "精霊");
}

#[test]
fn alert_once_per_real_turn_and_not_otherwise() {
    let e = engine();
    let mut alert = FavoriteAlert::default();
    let s = with(&captured_state(), |s| { s.remaining = 9; s.current_id = 0; });
    let name = e.predict_live(&s, 0).unwrap().monsters[0].clone();
    assert!(!alert.should_notify(&e, &captured_state(), Some(0), &name, true, 1));
    assert!(!alert.should_notify(&e, &s, Some(0), &name, false, 1));
    assert!(alert.should_notify(&e, &s, Some(0), &name, true, 1));
    for _ in 0..8 {
        assert!(!alert.should_notify(&e, &s, Some(0), &name, true, 1));
    }
    assert!(alert.should_notify(&e, &with(&s, |s| s.stage = 3), Some(0), &name, true, 1));
    let preview = e.next_live_stage_preview(&s, 0).unwrap().unwrap();
    let mut alert = FavoriteAlert::default();
    assert_ne!(preview, name);
    assert!(!alert.should_notify(&e, &s, Some(0), &preview, true, 1));
    assert!(!alert.should_notify(&e, &s, None, &name, true, 1));
    assert!(!alert.should_notify(&e, &with(&s, |s| s.remaining = 0), Some(0), &name, true, 1));
    assert!(!alert.should_notify(&e, &with(&s, |s| s.normal_mode = false), Some(0), &name, true, 1));
    for phase in [None, Some(0), Some(20)] {
        assert!(!alert.should_notify(&e, &with(&s, |s| s.phase = phase), Some(0), &name, true, 1));
    }
}

#[test]
fn toggle_requests_sound_once_and_species_change_turns_alert_off() {
    let mut m = AppModel::new(engine());
    m.begin_auto(1);
    let s = with(&captured_state(), |s| { s.remaining = 9; s.current_id = 0; });
    live(&mut m, s.clone());
    let name = m.engine.predict_live(&s, 0).unwrap().monsters[0].clone();
    m.select_alert(name);
    m.toggle_alert();
    assert_eq!(m.sound_requests, 1);
    for _ in 0..5 {
        live(&mut m, s.clone());
    }
    m.toggle_alert();
    m.toggle_alert();
    assert_eq!(m.sound_requests, 1);
    m.end_auto(2);
    m.set_stage(10);
    assert_eq!(m.sound_requests, 1);
    m.select_alert("黄精霊".into());
    m.alert_enabled = true;
    m.set_left("死者");
    m.set_right("死者");
    assert!(!m.alert_enabled);
    assert!(!m.alert_choices.contains(&"黄精霊".to_owned()));
}

#[test]
fn choices_are_species_union_and_live_table() {
    let e = engine();
    let csv = e.available_monsters("精霊", "スライム", None).unwrap();
    let live = e.available_monsters("精霊", "スライム", Some(&captured_state().table)).unwrap();
    let as_set = |v: &[String]| v.iter().cloned().collect::<std::collections::BTreeSet<_>>();
    assert_eq!(as_set(&csv), as_set(&live));
    assert_eq!(e.available_monsters("スライム", "スライム", None).unwrap().len(), 4);
    assert!(names(&["黄精霊"]).iter().all(|n| csv.contains(n)));
}

#[test]
fn embedded_alert_wav_is_valid_pcm() {
    let wav = toju5ds_fav::assets::ALERT_WAV;
    assert_eq!(&wav[0..4], b"RIFF");
    assert_eq!(&wav[8..12], b"WAVE");
    let channels = u16::from_le_bytes([wav[22], wav[23]]);
    let rate = u32::from_le_bytes(wav[24..28].try_into().unwrap());
    let bits = u16::from_le_bytes([wav[34], wav[35]]);
    assert_eq!((channels, rate, bits), (1, 44100, 16));
}
