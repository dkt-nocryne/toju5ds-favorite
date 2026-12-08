//! Console frontend using exactly the same engine as the GUI (port of cli.py).
use std::io::{self, BufRead, Write};
use toju5ds_fav::core::{Engine, MAX_STAGE, MIN_STAGE, RACES};

fn choose_race(prompt: &str, lines: &mut impl Iterator<Item = String>) -> Option<&'static str> {
    loop {
        print!("{prompt}");
        io::stdout().flush().ok();
        let value = lines.next()?.trim().to_owned();
        if value.eq_ignore_ascii_case("q") {
            return None;
        }
        if let Some((name, _)) = RACES.iter().find(|(name, _)| *name == value) {
            return Some(name);
        }
        if let Some((name, _)) = value.parse::<usize>().ok().and_then(|i| RACES.get(i)) {
            return Some(name);
        }
        println!("一覧の番号または種族名を入力してください。");
    }
}

fn option(args: &[String], name: &str) -> Option<String> {
    args.iter().position(|a| a == name).and_then(|i| args.get(i + 1)).cloned()
}

fn main() {
    std::process::exit(run(std::env::args().skip(1).collect()));
}

fn run(args: Vec<String>) -> i32 {
    let engine = match Engine::new() {
        Ok(engine) => engine,
        Err(error) => {
            eprintln!("エラー: {error}");
            return 1;
        }
    };
    let (left, right, stage) = (option(&args, "--left"), option(&args, "--right"), option(&args, "--stage"));
    if left.is_some() || right.is_some() || stage.is_some() {
        let (Some(left), Some(right), Some(stage)) = (left, right, stage) else {
            eprintln!("--left、--right、--stageはまとめて指定してください。");
            return 2;
        };
        let result = stage.parse::<u32>().map_err(|_| "ステージは整数で指定してください。".to_owned())
            .and_then(|stage| engine.predict(stage, &left, &right).map_err(|e| e.0));
        return match result {
            Ok(prediction) => {
                println!("{:?}", prediction.monsters);
                0
            }
            Err(error) => {
                eprintln!("エラー: {error}");
                1
            }
        };
    }
    let names: Vec<String> = RACES.iter().enumerate().map(|(i, (n, _))| format!("[{i}: {n}]")).collect();
    println!("{}\n終了する場合は q を入力してください。", names.join("  "));
    let stdin = io::stdin();
    let mut lines = stdin.lock().lines().map_while(Result::ok);
    let Some(left) = choose_race("左F: ", &mut lines) else { return 0 };
    let Some(right) = choose_race("右F: ", &mut lines) else { return 0 };
    loop {
        print!("ステージ ({MIN_STAGE}～{MAX_STAGE} / qで終了): ");
        io::stdout().flush().ok();
        let Some(value) = lines.next() else { return 0 };
        let value = value.trim();
        if value.eq_ignore_ascii_case("q") {
            return 0;
        }
        match value.parse::<u32>().map_err(|_| "ステージは整数で指定してください。".to_owned())
            .and_then(|stage| engine.predict(stage, left, right).map_err(|e| e.0)) {
            Ok(prediction) => println!("{:?}", prediction.monsters),
            Err(error) => println!("入力エラー: {error}"),
        }
    }
}
