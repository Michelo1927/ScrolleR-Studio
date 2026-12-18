"""
Striscia del video nell'inspector: i fotogrammi in fila, la parte usata tra le due maniglie (Inizio e Fine)
e il segno della copertina. Trascinando le maniglie si taglia, cliccando o trascinando altrove si sceglie
il fotogramma mostrato prima che il video parta. ←/→ spostano la copertina di un decimo (Maiusc: un secondo).
"""
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Optional

from PyQt6.QtCore import QObject, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget

from scrollr.canvas.video_item import format_time
from scrollr.imaging import pil_to_qimage
from scrollr.theme import THEME, ui_font
from scrollr.video import FrameReader

FRAMES = 12          # Fotogrammi letti per video: la striscia li distribuisce sulla larghezza
THUMB_H = 44         # Altezza dei fotogrammi


class _FramesNotifier(QObject):
    """Avvisa il thread principale che un fotogramma della striscia è pronto."""
    ready = pyqtSignal(str, int, QImage)


_FRAMES: Dict[str, List[Optional[QImage]]] = {}   # Fotogrammi già letti, per percorso del video
_POOL: Optional[ThreadPoolExecutor] = None
_NOTIFIER: Optional[_FramesNotifier] = None


def _read_frames(path: str, duration: float, notifier: _FramesNotifier):
    try:
        reader = FrameReader(path, THUMB_H * 2)
    except Exception:
        return
    try:
        for i in range(FRAMES):
            try:
                img = reader.frame_at((i + 0.5) * duration / FRAMES)
            except Exception:
                img = None
            if img is not None:
                notifier.ready.emit(path, i, pil_to_qimage(img).copy())
    finally:
        reader.close()


