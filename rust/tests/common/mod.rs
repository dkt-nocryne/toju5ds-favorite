//! Shared fixtures: the user's STAGE 2 capture (numeric state) with the source table.
#![allow(dead_code)]
use serde_json::Value;
use toju5ds_fav::core::{Engine, GameState};

pub fn fixture() -> Value {
    serde_json::from_str(include_str!("../fixtures/game_stage2.json")).unwrap()
}

pub fn ints(value: &Value) -> Vec<i32> {
    value.as_array().unwrap().iter().map(|v| v.as_i64().unwrap() as i32).collect()
}

pub fn variable(index: usize) -> Vec<i32> {
    ints(&fixture()["variables"][index.to_string()])
}

pub fn captured_state() -> GameState {
    let first = |i| variable(i)[0];
    GameState {
        pid: 13988,
        stage: first(202),
        counter: first(173),
        local_id: first(207),
        player_count: first(223),
        remaining: first(222),
        current_id: first(143),
        anchor_id: first(224),
        connected: variable(39),
        teams: variable(175),
        ranks: variable(178),
        races: variable(183),
        order: variable(228),
        table: ints(&fixture()["source_reference_table"]),
        normal_mode: true,
        phase: Some(21),
    }
}

pub fn engine() -> Engine {
    Engine::new().unwrap()
}

pub fn names(values: &[&str]) -> Vec<String> {
    values.iter().map(|s| s.to_string()).collect()
}
