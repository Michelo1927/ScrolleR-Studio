"""Finestra «Colore»: ruota, cursori fini, contagocce sullo schermo, codice esadecimale, preferiti e colori già usati nel progetto."""
import math
import re
from typing import List, Optional, Sequence

from PyQt6.QtCore import QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QConicalGradient, QCursor, QLinearGradient, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (
    QAbstractButton, QAbstractSpinBox, QApplication, QDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMenu,
    QPushButton, QSlider, QSpinBox, QToolButton, QVBoxLayout, QWidget
)

from scrollr.icons import make_icon, paint_checker, swatch_icon
from scrollr.theme import SWATCHES, THEME, ui_font
from scrollr.widgets import color_chip

MAX_FAVORITES = 24
CHIP_COLUMNS = 12


# ================= COLORI E TESTO =================
def parse_hex(text: str) -> Optional[QColor]:
    """«RRGGBB» o «RGB», con o senza #; None se non è un colore."""
    t = text.strip().lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{3}|[0-9a-fA-F]{6}", t):
        return None
    return QColor("#" + t)


def colors_to_text(colors: Sequence[QColor]) -> str:
    """Elenco di colori per le impostazioni: «#AARRGGBB,#AARRGGBB»."""
    return ",".join(c.name(QColor.NameFormat.HexArgb) for c in colors)


def colors_from_text(text) -> List[QColor]:
    """Il contrario di `colors_to_text`; salta quello che non è un colore."""
    if isinstance(text, (list, tuple)):
        text = ",".join(str(x) for x in text)
    colors = (QColor(x.strip()) for x in str(text or "").split(",") if x.strip().startswith("#"))
    return [c for c in colors if c.isValid()][:MAX_FAVORITES]


def color_name(c: QColor) -> str:
    """Codice da mostrare all'utente, con l'opacità se non è pieno."""
    name = c.name().upper()
    return name if c.alpha() == 255 else f"{name} · opacità {round(c.alphaF() * 100)}%"


# ================= RUOTA E CURSORI =================
def draw_handle(p: QPainter, at: QPointF, radius: float, fill: QColor):
    """Cerchietto che si vede sopra qualsiasi colore."""
    p.setBrush(fill)
    p.setPen(QPen(QColor(Qt.GlobalColor.black), 3.5))
    p.drawEllipse(at, radius, radius)
    p.setPen(QPen(QColor(Qt.GlobalColor.white), 2.0))
    p.drawEllipse(at, radius, radius)


class FineDrag:
    """
    Trascinamento che con Shift rallenta di 10 volte. Con Shift si riparte sempre da dove sta il cerchietto, così
    il colore non salta; lasciandolo si continua a velocità normale dallo stesso punto.
    """
    SLOW = 0.1

    def __init__(self):
        self._at = self._last = QPointF()  # Punto scelto e ultima posizione vera del mouse
        self._slow = False

    def start(self, event, handle: QPointF) -> QPointF:
        self._slow = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        self._last = event.position()
        self._at = QPointF(handle) if self._slow else event.position()
        return self._at

    def move(self, event, handle: QPointF) -> QPointF:
        slow = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if slow and not self._slow:
            self._at = QPointF(handle)
        self._slow = slow
        self._at += (event.position() - self._last) * (self.SLOW if slow else 1.0)
        self._last = event.position()
        return self._at


