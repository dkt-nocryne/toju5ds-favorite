"""One notification per matching, observed acquisition turn."""
class FavoriteAlert:
    def __init__(self, engine):
        self.engine=engine
        self.fired=set()
        self.history=[]

    def should_notify(self, state, player_id, monster, enabled, generation):
        if (not enabled or player_id is None or state.remaining <= 0 or
                state.current_id != player_id or state.phase != 21):
            return False
        try:
            prediction=self.engine.predict_live(state,player_id)
        except (ValueError,RuntimeError):return False
        if not prediction.monsters or prediction.monsters[0] != monster:return False
        key=(generation,state.pid,player_id,state.stage,state.remaining,monster)
        if key in self.fired:return False
        self.fired.add(key);self.history.append(key)
        if len(self.history)>512:self.fired.remove(self.history.pop(0))
        return True

def play_alert_sound():
    from .core import resource_dir
    path=resource_dir() / 'alert.wav'
    if not path.is_file():
        raise RuntimeError('通知音ファイルが見つかりません。最新版のExeを使用してください。')
    try:
        import winsound
        # Play an actual audio stream, independent of the Windows notification scheme.
        winsound.PlaySound(str(path),winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
    except (ImportError,RuntimeError,OSError) as exc:
        raise RuntimeError('通知音を再生できません。Windowsの出力先と音量ミキサーを確認してください。') from exc
