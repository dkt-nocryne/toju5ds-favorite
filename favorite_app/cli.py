"""Console frontend using exactly the same engine as the GUI."""
from __future__ import annotations
import argparse
from .core import FavoriteEngine, RACES, DataError, MIN_STAGE, MAX_STAGE

def choose_race(prompt):
    names = tuple(RACES)
    while True:
        value = input(prompt).strip()
        if value.lower() == "q":
            return None
        if value in RACES:
            return value
        try:
            index = int(value)
            if 0 <= index < len(names):
                return names[index]
        except ValueError:
            pass
        print("一覧の番号または種族名を入力してください。")

def main(argv=None):
    parser = argparse.ArgumentParser(description="闘獣王 5d's Favorite確認")
    parser.add_argument("--left", choices=tuple(RACES))
    parser.add_argument("--right", choices=tuple(RACES))
    parser.add_argument("--stage", type=int)
    args = parser.parse_args(argv)
    supplied = (args.left is not None, args.right is not None, args.stage is not None)
    if any(supplied) and not all(supplied):
        parser.error("--left、--right、--stageはまとめて指定してください。")
    try:
        engine = FavoriteEngine()
        if all(supplied):
            print(list(engine.predict(args.stage, args.left, args.right).monsters))
            return 0
        for index, name in enumerate(RACES):
            print(f"[{index}: {name}]", end="  ")
        print("\n終了する場合は q を入力してください。")
        left = choose_race("左F: ")
        if left is None:
            return 0
        right = choose_race("右F: ")
        if right is None:
            return 0
        while True:
            value = input(f"ステージ ({MIN_STAGE}～{MAX_STAGE} / qで終了): ").strip()
            if value.lower() == "q":
                break
            try:
                print(list(engine.predict(int(value), left, right).monsters))
            except ValueError as exc:
                print(f"入力エラー: {exc}")
    except (EOFError, KeyboardInterrupt):
        print()
    except (DataError, OSError, ValueError) as exc:
        print(f"エラー: {exc}")
        return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
