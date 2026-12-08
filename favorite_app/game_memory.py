"""Read-only adapter for the measured Windows x86 game build.

No write, injection, debug privilege, or remote execution APIs are used.
Addresses are rediscovered after every connection, never reused across processes.
"""
from __future__ import annotations
import ctypes as ct
from ctypes import wintypes as wt
from dataclasses import dataclass
import hashlib
from pathlib import Path
import struct
import sys
import time
from .game_ids import TABLE_PREFIX, RACE_NAMES, MONSTER_NAMES

EXE_SHA256 = '4aef15d7c31e5951c8fec6989531f8cccfc6e9ac565f96e160fbfc2d14670709'
INDICES = (39, 143, 173, 175, 178, 183, 201, 202, 205, 207, 213, 215,
           222, 223, 224, 228)

class ReadError(RuntimeError):
    pass

@dataclass(frozen=True)
class GameState:
    pid: int
    stage: int
    counter: int
    local_id: int
    player_count: int
    remaining: int
    current_id: int
    anchor_id: int
    connected: tuple[int, ...]
    teams: tuple[int, ...]
    ranks: tuple[int, ...]
    races: tuple[int, ...]  # first 16 left, then 16 right (HSP first index contiguous)
    order: tuple[int, ...]
    table: tuple[int, ...]  # 31 entries per race; actual runtime data
    normal_mode: bool
    phase: int | None = None  # var_213: 21 acquisition, 20 battle/transition

    def player_id(self, rank: int | None = None) -> int | None:
        if rank is None:
            i = self.local_id
            return i if 0 <= i < 16 and self.connected[i] and self.teams[i] <= 1 and self.ranks[i] > 0 else None
        return next((i for i in range(16) if self.connected[i] and self.teams[i] <= 1
                     and self.ranks[i] == rank), None)

    def race_names(self, player_id: int) -> tuple[str, str]:
        left, right = self.races[player_id], self.races[player_id + 16]
        if not (0 <= left < 16 and 0 <= right < 16):
            raise ReadError('種族情報を確認できません')
        return RACE_NAMES[left], RACE_NAMES[right]

class WindowsProcess:
    def __init__(self, pid: int):
        if sys.platform != 'win32':
            raise ReadError('自動取得はWindowsで利用できます')
        self.pid, self.handle = pid, None
        self.k = ct.WinDLL('kernel32', use_last_error=True)
        def bind(name, args, restype):
            f = getattr(self.k, name); f.argtypes = args; f.restype = restype; return f
        self._open = bind('OpenProcess', [wt.DWORD, wt.BOOL, wt.DWORD], wt.HANDLE)
        self._close = bind('CloseHandle', [wt.HANDLE], wt.BOOL)
        self._read = bind('ReadProcessMemory', [wt.HANDLE, ct.c_void_p, ct.c_void_p,
                                               ct.c_size_t, ct.POINTER(ct.c_size_t)], wt.BOOL)
        self._query = bind('QueryFullProcessImageNameW', [wt.HANDLE, wt.DWORD, wt.LPWSTR,
                                                         ct.POINTER(wt.DWORD)], wt.BOOL)
        self._exit = bind('GetExitCodeProcess', [wt.HANDLE, ct.POINTER(wt.DWORD)], wt.BOOL)
        class MBI(ct.Structure):
            _fields_ = [('base',ct.c_void_p),('allocation',ct.c_void_p),
                        ('allocation_protect',wt.DWORD),
                        *([('partition', wt.WORD)] if ct.sizeof(ct.c_void_p)==8 else []),
                        ('size',ct.c_size_t),('state',wt.DWORD),('protect',wt.DWORD),('type',wt.DWORD)]
        self.MBI = MBI
        self._vq = bind('VirtualQueryEx', [wt.HANDLE,ct.c_void_p,ct.POINTER(MBI),ct.c_size_t],ct.c_size_t)
        # PROCESS_QUERY_INFORMATION | PROCESS_VM_READ only.
        self.handle = self._open(0x410, False, pid)
        if not self.handle:
            raise ReadError(f'PID {pid} に読み取り接続できません（エラー{ct.get_last_error()}）')
        try:
            path = ct.create_unicode_buffer(32768); n = wt.DWORD(len(path))
            if not self._query(self.handle,0,path,ct.byref(n)):
                raise ReadError('ゲームの実行ファイルを確認できません')
            self.path = Path(path.value)
            data = self.path.read_bytes()
            if hashlib.sha256(data).hexdigest() != EXE_SHA256:
                raise ReadError('検証済みのゲームExeと一致しません')
            pe = struct.unpack_from('<I',data,60)[0]
            if struct.unpack_from('<H',data,pe+4)[0] != 0x14c:
                raise ReadError('検証済みの32bit版ゲームではありません')
        except Exception:
            self.close(); raise

    def close(self):
        if self.handle:
            self._close(self.handle); self.handle = None

    def alive(self):
        status = wt.DWORD()
        return bool(self.handle and self._exit(self.handle,ct.byref(status)) and status.value == 259)

    def read(self, address: int, size: int) -> bytes:
        if not self.handle or not 0x10000 <= address < 0x100000000 or not 0 < size <= 2*1024*1024:
            raise ReadError('読み取り範囲を確認できません')
        data = ct.create_string_buffer(size); got = ct.c_size_t()
        ok = self._read(self.handle, ct.c_void_p(address), data, size, ct.byref(got))
        if not ok or got.value != size:
            raise ReadError('ゲームの状態を読み取れません。再接続してください')
        return data.raw

    def regions(self):
        address = 0x10000
        while address < 0x100000000:
            info = self.MBI()
            if not self._vq(self.handle,ct.c_void_p(address),ct.byref(info),ct.sizeof(info)):
                break
            base, size = info.base or address, info.size
            if base + size <= address: break
            readable = (info.state == 0x1000 and not info.protect & 0x101 and
                        info.protect & 0xff in (2,4,8,0x20,0x40,0x80))
            if readable and (info.type == 0x20000 or 0x400000 <= base < 0x440000):
                yield base, size
            address = base + size

