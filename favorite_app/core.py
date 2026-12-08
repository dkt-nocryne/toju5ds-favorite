"""Shared, UI-independent Favorite rotation engine."""
from __future__ import annotations

import csv
import io
import sys
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

# The supported co-op mode clears at STAGE 30 (start.hsp: var_202 == 30 & var_201 == 1).
MIN_STAGE, MAX_STAGE = 1, 30
# Explicit mappings; never depend on CSV row order.
RACES = MappingProxyType({
    "スライム": "スライム", "死者": "ゾンデット", "ワンワン": "ワンワン",
    "シルフ": "シルフ", "リザードマン": "リザードマン", "悪魔": "ガーゴイル",
    "こうもり": "バット", "コボルト": "コボルト", "海洋生物": "ゼリーフィッシュ",
    "スネーク": "サーペント", "亡霊": "ファントム", "鳥": "カラス",
    "竜": "ドラゴン", "植物": "マンドラゴラ", "ダルマン": "ダルマン", "精霊": "精霊",
})

class DataError(ValueError):
    """Missing or malformed app data."""

def resource_dir() -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))

def read_rows(path: Path):
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise DataError(f"データを読み込めません: {path.name}") from exc
    for encoding in ("utf-8-sig", "shift_jis"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise DataError(f"文字コードを確認してください: {path.name}")
    try:
        return [row for row in csv.reader(io.StringIO(text), strict=True)
                if row and row[0].strip() and row[0] != "name"]
    except csv.Error as exc:
        raise DataError(f"CSVの形式を確認してください: {path.name}") from exc

@dataclass(frozen=True)
class Prediction:
    stage: int
    monsters: tuple[str, ...]

class FavoriteEngine:
    def __init__(self, data_dir: Path | None = None):
        self.data_dir = Path(data_dir) if data_dir is not None else resource_dir()
        rotations = {}
        for row in read_rows(self.data_dir / "favlist.csv"):
            if len(row) != 32 or any(not value.strip() for value in row):
                raise DataError("favlist.csv: 各行は名前と31件のモンスター名が必要です。")
            if row[0] in rotations:
                raise DataError(f"favlist.csv: 名前が重複しています: {row[0]}")
            # First block contains four entries; the other nine contain three.
            rotations[row[0]] = (tuple(row[1:5]),) + tuple(
                tuple(row[5 + index * 3:8 + index * 3]) for index in range(9)
            )
        missing = set(RACES.values()) - rotations.keys()
        if missing:
            raise DataError("favlist.csv: 種族データがありません: " + "、".join(sorted(missing)))
        images = {}
        for row in read_rows(self.data_dir / "imagefile.csv"):
            if len(row) != 2 or not row[1].strip():
                raise DataError("imagefile.csv: 名前と画像ファイル名が必要です。")
            if row[0] in images:
                raise DataError(f"imagefile.csv: 名前が重複しています: {row[0]}")
            if Path(row[1]).name != row[1] or "/" in row[1] or "\\" in row[1]:
                raise DataError("imagefile.csv: 画像ファイル名にフォルダは指定できません。")
            images[row[0]] = row[1]
        monsters = {m for blocks in rotations.values() for block in blocks for m in block}
        missing_images = monsters - images.keys()
        if missing_images:
            raise DataError("画像の対応表にありません: " + "、".join(sorted(missing_images)))
        self.rotations = MappingProxyType(rotations)
        self.images = MappingProxyType(images)

    def predict(self, stage: int, left: str, right: str) -> Prediction:
        if type(stage) is not int or not MIN_STAGE <= stage <= MAX_STAGE:
            raise ValueError(f"ステージは{MIN_STAGE}～{MAX_STAGE}の整数で指定してください。")
        if left not in RACES or right not in RACES:
            raise ValueError("左F・右Fは一覧にある種族から選択してください。")
        return self._rotation(stage, left, right)

    def _rotation(self, stage, left, right):
        block_index = (stage - 1) % 10
        left_block = self.rotations[RACES[left]][block_index]
        right_block = self.rotations[RACES[right]][block_index]
        if stage != 1 and block_index == 0:
            left_block, right_block = left_block[1:], right_block[1:]
        starts_left = stage % 2 == 1 and stage != 1
        monsters = tuple(
            (left_block if (index % 2 == 0) == starts_left else right_block)[index]
            for index in range(len(left_block))
        )
        return Prediction(stage, monsters)

    def next_stage_preview(self, stage, left, right):
        self.predict(stage, left, right)
        if not 2 <= stage < MAX_STAGE:
            return None
        return self._rotation(stage+1, left, right).monsters[0]

    def upcoming_stages(self, stage, left, right):
        """Up to eight following stages in the standard rotation, without order corrections.

        Stops at MAX_STAGE; nothing follows the final stage or post-clear stages.
        """
        if type(stage) is not int or stage < 1 or left not in RACES or right not in RACES:
            raise ValueError("ステージと種族を確認してください")
        return tuple(self._rotation(future,left,right)
                     for future in range(stage+1,min(stage+8,MAX_STAGE)+1))

    def available_monsters(self, left, right, table=None):
        from .game_ids import MONSTER_NAMES, RACE_NAMES
        if table is not None:
            if len(table) != 31*16:raise ValueError("Favoriteテーブルを確認できません")
            names = [MONSTER_NAMES[table[31*RACE_NAMES.index(race)+i]]
                     for race in (left,right) for i in range(31)]
        else:
            names = [m for race in (left,right) for block in self.rotations[RACES[race]] for m in block]
        return tuple(dict.fromkeys(names))

    def image_path(self, monster: str) -> Path:
        return self.data_dir / "images" / self.images[monster]

    def predict_live(self, state, player_id: int) -> Prediction:
        """Remaining normal card draws, using the observed counter and NEXT rule.

        This is shared domain logic, not a GUI approximation based on stage parity.
        Only the normal four-player mode has been corroborated on the user's game.
        Future BATTLE orders and shop purchases are deliberately not projected.
        """
        from .game_ids import MONSTER_NAMES
        if not state.normal_mode or state.player_count != 4:
            raise ValueError("自動予測は通常の4人プレイに対応しています")
        if not 1 <= state.stage or not 0 <= state.counter < 30:
            raise ValueError("ゲーム開始を待っています")
        active = {state.ranks[i]: i for i in range(16)
                  if state.connected[i] and state.teams[i] <= 1 and state.ranks[i] > 0}
        if (len(active) != 4 or set(active) != {1,2,3,4} or
                len(state.order) != 4 or tuple(state.order) not in ((1,2,3,4),(4,3,2,1)) or
                state.anchor_id not in active.values() or player_id not in active.values()):
            raise ValueError("プレイヤー情報の更新を待っています")
        if state.remaining == 0:
            return Prediction(state.stage, ())
        if not 0 < state.remaining <= (16 if state.stage == 1 else 12):
            raise ValueError("カード取得情報の更新を待っています")
        if active[state.order[(state.remaining-1) % 4]] != state.current_id:
            raise ValueError("手番情報の更新を待っています")
        left, right = state.races[player_id], state.races[player_id+16]
        if not (0 <= left < 16 and 0 <= right < 16) or len(state.table) != 31*16:
            raise ValueError("種族情報を確認できません")
        counter = state.counter
        monsters = []
        for remaining in range(state.remaining, 0, -1):
            turn = active[state.order[(remaining-1) % 4]]
            if turn == player_id:
                race = left if counter % 2 == 0 else right
                monster_id = state.table[31*race + counter % 30]
                name = MONSTER_NAMES.get(monster_id)
                if name not in self.images:
                    raise ValueError("対応するカード画像を確認できません")
                monsters.append(name)
            if remaining > 1:
                next_turn = active[state.order[(remaining-2) % 4]]
                if next_turn == state.anchor_id:
                    counter = (counter+1) % 30
        return Prediction(state.stage, tuple(monsters))

    def predict_live_stage(self, state, player_id: int):
        """Restore the start of this stage using only the reversible NEXT updates.

        Keep every lap visible even when attaching midway through acquisition.
        Returns (full-stage prediction, zero-based current lap or None).
        """
        from dataclasses import replace
        # Validate live mode, order, mapping and bounds before reversing updates.
        self.predict_live(state, player_id)
        total = 16 if state.stage == 1 else 12
        elapsed = total - state.remaining
        active = {state.ranks[i]: i for i in range(16)
                  if state.connected[i] and state.teams[i] <= 1 and state.ranks[i] > 0}
        crossed = sum(active[state.order[(remaining-1) % 4]] == state.anchor_id
                      for remaining in range(total-1, max(state.remaining, 1)-1, -1))
        # The final draw sends COUNT, not NEXT: no extra crossing at remaining=0.
        start = replace(state, counter=(state.counter-crossed) % 30, remaining=total,
                        current_id=active[state.order[(total-1) % 4]])
        result = self.predict_live(start, player_id)
        lap = elapsed // 4 if state.remaining else None
        return result, lap

    def next_live_stage_preview(self, state, player_id):
        """Tentative first draw next stage, assuming this stage's order continues."""
        from dataclasses import replace
        self.predict_live(state, player_id)
        if not 2 <= state.stage < MAX_STAGE:return None
        active = {state.ranks[i]:i for i in range(16)
                  if state.connected[i] and state.teams[i] <= 1 and state.ranks[i] > 0}
        crossings = sum(active[state.order[(r-1)%4]] == state.anchor_id
                        for r in range(state.remaining-1,0,-1))
        last_id = active[state.order[0]]
        counter = (state.counter+crossings+(last_id != state.anchor_id)) % 30
        next_state = replace(state, stage=state.stage+1, remaining=12, counter=counter,
                             current_id=active[state.order[11%4]])
        return self.predict_live(next_state, player_id).monsters[0]
