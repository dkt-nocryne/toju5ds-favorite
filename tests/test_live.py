import json
from pathlib import Path
from dataclasses import replace
import struct
import threading
import tkinter as tk
import unittest
from unittest.mock import patch
from favorite_app.core import FavoriteEngine
from favorite_app.game_ids import MONSTER_NAMES, RACE_NAMES
from favorite_app.game_memory import GameState, GameReader, ReadError
from favorite_app.connection import GameConnection
from favorite_app.gui import FavoriteWindow

FIXTURE=json.loads((Path(__file__).parent/'fixtures/game_stage2.json').read_text('utf-8'))

def captured_state():
    v={int(k):tuple(x) for k,x in FIXTURE['variables'].items()}
    return GameState(13988,v[202][0],v[173][0],v[207][0],v[223][0],v[222][0],v[143][0],
        v[224][0],v[39],v[175],v[178],v[183],v[228],tuple(FIXTURE['source_reference_table']),True,21)

class PredictionTests(unittest.TestCase):
    def setUp(self):self.engine=FavoriteEngine();self.state=captured_state()

    def test_captured_stage2_state_and_reference_prediction(self):
        s=self.state
        self.assertEqual((s.stage,s.counter,s.remaining,s.player_count,s.player_id()),(2,5,12,4,0))
        self.assertEqual(s.race_names(0),('精霊','スライム'))
        self.assertEqual(self.engine.predict_live(s,0).monsters,('グリーンスライム','青精霊','グリーンスライム'))

    def test_runtime_table_takes_precedence_over_legacy_csv(self):
        # Supplied CSV and source are not identical for every species. Live mode must
        # use observed numeric IDs, rather than silently substituting CSV rotations.
        races=list(self.state.races);races[0]=9;races[16]=0
        state=replace(self.state,stage=1,counter=1,remaining=16,races=tuple(races))
        self.assertEqual(self.engine.predict_live(state,0).monsters,
                         ('スライム','サーペント','スライム','サーペント'))
        self.assertNotEqual(self.engine.predict_live(state,0).monsters,
                            self.engine.predict(1,'スネーク','スライム').monsters)

    def test_reverse_order_uses_original_anchor_and_current_counter(self):
        s=replace(self.state,order=(4,3,2,1),current_id=0)
        # Initial counter=5 (right slime); entering original anchor ID 3 advances to 6.
        self.assertEqual(self.engine.predict_live(s,0).monsters,
                         ('グリーンスライム','青精霊','グリーンスライム'))
        # P4 is reached after entering the anchor, so its first counter is 6, not 5.
        self.assertEqual(self.engine.predict_live(s,3).monsters,
                         ('スケルトン','ゾンデット','スケルトン'))

    def test_mid_draw_only_remaining_cards_and_counter_wrap(self):
        # Countdown 9 selects rank 1. One local draw at counter 5; entering P4 increments.
        s=replace(self.state,remaining=9,current_id=0,counter=29)
        result=self.engine.predict_live(s,0).monsters
        self.assertEqual(len(result),3)
        self.assertEqual(result[0],MONSTER_NAMES[s.table[29]])
        self.assertEqual(result[1],MONSTER_NAMES[s.table[15*31]])
        s=replace(s,remaining=8,current_id=3,counter=0)
        self.assertEqual(len(self.engine.predict_live(s,0).monsters),2)

    def test_spectator_and_unsupported_mode(self):
        s=replace(self.state,local_id=4,connected=(*self.state.connected[:4],1,*self.state.connected[5:]),
                  teams=(*self.state.teams[:4],2,*self.state.teams[5:]))
        self.assertIsNone(s.player_id())
        self.assertEqual(s.player_id(1),0)
        for state in (replace(s,normal_mode=False),replace(s,player_count=3),
                      replace(s,current_id=2),replace(s,order=(1,1,3,4))):
            with self.assertRaises(ValueError):self.engine.predict_live(state,0)
        self.assertEqual(self.engine.predict_live(replace(s,remaining=0),0).monsters,())

    def test_full_stage_is_stable_through_every_lap_and_final_count(self):
        for stage in (1,2,30):
            total=16 if stage==1 else 12
            for order in ((1,2,3,4),(4,3,2,1)):
                for anchor in range(4):
                    for first_counter in (0,1,29):
                        counter=first_counter
                        s=replace(self.state,stage=stage,order=order,anchor_id=anchor,
                                  remaining=total,counter=counter,current_id=order[(total-1)%4]-1)
                        expected=self.engine.predict_live(s,0)
                        for remaining in range(total,-1,-1):
                            current=order[(remaining-1)%4]-1 if remaining else s.current_id
                            s=replace(s,remaining=remaining,counter=counter,current_id=current)
                            result,lap=self.engine.predict_live_stage(s,0)
                            self.assertEqual(result,expected,(stage,order,anchor,first_counter,remaining))
                            self.assertEqual(lap,(total-remaining)//4 if remaining else None)
                            if remaining>1 and order[(remaining-2)%4]-1==anchor:
                                counter=(counter+1)%30

class FakeProcess:
    """In-memory HSP fixture exercises discovery and reallocated array reads."""
    pid=13988
    def __init__(self):
        self.base=0x2000000;self.data=bytearray(0x40000);self.header=self.base+0x100
        self.context=self.base+0x400;self.table=self.base+0x1000;self.live=True
        header=[0]*28;header[:8]=[int.from_bytes(b'HSP3','little'),769,361,661655,112,581494,581606,74083]
        header[8:20]=[655689,100,655789,2,655791,80,655871,1792,657663,1448,659111,0]
        self.put(self.header,struct.pack('<28I',*header))
        ctx=[0]*12;ctx[0]=self.header;ctx[2]=self.base+0x30000;ctx[3]=self.header+header[6];ctx[11]=self.table
        self.put(self.context,struct.pack('<12I',*ctx))
        v={int(k):x for k,x in FIXTURE['variables'].items()};v[148]=FIXTURE['source_reference_table']
        v[213]=[21]  # Source-defined acquisition phase, not in the earlier numeric capture.
        self.alloc=self.base+0x10000
        for i in range(361):
            values=v.get(i,[0]);shape=(31,16) if i==148 else (16,2) if i==183 else (len(values),)
            self.variable(i,values,shape)
    def put(self,addr,data):
        off=addr-self.base;self.data[off:off+len(data)]=data
    def variable(self,i,values,shape):
        ptr=self.alloc;self.alloc+=len(values)*4+16
        d=bytearray(48);struct.pack_into('<hh5iiII',d,0,4,1,1,*shape,*([0]*(4-len(shape))),len(values)*4,ptr,0)
        self.put(self.table+i*48,d);self.put(ptr,struct.pack('<'+'i'*len(values),*values))
    def read(self,addr,n):
        off=addr-self.base
        if off<0 or off+n>len(self.data):raise ReadError('out of fixture bounds')
        return bytes(self.data[off:off+n])
    def regions(self):yield self.base,len(self.data)
    def alive(self):return self.live

class ReaderTests(unittest.TestCase):
    def test_discovery_with_zero_current_pc_and_reallocated_order(self):
        p=FakeProcess();r=GameReader(p);r.discover()
        self.assertEqual(r.snapshot(),captured_state())
        p.variable(228,[4,3,2,1],(4,));p.variable(143,[0,0],(2,))
        self.assertEqual(r.snapshot().order,(4,3,2,1))
        p.live=False
        with self.assertRaises(ReadError):r.snapshot()

    def test_rejects_false_header_reference_and_corrupt_fingerprint(self):
        p=FakeProcess();p.put(p.context+12,struct.pack('<I',0x12345678))
        with self.assertRaises(ReadError):GameReader(p).discover()
        p=FakeProcess();p.variable(148,[999]*(31*16),(31,16))
        with self.assertRaises(ReadError):GameReader(p).discover()

    def test_cancelled_discovery(self):
        stop=threading.Event();stop.set()
        with self.assertRaises(ReadError):GameReader(FakeProcess()).discover(stop)

class ConnectionTests(unittest.TestCase):
    def test_worker_closes_handle_on_failure(self):
        from unittest.mock import MagicMock
        connection=GameConnection();process=MagicMock()
        with patch('favorite_app.connection.WindowsProcess',return_value=process), \
             patch('favorite_app.connection.GameReader') as reader:
            reader.return_value.discover.side_effect=ReadError('not found')
            connection._run(0,threading.Event(),13988)
        process.close.assert_called_once()
        events=[]
        while not connection.events.empty():events.append(connection.events.get_nowait())
        self.assertEqual(events[-1],(0,'error','not found'))

    def test_cancelled_worker_does_not_publish_or_open(self):
        connection=GameConnection();stop=threading.Event();stop.set()
        with patch('favorite_app.connection.WindowsProcess') as process:
            connection._run(0,stop,13988)
        process.assert_not_called();self.assertTrue(connection.events.empty())

class GuiLiveTests(unittest.TestCase):
    def setUp(self):
        self.root=tk.Tk();self.root.withdraw();self.app=FavoriteWindow(self.root,FavoriteEngine())
    def tearDown(self):self.root.destroy()
    def deliver(self,kind,value,generation=None):
        a=self.app
        if a.poll_id is not None:self.root.after_cancel(a.poll_id);a.poll_id=None
        a.connection.events.put((a.connection.generation if generation is None else generation,kind,value))
        a.poll_connection()
    def test_live_updates_disconnect_and_stale_generation(self):
        a=self.app
        with patch.object(a.connection,'connect'):
            a.connect_game(13988)
        self.assertIn('disabled',a.stage_combo.state())
        self.deliver('snapshot',captured_state())
        self.assertEqual((a.stage.get(),a.left.get(),a.right.get()),('2','精霊','スライム'))
        self.assertEqual(a.slots[0].cget('image')[0],str(a.images['グリーンスライム']))
        preview = a.engine.next_live_stage_preview(captured_state(),0)
        self.assertEqual(a.slots[3].cget('image')[0],str(a.images[preview]))
        self.deliver('error','ゲームが終了しました')
        self.assertTrue(all(p.cget('image')[0]==str(a.none) for p in a.slots))
        a.disconnect_game()
        self.assertFalse(a.auto_enabled);self.assertNotIn('disabled',a.stage_combo.state())
        self.deliver('snapshot',replace(captured_state(),stage=7),a.connection.generation-1)
        self.assertEqual(a.stage.get(),'2')
    def test_dialog_fits_and_spectator_target(self):
        a=self.app;a.open_connection();self.root.update_idletasks()
        dialog=a.connection_window
        self.assertLessEqual(dialog.winfo_reqheight(),220)
        self.assertLessEqual(dialog.winfo_reqwidth(),404)
        a.auto_enabled=True;a.live_state=replace(captured_state(),local_id=4)
        a.refresh_live();self.assertIn('観戦',a.connection_message)
        dialog.target.set('プレイヤー1');dialog.change_target()
        self.assertIn('プレイヤー1',a.connection_message)
        self.assertEqual(a.left.get(),'精霊')
        self.root.update_idletasks()
        self.assertLessEqual(dialog.winfo_reqheight(),220)

    def test_lap_marker_moves_without_removing_first_lap(self):
        a=self.app;a.auto_enabled=True;a.live_state=captured_state();a.refresh_live()
        first_images=[p.cget('image') for p in a.slots]
        self.assertEqual([p.current for p in a.slots],[True,False,False,False])
        a.live_state=replace(captured_state(),remaining=8,counter=6);a.refresh_live()
        self.assertEqual([p.cget('image') for p in a.slots],first_images)
        self.assertEqual([p.current for p in a.slots],[False,True,False,False])
        for i,label in enumerate(a.slot_labels[:3]):self.assertEqual(label.cget('text'),f'{i+1}巡目')
        self.assertEqual(float(a.slots[1].itemcget('current_lap','width')),10)
        self.assertEqual(a.slots[1].itemcget('current_lap','outline'),'#ff0000')

    def test_inline_expansion_preserves_main_layout_and_stage_label(self):
        a=self.app;self.root.deiconify();self.root.update()
        before=[p.winfo_rooty()-self.root.winfo_rooty() for p in a.slots]
        self.assertEqual(self.root.title(),"闘獣王5d's FAVツール1.2")
        a.open_connection();self.root.update()
        self.assertEqual((self.root.winfo_width(),self.root.winfo_height()),(404,600))
        self.assertEqual([p.winfo_rooty()-self.root.winfo_rooty() for p in a.slots],before)
        self.assertEqual(a.connection_window.winfo_toplevel(),self.root)
        self.assertGreaterEqual(a.stage_combo.winfo_y(),a.stage_label.winfo_y()+a.stage_label.winfo_height())
        a.open_connection();self.root.update()
        self.assertEqual((self.root.winfo_width(),self.root.winfo_height()),(404,380))
        self.assertFalse(a.connection_window.winfo_ismapped())

    def test_process_picker_filters_and_fills_pid(self):
        a=self.app;a.open_connection();panel=a.connection_window
        with patch('favorite_app.connection_ui.game_processes',return_value=[(1,'python.exe'),(13988,"闘獣王5d's.exe")]):
            panel.open_picker()
        picker=panel.picker
        self.assertEqual(picker.table.get_children(),('13988',))
        with patch.object(a.connection,'connect') as connect:
            picker.choose()
            connect.assert_called_once_with(13988)
        self.assertEqual(panel.pid.get(),'13988')

if __name__=='__main__':unittest.main()
