import unittest
import tkinter as tk
from dataclasses import replace
from favorite_app.core import FavoriteEngine
from favorite_app.gui import FavoriteWindow
from test_live import captured_state

class UpcomingTests(unittest.TestCase):
    def test_next_eight_and_cycle_boundary(self):
        e=FavoriteEngine()
        for stage in (1,9,10,22,23,29,30,101):
            result=e.upcoming_stages(stage,'精霊','スライム')
            # Never past the final STAGE 30 of the supported mode (101 is post-clear).
            self.assertEqual([p.stage for p in result],list(range(stage+1,min(stage+8,30)+1)))
            self.assertTrue(all(len(p.monsters)==3 for p in result))
            for prediction in result:
                self.assertEqual(prediction,e.predict(prediction.stage,'精霊','スライム'))
                self.assertTrue(all(m in e.images for m in prediction.monsters))
        self.assertEqual(len(e.upcoming_stages(22,'精霊','スライム')),8)
        self.assertEqual(e.upcoming_stages(30,'精霊','スライム'),())

    def test_panels_stop_at_final_stage(self):
        root=tk.Tk();root.withdraw()
        try:
            a=FavoriteWindow(root,FavoriteEngine())
            a.stage.set('26');a.refresh()
            headings=[w.cget('text') for w in a.future_labels]
            self.assertEqual(headings,[f'STAGE {n}' for n in range(27,31)]+['']*4)
            self.assertTrue(all(s.find_all() for row in a.future_slots[:4] for s in row))
            self.assertTrue(all(not s.find_all() for row in a.future_slots[4:] for s in row))
            a.stage.set('30');a.refresh()
            self.assertEqual(a.slot_labels[3].cget('text'),'')
            self.assertEqual(a.slots[3].cget('image')[0],str(a.none))
            self.assertTrue(all(not s.find_all() for row in a.future_slots for s in row))
            a.auto_enabled=True
            for stage in (30,101):
                a.live_state=replace(captured_state(),stage=stage);a.refresh_live()
                self.assertIsNone(a.engine.next_live_stage_preview(a.live_state,0))
                self.assertNotEqual(a.slot_labels[3].cget('text'),'次1巡目(仮)')
                self.assertTrue(all(not s.find_all() for row in a.future_slots for s in row))
            a.live_state=replace(captured_state(),stage=29);a.refresh_live()
            self.assertEqual(a.slot_labels[3].cget('text'),'次1巡目(仮)')
            self.assertEqual([w.cget('text') for w in a.future_labels],['STAGE 30']+['']*7)
        finally:root.destroy()

    def test_live_panel_standard_rotation_survives_order_and_counter_change(self):
        root=tk.Tk();root.withdraw()
        try:
            a=FavoriteWindow(root,FavoriteEngine());a.auto_enabled=True
            a.live_state=replace(captured_state(),stage=9);a.refresh_live()
            headings=[w.cget('text') for w in a.future_labels]
            images=[[s.itemcget(s.find_all()[0],'image') for s in row] for row in a.future_slots]
            self.assertEqual(headings,[f'STAGE {n}' for n in range(10,18)])
            a.live_state=replace(a.live_state,order=(4,3,2,1),counter=14,current_id=0)
            a.refresh_live()
            self.assertEqual(images,[[s.itemcget(s.find_all()[0],'image') for s in row] for row in a.future_slots])
            root.deiconify();root.update()
            self.assertEqual((root.winfo_width(),root.winfo_height()),(404,380))
            bottom=a.future_panel.winfo_rooty()+a.future_panel.winfo_height()
            self.assertLessEqual(bottom,a.password_button.winfo_rooty())
            for row in a.future_slots:
                for slot in row:self.assertEqual((slot.winfo_width(),slot.winfo_height()),(32,32))
            a.connection.events.put((a.connection.generation,'error','切断'))
            root.after_cancel(a.poll_id);a.poll_id=None;a.poll_connection()
            self.assertTrue(all(not s.find_all() for row in a.future_slots for s in row))
        finally:root.destroy()

if __name__=='__main__':unittest.main()
