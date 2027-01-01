"""A store that runs out of room and has it again: what the saver is handed
and what is written at once are refused (ENOSPC) while `full` is set."""
from runtime import moy_carts, moy_journal


class Room:
    full = False

    def __init__(self, monkeypatch):
        native = moy_journal._native
        self._save, self._steps, self._write = native.save_step, native.save_steps, moy_carts._write_atomic
        self._cut = []
        monkeypatch.setattr(native, "save_step", self._save_step)
        monkeypatch.setattr(native, "save_steps", self._save_steps)
        monkeypatch.setattr(moy_carts, "_write_atomic", self._atomic)

    def _save_step(self, cart, group, rows, *a):
        if self.full:
            self._cut.append(group)
        else:
            self._save(cart, group, rows, *a)

    def _save_steps(self):
        got = [r for r in self._steps() if r[0] not in self._cut] + [(g, 0, 0, 28) for g in self._cut]
        del self._cut[:]
        return got

    def _atomic(self, path, *a, **k):
        if self.full:
            raise OSError(28)
        return self._write(path, *a, **k)
