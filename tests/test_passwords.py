import tkinter as tk
import unittest
from unittest.mock import patch
from favorite_app.core import FavoriteEngine
from favorite_app.gui import FavoriteWindow
from favorite_app.passwords import PASSWORDS


class PasswordTests(unittest.TestCase):
    def test_click_each_row_copies_only_password_and_reopens(self):
        root = tk.Tk()
        root.withdraw()
        try:
            app = FavoriteWindow(root, FavoriteEngine())
            root.deiconify()
            root.update()
            app.password_button.invoke()
            root.update()
            popup = app.password_window
            self.assertTrue(popup.winfo_exists())
            self.assertEqual(len(PASSWORDS), 12)
            self.assertLessEqual(len(PASSWORDS)*popup.ROW_HEIGHT, popup.table.winfo_height())
            self.assertLessEqual(root.winfo_reqwidth(), 404)
            self.assertLessEqual(root.winfo_reqheight(), 380)
            with patch.object(popup, "clipboard_clear") as clear, patch.object(popup, "clipboard_append") as append:
                for i, entry in enumerate(PASSWORDS):
                    popup.table.event_generate("<Button-1>", x=20, y=i*popup.ROW_HEIGHT+14)
                    root.update()
                    self.assertEqual(popup.selected, i)
                    append.assert_called_with(entry.password)
                    self.assertIn(entry.password, popup.feedback.cget("text"))
                self.assertEqual(append.call_count, 12)
                self.assertEqual(clear.call_count, 12)
                popup.move_selection(-1)
                self.assertEqual(append.call_count, 12)
                popup.copy_selected()
                append.assert_called_with(PASSWORDS[-2].password)
            app.password_button.invoke()
            self.assertIs(app.password_window, popup)
            popup.table.focus_force()
            root.update()
            popup.table.event_generate("<Escape>")
            root.update()
            self.assertFalse(popup.winfo_exists())
            app.password_button.invoke()
            root.update()
            self.assertIsNot(app.password_window, popup)
            self.assertTrue(app.password_window.winfo_exists())
        finally:
            root.destroy()

    def test_copy_error_is_reported(self):
        root = tk.Tk()
        root.withdraw()
        try:
            app = FavoriteWindow(root, FavoriteEngine())
            app.open_passwords()
            popup = app.password_window
            popup.selected = 0
            with patch.object(popup, "clipboard_clear", side_effect=tk.TclError("busy")):
                popup.copy_selected()
            self.assertIn("コピーできませんでした", popup.feedback.cget("text"))
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
