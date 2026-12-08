"""Background polling; messages only, with no Tk calls from worker threads."""
import queue
import threading
from .game_memory import WindowsProcess, GameReader, ReadError, game_processes

class GameConnection:
    def __init__(self):
        self.events = queue.Queue()
        self._stop = threading.Event()
        self.generation = 0

    def disconnect(self):
        self._stop.set()
        self.generation += 1

    def connect(self, pid=None):
        self.disconnect()
        generation = self.generation
        stop = self._stop = threading.Event()
        threading.Thread(target=self._run,args=(generation,stop,pid),daemon=True,
                         name='Favorite read-only connection').start()

    def _run(self, generation, stop, pid):
        process = None
        def emit(kind,value):
            if not stop.is_set():self.events.put((generation,kind,value))
        try:
            emit('status','ゲームを確認しています…')
            if pid is None:
                found=game_processes()
                if len(found)!=1:
                    raise ReadError('ゲームを起動し、PIDを入力してください' if not found else
                                    'ゲームが複数あります。PIDを入力してください')
                pid=found[0][0]
            if stop.is_set():return
            process=WindowsProcess(pid)
            emit('status','ゲームの読み取り位置を確認しています…')
            reader=GameReader(process);reader.discover(stop)
            if stop.is_set():return
            failures=0
            while not stop.is_set():
                try:
                    state=reader.snapshot();failures=0
                    emit('snapshot',state)
                except ReadError as exc:
                    failures+=1
                    # Immediately invalidate stale cards. Brief reallocations may recover.
                    emit('status',str(exc))
                    if failures>=6 or not process.alive():raise
                if stop.wait(0.5):break
        except (ReadError,OSError,ValueError) as exc:
            emit('error',str(exc))
        except Exception:
            emit('error','ゲーム情報の取得に失敗しました。再接続してください')
        finally:
            if process is not None:process.close()
