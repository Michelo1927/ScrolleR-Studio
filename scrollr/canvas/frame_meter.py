"""Contatore di fluidità della tela: fotogrammi al secondo e tempo di ogni fotogramma (menu Vista)."""
import time
from collections import deque
from typing import Optional

from PyQt6.QtCore import QObject, QTimer, pyqtSignal


class FrameMeter(QObject):
    """
    Un fotogramma va dal gesto (spostamento o zoom) a quando la finestra ha finito di mostrarlo, qualunque
    sia il numero di pagine ridisegnate. Spento non misura niente.
    """
    text_changed = pyqtSignal(str)
    GAP_S = 0.25      # Fermo da tanto: il movimento è finito
    WINDOW_S = 0.5    # I valori mostrati durante il movimento riguardano l'ultimo mezzo secondo
    SHOW_MS = 200

    def __init__(self, parent: QObject):
        super().__init__(parent)
        self.enabled = False
        self._started: Optional[float] = None
        self._painted = False
        self._frames: deque = deque()    # Movimento in corso: (fine del fotogramma, durata in secondi)
        self._timer = QTimer(self)
        self._timer.setInterval(self.SHOW_MS)
        self._timer.timeout.connect(self._show)

    def set_enabled(self, on: bool):
        self.enabled = on
        self._started, self._painted = None, False
        self._frames.clear()
        self._timer.stop()
        self.text_changed.emit("Fluidità: muovi la tela" if on else "")

    def begin(self, at: Optional[float] = None):
        """Un gesto sposta o ingrandisce la tela: il tempo parte da qui (o da `at`), dal primo per ogni fotogramma."""
        if self.enabled and self._started is None:
            self._started = time.perf_counter() if at is None else at

    def painted(self):
        """La tela si sta ridisegnando (contano solo i ridisegni di un gesto, non il mouse che ci passa sopra)."""
        if self._started is not None:
            self._painted = True

    def frame_done(self):
        """La finestra ha finito di aggiornarsi."""
        if not self._painted or self._started is None:
            return
        now = time.perf_counter()
        if self._frames and self._started - self._frames[-1][0] > self.GAP_S:
            self._frames.clear()
        self._frames.append((now, now - self._started))
        self._started, self._painted = None, False
        if not self._timer.isActive():
            self._timer.start()

    @staticmethod
    def _summary(frames: list) -> str:
        costs = [c for _t, c in frames]
        average = 1000.0 * sum(costs) / len(costs)
        word = "fluido" if average <= 17 else "discreto" if average <= 33 else "scattoso"
        span = frames[-1][0] - frames[0][0]
        fps = f"{round((len(frames) - 1) / span)} fps · " if len(frames) > 2 and span > 0 else ""
        return f"{fps}{average:.0f} ms a fotogramma (il più lento {1000.0 * max(costs):.0f}) · {word}"

    def _show(self):
        now = time.perf_counter()
        frames = list(self._frames)
        if not frames:
            self._timer.stop()
        elif now - frames[-1][0] > self.GAP_S:
            self._timer.stop()
            self.text_changed.emit("Ultimo movimento: " + self._summary(frames))
        else:
            self.text_changed.emit(self._summary([f for f in frames if now - f[0] <= self.WINDOW_S] or frames[-1:]))

