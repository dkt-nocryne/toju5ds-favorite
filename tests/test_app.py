import ast
import copy
import csv
import io
import os
import subprocess
import sys
import tempfile
import tkinter as tk
import unittest
from contextlib import redirect_stdout, ExitStack
from pathlib import Path
from unittest.mock import patch
from favorite_app.core import FavoriteEngine, RACES, DataError
from favorite_app.gui import FavoriteWindow
from favorite_app.cli import main as cli_main

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"

def legacy_functions(filename):
    tree = ast.parse((FIXTURES / filename).read_text("utf-8"))
    nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef)
             and node.name in {"loadfav", "extract_F", "GetFavList"}]
    scope = {"copy": copy, "csv": csv}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), filename, "exec"), scope)
    return scope

class RotationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = FavoriteEngine()

    def test_all_7936_combinations_against_both_original_frontends(self):
        # Execute the original loaders as well as their original prediction functions.
        previous = Path.cwd()
        os.chdir(self.engine.data_dir)
        try:
            originals = []
            for name in ("main_gui_v2.py", "main_cui.py"):
                legacy = legacy_functions(name)
                with ExitStack() as handles:
                    legacy["open"] = lambda *a, **kw: handles.enter_context(open(*a, **kw))
                    originals.append((legacy["GetFavList"], legacy["loadfav"]()))
        finally:
            os.chdir(previous)
        comparisons = 0
        for stage in range(1, 31):
            for left, left_key in RACES.items():
                for right, right_key in RACES.items():
                    actual = self.engine.predict(stage, left, right).monsters
                    for predict, data in originals:
                        self.assertEqual(tuple(predict(stage, left_key, right_key, data)), actual,
                                         (stage, left, right))
                    comparisons += 1
        self.assertEqual(comparisons, 7680)
        with self.assertRaises(ValueError):
            self.engine.predict(31, "精霊", "精霊")

    def test_special_stages_with_spirit_colors(self):
        # Hand-written expectations exercise the extra leading element and its removal.
        expected = {
            1: ("紫精霊", "青精霊", "赤精霊", "黄精霊"),
            2: ("紫精霊", "青精霊", "赤精霊"),
            11: ("青精霊", "赤精霊", "黄精霊"),
            21: ("青精霊", "赤精霊", "黄精霊"),
        }
        for stage, monsters in expected.items():
            self.assertEqual(self.engine.predict(stage, "精霊", "精霊").monsters, monsters)

    def test_mixed_sides_are_not_swapped(self):
        self.assertEqual(self.engine.predict(1, "スライム", "精霊").monsters,
                         ("紫精霊", "スライム", "赤精霊", "スライム"))
        self.assertEqual(self.engine.predict(11, "スライム", "精霊").monsters,
                         ("スライム", "赤精霊", "スライム"))

    def test_inputs_rejected(self):
        for value in (0, 32, -1, 1.0, True, "1"):
            with self.assertRaises(ValueError):
                self.engine.predict(value, "スライム", "スライム")
        with self.assertRaises(ValueError):
            self.engine.predict(1, "不明", "スライム")

    def test_prediction_does_not_mutate_data(self):
        before = repr(dict(self.engine.rotations))
        for stage in (11, 21, 30, 1, 11):
            self.engine.predict(stage, "スライム", "精霊")
        self.assertEqual(before, repr(dict(self.engine.rotations)))

    def test_csv_and_all_assets_unchanged_and_complete(self):
        reference = FIXTURES / "sha256.json"
        import hashlib, json
        hashes = json.loads(reference.read_text("utf-8"))
        for relative, expected in hashes.items():
            self.assertEqual(hashlib.sha256((self.engine.data_dir / relative).read_bytes()).hexdigest(),
                             expected, relative)
        self.assertEqual(len(self.engine.images), 57)
        self.assertEqual(len(list((self.engine.data_dir / "images").glob("*.png"))), 58)
        for monster in self.engine.images:
            self.assertTrue(self.engine.image_path(monster).is_file())

    def test_malformed_data_and_utf8_support(self):
        with tempfile.TemporaryDirectory() as temp:
            dst = Path(temp)
            for filename in ("favlist.csv", "imagefile.csv"):
                (dst / filename).write_text((self.engine.data_dir / filename).read_text("shift_jis"),
                                           encoding="utf-8-sig")
            self.assertEqual(FavoriteEngine(dst).predict(30, "精霊", "精霊"),
                             self.engine.predict(30, "精霊", "精霊"))
            (dst / "favlist.csv").write_text("name,1\nスライム,スライム\n", encoding="utf-8")
            with self.assertRaises(DataError):
                FavoriteEngine(dst)

    def test_cli_uses_shared_engine(self):
        output = io.StringIO()
        with patch.object(FavoriteEngine, "predict", autospec=True,
                          side_effect=FavoriteEngine.predict) as predict, redirect_stdout(output):
            self.assertEqual(cli_main(["--left", "スライム", "--right", "精霊", "--stage", "11"]), 0)
            self.assertEqual(predict.call_count, 1)
        self.assertIn("赤精霊", output.getvalue())

    def test_cli_interactive_errors_and_exit(self):
        output = io.StringIO()
        with patch("builtins.input", side_effect=["99", "死者", "15", "0", "abc", "31", "q"]), redirect_stdout(output):
            self.assertEqual(cli_main([]), 0)
        self.assertIn("入力エラー", output.getvalue())
        self.assertIn("一覧の番号", output.getvalue())

    def test_launch_from_different_directory(self):
        run = subprocess.run([sys.executable, str(ROOT / "main_cui.py"),
                              "--left", "精霊", "--right", "精霊", "--stage", "30"],
                             cwd=tempfile.gettempdir(), capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr)