class ColorWheel(QWidget):
    """
    Anello della tinta con dentro il quadrato di vivacità (saturazione, in orizzontale) e luminosità (in verticale).
    Tiene il colore con più precisione dei 256 livelli, per i ritocchi fini; i ColorSlider lavorano su questi valori.
    Emette `changed` solo quando il colore lo cambia l'utente.
    """
    changed = pyqtSignal(QColor)
    SIDE, RING = 280, 18
    HUE, SAT, VAL = 0, 1, 2

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(self.SIDE, self.SIDE)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Ruota dei colori")
        self.setToolTip("Anello: tinta. Quadrato: più o meno vivo, più o meno chiaro.\n"
                        "Shift mentre trascini: più lento e preciso.\n"
                        "Frecce: il ritocco più piccolo nel quadrato, Pag su e Pag giù per la tinta (con Shift 10 alla volta)")
        self._h, self._s, self._v = 0.0, 0.0, 1.0
        self._drag = ""  # "ring", "square" o niente
        self._fine = FineDrag()  # Nel quadrato; sull'anello si rallenta l'angolo
        self._angle = 0.0  # Ultimo angolo del mouse sull'anello, in giri
        self._ring_pm: Optional[QPixmap] = None

    # ---------- Valore ----------
    def set_color(self, c: QColor):
        """Mostra un colore scelto altrove. Grigi e nero non hanno tinta: resta quella di prima."""
        if c.rgb() == self.color().rgb():
            return
        h, s, v, _a = c.getHsvF()
        if h >= 0 and s > 0:
            self._h = h % 1.0
        if v > 0:
            self._s = s
        self._v = v
        self.update()

    def color(self) -> QColor:
        return QColor.fromRgb(QColor.fromHsvF(self._h, self._s, self._v).rgb())

    def _set(self, h: float, s: float, v: float):
        self._h, self._s, self._v = h % 1.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, v))
        self.update()
        self.changed.emit(self.color())

    def _turn(self, h: float):
        """Cambia la tinta. Su bianco, grigi e nero non si vedrebbe: il colore diventa vivo."""
        if self.is_neutral():
            self._set(h, 1.0, self._v if self._v >= 0.03 else 1.0)
        else:
            self._set(h, self._s, self._v)  # Un bianco appena caldo resta tenue

    def is_neutral(self) -> bool:
        """Bianco, grigio o nero: la tinta non si vede."""
        c = self.color()
        return c.red() == c.green() == c.blue()

    def value(self, part: int) -> float:
        """Tinta, vivacità o luminosità, da 0 a 1."""
        return (self._h, self._s, self._v)[part]

    def set_value(self, part: int, x: float):
        x = max(0.0, min(1.0, x))
        if part == self.HUE:
            self._set(min(x, 0.99999), self._s, self._v)  # In fondo al cursore non si torna all'inizio
        else:
            self._set(self._h, x if part == self.SAT else self._s, x if part == self.VAL else self._v)

    def can_change(self, part: int) -> bool:
        """Falso se quel valore non cambierebbe il colore: la tinta di un grigio, la vivacità del nero."""
        if part == self.HUE:
            return not self.is_neutral()
        return part == self.VAL or self.color().value() > 0

    def nudge(self, part: int, steps: int):
        """
        Sposta un valore del minimo che cambia davvero il colore, `steps` volte (negativo = indietro). Il passo non è
        fisso: un colore ha solo 256 livelli di rosso, verde e blu, e nei colori tenui o scuri uno scatto è più largo.
        """
        if not self.can_change(part):
            return
        tiny = math.copysign(1 / 7200.0 if part == self.HUE else 1 / 2040.0, steps)
        hsv = [self._h, self._s, self._v]

        def put(x: float) -> int:
            hsv[part] = x % 1.0 if part == self.HUE else max(0.0, min(1.0, x))
            return QColor.fromHsvF(*hsv).rgb()

        for _ in range(abs(steps)):
            start, x = put(hsv[part]), hsv[part]
            for _try in range(7200):
                x += tiny
                if put(x) != start:
                    same = x - tiny
                    for _half in range(6):  # Il primo colore diverso, senza saltarne uno vicinissimo
                        mid = (same + x) / 2.0
                        if put(mid) == start:
                            same = mid
                        else:
                            x = mid
                    put(x)
                    break
                if part != self.HUE and hsv[part] in (0.0, 1.0):
                    break
            self._settle(hsv, part, tiny)
        self._set(*hsv)

    def _settle(self, hsv: List[float], part: int, tiny: float):
        """
        Porta il valore a quello proprio del colore ottenuto, non al bordo appena superato: così tornando indietro
        si rivedono gli stessi numeri. Se quello proprio darebbe un altro colore, sta a metà tra i due bordi.
        """
        if part != self.HUE and hsv[part] in (0.0, 1.0):
            return
        rgb, edge = QColor.fromHsvF(*hsv).rgb(), hsv[part]
        own = QColor.fromRgb(rgb).getHsvF()[part]
        if own >= 0:
            hsv[part] = own % 1.0 if part == self.HUE else own
            if QColor.fromHsvF(*hsv).rgb() == rgb:
                return
        n = 0
        for n in range(1, 7200):
            x = edge + tiny * n
            if part != self.HUE and not 0.0 <= x <= 1.0:
                break
            hsv[part] = x % 1.0 if part == self.HUE else x
            if QColor.fromHsvF(*hsv).rgb() != rgb:
                break
        hsv[part] = edge + tiny * ((n - 1) // 2)
        if part == self.HUE:
            hsv[part] %= 1.0

    # ---------- Geometria ----------
    def _square(self) -> QRectF:
        half = (self.SIDE / 2.0 - self.RING - 7) / math.sqrt(2)
        c = self.SIDE / 2.0
        return QRectF(c - half, c - half, 2 * half, 2 * half)

    def _angle_at(self, pos: QPointF) -> float:
        """Angolo di un punto attorno al centro, in giri come la tinta."""
        c = self.SIDE / 2.0
        return math.atan2(c - pos.y(), pos.x() - c) / (2 * math.pi)

    def _pick_at(self, pos: QPointF):
        sq = self._square()
        self._set(self._h, (pos.x() - sq.left()) / sq.width(), 1.0 - (pos.y() - sq.top()) / sq.height())

    def _handle_at(self) -> QPointF:
        """Dove sta il cerchietto del quadrato."""
        sq = self._square()
        return QPointF(sq.left() + self._s * sq.width(), sq.bottom() - self._v * sq.height())

    # ---------- Mouse e tastiera ----------
    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        pos, c = event.position(), self.SIDE / 2.0
        dist = math.hypot(pos.x() - c, pos.y() - c)
        if self._square().adjusted(-4, -4, 4, 4).contains(pos):
            self._drag = "square"
        elif c - self.RING - 5 <= dist <= c + 2:
            self._drag = "ring"
        else:
            return
        slow = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if self._drag == "ring":
            self._angle = self._angle_at(pos)
            if not slow:
                self._turn(self._angle)
            return
        at = self._fine.start(event, self._handle_at())
        if not slow:
            self._pick_at(at)

    def mouseMoveEvent(self, event):
        if self._drag == "ring":
            angle = self._angle_at(event.position())
            delta = (angle - self._angle + 0.5) % 1.0 - 0.5  # La strada più corta, anche passando dal rosso
            self._angle = angle
            slow = event.modifiers() & Qt.KeyboardModifier.ShiftModifier
            if delta:
                self._turn(self._h + delta * (FineDrag.SLOW if slow else 1.0))
        elif self._drag:
            self._pick_at(self._fine.move(event, self._handle_at()))

    def mouseReleaseEvent(self, event):
        self._drag = ""

    def keyPressEvent(self, event):
        moves = {Qt.Key.Key_Left: (self.SAT, -1), Qt.Key.Key_Right: (self.SAT, 1),
                 Qt.Key.Key_Up: (self.VAL, 1), Qt.Key.Key_Down: (self.VAL, -1),
                 Qt.Key.Key_PageUp: (self.HUE, 1), Qt.Key.Key_PageDown: (self.HUE, -1)}
        move = moves.get(event.key())
        if move is None:
            super().keyPressEvent(event)
            return
        self.nudge(move[0], move[1] * (10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1))

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.update()

    # ---------- Disegno ----------
    def _ring(self) -> QPixmap:
        dpr = self.devicePixelRatioF()
        if self._ring_pm is None or self._ring_pm.devicePixelRatio() != dpr:
            pm = QPixmap(round(self.SIDE * dpr), round(self.SIDE * dpr))
            pm.setDevicePixelRatio(dpr)
            pm.fill(Qt.GlobalColor.transparent)
            c = QPointF(self.SIDE / 2.0, self.SIDE / 2.0)
            grad = QConicalGradient(c, 0)
            for i in range(13):
                grad.setColorAt(i / 12.0, QColor.fromHsvF((i / 12.0) % 1.0, 1.0, 1.0))
            p = QPainter(pm)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setPen(QPen(QBrush(grad), self.RING))
            r = self.SIDE / 2.0 - self.RING / 2.0 - 1
            p.drawEllipse(c, r, r)
            p.end()
            self._ring_pm = pm
        return self._ring_pm

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.drawPixmap(0, 0, self._ring())
        sq = self._square()
        across = QLinearGradient(sq.topLeft(), sq.topRight())
        across.setColorAt(0, QColor(Qt.GlobalColor.white))
        across.setColorAt(1, QColor.fromHsvF(self._h, 1.0, 1.0))
        down = QLinearGradient(sq.topLeft(), sq.bottomLeft())
        down.setColorAt(0, QColor(0, 0, 0, 0))
        down.setColorAt(1, QColor(0, 0, 0, 255))
        p.fillRect(sq, across)
        p.fillRect(sq, down)
        if self.hasFocus():
            p.setPen(QPen(QColor(THEME["accent_text"]), 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(sq.adjusted(-2.5, -2.5, 2.5, 2.5))
        c, r = self.SIDE / 2.0, self.SIDE / 2.0 - self.RING / 2.0 - 1
        a = self._h * 2 * math.pi
        draw_handle(p, QPointF(c + r * math.cos(a), c - r * math.sin(a)), self.RING / 2.0 - 3,
                    QColor.fromHsvF(self._h, 1.0, 1.0))
        draw_handle(p, QPointF(sq.left() + self._s * sq.width(), sq.bottom() - self._v * sq.height()), 6, self.color())
        p.end()


class ColorSlider(QWidget):
    """Cursore di tinta, vivacità o luminosità di una ruota: la striscia mostra i colori che si otterrebbero."""
    BAR, HANDLE = 12, 7

    def __init__(self, wheel: ColorWheel, part: int, name: str, parent=None):
        super().__init__(parent)
        self.wheel, self.part = wheel, part
        self._fine = FineDrag()
        self.setFixedHeight(22)
        self.setMinimumWidth(160)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(name)

    def _track(self) -> QRectF:
        m = self.HANDLE + 2.0
        return QRectF(m, (self.height() - self.BAR) / 2.0, self.width() - 2 * m, self.BAR)

    def _handle_at(self) -> QPointF:
        t = self._track()
        return QPointF(t.left() + self.wheel.value(self.part) * t.width(), t.center().y())

    def _pick_at(self, pos: QPointF):
        t = self._track()
        self.wheel.set_value(self.part, (pos.x() - t.left()) / t.width())

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        at = self._fine.start(event, self._handle_at())
        if not event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self._pick_at(at)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._pick_at(self._fine.move(event, self._handle_at()))

    def keyPressEvent(self, event):
        step = {Qt.Key.Key_Left: -1, Qt.Key.Key_Down: -1, Qt.Key.Key_Right: 1, Qt.Key.Key_Up: 1}.get(event.key())
        if step is None:
            super().keyPressEvent(event)
            return
        self.wheel.nudge(self.part, step * (10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1))

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if not self.isEnabled():
            p.setOpacity(0.35)
        t = self._track()
        grad = QLinearGradient(t.topLeft(), t.topRight())
        hsv = [self.wheel.value(i) for i in range(3)]
        stops = 12 if self.part == ColorWheel.HUE else 1
        for i in range(stops + 1):
            hsv[self.part] = i / stops if self.part != ColorWheel.HUE else (i / stops) % 1.0
            grad.setColorAt(i / stops, QColor.fromHsvF(*hsv))
        p.setPen(QPen(QColor(THEME["accent_text"] if self.hasFocus() else THEME["line"]), 1.5 if self.hasFocus() else 1.0))
        p.setBrush(QBrush(grad))
        p.drawRoundedRect(t, 3, 3)
        draw_handle(p, self._handle_at(), self.HANDLE - 1, self.wheel.color())
        p.end()


# ================= CONTAGOCCE =================
class _PickOverlay(QWidget):
    """Fotografia di uno schermo a tutto schermo, con la lente accanto al puntatore: un clic prende il colore."""
    picked = pyqtSignal(QColor)
    cancelled = pyqtSignal()
    CELLS, ZOOM = 11, 11  # Pixel dentro la lente e quanto si vedono grandi

    def __init__(self, shot: QPixmap, geometry: QRect, parent: QWidget):
        super().__init__(parent, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)
        self.setWindowTitle("Contagocce")
        self.setGeometry(geometry)
        self._shot = shot
        self._image = shot.toImage()
        self._pos: Optional[QPoint] = None
        here = QCursor.pos()
        if geometry.contains(here):
            self._pos = here - geometry.topLeft()

    def _pixel(self, pos: QPoint) -> QPoint:
        img = self._image
        return QPoint(max(0, min(img.width() - 1, int(pos.x() * img.width() / max(1, self.width())))),
                      max(0, min(img.height() - 1, int(pos.y() * img.height() / max(1, self.height())))))

    def color_at(self, pos: QPoint) -> QColor:
        return QColor.fromRgb(self._image.pixelColor(self._pixel(pos)).rgb())

    def _lens(self, pos: QPoint) -> QRect:
        """Riquadro della lente con la scritta: in basso a destra del puntatore, dall'altro lato vicino ai bordi."""
        w, h = self.CELLS * self.ZOOM, self.CELLS * self.ZOOM + 24
        x = pos.x() + 22 if pos.x() + 22 + w < self.width() else pos.x() - 22 - w
        y = pos.y() + 22 if pos.y() + 22 + h < self.height() else pos.y() - 22 - h
        return QRect(x, y, w, h)

    def _move_lens(self, pos: Optional[QPoint]):
        for at in (self._pos, pos):
            if at is not None:
                self.update(self._lens(at).adjusted(-3, -3, 3, 3))
        self._pos = pos

    def mouseMoveEvent(self, event):
        self._move_lens(event.position().toPoint())

    def leaveEvent(self, event):
        self._move_lens(None)  # Il puntatore è passato su un altro schermo

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.picked.emit(self.color_at(event.position().toPoint()))
        else:
            self.cancelled.emit()

    def keyPressEvent(self, event):
        event.accept()  # Nessun tasto deve arrivare alla finestra dei colori, che adesso non si vede
        if event.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()

    def closeEvent(self, event):
        super().closeEvent(event)
        self.cancelled.emit()

    def paintEvent(self, event):
        p = QPainter(self)
        p.drawPixmap(self.rect(), self._shot, self._shot.rect())
        if self._pos is None:
            return
        lens = self._lens(self._pos)
        px, half = self._pixel(self._pos), self.CELLS // 2
        color = self.color_at(self._pos)
        p.fillRect(lens, QColor(THEME["panel"]))
        for j in range(self.CELLS):
            for i in range(self.CELLS):
                at = QPoint(px.x() + i - half, px.y() + j - half)
                if self._image.rect().contains(at):
                    p.fillRect(lens.x() + i * self.ZOOM, lens.y() + j * self.ZOOM, self.ZOOM, self.ZOOM,
                               self._image.pixelColor(at))
        mid = QRect(lens.x() + half * self.ZOOM, lens.y() + half * self.ZOOM, self.ZOOM, self.ZOOM)
        p.setPen(QColor(Qt.GlobalColor.black))
        p.drawRect(mid.adjusted(-1, -1, 0, 0))
        p.setPen(QColor(Qt.GlobalColor.white))
        p.drawRect(mid.adjusted(-2, -2, 1, 1))
        p.setPen(QColor(THEME["text"]))
        p.setFont(ui_font(12))
        p.drawText(lens.adjusted(0, self.CELLS * self.ZOOM, 0, 0), Qt.AlignmentFlag.AlignCenter, color.name().upper())
        p.setPen(QColor(THEME["outline"]))
        p.drawRect(lens.adjusted(0, 0, -1, -1))
        p.end()


class ScreenPicker(QObject):
    """Contagocce su tutti gli schermi. `finished` porta il colore preso, o None se si è annullato."""
    finished = pyqtSignal(object)

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self._overlays: List[_PickOverlay] = []
        self._done = False

    @staticmethod
    def _grab(screen) -> QPixmap:
        return screen.grabWindow(0)

    def start(self) -> bool:
        """Falso se lo schermo non si può fotografare."""
        shots = [(s.geometry(), self._grab(s)) for s in QApplication.screens()]  # Prima tutte, poi le finestre sopra
        for geometry, shot in shots:
            if shot.isNull():
                continue
            overlay = _PickOverlay(shot, geometry, self.parent())
            overlay.picked.connect(self._end)
            overlay.cancelled.connect(lambda: self._end(None))
            self._overlays.append(overlay)
        for overlay in self._overlays:
            overlay.show()
            overlay.raise_()
        if self._overlays:
            front = next((o for o in self._overlays if o._pos is not None), self._overlays[0])
            front.activateWindow()
            front.setFocus()
        return bool(self._overlays)

    def _end(self, color: Optional[QColor]):
        if self._done:
            return
        self._done = True
        for overlay in self._overlays:
            overlay.hide()
            overlay.deleteLater()
        self.finished.emit(color)


# ================= CAMPI =================
class _NumberField(QSpinBox):
    """Casella numerica: Invio conferma il numero senza chiudere la finestra."""

    def __init__(self, hi: int, suffix: str = "", parent=None):
        super().__init__(parent)
        self.setRange(0, hi)
        self.setSuffix(suffix)
        self.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)

    def keyPressEvent(self, event):
        super().keyPressEvent(event)
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            event.accept()


class _HexField(QLineEdit):
    """Codice «#RRGGBB»: si può incollare; Invio conferma senza chiudere la finestra."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("TextField")

    def keyPressEvent(self, event):
        super().keyPressEvent(event)
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.selectAll()
            event.accept()


class _BeforeAfter(QAbstractButton):
    """Il colore di adesso sopra e quello di prima sotto; un clic torna a quello di prima."""

    def __init__(self, before: QColor, parent=None):
        super().__init__(parent)
        self.before, self.now = QColor(before), QColor(before)
        self.setFixedHeight(64)
        self.setMouseTracking(True)
        self.setToolTip("Clic su «Prima»: torna al colore di partenza")
        self.setAccessibleName("Torna al colore di prima")

    def hitButton(self, pos: QPoint) -> bool:
        return self.rect().contains(pos) and pos.y() >= self.height() // 2  # «Adesso» non si preme: si perderebbe

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        self.setCursor(Qt.CursorShape.PointingHandCursor if self.hitButton(event.position().toPoint())
                       else Qt.CursorShape.ArrowCursor)

    def set_now(self, c: QColor):
        self.now = QColor(c)
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(150, 64)

    def paintEvent(self, event):
        p = QPainter(self)
        r = self.rect()
        half = r.height() // 2
        p.setFont(ui_font(11))
        for box, c, text in ((QRect(0, 0, r.width(), half), self.now, "Adesso"),
                             (QRect(0, half, r.width(), r.height() - half), self.before, "Prima")):
            if c.alpha() < 255:
                paint_checker(p, box)
            p.fillRect(box, c)
            # Scritta scura o chiara secondo il colore che si vede davvero (sulla scacchiera, chiara)
            light = QColor(THEME["checker_light"]).lightnessF() * (1 - c.alphaF())
            lum = (0.299 * c.redF() + 0.587 * c.greenF() + 0.114 * c.blueF()) * c.alphaF() + light
            p.setPen(QColor(Qt.GlobalColor.black if lum > 0.5 else Qt.GlobalColor.white))
            p.drawText(box.adjusted(8, 0, -8, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
        p.setPen(QColor(THEME["accent_text"] if self.hasFocus() else THEME["line"]))
        p.drawRect(r.adjusted(0, 0, -1, -1))
        p.end()


# ================= FINESTRA =================
class ColorDialog(QDialog):
    """
    Sceglie un colore: `color_changed` a ogni prova (per l'anteprima sulla pagina), `color()` alla fine.
    I preferiti cambiano subito e `favorites_changed` li porta a chi li salva, anche se poi si annulla.
    """
    color_changed = pyqtSignal(QColor)
    favorites_changed = pyqtSignal(list)

    def __init__(self, initial: QColor, title: str, parent: Optional[QWidget] = None, favorites: Sequence[QColor] = (),
                 project: Sequence[QColor] = (), alpha: bool = False):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._alpha = alpha
        self._favorites = [QColor(c) for c in favorites]
        self._picking = False  # Il contagocce è in uso: la finestra non si vede
        self._color = QColor(initial)
        if not alpha or initial.alpha() == 0:
            self._color.setAlpha(255)  # Da «Nessuno» si riparte pieni, se no non si vedrebbe niente
        self._touched = False
        self._syncing = False
        self._typing = False  # Si sta scrivendo il codice: il testo non si tocca
        self._chips: List[QToolButton] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 10)
        lay.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(16)
        self.wheel = ColorWheel()
        self.wheel.changed.connect(self._from_wheel)
        top.addWidget(self.wheel, 0, Qt.AlignmentFlag.AlignTop)
        top.addLayout(self._build_fields(initial), 1)
        lay.addLayout(top)

        # Una riga per comando: nome a sinistra, tutto allineato (la finestra deve stare anche in uno schermo basso)
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(3)
        grid.setColumnStretch(1, 1)
        self.sliders = []
        for row, (part, name, off) in enumerate((
                (ColorWheel.HUE, "Tinta", "Bianco, grigi e nero non hanno tinta: scegline una sull'anello"),
                (ColorWheel.SAT, "Vivacità", "Il nero non può essere più vivo: alza prima la luminosità"),
                (ColorWheel.VAL, "Luminosità", ""))):
            slider = ColorSlider(self.wheel, part, name)
            grid.addWidget(self._label(name), row, 0)
            grid.addWidget(slider, row, 1)
            grid.addLayout(self._build_steps(slider, name, off), row, 2)
            self.sliders.append(slider)
        hint = QLabel("Shift mentre trascini: più lento e preciso, anche sulla ruota")
        hint.setObjectName("Hint")
        grid.addWidget(hint, 3, 1, 1, 2)
        self.fav_grid = self._chip_grid()
        self.btn_star = QToolButton()
        self.btn_star.setObjectName("SoftButton")
        self.btn_star.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.btn_star.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_star.clicked.connect(lambda: self._toggle_favorite(self._color))
        self.lbl_no_fav = QLabel("Nessuno ancora: scegli un colore e premi «Aggiungi».")
        self.lbl_no_fav.setObjectName("Hint")
        favorites_box = QVBoxLayout()
        favorites_box.addLayout(self.fav_grid)
        favorites_box.addWidget(self.lbl_no_fav)
        grid.addWidget(self._label("Preferiti"), 4, 0)
        grid.addLayout(favorites_box, 4, 1)
        grid.addWidget(self.btn_star, 4, 2, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        for row, name, tip, colors in ((5, "Rapidi", "Colori rapidi", [QColor(c) for c in SWATCHES]),
                                       (6, "Nel progetto", "Colori già usati in questo progetto",
                                        [self._usable(c) for c in project])):
            if colors:
                lbl = self._label(name)
                lbl.setToolTip(tip)
                grid.addWidget(lbl, row, 0)
                chips = self._chip_grid()
                for i, c in enumerate(colors[:CHIP_COLUMNS]):
                    chips.addWidget(self._add_chip(c), 0, i)
                grid.addLayout(chips, row, 1, 1, 2)
        lay.addLayout(grid)

        foot = QHBoxLayout()
        foot.setContentsMargins(0, 2, 0, 0)
        self.lbl_full = QLabel("Preferiti pieni: clic destro su un colore per toglierlo.")
        self.lbl_full.setObjectName("Hint")
        foot.addWidget(self.lbl_full)
        foot.addStretch()
        cancel, ok = QPushButton("Annulla"), QPushButton("OK")
        cancel.setObjectName("Ghost")
        ok.setObjectName("Primary")
        ok.setDefault(True)
        for b, slot in ((cancel, self.reject), (ok, self.accept)):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(slot)
            foot.addWidget(b)
        lay.addLayout(foot)

        self._fill_favorites()
        self._sync()
        self.wheel.setFocus()
        lay.setSizeConstraint(QVBoxLayout.SizeConstraint.SetFixedSize)  # Segue le righe dei preferiti

    # ---------- Costruzione ----------
    @staticmethod
    def _label(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("FieldLabel")
        return lbl

    def _build_steps(self, slider: ColorSlider, name: str, off: str) -> QHBoxLayout:
        """− valore +: ogni clic è il ritocco più piccolo possibile, tenendo premuto continua."""
        row = QHBoxLayout()
        row.setSpacing(2)
        slider.off_tip = off
        slider.lbl_value = QLabel()
        slider.lbl_value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        slider.lbl_value.setFixedWidth(50)
        slider.steps = []
        for icon, step, word in (("minus", -1, "meno"), ("plus", 1, "più")):
            b = QToolButton()
            b.setObjectName("SoftButton")
            b.setIcon(make_icon(icon, THEME["text"], 14))
            b.setFixedSize(24, 24)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setAccessibleName(f"{name}: {word}")
            b.setAutoRepeat(True)
            b.setAutoRepeatDelay(350)
            b.setAutoRepeatInterval(60)
            b.clicked.connect(lambda _c=False, n=step, s=slider: self.wheel.nudge(s.part, n))
            slider.steps.append(b)
        row.addWidget(slider.steps[0])
        row.addWidget(slider.lbl_value)
        row.addWidget(slider.steps[1])
        return row

    def _sync_sliders(self):
        for s in self.sliders:
            v = self.wheel.value(s.part)
            text = f"{v * 360:.1f}°" if s.part == ColorWheel.HUE else f"{v * 100:.1f}%"
            s.lbl_value.setText(text.replace(".", ","))
            on = self.wheel.can_change(s.part)
            s.setEnabled(on)
            s.setToolTip("Shift mentre trascini: più lento e preciso.\nFrecce: un passo alla volta (con Shift 10)" if on
                         else s.off_tip)
            for b, end in zip(s.steps, (0.0, 1.0)):
                b.setEnabled(on and (s.part == ColorWheel.HUE or v != end))  # La tinta gira e non ha un limite
                b.setToolTip("Il ritocco più piccolo possibile (tieni premuto per continuare)" if on else s.off_tip)
            s.update()

    @staticmethod
    def _chip_grid() -> QGridLayout:
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(4)
        grid.setColumnStretch(CHIP_COLUMNS, 1)
        return grid

    def _build_fields(self, initial: QColor) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(8)
        self.compare = _BeforeAfter(initial)
        self.compare.clicked.connect(lambda: self._set(self.compare.before))
        col.addWidget(self.compare)
        self.btn_pick = QToolButton()
        self.btn_pick.setObjectName("SoftButton")
        self.btn_pick.setIcon(make_icon("eyedropper", THEME["text"], 16))
        self.btn_pick.setText("Contagocce")
        self.btn_pick.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.btn_pick.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pick.setToolTip("Prende un colore da qualsiasi punto dello schermo (Esc annulla)")
        self.btn_pick.clicked.connect(self._pick_from_screen)
        col.addWidget(self.btn_pick)

        def label(text: str, buddy: QWidget) -> QLabel:
            lbl = self._label(text)
            buddy.setAccessibleName(text)
            return lbl

        grid = QGridLayout()
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(4)
        self.edit_hex = _HexField()
        self.edit_hex.setToolTip("Codice del colore, per esempio #FF9500: si può anche incollare")
        self.edit_hex.textEdited.connect(self._from_hex)
        self.edit_hex.editingFinished.connect(self._sync)  # Un codice a metà torna quello vero
        grid.addWidget(label("Codice", self.edit_hex), 0, 0)
        grid.addWidget(self.edit_hex, 0, 1, 1, 3)
        self.spins = []
        for i, name in enumerate(("Rosso", "Verde", "Blu")):
            spin = _NumberField(255)
            spin.setFixedWidth(50)
            spin.valueChanged.connect(self._from_rgb)
            grid.addWidget(label(name, spin), 1, i + 1, Qt.AlignmentFlag.AlignHCenter)
            grid.addWidget(spin, 2, i + 1)
            self.spins.append(spin)
        col.addLayout(grid)

        self.slider_alpha = QSlider(Qt.Orientation.Horizontal)
        self.slider_alpha.setRange(0, 100)
        self.slider_alpha.setCursor(Qt.CursorShape.PointingHandCursor)
        self.spin_alpha = _NumberField(100, "%")
        self.spin_alpha.setFixedWidth(50)
        self.slider_alpha.valueChanged.connect(self._from_alpha)
        self.spin_alpha.valueChanged.connect(self._from_alpha)
        if self._alpha:
            row = QHBoxLayout()
            row.setSpacing(6)
            row.addWidget(label("Opacità", self.slider_alpha))
            row.addWidget(self.slider_alpha, 1)
            row.addWidget(self.spin_alpha)
            self.spin_alpha.setAccessibleName("Opacità")
            col.addLayout(row)
        else:
            for w in (self.slider_alpha, self.spin_alpha):
                w.setParent(self)
                w.hide()
        col.addStretch()
        return col

    def _add_chip(self, c: QColor) -> QToolButton:
        chip = color_chip(swatch_icon(c, 18), color_name(c))
        chip.setAccessibleName(color_name(c))
        chip.setCheckable(True)
        chip.color = QColor(c)
        chip.clicked.connect(lambda: self._set(chip.color))
        self._chips.append(chip)
        return chip

    # ---------- Valore ----------
    def color(self) -> QColor:
        return QColor(self._color)

    def touched(self) -> bool:
        """Vero se l'utente ha scelto un colore, anche uguale a quello di partenza."""
        return self._touched

    def _set(self, c: QColor):
        """Un colore scelto dall'utente, da qualunque comando."""
        c = QColor(c)
        if not self._alpha:
            c.setAlpha(255)
        changed = c.rgba() != self._color.rgba() or not self._touched
        self._touched = True
        self._color = c
        self._sync()
        if changed:
            self.color_changed.emit(QColor(c))

    def _set_rgb(self, c: QColor):
        """Come `_set`, ma tiene l'opacità di adesso (da trasparente si riparte pieni, se no non si vedrebbe niente)."""
        c = QColor(c)
        c.setAlpha(self._color.alpha() or 255)
        self._set(c)

    def _from_wheel(self, c: QColor):
        self._set_rgb(c)

    def _from_hex(self, text: str):
        c = parse_hex(text)
        if c is not None:
            self._typing = True
            self._set_rgb(c)
            self._typing = False

    def _from_rgb(self, *_):
        if not self._syncing:
            self._set_rgb(QColor(*(s.value() for s in self.spins)))

    def _from_alpha(self, percent: int):
        if not self._syncing:
            c = QColor(self._color)
            c.setAlpha(round(percent * 2.55))
            self._set(c)

    def _sync(self):
        """Tutti i comandi mostrano il colore attuale, senza emettere niente."""
        self._syncing = True
        c = self._color
        self.wheel.set_color(c)
        self._sync_sliders()
        self.compare.set_now(c)
        if not self._typing:
            self.edit_hex.setText(c.name().upper())
        for spin, v in zip(self.spins, (c.red(), c.green(), c.blue())):
            spin.setValue(v)
        percent = round(c.alphaF() * 100)
        self.slider_alpha.setValue(percent)
        self.spin_alpha.setValue(percent)
        for chip in self._chips:
            chip.setChecked(chip.color.rgba() == c.rgba())
        starred = self._favorite_index(c) >= 0
        full = not starred and len(self._favorites) >= MAX_FAVORITES
        self.btn_star.setIcon(make_icon("star_full" if starred else "star", THEME["text"], 16))
        self.btn_star.setText("Togli" if starred else "Aggiungi")
        self.btn_star.setEnabled(not full)
        self.btn_star.setToolTip("I preferiti sono pieni: togline uno per aggiungerne altri" if full
                                 else "Toglie questo colore dai preferiti" if starred
                                 else "Aggiunge questo colore ai preferiti: restano anche chiudendo l'app")
        self._syncing = False

    # ---------- Preferiti ----------
    def _favorite_index(self, c: QColor) -> int:
        return next((i for i, f in enumerate(self._favorites) if self._usable(f).rgba() == c.rgba()), -1)

    def _usable(self, c: QColor) -> QColor:
        """Il colore come lo prende questa finestra: pieno, se qui l'opacità non si sceglie."""
        return QColor(c) if self._alpha else QColor.fromRgb(c.rgb())

    def _toggle_favorite(self, c: QColor):
        i = self._favorite_index(c)
        if i >= 0:
            del self._favorites[i]
        elif len(self._favorites) < MAX_FAVORITES:
            self._favorites.append(QColor(c))
        else:
            return
        self._fill_favorites()
        self._sync()
        self.favorites_changed.emit([QColor(f) for f in self._favorites])

    def _fill_favorites(self):
        while self.fav_grid.count():
            chip = self.fav_grid.takeAt(0).widget()
            self._chips.remove(chip)
            chip.hide()
            chip.deleteLater()
        for i, c in enumerate(self._favorites):
            chip = self._add_chip(self._usable(c))
            chip.setToolTip(f"{color_name(chip.color)}\nClic destro per toglierlo dai preferiti")
            chip.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            chip.customContextMenuRequested.connect(lambda pos, b=chip: self._favorite_menu(b, pos))
            self.fav_grid.addWidget(chip, i // CHIP_COLUMNS, i % CHIP_COLUMNS)
        self.lbl_full.setVisible(len(self._favorites) >= MAX_FAVORITES)
        self.lbl_no_fav.setVisible(not self._favorites)

    def _favorite_menu(self, chip: QToolButton, pos: QPoint):
        color = QColor(chip.color)
        menu = QMenu(self)
        remove = menu.addAction("Togli dai preferiti")
        if menu.exec(chip.mapToGlobal(pos)) is remove:
            self._toggle_favorite(color)

    # ---------- Contagocce ----------
    def keyPressEvent(self, event):
        if self._picking:
            event.accept()  # Esc o Invio non devono chiudere una finestra che non si vede
            return
        super().keyPressEvent(event)

    def _pick_from_screen(self):
        self._picking = True
        self.btn_pick.setEnabled(False)
        # La finestra diventa trasparente e non si nasconde: nascosta, si chiuderebbe
        self.setWindowOpacity(0.0)
        QTimer.singleShot(150, self._start_picker)

    def _start_picker(self):
        if not self.isVisible():
            return
        picker = ScreenPicker(self)
        picker.finished.connect(self._picked_from_screen)
        try:
            started = picker.start()
        except Exception:
            self._picked_from_screen(None)  # La finestra deve tornare visibile in ogni caso
            raise
        if not started:
            self._picked_from_screen(None)
            self.btn_pick.setEnabled(False)
            self.btn_pick.setToolTip("Qui non si può leggere il colore dello schermo")

    def _picked_from_screen(self, color: Optional[QColor]):
        self._picking = False
        self.setWindowOpacity(1.0)
        self.btn_pick.setEnabled(True)
        self.activateWindow()
        if color is not None:
            self._set_rgb(color)
