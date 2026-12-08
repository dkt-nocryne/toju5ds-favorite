//! Live prediction, memory discovery and the connection worker (port of test_live.py).
mod common;
use common::{captured_state, engine, names};
use std::cell::RefCell;
use std::collections::HashMap;
use std::sync::atomic::AtomicBool;
use std::sync::mpsc::channel;
use toju5ds_fav::connection::{run, Event};
use toju5ds_fav::core::{FavError, GameState};
use toju5ds_fav::game_ids::monster_name;
use toju5ds_fav::memory::{GameReader, ProcessMemory};

fn with(state: &GameState, f: impl FnOnce(&mut GameState)) -> GameState {
    let mut s = state.clone();
    f(&mut s);
    s
}

#[test]
fn captured_stage2_state_and_reference_prediction() {
    let (e, s) = (engine(), captured_state());
    assert_eq!((s.stage, s.counter, s.remaining, s.player_count, s.player_id(None)), (2, 5, 12, 4, Some(0)));
    assert_eq!(s.race_names(0).unwrap(), ("精霊", "スライム"));
    assert_eq!(e.predict_live(&s, 0).unwrap().monsters, names(&["グリーンスライム", "青精霊", "グリーンスライム"]));
}

#[test]
fn runtime_table_takes_precedence_over_legacy_csv() {
    let e = engine();
    let s = with(&captured_state(), |s| { s.races[0] = 9; s.races[16] = 0; s.stage = 1; s.counter = 1; s.remaining = 16; });
    let live = e.predict_live(&s, 0).unwrap().monsters;
    assert_eq!(live, names(&["スライム", "サーペント", "スライム", "サーペント"]));
    assert_ne!(live, e.predict(1, "スネーク", "スライム").unwrap().monsters);
}

#[test]
fn reverse_order_uses_original_anchor_and_current_counter() {
    let e = engine();
    let s = with(&captured_state(), |s| { s.order = vec![4, 3, 2, 1]; s.current_id = 0; });
    assert_eq!(e.predict_live(&s, 0).unwrap().monsters, names(&["グリーンスライム", "青精霊", "グリーンスライム"]));
    assert_eq!(e.predict_live(&s, 3).unwrap().monsters, names(&["スケルトン", "ゾンデット", "スケルトン"]));
}

#[test]
fn mid_draw_only_remaining_cards_and_counter_wrap() {
    let e = engine();
    let s = with(&captured_state(), |s| { s.remaining = 9; s.current_id = 0; s.counter = 29; });
    let result = e.predict_live(&s, 0).unwrap().monsters;
    assert_eq!(result.len(), 3);
    assert_eq!(result[0], monster_name(s.table[29]).unwrap());
    assert_eq!(result[1], monster_name(s.table[15 * 31]).unwrap());
    let s = with(&s, |s| { s.remaining = 8; s.current_id = 3; s.counter = 0; });
    assert_eq!(e.predict_live(&s, 0).unwrap().monsters.len(), 2);
}

#[test]
fn spectator_and_unsupported_mode() {
    let e = engine();
    let s = with(&captured_state(), |s| { s.local_id = 4; s.connected[4] = 1; s.teams[4] = 2; });
    assert_eq!(s.player_id(None), None);
    assert_eq!(s.player_id(Some(1)), Some(0));
    for bad in [with(&s, |s| s.normal_mode = false), with(&s, |s| s.player_count = 3),
                with(&s, |s| s.current_id = 2), with(&s, |s| s.order = vec![1, 1, 3, 4])] {
        assert!(e.predict_live(&bad, 0).is_err());
    }
    assert!(e.predict_live(&with(&s, |s| s.remaining = 0), 0).unwrap().monsters.is_empty());
}