class VideoTimeline(QWidget):
    """Striscia dei fotogrammi con taglio (Inizio/Fine) e copertina. I valori sono in secondi."""
    start_changed = pyqtSignal(float)
    end_changed = pyqtSignal(float)
    poster_changed = pyqtSignal(float)
    HANDLE = 7       # Larghezza delle maniglie del taglio
    TOP = 18         # Spazio sopra la striscia per l'etichetta della copertina
    BOTTOM = 16      # Spazio sotto per i tempi di Inizio e Fine

    def __init__(self, parent=None):
        super().__init__(parent)
        self.path = ""
        self.duration = 0.0
        self.start = 0.0
        self.end = 0.0
        self.poster = 0.0
        self._drag: Optional[str] = None
        self.setFixedHeight(self.TOP + THUMB_H + self.BOTTOM)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setToolTip("Trascina i bordi chiari per scegliere la parte usata.\n"
                        "Clicca o trascina sui fotogrammi per scegliere la copertina,\n"
                        "il fotogramma mostrato prima che il video parta.\n"
                        "←/→: copertina di un decimo di secondo (Maiusc: un secondo).")
        global _NOTIFIER
        if _NOTIFIER is None:
            _NOTIFIER = _FramesNotifier()
        _NOTIFIER.ready.connect(self._on_frame_ready)

    # ---------- Dati ----------
    def set_video(self, path: str, duration: float, start: float, end: float, poster: float):
        """Mostra un video (legge i fotogrammi in sottofondo la prima volta) con il suo taglio e la copertina."""
        global _POOL
        self.duration = max(0.1, float(duration))
        if path != self.path:
            self.path = path
            if path and path not in _FRAMES:
                _FRAMES[path] = [None] * FRAMES
                if _POOL is None:
                    _POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="striscia")
                _POOL.submit(_read_frames, path, self.duration, _NOTIFIER)
        self.set_values(start, end, poster)

    def set_values(self, start: float, end: float, poster: float):
        self.start, self.end, self.poster = float(start), float(end), float(poster)
        self.update()

    def _on_frame_ready(self, path: str, i: int, img: QImage):
        frames = _FRAMES.get(path)
        if frames is not None and 0 <= i < len(frames):
            frames[i] = img
            if path == self.path:
                self.update()

    # ---------- Coordinate ----------
    def _strip(self) -> QRectF:
        return QRectF(self.HANDLE, self.TOP, max(1.0, self.width() - 2 * self.HANDLE), THUMB_H)

    def x_of(self, t: float) -> float:
        r = self._strip()
        return r.left() + max(0.0, min(1.0, t / self.duration)) * r.width()

    def t_of(self, x: float) -> float:
        r = self._strip()
        t = (x - r.left()) / r.width() * self.duration
        return round(max(0.0, min(self.duration, t)) * 10) / 10.0   # Al decimo, come prima con i cursori

    # ---------- Disegno ----------
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        strip = self._strip()
        clip = QPainterPath()
        clip.addRoundedRect(strip, 4, 4)
        p.save()
        p.setClipPath(clip)
        p.fillRect(strip, QColor(THEME["field"]))
        frames = _FRAMES.get(self.path) or []
        if frames:
            # Ogni fotogramma copre la sua parte di tempo; quelli non ancora letti restano scuri
            cell = strip.width() / len(frames)
            for i, img in enumerate(frames):
                if img is None or img.isNull():
                    continue
                target = QRectF(strip.left() + i * cell, strip.top(), cell + 0.5, strip.height())
                # Riempie la cella tagliando i bordi, senza deformare il fotogramma
                scale = max(target.width() / img.width(), target.height() / img.height())
                sw, sh = target.width() / scale, target.height() / scale
                source = QRectF((img.width() - sw) / 2.0, (img.height() - sh) / 2.0, sw, sh)
                p.drawImage(target, img, source)
        # Fuori dalla parte usata: più scuro
        x1, x2 = self.x_of(self.start), self.x_of(self.end)
        shade = QColor(THEME["backdrop"])
        shade.setAlpha(190)
        p.fillRect(QRectF(strip.left(), strip.top(), x1 - strip.left(), strip.height()), shade)
        p.fillRect(QRectF(x2, strip.top(), strip.right() - x2, strip.height()), shade)
        p.restore()

        # Cornice della parte usata e maniglie
        accent = QColor(THEME["accent"])
        p.setPen(QPen(accent, 2.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(x1, strip.top() + 1, max(2.0, x2 - x1), strip.height() - 2), 3, 3)
        for x, side in ((x1, -1), (x2, 1)):
            r = QRectF(x - self.HANDLE if side < 0 else x, strip.top(), self.HANDLE, strip.height())
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(accent)
            p.drawRoundedRect(r, 2, 2)
            p.setPen(QPen(QColor(THEME["accent_ink"]), 1.0))
            cx = r.center().x()
            p.drawLine(QPointF(cx, r.center().y() - 6), QPointF(cx, r.center().y() + 6))

        # Copertina: linea chiara sul fotogramma scelto, con il tempo sopra
        xp = self.x_of(self.poster)
        ink = QColor(THEME["accent_ink"])
        p.setPen(QPen(QColor(0, 0, 0, 140), 4.0))
        p.drawLine(QPointF(xp, strip.top()), QPointF(xp, strip.bottom()))
        p.setPen(QPen(ink, 2.0))
        p.drawLine(QPointF(xp, strip.top() - 3), QPointF(xp, strip.bottom()))
        p.setFont(ui_font(10, QFont.Weight.DemiBold))
        fm = QFontMetricsF(p.font())
        label = f"Copertina {format_time(self.poster)}"
        lw = fm.horizontalAdvance(label) + 10
        lx = max(0.0, min(self.width() - lw, xp - lw / 2.0))
        tag = QRectF(lx, 0, lw, self.TOP - 4)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(THEME["raised"]))
        p.drawRoundedRect(tag, 3, 3)
        p.setPen(QColor(THEME["text"]))
        p.drawText(tag, Qt.AlignmentFlag.AlignCenter, label)

        # Tempi di Inizio e Fine sotto le maniglie
        p.setFont(ui_font(10))
        fm = QFontMetricsF(p.font())
        p.setPen(QColor(THEME["muted"]))
        y = strip.bottom() + 2
        a, b = format_time(self.start), format_time(self.end)
        aw, bw = fm.horizontalAdvance(a), fm.horizontalAdvance(b)
        ax = max(0.0, min(x1 - aw / 2.0, self.width() - aw))
        bx = max(0.0, min(x2 - bw / 2.0, self.width() - bw))
        if bx < ax + aw + 6:  # Taglio stretto: i due tempi non si sovrappongono
            bx = min(self.width() - bw, ax + aw + 6)
            ax = min(ax, bx - aw - 6)
        p.drawText(QRectF(ax, y, aw + 1, self.BOTTOM - 2), Qt.AlignmentFlag.AlignLeft, a)
        p.drawText(QRectF(bx, y, bw + 1, self.BOTTOM - 2), Qt.AlignmentFlag.AlignLeft, b)
        if self.hasFocus():
            p.setPen(QPen(QColor(THEME["edge"]), 1.0, Qt.PenStyle.DotLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 4, 4)
        p.end()

    # ---------- Interazione ----------
    def _hit(self, x: float) -> str:
        """«start»/«end» sopra una maniglia (la più vicina), altrimenti «poster»."""
        x1, x2 = self.x_of(self.start), self.x_of(self.end)
        d1 = abs(x - (x1 - self.HANDLE / 2.0))
        d2 = abs(x - (x2 + self.HANDLE / 2.0))
        if min(d1, d2) <= self.HANDLE:
            return "start" if d1 <= d2 else "end"
        return "poster"

    def _apply(self, which: str, x: float):
        t = self.t_of(x)
        if which == "start":
            self.start_changed.emit(t)
        elif which == "end":
            self.end_changed.emit(t)
        else:
            self.poster_changed.emit(t)

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or not self.path:
            return super().mousePressEvent(event)
        x = event.position().x()
        self._drag = self._hit(x)
        if self._drag == "poster":
            self._apply("poster", x)  # Clic: la copertina salta lì
        event.accept()

    def mouseMoveEvent(self, event):
        x = event.position().x()
        if self._drag is not None:
            self._apply(self._drag, x)
            return
        shape = Qt.CursorShape.SizeHorCursor if self._hit(x) != "poster" else Qt.CursorShape.PointingHandCursor
        self.setCursor(shape)

    def mouseReleaseEvent(self, event):
        self._drag = None
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right) and self.path:
            step = 1.0 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 0.1
            sign = -1 if key == Qt.Key.Key_Left else 1
            self.poster_changed.emit(round((self.poster + sign * step) * 10) / 10.0)
            return
        super().keyPressEvent(event)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.update()
