"""Barra di avanzamento che segue il lavoro vero e non resta mai ferma (anteprima ed esportazione)."""
import math
import time
from concurrent.futures import Future, wait
from typing import Optional

from PyQt6.QtWidgets import QApplication, QProgressDialog


class SmoothProgress:
    """
    Il lavoro si conta in unità che pesano quanto il tempo che chiedono (vedi i pesi qui sotto): leggere
    una foto costa poco, disegnarla alla risoluzione di uscita o salvare un file molto di più. Così la
    barra non corre sulle cose veloci per poi fermarsi su quelle lente. Va in centesimi di unità, non
    torna mai indietro e non arriva al massimo da sola (il massimo la chiude: lo mette chi ha finito).
    """
    # Pesi misurati su un progetto di 76 foto da 12 MP esportato a 2× (dicembre 2026)
    UNITS_PER_SECOND = 20     # Scala dei pesi: un'unità vale circa 1/20 di secondo
    READ = 1.6                # Leggere un originale (in parallelo su più core): ~0,08 s
    PAINT = 3.4               # Disegnare una foto alla risoluzione di uscita (ricampionamento e regolazioni): ~0,17 s
    _SUB = 100                # Passi della barra per unità
    _EVERY = 0.03             # Secondi tra un aggiornamento della finestra e l'altro

    def __init__(self, dialog: QProgressDialog, units: float):
        self.dialog = dialog
        self.done = 0.0
        self._last = 0.0
        dialog.setRange(0, max(1, round(units * self._SUB)))

    @classmethod
    def save_units(cls, pixels: int, ext: str) -> float:
        """Peso del salvataggio di un'immagine: il PNG di un collage enorme chiede decine di secondi."""
        return max(1.0, cls.save_seconds(pixels, ext) * cls.UNITS_PER_SECOND)

    @staticmethod
    def save_seconds(pixels: int, ext: str) -> float:
        per_mp = 0.05 if ext.lower() in (".jpg", ".jpeg") else 0.27  # Secondi per megapixel
        return pixels / 1e6 * per_mp

    def canceled(self) -> bool:
        return self.dialog.wasCanceled()

    def label(self, text: str):
        self.dialog.setLabelText(text)

    def reach(self, units: float):
        """Porta il lavoro fatto almeno a `units` (dopo un passo il cui peso era solo una stima)."""
        self.done = max(self.done, units)
        self.show(force=True)

    def add(self, units: float):
        self.done += units
        self.show()

    def show(self, extra: float = 0.0, force: bool = False):
        """Aggiorna la barra e lascia passare gli eventi (non più spesso di ogni pochi centesimi di secondo)."""
        now = time.monotonic()
        if not force and now - self._last < self._EVERY:
            return
        self._last = now
        value = min(self.dialog.maximum() - 1, round((self.done + extra) * self._SUB))
        if value > self.dialog.value():
            self.dialog.setValue(value)
        QApplication.processEvents()

    def wait(self, future: Future, units: float, seconds: Optional[float] = None, cancelable: bool = False):
        """
        Aspetta un lavoro fatto in un thread tenendo viva la finestra. Se `seconds` (durata prevista) è dato,
        intanto la barra scorre verso la fine dei suoi `units`, sempre più piano: non ci arriva prima che il
        lavoro sia finito. Restituisce il risultato (o None se annullato, con cancelable=True).
        """
        start = time.monotonic()
        while not future.done():
            wait([future], timeout=self._EVERY)
            if cancelable and self.canceled():
                return None
            extra = 0.0
            if seconds:
                # Al passo del tempo previsto fino all'85%, poi sempre più piano verso il 98%
                x = (time.monotonic() - start) / max(0.1, seconds)
                frac = x if x < 0.85 else 0.85 + 0.13 * (1.0 - math.exp(-(x - 0.85) / 0.3))
                extra = units * frac
            self.show(extra, force=True)
        self.done += units
        self.show(force=True)
        return future.result()
