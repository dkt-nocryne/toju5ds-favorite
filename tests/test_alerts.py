import unittest
from dataclasses import replace
from unittest.mock import Mock
import tkinter as tk
import wave
from pathlib import Path
from unittest.mock import patch
from favorite_app.core import FavoriteEngine
from favorite_app.alerts import FavoriteAlert, play_alert_sound
from favorite_app.gui import FavoriteWindow
from test_live import captured_state

class PreviewTests(unittest.TestCase):
    def setUp(self):self.engine=FavoriteEngine()

    def test_manual_next_stage_and_first_stage_exception(self):
        self.assertIsNone(self.engine.next_stage_preview(1,'精霊','スライム'))
        for stage in range(2,30):
            self.assertEqual(self.engine.next_stage_preview(stage,'精霊','スライム'),
                             self.engine.predict(stage+1,'精霊','スライム').monsters[0])
        # STAGE 30 is the final stage of the supported mode: nothing follows it.
        self.assertIsNone(self.engine.next_stage_preview(30,'精霊','スライム'))

    def test_live_preview_uses_end_of_stage_then_battle_counter_and_is_stable(self):
        for order in ((1,2,3,4),(4,3,2,1)):
            # With anchor ID3 and current counter27, stage9 ends at29/0 depending
            # on order. Either way BATTLE produces the next counter0 here.
            s=replace(captured_state(),stage=9,counter=27,order=order,current_id=order[-1]-1)
            next_start=replace(s,stage=10,counter=0,remaining=12,current_id=order[-1]-1)
            expected=self.engine.predict_live(next_start,0).monsters[0]
            for remaining in range(12,-1,-1):
                s=replace(s,remaining=remaining,
                          current_id=order[(remaining-1)%4]-1 if remaining else s.current_id)
                self.assertEqual(self.engine.next_live_stage_preview(s,0),expected)
                if remaining>1 and order[(remaining-2)%4]-1==s.anchor_id:
                    s=replace(s,counter=(s.counter+1)%30)

    def test_choices_are_full_species_union_and_live_table(self):
        e=self.engine
        expected=set(m for race in ('精霊','スライム') for block in e.rotations[race] for m in block)
        self.assertEqual(set(e.available_monsters('精霊','スライム')),expected)
        self.assertEqual(len(e.available_monsters('スライム','スライム')),4)
        self.assertEqual(set(e.available_monsters('精霊','スライム',captured_state().table)),expected)

class AlertTests(unittest.TestCase):
    def setUp(self):
        self.e=FavoriteEngine();self.alert=FavoriteAlert(self.e)
        self.s=replace(captured_state(),remaining=9,current_id=0)

    def test_once_per_real_turn_and_not_other_players_or_disabled(self):
        name=self.e.predict_live(self.s,0).monsters[0]
        self.assertFalse(self.alert.should_notify(captured_state(),0,name,True,1))
        self.assertFalse(self.alert.should_notify(self.s,0,name,False,1))
        self.assertTrue(self.alert.should_notify(self.s,0,name,True,1))
        for _ in range(8):self.assertFalse(self.alert.should_notify(self.s,0,name,True,1))
        # OFF/ON and a refreshed UI must not repeat the notification for that turn.
        self.assertFalse(self.alert.should_notify(self.s,0,name,False,1))
        self.assertFalse(self.alert.should_notify(self.s,0,name,True,1))
        later=replace(self.s,stage=3)
        self.assertTrue(self.alert.should_notify(later,0,name,True,1))

    def test_preview_wrong_target_and_end_of_acquisition_do_not_alert(self):
        preview=self.e.next_live_stage_preview(self.s,0)
        actual=self.e.predict_live(self.s,0).monsters[0]
        self.assertNotEqual(preview,actual)
        self.assertFalse(self.alert.should_notify(self.s,0,preview,True,1))
        self.assertFalse(self.alert.should_notify(self.s,None,actual,True,1))
        self.assertFalse(self.alert.should_notify(replace(self.s,remaining=0),0,actual,True,1))
        self.assertFalse(self.alert.should_notify(replace(self.s,normal_mode=False),0,actual,True,1))
        for phase in (None,0,20):
            self.assertFalse(self.alert.should_notify(replace(self.s,phase=phase),0,actual,True,1))