def game_processes() -> list[tuple[int, str]]:
    """Enumerate candidates by name; connect still verifies the full SHA-256."""
    if sys.platform != 'win32': return []
    k = ct.WinDLL('kernel32',use_last_error=True)
    class Entry(ct.Structure):
        _fields_ = [('size',wt.DWORD),('usage',wt.DWORD),('pid',wt.DWORD),
                    ('heap',ct.c_size_t),('module',wt.DWORD),('threads',wt.DWORD),
                    ('parent',wt.DWORD),('priority',wt.LONG),('flags',wt.DWORD),('name',wt.WCHAR*260)]
    snap = k.CreateToolhelp32Snapshot; snap.argtypes=[wt.DWORD,wt.DWORD];snap.restype=wt.HANDLE
    first=k.Process32FirstW;first.argtypes=[wt.HANDLE,ct.POINTER(Entry)];first.restype=wt.BOOL
    nxt=k.Process32NextW;nxt.argtypes=first.argtypes;nxt.restype=wt.BOOL
    close=k.CloseHandle;close.argtypes=[wt.HANDLE];close.restype=wt.BOOL
    handle=snap(2,0)
    if handle==ct.c_void_p(-1).value:raise ReadError('プロセス一覧を取得できません。PIDを入力してください')
    found=[]
    try:
        e=Entry();e.size=ct.sizeof(e);ok=first(handle,ct.byref(e))
        while ok:
            if '闘獣王' in e.name:found.append((e.pid,e.name))
            ok=nxt(handle,ct.byref(e))
    finally:close(handle)
    return found

def valid_descriptor(data: bytes, offset: int) -> bool:
    flag, mode = struct.unpack_from('<hh',data,offset)
    dims = struct.unpack_from('<5i',data,offset+4)
    size, ptr = struct.unpack_from('<iI',data,offset+24)
    return (1 <= flag <= 8 and mode in (-1,0,1,2) and
            all(0 <= d <= 100000000 for d in dims) and 0 <= size <= 128*1024*1024 and
            0x10000 <= ptr < 0x100000000)

