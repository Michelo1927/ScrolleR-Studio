"""
Video sulla tela: si comporta come una foto (riquadro, ritaglio, bordi, ombra, aggancio), mostra la
copertina e si può riprodurre (senza audio) per vedere il taglio. Le regolazioni colore valgono per
ogni fotogramma (tela, riproduzione ed esportazione), calcolate sulla copertina.
"""
from typing import Optional, Tuple

from PyQt6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPixmap, QPolygonF
from PyQt6.QtWidgets import QGraphicsItem
from PIL import Image

from scrollr.canvas.photo_item import PhotoItem
from scrollr.imaging import (
    IMAGE_CACHE, PIXEL_ADJUST, adjustments_active, apply_adjustments, contrast_mean_of, pil_to_qimage, qimage_to_pil,
)
from scrollr.theme import ui_font
from scrollr.video import FrameReader, grab_frame, video_info


def format_time(seconds: float) -> str:
    """Durata leggibile: «0:07», «1:05», con i decimi sotto i 10 secondi («0:04,5»)."""
    seconds = max(0.0, seconds)
    m, s = divmod(seconds, 60.0)
    if m < 1 and s < 10 and abs(s - round(s)) >= 0.05:
        return f"0:{s:04.1f}".replace(".", ",")
    return f"{int(m)}:{int(round(s)) if round(s) < 60 else 59:02d}"


