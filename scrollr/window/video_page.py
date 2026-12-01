"""
Pagina con video disegnata un fotogramma alla volta: la usano l'MP4 esportato e l'Anteprima carosello.
Ciò che sta sotto e sopra i video si disegna una volta sola; a ogni fotogramma si ridisegnano solo i video
e i loro sottotitoli (e gli elementi tra l'uno e l'altro). I video più corti ripartono da capo, con i loro
sottotitoli: la pagina dura quanto il video più lungo.
"""
from contextlib import contextmanager
from typing import TYPE_CHECKING, List, Optional, Tuple

from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QImage, QPainter

from scrollr.video import VIDEO_FPS, FrameReader, loop_audio, mix_audio, read_audio

if TYPE_CHECKING:
    from scrollr.window.main_window import MainWindow

AudioJob = Tuple[str, float, float]  # (file, inizio, fine) della parte usata di un video con audio


def page_audio(jobs: List[AudioJob], seconds: float) -> Optional[bytes]:
    """
    Audio della pagina (PCM s16 stereo a AUDIO_RATE, lungo `seconds`): i video non muti sovrapposti, i più
    corti ripetuti. Solo PyAV: si può chiamare da un altro thread. None se nessun video ha audio.
    """
    tracks = []
    for path, start, end in jobs:
        try:
            pcm = read_audio(path, start, end)
        except Exception:
            pcm = None
        if pcm:
            tracks.append(loop_audio(pcm, seconds))
    return mix_audio(tracks) if tracks else None


class VideoPageRenderer:
    """
    La pagina k a out_w × out_h pixel, al secondo t. prepare() disegna gli strati fermi; frame(t) compone
    un fotogramma; close() rimette video e sottotitoli com'erano (sempre, anche dopo un errore).
    """

    def __init__(self, win: "MainWindow", k: int, out_w: int, out_h: int, sharp_layers: bool = True):
        """
        sharp_layers=False (anteprima): gli strati fermi si disegnano dalle anteprime delle foto, come la tela,
        invece che dagli originali: alla misura dello schermo non cambia nulla e la pagina parte subito.
        """
        self.win = win
        self.sharp_layers = sharp_layers
        self.scene = win.scene
        fw, fh = self.scene.frame_w, self.scene.frame_h
        self.source = QRectF(k * fw, 0, fw, fh)
        self.out_w, self.out_h = max(1, out_w), max(1, out_h)
        self.videos = win._page_videos(k)
        self.frames = win._video_page_frames(k)
        self.seconds = self.frames / VIDEO_FPS
        self.by_uid = {v.uid: v for v in self.videos}
        self.captions = [c for c in win.get_canvas_captions()
                         if c.video_uid in self.by_uid and c.isVisible() and win._painted_rect(c).intersects(self.source)]
        # Solo gli elementi che scene.render può toccare in questa pagina (anche coi figli): sono gli unici
        # da nascondere per disegnare uno strato
        self.elements = [it for it in win._all_elements()
                         if it.sceneBoundingRect().united(it.mapRectToScene(it.childrenBoundingRect()))
                         .intersects(self.source)]
        layer = self.videos + self.captions
        self.z_lo = min((it.zValue() for it in layer), default=0.0)
        self.z_hi = max((it.zValue() for it in layer), default=0.0)
        self.below: Optional[QImage] = None
        self.above: Optional[QImage] = None
        self._readers = {}
        self._touched = False

    @contextmanager
    def _exporting(self):
        """I video si disegnano dal fotogramma dato e le foto dagli originali, come nel file esportato."""
        before = self.scene.is_exporting
        self.scene.is_exporting = True
        try:
            yield
        finally:
            self.scene.is_exporting = before

    @contextmanager
    def _clean(self):
        """Come la tela senza guide né selezione (le foto dalle anteprime)."""
        before = self.scene.clean_render
        self.scene.clean_render = True
        try:
            yield
        finally:
            self.scene.clean_render = before

    def prepare(self) -> bool:
        """Strati fermi sotto e sopra i video. False se non si possono disegnare (memoria)."""
        with self._exporting() if self.sharp_layers else self._clean():
            self.below = self.win._render_layer(self.source, self.out_w, self.out_h,
                                                lambda it: it.zValue() < self.z_lo, True, False, self.elements)
            self.above = self.win._render_layer(self.source, self.out_w, self.out_h,
                                                lambda it: it.zValue() > self.z_hi, False, True, self.elements)
        return self.below is not None and self.above is not None

    def audio_jobs(self) -> List[AudioJob]:
        """Video con audio non muti: cosa leggere per page_audio() (da fare anche in sottofondo)."""
        return [(v.image_path, v.trim_start, v.clip_end()) for v in self.videos if v.has_audio and not v.muted]

    def video_time(self, v, t: float) -> float:
        """Secondo del video v quando la pagina è al secondo t: i più corti ricominciano da capo."""
        return v.trim_start + t % v.clip_length()

    def frame(self, t: float) -> Optional[QImage]:
        """Fotogramma della pagina al secondo t (dall'inizio della pagina). None se non si può disegnare."""
        if self.below is None or self.above is None:
            return None
        self._touched = True
        if not self._readers:
            px = self.out_w / self.source.width()  # Pixel d'uscita per unità della tela
            for v in self.videos:
                size = v.export_frame_size(px)
                self._readers[v] = FrameReader(v.image_path, None if size else v.export_side(px), size)
        for v in self.videos:
            v.set_export_frame(self._readers[v].frame_at(self.video_time(v, t)))
        for c in self.captions:
            c.set_export_time(self.video_time(self.by_uid[c.video_uid], t))
        with self._exporting():
            middle = self.win._render_layer(self.source, self.out_w, self.out_h,
                                            lambda it: self.z_lo <= it.zValue() <= self.z_hi, False, False,
                                            self.elements)
        if middle is None:
            return None
        img = QImage(self.below)
        painter = QPainter(img)
        painter.drawImage(0, 0, middle)
        painter.drawImage(0, 0, self.above)
        painter.end()
        return img

    def close(self):
        if self._touched:
            for v in self.videos:
                v.set_export_frame(None)
            for c in self.captions:
                c.set_export_time(None)
            self._touched = False
        for r in self._readers.values():
            r.close()
        self._readers = {}