#[test]
fn full_stage_is_stable_through_every_lap_and_final_count() {
    let e = engine();
    for stage in [1, 2, 30] {
        let total = if stage == 1 { 16 } else { 12 };
        for order in [vec![1, 2, 3, 4], vec![4, 3, 2, 1]] {
            let at = |r: i32| order[((r - 1).rem_euclid(4)) as usize] - 1;
            for anchor in 0..4 {
                for first_counter in [0, 1, 29] {
                    let mut counter = first_counter;
                    let mut s = with(&captured_state(), |s| {
                        s.stage = stage; s.order = order.clone(); s.anchor_id = anchor;
                        s.remaining = total; s.counter = counter; s.current_id = at(total);
                    });
                    let expected = e.predict_live(&s, 0).unwrap();
                    for remaining in (0..=total).rev() {
                        let current = if remaining > 0 { at(remaining) } else { s.current_id };
                        s = with(&s, |s| { s.remaining = remaining; s.counter = counter; s.current_id = current; });
                        let (result, lap) = e.predict_live_stage(&s, 0).unwrap();
                        assert_eq!(result, expected, "{stage} {order:?} {anchor} {first_counter} {remaining}");
                        assert_eq!(lap, (remaining > 0).then_some(((total - remaining) / 4) as usize));
                        if remaining > 1 && at(remaining - 1) == anchor {
                            counter = (counter + 1) % 30;
                        }
                    }
                }
            }
        }
    }
}

#[test]
fn live_preview_uses_end_of_stage_then_battle_counter_and_is_stable() {
    let e = engine();
    for order in [vec![1, 2, 3, 4], vec![4, 3, 2, 1]] {
        // With anchor ID3 and counter 27, stage 9 ends at 29/0 depending on order;
        // either way BATTLE produces counter 0 for the next stage.
        let last = order[3] - 1;
        let mut s = with(&captured_state(), |s| { s.stage = 9; s.counter = 27; s.order = order.clone(); s.current_id = last; });
        let next_start = with(&s, |s| { s.stage = 10; s.counter = 0; s.remaining = 12; });
        let expected = e.predict_live(&next_start, 0).unwrap().monsters[0].clone();
        for remaining in (0..=12).rev() {
            let current = if remaining > 0 { order[((remaining - 1) % 4) as usize] - 1 } else { s.current_id };
            s = with(&s, |s| { s.remaining = remaining; s.current_id = current; });
            assert_eq!(e.next_live_stage_preview(&s, 0).unwrap(), Some(expected.clone()));
            if remaining > 1 && order[((remaining - 2) % 4) as usize] - 1 == s.anchor_id {
                s.counter = (s.counter + 1) % 30;
            }
        }
    }
    // The final stage and post-clear stage 101 have no next stage.
    for stage in [30, 101] {
        assert_eq!(e.next_live_stage_preview(&with(&captured_state(), |s| s.stage = stage), 0).unwrap(), None);
    }
}

/// In-memory HSP fixture: discovery and reallocated array reads (FakeProcess in Python).
struct FakeProcess {
    base: u64,
    data: RefCell<Vec<u8>>,
    header: u64,
    context: u64,
    table: u64,
    alloc: RefCell<u64>,
    live: RefCell<bool>,
}

impl FakeProcess {
    fn new() -> Self {
        let base = 0x200_0000;
        let p = Self { base, data: RefCell::new(vec![0; 0x40000]), header: base + 0x100, context: base + 0x400,
                       table: base + 0x1000, alloc: RefCell::new(base + 0x10000), live: RefCell::new(true) };
        let mut header = [0u32; 28];
        header[..8].copy_from_slice(&[u32::from_le_bytes(*b"HSP3"), 769, 361, 661655, 112, 581494, 581606, 74083]);
        header[8..20].copy_from_slice(&[655689, 100, 655789, 2, 655791, 80, 655871, 1792, 657663, 1448, 659111, 0]);
        p.put(p.header, &header.iter().flat_map(|v| v.to_le_bytes()).collect::<Vec<_>>());
        let mut ctx = [0u32; 12];
        ctx[0] = p.header as u32;
        ctx[2] = (base + 0x30000) as u32;
        ctx[3] = p.header as u32 + header[6];
        ctx[11] = p.table as u32;
        p.put(p.context, &ctx.iter().flat_map(|v| v.to_le_bytes()).collect::<Vec<_>>());
        let fixture = common::fixture();
        let mut vars: HashMap<usize, Vec<i32>> = fixture["variables"].as_object().unwrap().iter()
            .map(|(k, v)| (k.parse().unwrap(), common::ints(v))).collect();
        vars.insert(148, common::ints(&fixture["source_reference_table"]));
        vars.insert(213, vec![21]); // Source-defined acquisition phase.
        for i in 0..361 {
            let values = vars.get(&i).cloned().unwrap_or(vec![0]);
            let shape = match i { 148 => vec![31, 16], 183 => vec![16, 2], _ => vec![values.len() as i32] };
            p.variable(i, &values, &shape);
        }
        p
    }

