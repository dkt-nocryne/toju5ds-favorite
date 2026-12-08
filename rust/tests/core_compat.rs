//! Manual prediction must match the Python engine for every stage/race combination.
//! `fixtures/python_manual.json` was generated from the 1.2 Python source (kept in the git history).
mod common;
use serde_json::Value;
use toju5ds_fav::core::{read_rows, Engine, RACES};

#[test]
fn all_manual_results_match_python() {
    let engine = common::engine();
    let golden: Value = serde_json::from_str(include_str!("fixtures/python_manual.json")).unwrap();
    let cases = golden["cases"].as_array().unwrap();
    assert_eq!(cases.len(), 30 * 16 * 16);
    let strings = |v: &Value| -> Vec<String> {
        v.as_array().unwrap().iter().map(|m| m.as_str().unwrap().to_owned()).collect()
    };
    let mut by_key = std::collections::HashMap::new();
    for case in cases {
        let stage = case[0].as_u64().unwrap() as u32;
        let (left, right) = (case[1].as_str().unwrap(), case[2].as_str().unwrap());
        let monsters = strings(&case[3]);
        assert_eq!(engine.predict(stage, left, right).unwrap().monsters, monsters, "{stage} {left} {right}");
        assert_eq!(engine.next_stage_preview(stage, left, right).unwrap(),
                   case[4].as_str().map(str::to_owned), "{stage} {left} {right}");
        by_key.insert((stage, left.to_owned(), right.to_owned()), monsters);
    }
    // Upcoming stages: the following stages' predictions, never past STAGE 30.
    for (left, _) in RACES {
        for (right, _) in RACES {
            for stage in 1..=30u32 {
                let upcoming = engine.upcoming_stages(stage, left, right).unwrap();
                let stages: Vec<u32> = upcoming.iter().map(|p| p.stage).collect();
                assert_eq!(stages, (stage + 1..=(stage + 8).min(30)).collect::<Vec<_>>());
                for p in upcoming {
                    assert_eq!(&p.monsters, &by_key[&(p.stage, left.to_owned(), right.to_owned())]);
                }
            }
            let expected = strings(&golden["choices"][format!("{left}/{right}")]);
            assert_eq!(engine.available_monsters(left, right, None).unwrap(), expected);
        }
    }
    assert!(engine.upcoming_stages(101, "精霊", "スライム").unwrap().is_empty());
}

#[test]
fn invalid_input_and_stage_limits() {
    let engine = common::engine();
    assert!(engine.predict(0, "精霊", "精霊").is_err());
    assert!(engine.predict(31, "精霊", "精霊").is_err());
    assert!(engine.predict(1, "不明", "スライム").is_err());
    assert_eq!(engine.next_stage_preview(1, "精霊", "スライム").unwrap(), None);
    assert_eq!(engine.next_stage_preview(30, "精霊", "スライム").unwrap(), None);
    assert_eq!(engine.predict(1, "精霊", "精霊").unwrap().monsters, common::names(&["紫精霊", "青精霊", "赤精霊", "黄精霊"]));
    assert_eq!(engine.predict(21, "精霊", "精霊").unwrap().monsters, common::names(&["青精霊", "赤精霊", "黄精霊"]));
}

#[test]
fn csv_reader_handles_utf8_bom_quotes_and_rejects_bad_data() {
    let rows = read_rows("\u{feff}name,x\n\"a,b\",\"say \"\"hi\"\"\"\r\n\n,skip\n".as_bytes(), "t.csv").unwrap();
    assert_eq!(rows, vec![vec!["a,b".to_owned(), "say \"hi\"".to_owned()]]);
    assert!(read_rows(b"\"open\n", "t.csv").is_err());
    let bad = Engine::from_data("name,1\nスライム,スライム\n".as_bytes(), b"", |_| true);
    assert!(bad.is_err());
    // The embedded Shift_JIS CSVs decode and every monster has an embedded image.
    let engine = common::engine();
    assert_eq!(engine.monster_names().count(), 57);
    for name in engine.monster_names() {
        assert!(toju5ds_fav::assets::image(engine.image_file(name).unwrap()).is_some(), "{name}");
    }
    assert_eq!(toju5ds_fav::assets::IMAGES.len(), 58);
}