class SoundTests(unittest.TestCase):
    def test_dedicated_wav_is_valid_and_played_without_notification_alias(self):
        from favorite_app.core import resource_dir
        import winsound
        path=resource_dir()/'alert.wav'
        with wave.open(str(path),'rb') as wav:
            self.assertEqual((wav.getnchannels(),wav.getsampwidth(),wav.getframerate()),(1,2,44100))
            self.assertGreater(wav.getnframes(),44100)
        with patch('winsound.PlaySound') as play:
            play_alert_sound()
            play.assert_called_once_with(str(path),winsound.SND_FILENAME|winsound.SND_ASYNC|winsound.SND_NODEFAULT)

    def test_playback_failure_is_not_silently_swallowed(self):
        with patch('winsound.PlaySound',side_effect=RuntimeError('device unavailable')):
            with self.assertRaisesRegex(RuntimeError,'再生できません'):
                play_alert_sound()

class AlertGuiTests(unittest.TestCase):
    def setUp(self):
        self.root=tk.Tk();self.root.withdraw();self.a=FavoriteWindow(self.root,FavoriteEngine())
        self.a.play_sound=Mock()
    def tearDown(self):self.root.destroy()

    def test_playback_failure_is_reported_to_user(self):
        with patch('favorite_app.gui.play_alert_sound',side_effect=RuntimeError('再生エラー')), \
             patch('favorite_app.gui.messagebox.showerror') as report:
            self.a.play_notification_sound()
            report.assert_called_once_with('通知音を再生できません','再生エラー',parent=self.root)

    def test_preview_label_marker_and_controls_fit(self):
        a=self.a;a.stage.set('9');a.refresh()
        self.assertEqual(a.slot_labels[3].cget('text'),'次1巡目(仮)')
        a.auto_enabled=True;a.live_state=captured_state();a.refresh_live()
        self.assertEqual(a.slot_labels[3].cget('text'),'次1巡目(仮)')
        self.assertFalse(a.slots[3].current)
        self.root.deiconify();self.root.update()
        self.assertEqual((self.root.winfo_width(),self.root.winfo_height()),(404,380))
        for widget in (*a.race_selects,a.stage_combo,a.prev,a.next,a.alert_selector,a.alert_button,a.alert_test_button):
            self.assertLessEqual(widget.winfo_x()+widget.winfo_width(),400)
        self.assertLessEqual(a.next.winfo_x()+a.next.winfo_width(),a.alert_selector.winfo_x())
        self.assertFalse(a.stage_combo.large)

    def test_toggle_and_poll_notification_and_species_change(self):
        a=self.a;a.auto_enabled=True;a.live_state=replace(captured_state(),remaining=9,current_id=0)
        a.refresh_live()
        name=a.engine.predict_live(a.live_state,0).monsters[0]
        a.alert_monster.set(name);a.toggle_alert()
        a.play_sound.assert_called_once()
        for _ in range(5):a.refresh_live()
        a.play_sound.assert_called_once()
        a.disconnect_game();a.play_sound.reset_mock()
        a.stage.set('10');a.refresh();a.play_sound.assert_not_called()
        a.alert_monster.set('黄精霊');a.alert_enabled=True
        a.left.set('死者');a.right.set('死者');a.refresh()
        self.assertFalse(a.alert_enabled)
        self.assertFalse(a.alert_button.value)
        self.assertNotIn('黄精霊',a.alert_selector.values)

    def test_switch_thumb_color_keyboard_and_disabled_state(self):
        a=self.a;switch=a.alert_button
        self.root.update_idletasks()
        off_position=switch.coords('thumb')
        off_color=switch.itemcget(switch.find_withtag('track')[0],'fill')
        self.assertFalse(switch.value)
        switch.invoke()
        self.assertTrue(switch.value);self.assertTrue(a.alert_enabled)
        self.assertGreater(switch.coords('thumb')[0],off_position[0])
        self.assertEqual(switch.itemcget(switch.find_withtag('track')[0],'fill'),'#16a34a')
        self.assertNotEqual(off_color,'#16a34a')
        self.assertEqual(switch.itemcget('state_label','text'),'ON')
        switch._keyboard()
        self.assertFalse(switch.value);self.assertFalse(a.alert_enabled)
        self.assertEqual(switch.coords('thumb'),off_position)
        switch.state(['disabled']);switch.invoke()
        self.assertFalse(a.alert_enabled)

    def test_test_playback_uses_same_sound_without_enabling_notifications(self):
        a=self.a
        self.assertFalse(a.auto_enabled)
        self.assertFalse(a.alert_enabled)
        a.alert_test_button.invoke()
        a.play_sound.assert_called_once_with()
        self.assertFalse(a.alert_enabled)
        self.assertFalse(a.alert_button.value)
        a.alert_button.invoke()
        a.alert_test_button.invoke()
        self.assertEqual(a.play_sound.call_count,2)
        self.assertTrue(a.alert_enabled)
        self.root.update_idletasks()
        self.assertGreaterEqual(a.alert_test_button.winfo_x(),a.alert_button.winfo_x()+a.alert_button.winfo_width())

if __name__=='__main__':unittest.main()