class VideoItem(PhotoItem):
    playing_changed = pyqtSignal(object)  # Riproduzione sulla tela avviata o fermata
    PLAY_SIDE = 960                       # Fotogrammi della riproduzione: leggeri, bastano per guardare
    PLAY_COLOR_SIDE = 600                 # ... e più piccoli ancora se vanno regolati i colori (fluidità)
    EXPORT_RESAMPLE = Image.Resampling.BILINEAR  # Un fotogramma alla volta: conta la velocità
    MISSING_LABEL = "Video mancante"
    SUPPORTS_CUTOUT = False  # La sagoma vale solo per le foto

    def __init__(self, image_path: str, cell_w: float = 400.0, cell_h: float = 500.0, uid: Optional[int] = None):
        super().__init__(image_path, cell_w, cell_h, uid)
        self.trim_start = 0.0                  # Taglio: inizio e fine in secondi (None = fino alla fine)
        self.trim_end: Optional[float] = None
        self.muted = False                     # Audio tolto dall'MP4 esportato
        self.poster = 0.0                      # Copertina: secondo mostrato sulla tela e nel collage intero
        self._poster_cache: Optional[Tuple[float, QPixmap]] = None
        self._color_cache: Optional[Tuple[tuple, QPixmap]] = None   # Copertina con i colori regolati
        self._mean_cache: Optional[Tuple[tuple, int]] = None        # Grigio medio della copertina (contrasto)
        self._export_poster: Optional[Tuple[tuple, Image.Image]] = None
        self._export_frame: Optional[Image.Image] = None
        self._reader: Optional[FrameReader] = None
        self._live: Optional[QPixmap] = None
        self._live_src = None
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)
        self._clock = QElapsedTimer()

    def _info(self) -> dict:
        """Letta dal file (in cache): vale anche dopo «Ricollega», quando il percorso cambia."""
        try:
            return video_info(self.image_path)
        except Exception:
            return {"duration": 0.0, "audio": False}

    @property
    def duration(self) -> float:
        return float(self._info()["duration"])

    @property
    def has_audio(self) -> bool:
        return bool(self._info()["audio"])

    # ---------- Taglio ----------
    def clip_end(self) -> float:
        end = self.trim_end if self.trim_end is not None else self.duration
        if self.duration > 0:
            end = min(end, self.duration)
        return max(self.trim_start + 0.1, end)

    def clip_length(self) -> float:
        return max(0.1, self.clip_end() - self.trim_start)

    def set_trim(self, start: float, end: Optional[float]):
        dur = self.duration if self.duration > 0 else None
        start = max(0.0, float(start))
        if dur is not None:
            start = min(start, max(0.0, dur - 0.1))
        if end is not None:
            end = max(start + 0.1, float(end))
            if dur is not None and end >= dur - 0.05:
                end = None  # Fino alla fine
        # La copertina che stava sull'inizio lo segue; in ogni caso resta dentro la parte usata
        follows = abs(self.poster - self.trim_start) < 0.05
        self.trim_start, self.trim_end = start, end
        self.poster = self.clamp_poster(start if follows else self.poster)
        if self.is_playing:
            self._clock.restart()
        self.update()

    def clamp_poster(self, seconds: float) -> float:
        """Secondo della copertina riportato dentro la parte usata (tra Inizio e l'ultimo decimo prima della Fine)."""
        return max(self.trim_start, min(float(seconds), self.clip_end() - 0.1))

    def limit_clip(self, max_len: float, keep_end: bool = False) -> bool:
        """
        Parte usata lunga al massimo max_len secondi: si accorcia la fine (o, con keep_end, l'inizio).
        True se il taglio è cambiato.
        """
        if self.clip_length() <= max_len + 0.05:
            return False
        if keep_end:
            end = self.clip_end()
            self.set_trim(max(0.0, end - max_len), end)
        else:
            self.set_trim(self.trim_start, self.trim_start + max_len)
        return True

    # ---------- Stato ----------
    def get_state(self) -> dict:
        s = super().get_state()
        s.update(kind="video", trim_start=round(self.trim_start, 3),
                 trim_end=None if self.trim_end is None else round(self.trim_end, 3),
                 muted=self.muted, poster=round(self.poster, 3))
        return s

    def set_state(self, s: dict):
        super().set_state(s)
        end = s.get("trim_end")
        self.set_trim(s.get("trim_start", 0.0), None if end is None else end)
        self.muted = bool(s.get("muted", False))
        self.poster = self.clamp_poster(s.get("poster", 0.0))
        self.update()

    # ---------- Disegno ----------
    def _poster_pixmap(self) -> QPixmap:
        """Fotogramma della copertina, senza regolazioni."""
        if self.poster <= 0.01 or self.is_missing:
            return self.pixmap
        if self._poster_cache is None or self._poster_cache[0] != self.poster:
            try:
                img = grab_frame(self.image_path, self.poster, IMAGE_CACHE.PREVIEW_MAX_SIDE)
                pm = QPixmap.fromImage(pil_to_qimage(img))
            except Exception:
                pm = self.pixmap
            self._poster_cache = (self.poster, pm)
        return self._poster_cache[1]

    def display_pixmap(self, sharp: bool = False) -> QPixmap:
        return self._adjusted_pixmap(sharp)

    def _adjusted_pixmap(self, sharp: bool = False) -> QPixmap:
        """
        In riproduzione il fotogramma del momento (già regolato in _tick), altrimenti la copertina con
        le regolazioni colore. Mentre si trascina uno slider dei colori si calcolano su una copia piccola.
        """
        if self._live is not None:
            return self._live
        base = self._poster_pixmap()
        if base.isNull() or not adjustments_active(self.adjust) or self._showing_original():
            return base
        draft = PhotoItem.draft_adjust
        key = (base.cacheKey(), draft, tuple((k, self.adjust.get(k)) for k in PIXEL_ADJUST))
        if self._color_cache is None or self._color_cache[0] != key:
            small = base
            if draft and max(base.width(), base.height()) > self.DRAFT_SIDE:
                small = base.scaled(self.DRAFT_SIDE, self.DRAFT_SIDE, Qt.AspectRatioMode.KeepAspectRatio,
                                    Qt.TransformationMode.FastTransformation)
            out = QPixmap.fromImage(pil_to_qimage(self._apply_colors(qimage_to_pil(small.toImage()))))
            if out.size() != base.size():
                out = out.scaled(base.size(), Qt.AspectRatioMode.IgnoreAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
            self._color_cache = (key, out)
        return self._color_cache[1]

    def _apply_colors(self, img: Image.Image, playback: bool = False) -> Image.Image:
        """
        Regolazioni colore su un fotogramma intero (copertina o riproduzione). In riproduzione sulla tela
        niente nitidezza: da sola costa più di tutto il resto e il video scatterebbe (nell'MP4 c'è).
        """
        adj = self.adjust
        if playback:
            adj = dict(adj, sharpness=0)
        return apply_adjustments(img, adj, detail_scale=img.width / 1000.0, auto_lut=self.auto_lut(),
                                 contrast_mean=self.contrast_mean())

    # ---------- Colori: calcolati sulla copertina e uguali per tutti i fotogrammi ----------
    def color_source_pixmap(self) -> QPixmap:
        return self._poster_pixmap()

    def contrast_mean(self) -> Optional[int]:
        """
        Il contrasto si allarga attorno al grigio medio della copertina, lo stesso per ogni fotogramma:
        con la media di ciascuno la luminosità «pulserebbe» quando la scena cambia.
        """
        if not self.adjust.get("contrast"):
            return None
        pm = self.color_source_pixmap()
        if pm.isNull():
            return None
        key = (pm.cacheKey(), bool(self.adjust.get("auto")), self.adjust.get("brightness", 0))
        if self._mean_cache is None or self._mean_cache[0] != key:
            self._mean_cache = (key, contrast_mean_of(qimage_to_pil(pm.toImage()), self.adjust, self.auto_lut()))
        return self._mean_cache[1]

    def needs_adjusted(self) -> bool:
        return False  # La copertina regolata si calcola al primo disegno (non è l'anteprima del file)

    def _needs_sharp(self, painter: QPainter) -> bool:
        return False  # Niente versione nitida: per lo zoom basta l'anteprima del fotogramma

    def _export_source(self, side: Optional[int]) -> Optional[Image.Image]:
        """In esportazione: il fotogramma del momento (MP4) oppure la copertina (immagini)."""
        if self._export_frame is not None:
            return self._export_frame
        key = (self.poster, side)
        if self._export_poster is None or self._export_poster[0] != key:
            try:
                self._export_poster = (key, grab_frame(self.image_path, self.poster, side))
            except Exception:
                return None
        return self._export_poster[1]

    def export_frame_size(self, px: float) -> Optional[Tuple[int, int]]:
        """
        Misura (larghezza, altezza come appare) a cui leggere i fotogrammi perché, esportando a `px` pixel
        per unità della tela, la parte visibile vada 1:1 sui pixel dell'MP4: così basta ritagliarla.
        None se servirebbe un'immagine enorme (zoom forte): allora si legge a export_side() e si ricampiona.
        """
        pm = self.pixmap
        if pm.width() <= 0 or pm.height() <= 0:
            return None
        src = self._crop_rect(pm.width(), pm.height())
        draw_w, draw_h = self._cover_geometry(src.width(), src.height())[3:5]
        x0, y0, x1, y1 = self.crop
        # Il fotogramma tiene le proporzioni vere: lo stiramento lo applica il disegno (con un video
        # stirato il ritaglio 1:1 non è possibile e _resample ricampiona, come per le foto)
        w = round(draw_w / max(1e-6, self.stretch) / max(1e-6, x1 - x0) * px)
        h = round(draw_h / max(1e-6, y1 - y0) * px)
        if w < 2 or h < 2 or w * h > 24_000_000:
            return None
        return w, h

    def _resample(self, full: Image.Image, size: Tuple[int, int], box: tuple) -> Image.Image:
        """Fotogramma letto già alla misura giusta: la porzione si ritaglia, senza ricampionare."""
        out_w, out_h = size
        x, y = round(box[0]), round(box[1])
        if (abs(box[2] - box[0] - out_w) < 1.0 and abs(box[3] - box[1] - out_h) < 1.0
                and x >= 0 and y >= 0 and x + out_w <= full.width and y + out_h <= full.height):
            return full.crop((x, y, x + out_w, y + out_h))
        return super()._resample(full, size, box)

    def set_export_frame(self, img: Optional[Image.Image]):
        self._export_frame = img
        if img is None:
            self._export_poster = None

    def paint(self, painter: QPainter, option, widget=None):
        super().paint(painter, option, widget)
        scene = self.scene()
        if scene is None or getattr(scene, "is_exporting", False) or getattr(scene, "clean_render", False) \
                or self.is_missing:
            return
        self._paint_badge(painter)

    def _paint_badge(self, painter: QPainter):
        """Etichetta in alto a sinistra: ▶ (o pausa) e durata del taglio, a misura costante sullo schermo."""
        k = 1.0 / self._view_scale()
        font = ui_font(10, QFont.Weight.DemiBold)
        text = format_time(self.clip_length())
        if self.muted or not self.has_audio:
            text += "  muto"
        fm = QFontMetricsF(font)
        h = 18.0
        w = 22.0 + fm.horizontalAdvance(text) + 8.0
        if w * k > self.cell_w - 8 * k or h * k > self.cell_h - 8 * k:
            return
        painter.save()
        painter.translate(6 * k, 6 * k)
        painter.scale(k, k)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 165))
        painter.drawRoundedRect(QRectF(0, 0, w, h), h / 2.0, h / 2.0)
        painter.setBrush(QColor("#FFFFFF"))
        if self.is_playing:
            painter.drawRect(QRectF(8.0, 5.0, 2.6, 8.0))
            painter.drawRect(QRectF(12.4, 5.0, 2.6, 8.0))
        else:
            painter.drawPolygon(QPolygonF([QPointF(8.0, 4.5), QPointF(15.5, 9.0), QPointF(8.0, 13.5)]))
        painter.setPen(QColor("#FFFFFF"))
        painter.setFont(font)
        painter.drawText(QRectF(20.0, 0, w - 24.0, h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
        painter.restore()

    # ---------- Riproduzione sulla tela ----------
    @property
    def is_playing(self) -> bool:
        return self._timer.isActive()

    def play(self):
        if self.is_playing or self.is_missing:
            return
        try:
            # Con i colori da regolare i fotogrammi si leggono più piccoli (li riduce il decoder, veloce)
            side = self.PLAY_COLOR_SIDE if adjustments_active(self.adjust) else self.PLAY_SIDE
            self._reader = FrameReader(self.image_path, side)
        except Exception:
            self._reader = None
            return
        self._clock.start()
        self._timer.start()
        self._tick()
        self.playing_changed.emit(self)

    def stop(self):
        if self._reader is None and not self._timer.isActive():
            return
        self._timer.stop()
        if self._reader is not None:
            self._reader.close()
            self._reader = None
        self._live = None
        self._live_src = None
        self.update()
        self.notify_captions()
        self.playing_changed.emit(self)

    def current_time(self) -> float:
        """Secondo del video in riproduzione: il taglio si ripete da capo."""
        return self.trim_start + (self._clock.elapsed() / 1000.0) % self.clip_length()

    def _tick(self):
        if self.scene() is None or self._reader is None:
            self.stop()
            return
        try:
            img = self._reader.frame_at(self.current_time())
        except Exception:
            self.stop()
            return
        if img is not None and img is not self._live_src:
            self._live_src = img
            if adjustments_active(self.adjust) and not self._showing_original():
                img = self._apply_colors(img, playback=True)
            self._live = QPixmap.fromImage(pil_to_qimage(img))
            self.update()
        self.notify_captions()

    def notify_captions(self):
        """I sottotitoli collegati seguono il tempo del video (riproduzione o copertina)."""
        scene = self.scene()
        if scene is None:
            return
        for it in scene.items():
            if getattr(it, "video_uid", None) == self.uid and hasattr(it, "refresh_time"):
                it.refresh_time()

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemSceneHasChanged and value is None:
            self.stop()  # Tolto dalla tela (eliminato, annullato…): la riproduzione si ferma
        return super().itemChange(change, value)
