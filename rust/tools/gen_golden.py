"""Write the Python engine's manual results as the Rust compatibility fixture.

Run from the repository root: python rust/tools/gen_golden.py
"""
import json
import sys
from pathlib import Path
root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))
from favorite_app.core import FavoriteEngine, RACES, MAX_STAGE

engine = FavoriteEngine()
cases = []
for stage in range(1, MAX_STAGE + 1):
    for left in RACES:
        for right in RACES:
            # [stage, left, right, monsters, next-stage preview]; upcoming stages are
            # predictions of later stages, so the Rust test derives them from these rows.
            cases.append([stage, left, right, list(engine.predict(stage, left, right).monsters),
                          engine.next_stage_preview(stage, left, right)])
choices = {f"{l}/{r}": list(engine.available_monsters(l, r)) for l in RACES for r in RACES}
out = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "python_manual.json"
out.write_text(json.dumps({"cases": cases, "choices": choices}, ensure_ascii=False), encoding="utf-8")
print(len(cases), "cases ->", out)