class GuiTests(unittest.TestCase):
    def test_dropdown_full_race_list_and_reclick_closes(self):
        root = tk.Tk()
        root.withdraw()
        try:
            app = FavoriteWindow(root, FavoriteEngine())
            root.deiconify()
            root.update()
            for selector in (*app.race_selects, app.stage_combo):
                selector.event_generate("<ButtonPress-1>", x=12, y=12)
                root.update()
                selector.event_generate("<ButtonRelease-1>", x=12, y=12)
                root.update()
                self.assertIsNotNone(selector.popup)
                expected_rows = 8 if selector is app.stage_combo else 16
                self.assertEqual(int(selector.listbox.cget("height")), expected_rows)
                if selector is not app.stage_combo:
                    self.assertEqual(selector.listbox.size(), 16)
                    self.assertEqual(selector.listbox.yview(), (0.0, 1.0))
                    self.assertIsNotNone(selector.listbox.bbox(15))
                value = selector.variable.get()
                # Process focus events between press and release to reproduce
                # the previous close-then-reopen race.
                selector.event_generate("<ButtonPress-1>", x=12, y=12)
                root.update()
                selector.event_generate("<ButtonRelease-1>", x=12, y=12)
                root.update()
                self.assertIsNone(selector.popup)
                self.assertEqual(selector.variable.get(), value)
                selector.invoke()
                root.update()
                self.assertIsNotNone(selector.popup)
                selector.close()
                root.update()
        finally:
            root.destroy()

    def test_modern_dropdown_selection_keyboard_and_cleanup(self):
        root = tk.Tk()
        root.withdraw()
        try:
            app = FavoriteWindow(root, FavoriteEngine())
            root.update_idletasks()
            self.assertLessEqual(root.winfo_reqwidth(), 404)
            self.assertLessEqual(root.winfo_reqheight(), 380)
            self.assertEqual(app.prev.winfo_reqwidth(), 27)
            selector = app.race_selects[0]
            selector.toggle()
            root.update_idletasks()
            self.assertIsNotNone(selector.popup)
            selector.listbox.selection_clear(0, "end")
            selector.listbox.selection_set(15)
            selector.choose()
            self.assertEqual(app.left.get(), "精霊")
            self.assertIsNone(selector.popup)
            self.assertIsNone(selector._outside_binding)
            app.stage_combo.toggle()
            app.stage_combo.listbox.selection_clear(0, "end")
            self.assertEqual(app.stage_combo.listbox.size(), 30)
            app.stage_combo.listbox.selection_set(29)
            app.stage_combo.choose()
            self.assertEqual(app.current_stage, 30)
            self.assertIn("disabled", app.next.state())
            app.stage_combo.step(-1)
            self.assertEqual(app.current_stage, 29)
            app.stage_combo.toggle()
            app.stage_combo.close()
            self.assertIsNone(app.stage_combo.popup)
            selector.toggle()
            selector.destroy()
        finally:
            root.destroy()

    def test_real_tk_render_updates_and_boundaries(self):
        root = tk.Tk()
        root.withdraw()
        try:
            app = FavoriteWindow(root, FavoriteEngine())
            root.update_idletasks()
            self.assertEqual(len(app.images), 57)
            self.assertFalse(app.image_warnings)
            self.assertEqual(app.slots[3].cget("image")[0], str(app.images["スライム"]))
            self.assertIn("disabled", app.prev.state())
            app.right.set("精霊")
            app.refresh()
            self.assertEqual(app.slots[0].cget("image")[0], str(app.images["紫精霊"]))
            app.stage.set("11")
            app.refresh()
            self.assertEqual(app.slots[1].cget("image")[0], str(app.images["赤精霊"]))
            preview = app.engine.next_stage_preview(11, app.left.get(), app.right.get())
            self.assertEqual(app.slots[3].cget("image")[0], str(app.images[preview]))
            for stage in (1, 2, 3, 10, 11, 20, 21, 29, 30):
                app.stage.set(str(stage))
                app.refresh()
                root.update_idletasks()
            app.next.invoke()
            self.assertEqual(app.current_stage, 30)
            self.assertIn("disabled", app.next.state())
            app.stage.set("1")
            app.refresh()
            app.prev.invoke()
            self.assertEqual(app.current_stage, 1)
            app.next.invoke()
            self.assertEqual(app.current_stage, 2)
            for name in RACES:
                app.left.set(name)
                app.right.set(name)
                app.refresh()
        finally:
            root.destroy()

    def test_missing_image_shows_placeholder_and_warning(self):
        engine = FavoriteEngine()
        original = tk.PhotoImage
        def missing(*args, **kwargs):
            if str(kwargs.get("file", "")).endswith("sura1.png"):
                raise tk.TclError("test missing image")
            return original(*args, **kwargs)
        root = tk.Tk()
        root.withdraw()
        try:
            with patch("favorite_app.gui.tk.PhotoImage", side_effect=missing):
                app = FavoriteWindow(root, engine)
            self.assertEqual(app.slots[0].cget("image")[0], str(app.none))
            self.assertIn("スライム", app.image_warnings)
        finally:
            root.destroy()

if __name__ == "__main__":
    unittest.main()