class GameReader:
    def __init__(self, process: WindowsProcess):
        self.process = process
        self.header = self.context = self.table = 0

    def discover(self, stop=None):
        started=time.monotonic();chunks=[];total=0;limit=256*1024*1024;incomplete=False
        def cancelled():return stop is not None and stop.is_set()
        for base,size in self.process.regions():
            if cancelled():raise ReadError('接続を中止しました')
            for offset in range(0,size,1024*1024):
                if cancelled():raise ReadError('接続を中止しました')
                if total>=limit or time.monotonic()-started>40:incomplete=True;break
                amount=min(1024*1024+128,size-offset,limit-total);total+=amount
                try:raw=self.process.read(base+offset,amount)
                except ReadError:continue
                chunks.append((base+offset,raw))
            if incomplete:break
        headers={}
        for base,raw in chunks:
            pos=0
            while (pos:=raw.find(b'HSP3',pos))>=0:
                addr=base+pos;pos+=4
                try:
                    v=struct.unpack('<28I',self.process.read(addr,112))
                    if v[2]!=361 or v[3]!=661655 or v[5]!=581494 or v[7]!=74083:continue
                    if any(v[i]>v[3] or v[i+1]>v[3]-v[i] for i in (4,6,8,10,12,14,16,18)):continue
                    headers[addr]=v
                except (ReadError,struct.error):continue
        candidates=set()
        for header,v in headers.items():
            needle=struct.pack('<I',header)
            for base,raw in chunks:
                if cancelled():raise ReadError('接続を中止しました')
                pos=0
                while (pos:=raw.find(needle,pos))>=0:
                    addr=base+pos;pos+=4
                    if addr%4:continue
                    try:
                        ctx=struct.unpack('<12I',self.process.read(addr,48))
                        # Measured layout, independently cross-checked by data-segment pointer,
                        # every descriptor, dimensions and Favorite table fingerprint.
                        if ctx[3]!=header+v[6]:continue
                        descriptors=self.process.read(ctx[11],361*48)
                        if not all(valid_descriptor(descriptors,i*48) for i in range(361)):continue
                        self.header,self.context,self.table=header,addr,ctx[11]
                        self.validate_shapes()
                        candidates.add((header,addr,ctx[11]))
                    except (ReadError,struct.error):continue
        if incomplete:
            raise ReadError('探索範囲の上限に達しました。ゲームを再起動して再接続してください')
        if len(candidates)!=1:
            raise ReadError('ゲームの変数領域を一意に確認できません。再接続してください')
        self.header,self.context,self.table=candidates.pop()
        self.validate_shapes()

    def integers(self,index: int, expected_shape=None) -> tuple[int,...]:
        descriptor=self.process.read(self.table+index*48,48)
        flag,mode=struct.unpack_from('<hh',descriptor)
        lengths=struct.unpack_from('<5i',descriptor,4)
        size,ptr=struct.unpack_from('<iI',descriptor,24)
        if flag!=4 or mode not in (0,1,2) or not 4<=size<=4096 or size%4:
            raise ReadError('変数の形式が変化しました')
        shape=tuple(d for d in lengths[1:] if d)
        if expected_shape is not None and shape!=expected_shape:
            raise ReadError('変数の配列サイズが一致しません')
        count=1
        for d in shape:count*=d
        if size!=count*4:raise ReadError('変数のサイズが一致しません')
        raw=self.process.read(ptr,size)
        # Ignore transient index/array offsets, but detect reallocation/type changes.
        if self.process.read(self.table+index*48,36)!=descriptor[:36]:
            raise ReadError('状態更新中です')
        return struct.unpack('<'+'i'*count,raw)

    def validate_shapes(self):
        for i in (39,175,178):self.integers(i,(16,))
        self.integers(183,(16,2))
        table=self.integers(148,(31,16))
        if table[:31]!=TABLE_PREFIX or any(x not in MONSTER_NAMES for x in table):
            raise ReadError('Favoriteテーブルが検証済みの形式と一致しません')

    def snapshot(self) -> GameState:
        if not self.process.alive():raise ReadError('ゲームが終了しました')
        ctx=struct.unpack('<12I',self.process.read(self.context,48))
        if ctx[0]!=self.header or ctx[11]!=self.table or self.process.read(self.header,4)!=b'HSP3':
            raise ReadError('ゲームの管理情報が変わりました。再接続してください')
        for _ in range(3):
            data={i:self.integers(i) for i in INDICES}
            table=self.integers(148,(31,16))
            if any(self.integers(i)!=data[i] for i in (143,173,202,213,222,223,228)):
                continue
            if any(len(data[i])!=16 for i in (39,175,178)) or len(data[183])!=32:
                raise ReadError('プレイヤー情報の形式が変わりました')
            scalars=(173,201,202,205,207,213,215,222,223,224)
            if any(len(data[i])!=1 for i in scalars) or len(data[143])<1:
                raise ReadError('ゲーム情報の形式が変わりました')
            if not 0<=data[173][0]<30 or not 0<=data[207][0]<16:
                raise ReadError('ゲーム情報の範囲を確認できません')
            return GameState(self.process.pid,data[202][0],data[173][0],data[207][0],
                data[223][0],data[222][0],data[143][0],data[224][0],data[39],data[175],
                data[178],data[183],data[228],table,
                data[201][0]==1 and data[205][0]==0 and data[215][0]==0, data[213][0])
        raise ReadError('ゲームの状態更新中です')