    fn put(&self, address: u64, bytes: &[u8]) {
        let offset = (address - self.base) as usize;
        self.data.borrow_mut()[offset..offset + bytes.len()].copy_from_slice(bytes);
    }

    fn variable(&self, index: usize, values: &[i32], shape: &[i32]) {
        let ptr = *self.alloc.borrow();
        *self.alloc.borrow_mut() += values.len() as u64 * 4 + 16;
        let mut d = Vec::new();
        d.extend(4i16.to_le_bytes());
        d.extend(1i16.to_le_bytes());
        d.extend(1i32.to_le_bytes());
        for i in 0..4 {
            d.extend(shape.get(i).copied().unwrap_or(0).to_le_bytes());
        }
        d.extend((values.len() as i32 * 4).to_le_bytes());
        d.extend((ptr as u32).to_le_bytes());
        d.resize(48, 0);
        self.put(self.table + index as u64 * 48, &d);
        self.put(ptr, &values.iter().flat_map(|v| v.to_le_bytes()).collect::<Vec<_>>());
    }
}

impl ProcessMemory for FakeProcess {
    fn pid(&self) -> u32 { 13988 }
    fn read(&self, address: u64, size: usize) -> Result<Vec<u8>, FavError> {
        let data = self.data.borrow();
        let offset = address.checked_sub(self.base).map(|o| o as usize)
            .filter(|o| o + size <= data.len()).ok_or(FavError("out of fixture bounds".into()))?;
        Ok(data[offset..offset + size].to_vec())
    }
    fn regions(&self) -> Vec<(u64, u64)> { vec![(self.base, self.data.borrow().len() as u64)] }
    fn alive(&self) -> bool { *self.live.borrow() }
}

#[test]
fn discovery_with_zero_current_pc_and_reallocated_order() {
    let mut reader = GameReader::new(FakeProcess::new());
    reader.discover(&AtomicBool::new(false)).unwrap();
    assert_eq!(reader.snapshot().unwrap(), captured_state());
    reader.process.variable(228, &[4, 3, 2, 1], &[4]);
    reader.process.variable(143, &[0, 0], &[2]);
    assert_eq!(reader.snapshot().unwrap().order, vec![4, 3, 2, 1]);
    *reader.process.live.borrow_mut() = false;
    assert!(reader.snapshot().is_err());
}

#[test]
fn rejects_false_header_reference_and_corrupt_fingerprint() {
    let p = FakeProcess::new();
    p.put(p.context + 12, &0x1234_5678u32.to_le_bytes());
    assert!(GameReader::new(p).discover(&AtomicBool::new(false)).is_err());
    let p = FakeProcess::new();
    p.variable(148, &[999; 31 * 16], &[31, 16]);
    assert!(GameReader::new(p).discover(&AtomicBool::new(false)).is_err());
}

#[test]
fn cancelled_discovery() {
    assert!(GameReader::new(FakeProcess::new()).discover(&AtomicBool::new(true)).is_err());
}

struct Failing;
impl ProcessMemory for Failing {
    fn pid(&self) -> u32 { 1 }
    fn read(&self, _: u64, _: usize) -> Result<Vec<u8>, FavError> { Err(FavError("x".into())) }
    fn regions(&self) -> Vec<(u64, u64)> { Vec::new() }
    fn alive(&self) -> bool { true }
}

#[test]
fn worker_reports_failure_and_cancelled_worker_stays_silent() {
    let (sender, events) = channel();
    run(7, &AtomicBool::new(false), 13988, |_| Ok(Failing), &sender);
    let got: Vec<_> = events.try_iter().collect();
    assert_eq!(got.last().unwrap(), &(7, Event::Error("ゲームの変数領域を一意に確認できません。再接続してください".into())));

    let (sender, events) = channel();
    let opened = std::cell::Cell::new(false);
    run(7, &AtomicBool::new(true), 13988, |_| { opened.set(true); Ok(Failing) }, &sender);
    assert!(!opened.get());
    assert!(events.try_iter().next().is_none());

    let (sender, events) = channel();
    run(7, &AtomicBool::new(false), 13988, |_| Err::<Failing, _>(FavError("PID 13988 に読み取り接続できません".into())), &sender);
    assert!(matches!(events.try_iter().last(), Some((7, Event::Error(m))) if m.contains("読み取り接続できません")));
}
