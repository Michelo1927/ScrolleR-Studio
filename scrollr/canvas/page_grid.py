"""Pagine a scacchiera: una vista per pagina sulla stessa tela, disposte in griglia scorrevole."""
import math
import time
from typing import List, Optional

from PyQt6.QtCore import Qt, QEvent, QPoint, QPointF, QRectF, QSize, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QRegion
from PyQt6.QtWidgets import QApplication, QFrame, QGridLayout, QScrollArea, QToolTip, QWidget

from scrollr.canvas.scene import CollageScene
from scrollr.canvas.view import CanvasView, hold_hires, pan_bars_by, wheel_action
from scrollr.theme import THEME, ui_font

# Margini di ogni pagina sullo schermo, in pixel: in alto c'è l'etichetta "Pagina N"
SIDE_PX, TOP_PX, BOTTOM_PX = 7, 28, 10
GAP_PX = 28    # Spazio tra le colonne: lì stanno il «+» per aggiungere una pagina e la catena «a cavallo»
IMAGES_IDLE_MS = 350        # Tela ferma da tanto: si preparano le immagini delle pagine (vedi PageTileView.image)
IMAGES_MAX_PX = 40_000_000  # Pixel tenuti in tutto dalle immagini delle pagine (circa 160 MB)
OUTER_PX = 24  # Spazio libero minimo attorno alla griglia
FIT_PX = 70    # Fascia di sfondo attorno alla griglia adattata alla finestra (comoda da afferrare)


class PageTileView(CanvasView):
    """
    Vista fissa su una sola pagina della tela condivisa. La tela resta una striscia continua
    (le foto «a cavallo» si vedono spezzate tra le due pagine, come nel carosello pubblicato):
    cambia solo il modo di mostrarla. Zoom e scorrimento li gestisce la griglia.
    """

    FREE_PAN = False

    def __init__(self, scene: CollageScene, grid: "PageGridView", index: int):
        super().__init__(scene)
        self.grid = grid
        self.index = index
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        # Immagine della pagina com'è sullo schermo: (misura e zoom, immagine, foto che chiedono la versione nitida)
        self._image = None
        self._changed_at = 0.0  # Ultima modifica della pagina

    # ---------- Immagine pronta: spostando la griglia si copia quella ----------
    def _image_key(self) -> tuple:
        return self.grid.scale, self.width(), self.height(), self.devicePixelRatioF()

    def image_ready(self) -> bool:
        return self._image is not None and self._image[0] == self._image_key()

    def image_pixels(self) -> int:
        return round(self.width() * self.height() * self.devicePixelRatioF() ** 2)

    def forget_image(self):
        self._image = None
        self._changed_at = time.monotonic()

    def make_image(self) -> bool:
        """
        Prepara l'immagine della pagina, se non c'è già e se non è troppo grande. Mai mentre la pagina si sta
        disegnando: Qt chiuderebbe il disegno in corso e la pagina resterebbe vuota.
        """
        if self.image_ready():
            return True
        self._image = None
        if not self.grid.room_for(self):
            return False
        # Disegnandola non si caricano versioni nitide (la pagina può essere fuori dallo schermo): si segna
        # quali servirebbero, e si chiedono solo quando la pagina si vede
        sc = self.scene()
        hold, wanted = sc.hires_on_hold, sc.hires_wanted
        sc.hires_on_hold, sc.hires_wanted = True, set()
        self._making = True
        try:
            pm = self.viewport().grab()
        finally:
            self._making = False
            missing = sc.hires_wanted
            sc.hires_on_hold, sc.hires_wanted = hold, wanted
        self._image = (self._image_key(), pm, missing)
        return True

    def _ready_image(self):
        return (self._image[1], self.viewportTransform()) if self.image_ready() else None

    def _take_snap(self, visible):
        # Tutta la pagina, non solo la parte visibile: rimpicciolendo il resto entra nello schermo
        return self._ready_image() if self.make_image() else super()._take_snap(visible)

    def _drop_snap(self):
        # Lo zoom finisce per tutte le pagine insieme: una sola ancora «in zoom» lo farebbe ricominciare alle altre
        for tile in self.grid.tiles:
            tile._snap_timer.stop()
            CanvasView._drop_snap(tile)

    def is_changing(self) -> bool:
        """La pagina è appena cambiata (o c'è un video in riproduzione): la sua immagine durerebbe un attimo."""
        return time.monotonic() - self._changed_at <= 0.3

    def on_screen(self) -> bool:
        return not self.viewport().visibleRegion().isEmpty()

    def start_snap(self):
        """Pagina entrata nello schermo durante uno zoom continuo: da qui in poi si ingrandisce la sua immagine."""
        if self._snap is None and self.make_image():
            self._snap = self._ready_image()
            self._snap_timer.start()

    _making = False

    def viewportEvent(self, event):
        # Griglia in movimento: ogni pagina che entra si copia dalla sua immagine invece di ridisegnarla.
        # L'immagine si usa solo se c'è già: prepararla qui, a disegno iniziato, lascerebbe la pagina vuota
        # (vedi PageGridView.prepare_visible)
        if event.type() == QEvent.Type.Paint and not self._making and not self.hold_paint and self._snap is None \
                and self.grid.moving() and self.image_ready():
            sc = self.scene()
            if sc.frame_meter is not None:
                sc.frame_meter.painted()
            sc.hires_wanted |= self._image[2]
            painter = QPainter(self.viewport())
            painter.setClipRegion(event.region())
            painter.drawPixmap(0, 0, self._image[1])
            painter.end()
            return True
        return super().viewportEvent(event)

    def page_rect(self) -> QRectF:
        sc = self.scene()
        return QRectF(self.index * sc.frame_w, 0, sc.frame_w, sc.frame_h)

    def apply_scale(self, s: float):
        self._image = None  # Era della misura di prima: non serve più, e occuperebbe memoria
        rect = self.page_rect().adjusted(-SIDE_PX / s, -TOP_PX / s, SIDE_PX / s, BOTTOM_PX / s)
        self.setSceneRect(rect)
        self.resetTransform()
        self.scale(s, s)
        self.setFixedSize(math.ceil(rect.width() * s), math.ceil(rect.height() * s))
        self.centerOn(rect.center())

    # Zoom e scorrimento sono quelli della griglia
    def current_scale(self) -> float:
        return self.grid.scale

    def zoom_by(self, factor: float, under_mouse: bool = True):
        self.grid.zoom_by(factor)

    def _wheel_zoom(self, factor: float, event):
        self.grid.zoom_at(factor, event.globalPosition())

    def _pinch_zoom(self, factor: float, event):
        self.grid.zoom_at(factor, event.globalPosition())

    def fit_to(self, rect: QRectF):
        self.grid.fit()

    def _pan_bars(self):
        return self.grid.horizontalScrollBar(), self.grid.verticalScrollBar()

    def _pan_owner(self):
        return self.grid

    def _only_page(self):
        return self.index

    def _paint_uncovered(self, region: QRegion):
        # Attorno alla pagina c'è solo lo sfondo (i margini restano di pochi pixel a ogni zoom)
        page = self.viewportTransform().mapRect(self.page_rect()).toAlignedRect().adjusted(2, 2, -2, -2)
        if not region.intersects(page):
            painter = QPainter(self.viewport())
            painter.setClipRegion(region)
            painter.fillRect(region.boundingRect(), QColor(THEME["backdrop"]))
            painter.end()
            return
        super()._paint_uncovered(region)

    def drawForeground(self, painter: QPainter, rect: QRectF):
        super().drawForeground(painter, rect)
        sc = self.scene()
        if sc.is_exporting or sc.clean_render:
            return
        # Fuori dalla pagina si vedrebbero i bordi delle pagine vicine: coperti del tutto dallo sfondo
        # La copertura è allineata ai pixel dello schermo, così sui bordi non restano filini sfumati
        page = self.page_rect()
        dev = painter.worldTransform().mapRect(page)
        page_px = QRectF(QPointF(round(dev.left()), round(dev.top())), QPointF(round(dev.right()), round(dev.bottom())))
        top_left = page_px.topLeft()
        painter.save()
        painter.resetTransform()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        # Quattro fasce attorno alla pagina (più veloce di un percorso «vista meno pagina»)
        vp = QRectF(self.viewport().rect()).adjusted(-2, -2, 2, 2)
        back = QColor(THEME["backdrop"])
        painter.fillRect(QRectF(vp.left(), vp.top(), vp.width(), page_px.top() - vp.top()), back)
        painter.fillRect(QRectF(vp.left(), page_px.bottom(), vp.width(), vp.bottom() - page_px.bottom()), back)
        painter.fillRect(QRectF(vp.left(), page_px.top(), page_px.left() - vp.left(), page_px.height()), back)
        painter.fillRect(QRectF(page_px.right(), page_px.top(), vp.right() - page_px.right(), page_px.height()), back)
        if self.index == sc.active_page and sc.num_frames > 1:
            sc.paint_current_outline(painter, page_px)  # Pagina corrente: filo staccato dalla pagina
        empty = sc.empty_pages() if sc.num_frames > 1 else set()
        if self.index in empty and len(empty) < sc.num_frames:  # Pagina vuota (se non lo è tutta la tela)
            sc.paint_empty_page(painter, page_px, self.index)
        # Etichetta e pulsanti della pagina, in pixel dello schermo: solo se si ridisegna sopra la pagina
        if rect.top() < page.top():
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            painter.setFont(ui_font(11))
            sc.draw_page_label(painter, QPointF(top_left.x() + 1, top_left.y() - 10), self.index,
                               sc.label_room(self.index, page_px.width()))
            sc.paint_page_controls(painter, self.viewportTransform(), self.index)
        painter.restore()


class _GridContainer(QWidget):
    """
    Contenitore delle pagine. È opaco (dipinge da sé il fondo): così, scorrendo, Qt sposta i pixel già
    disegnati e ridisegna solo la striscia che entra; con lo sfondo dal foglio di stile ridisegnerebbe
    ogni volta tutte le pagine visibili.
    A metà dello spazio tra due pagine, centrati in altezza, disegna il «+» per aggiungerne una e subito sotto la catena
    per unirle «a cavallo».
    """

    def __init__(self, grid: "PageGridView"):
        super().__init__()
        self.grid = grid
        self._hover = None
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setMouseTracking(True)

    def controls(self) -> list:
        """(tipo, pagina, riquadro, utilizzabile) nello spazio a destra di ogni pagina (e a sinistra della prima)."""
        sc = self.grid._scene
        tiles = self.grid.tiles
        out = []
        if not tiles or sc.clean_render:
            return out
        n = len(tiles)
        can_add = sc.max_pages > 1
        cross = sc.cross_mode()
        for t in tiles:
            # Bordi veri della pagina nel contenitore: il «+» e la catena stanno a metà dello spazio tra due
            # pagine (anche dopo l'ultima colonna, dove starebbe la pagina seguente)
            page = t.page_rect()
            left = t.viewport().mapTo(self, t.mapFromScene(page.topLeft()))
            right = t.viewport().mapTo(self, t.mapFromScene(page.bottomRight()))
            cx = right.x() + SIDE_PX + GAP_PX / 2
            nxt = tiles[t.index + 1] if t.index + 1 < n else None
            if nxt is not None and nxt.geometry().top() == t.geometry().top():  # Pagina dopo nella stessa riga
                cx = (right.x() + nxt.viewport().mapTo(self, nxt.mapFromScene(nxt.page_rect().topLeft())).x()) / 2
            mid = (left.y() + right.y()) / 2
            if can_add:
                out.append(("add", t.index + 1, QRectF(cx - 9, mid - 22, 18, 18), n < sc.max_pages))
                if t.index == 0:
                    lx = left.x() - SIDE_PX - GAP_PX / 2
                    out.append(("add", 0, QRectF(lx - 9, mid - 22, 18, 18), n < sc.max_pages))
            if t.index < n - 1 and not cross:
                out.append(("join", t.index, QRectF(cx - 11, mid - 1, 22, 22), True))
        return out

    def _hit(self, pos):
        for kind, k, r, enabled in self.controls():
            if enabled and r.adjusted(-2, -2, 2, 2).contains(QPointF(pos)):
                return kind, k
        return None

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(event.rect(), QColor(THEME["backdrop"]))
        if CanvasView.hold_paint:  # Pagine non ancora disegnate (apertura di un progetto): niente pulsanti sospesi nel vuoto
            p.end()
            return
        sc = self.grid._scene
        for kind, k, r, enabled in self.controls():
            if r.intersects(QRectF(event.rect())):
                sc.paint_control(p, kind, k, r, enabled, self._hover == (kind, k))
        p.end()

    def mouseMoveEvent(self, event):
        hit = self._hit(event.position().toPoint()) if event.buttons() == Qt.MouseButton.NoButton else None
        if hit != self._hover:
            self._hover = hit
            self.update()
            # Spiegazione subito, senza l'attesa del tooltip normale
            if hit:
                QToolTip.showText(event.globalPosition().toPoint(), self.grid._scene.control_tip(hit), self)
            else:
                QToolTip.hideText()
        if hit:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.unsetCursor()
        event.ignore()  # Lo spostamento della griglia lo gestisce la vista

    def leaveEvent(self, event):
        if self._hover is not None:
            self._hover = None
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        hit = self._hit(event.position().toPoint()) if event.button() == Qt.MouseButton.LeftButton else None
        if hit:
            self._hover = None  # Al prossimo passaggio la spiegazione aggiornata (es. pagine ora unite)
            QToolTip.hideText()
            self.grid._scene.page_control.emit(*hit)
            event.accept()
            return
        event.ignore()

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip:
            hit = self._hit(event.pos())
            if hit:
                QToolTip.showText(event.globalPos(), self.grid._scene.control_tip(hit), self)
            else:
                QToolTip.hideText()
            return True
        return super().event(event)


class PageGridView(QScrollArea):
    """Griglia delle pagine con barre di scorrimento orizzontale e verticale."""
    zoom_changed = pyqtSignal(float)
    files_dropped = pyqtSignal(list, QPointF)
    library_dropped = pyqtSignal(list, QPointF)
    context_menu_requested = pyqtSignal(object, QPoint)  # (vista della pagina, punto nella vista)
    MIN_SCALE = 0.03
    MAX_SCALE = 4.0

    def __init__(self, scene: CollageScene, parent=None):
        super().__init__(parent)
        self._scene = scene
        self.scale = 0.25
        self.columns = 1
        self.tiles: List[PageTileView] = []
        self._shape = None  # (pagine, larghezza, altezza) delle viste costruite
        self._drag = None   # Trascinamento tra le pagine: (tasto, inizio, ultimo punto, spostato)
        self._margins = (OUTER_PX, OUTER_PX)  # Spazio attorno alla griglia (mezza finestra per lato)
        self.keep_left_on_resize = False  # Vedi CanvasView.keep_left_on_resize
        self.setObjectName("PageGridArea")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._container = _GridContainer(self)
        self._container.setObjectName("PageGrid")
        self._layout = QGridLayout(self._container)
        self._layout.setContentsMargins(OUTER_PX, OUTER_PX, OUTER_PX, OUTER_PX)
        self._layout.setHorizontalSpacing(GAP_PX)
        self._layout.setVerticalSpacing(0)
        self._layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setWidget(self._container)
        scene.changed.connect(self._refresh_controls)
        scene.changed.connect(self._forget_images)
        self._images_timer = QTimer(self)
        self._images_timer.setSingleShot(True)
        self._images_timer.timeout.connect(self._prepare_images)
        for bar in (self.horizontalScrollBar(), self.verticalScrollBar()):
            bar.sliderMoved.connect(lambda _v: self.prepare_visible())

    # ---------- Immagini delle pagine ----------
    def moving(self) -> bool:
        """La griglia si sta spostando (o si è appena fermata)."""
        return self._scene.hires_on_hold or self.horizontalScrollBar().isSliderDown() \
            or self.verticalScrollBar().isSliderDown()

    def zooming(self) -> bool:
        """Zoom continuo in corso."""
        return any(t._snap is not None for t in self.tiles)

    def prepare_visible(self):
        """La griglia si è appena spostata o ingrandita: immagini delle pagine entrate nello schermo, prima che si disegnino."""
        if CanvasView.hold_paint or not self.moving():
            return
        zooming = self.zooming()
        for tile in self.tiles:
            if tile._snap is not None or not tile.on_screen():
                continue
            if zooming:
                tile.start_snap()
            elif not tile.is_changing():
                tile.make_image()

    def _forget_images(self, rects):
        """La tela è cambiata lì: le immagini di quelle pagine non valgono più."""
        if not self.tiles:
            return
        for tile in self.tiles:
            area = tile.sceneRect()
            if any(area.intersects(r) for r in rects):
                tile.forget_image()
        self._images_timer.start(IMAGES_IDLE_MS)

    def _by_distance(self) -> list:
        """Pagine dalla più vicina al centro della finestra alla più lontana."""
        center = self._container.mapFrom(self.viewport(), self.viewport().rect().center())
        return sorted(self.tiles, key=lambda t: (t.geometry().center() - center).manhattanLength())

    def room_for(self, tile: PageTileView) -> bool:
        """C'è posto per l'immagine di quella pagina; se serve si buttano quelle più lontane."""
        need = tile.image_pixels()
        vp = self.viewport()
        if need > 1.5 * vp.width() * vp.height() * self.devicePixelRatioF() ** 2:
            return False  # Zoom forte: se ne vede solo un pezzo
        used = sum(t.image_pixels() for t in self.tiles if t.image_ready())
        for other in reversed(self._by_distance()):
            if used + need <= IMAGES_MAX_PX or other is tile:
                break
            if other.image_ready():
                used -= other.image_pixels()
                other._image = None
        return used + need <= IMAGES_MAX_PX

    def _prepare_images(self):
        """A tela ferma prepara le immagini una alla volta, dalle pagine più vicine: il primo spostamento è già fluido."""
        sc = self._scene
        if not self.tiles or not self.isVisible():
            return
        if self.moving() or CanvasView.hold_paint or sc.is_exporting or sc.clean_render \
                or QApplication.mouseButtons() != Qt.MouseButton.NoButton:
            self._images_timer.start(IMAGES_IDLE_MS)
            return
        used = 0
        for tile in self._by_distance():
            used += tile.image_pixels()
            if used > IMAGES_MAX_PX:
                return
            if not tile.image_ready():
                if tile.make_image():
                    self._images_timer.start(15)  # La prossima dopo aver ascoltato mouse e tastiera
                return

    def _refresh_controls(self, *_):
        """Ridisegna solo i pulsanti tra le pagine (pagine unite, aggiunte o tolte, bloccate)."""
        if self.tiles and self.isVisible():
            for _kind, _k, r, _en in self._container.controls():
                self._container.update(r.toAlignedRect().adjusted(-2, -2, 2, 2))

    # ---------- Costruzione ----------
    def sync(self):
        """Ricostruisce le viste se sono cambiati numero o formato delle pagine."""
        sc = self._scene
        shape = (sc.num_frames, sc.frame_w, sc.frame_h)
        if shape != self._shape or len(self.tiles) != sc.num_frames:
            self._shape = shape
            self._rebuild()

    def _rebuild(self):
        self.detach()
        for i in range(self._scene.num_frames):
            tile = PageTileView(self._scene, self, i)
            tile.files_dropped.connect(self.files_dropped)
            tile.library_dropped.connect(self.library_dropped)
            tile.customContextMenuRequested.connect(
                lambda pos, t=tile: self.context_menu_requested.emit(t, pos))
            self.tiles.append(tile)
        self._place()

    def detach(self):
        """Toglie le viste dalla tela (in modalità «in fila» non devono restare collegate alla scena)."""
        for tile in self.tiles:
            self._layout.removeWidget(tile)
            tile.hide()  # Sparisce subito: deleteLater aspetta il ciclo eventi, e intanto coprirebbe i pulsanti
            tile.setScene(None)
            tile.deleteLater()
        self.tiles = []
        self._shape = None

    def _place(self):
        for tile in self.tiles:
            self._layout.removeWidget(tile)
        for tile in self.tiles:
            r, c = divmod(tile.index, self.columns)
            self._layout.addWidget(tile, r, c)
            tile.apply_scale(self.scale)

    def _rescale(self):
        """Zoom: stesse colonne, cambia solo la misura delle pagine (senza toglierle e rimetterle)."""
        for tile in self.tiles:
            tile.apply_scale(self.scale)
        self._container.update()  # I pulsanti tra le pagine si spostano

    # ---------- Spazio attorno alla griglia ----------
    def _center_in_grid(self, vp_size: Optional[QSize] = None) -> QPointF:
        """Punto della griglia (senza lo spazio attorno) al centro della finestra, in frazioni della griglia."""
        vp_size = vp_size or self.viewport().size()
        mx, my = self._margins
        gw = max(1, self._container.width() - 2 * mx)
        gh = max(1, self._container.height() - 2 * my)
        return QPointF((self.horizontalScrollBar().value() + vp_size.width() / 2 - mx) / gw,
                       (self.verticalScrollBar().value() + vp_size.height() / 2 - my) / gh)

    def _scroll_to_grid_point(self, f: QPointF):
        mx, my = self._margins
        gw = self._container.width() - 2 * mx
        gh = self._container.height() - 2 * my
        self.horizontalScrollBar().setValue(round(mx + f.x() * gw - self.viewport().width() / 2))
        self.verticalScrollBar().setValue(round(my + f.y() * gh - self.viewport().height() / 2))

    def _update_margins(self):
        """
        Mezza finestra di spazio per lato: trascinando lo sfondo, qualunque pagina, anche quelle
        ai bordi della griglia, arriva al centro dello schermo.
        """
        vp = self.viewport()
        self._margins = (max(OUTER_PX, vp.width() // 2), max(OUTER_PX, vp.height() // 2))
        mx, my = self._margins
        self._layout.setContentsMargins(mx, my, mx, my)

    def resizeEvent(self, event):
        if self.keep_left_on_resize and self.tiles and event.oldSize().isValid():
            # Pannello Proprietà che compare o sparisce: le pagine restano ferme sullo schermo
            (mx, my), h, v = self._margins, self.horizontalScrollBar().value(), self.verticalScrollBar().value()
            super().resizeEvent(event)
            self._update_margins()
            self._resize_now()
            self.horizontalScrollBar().setValue(h + self._margins[0] - mx)
            self.verticalScrollBar().setValue(v + self._margins[1] - my)
            return
        f = None
        if self.tiles and event.oldSize().isValid():
            # Il centro si legge con la misura di prima: la finestra ha già quella nuova
            f = self._center_in_grid(self.viewport().size() - (event.size() - event.oldSize()))
        super().resizeEvent(event)
        self._update_margins()
        self._resize_now()
        if f is not None:
            self._scroll_to_grid_point(f)

    # ---------- Zoom ----------
    def current_scale(self) -> float:
        return self.scale

    def fit(self):
        """Colonne e zoom che mostrano tutte le pagine nella finestra, il più grandi possibile."""
        self.sync()
        sc = self._scene
        n = max(1, sc.num_frames)
        avail_w = max(100, self.viewport().width() - 2 * FIT_PX)
        avail_h = max(100, self.viewport().height() - 2 * FIT_PX)
        best = None
        for cols in range(1, n + 1):
            rows = math.ceil(n / cols)
            s = min((avail_w - cols * 2 * SIDE_PX - (cols - 1) * GAP_PX) / (cols * sc.frame_w),
                    (avail_h - rows * (TOP_PX + BOTTOM_PX)) / (rows * sc.frame_h))
            if best is None or s > best[0] + 1e-9:
                best = (s, cols)
        self.columns = best[1]
        self.scale = max(self.MIN_SCALE, min(self.MAX_SCALE, best[0]))
        self._place()
        self._update_margins()
        self._resize_now()
        self._scroll_to_grid_point(QPointF(0.5, 0.5))
        self.zoom_changed.emit(self.scale)

    def set_scale(self, s: float):
        s = max(self.MIN_SCALE, min(self.MAX_SCALE, s))
        f = self._center_in_grid()  # Mantiene al centro lo stesso punto della griglia
        self._quick_zoom()
        self.scale = s
        self._rescale()
        self._resize_now()
        self._scroll_to_grid_point(f)
        self.zoom_changed.emit(self.scale)

    def _resize_now(self):
        """Dimensione nuova della griglia subito (non al prossimo giro), così le barre sono già giuste."""
        size = QSize(0, 0)
        if self.tiles:
            # Calcolata a mano: le pagine appena rimesse nella griglia sono ancora nascoste e il layout le ignora
            mx, my = self._margins
            rows = math.ceil(len(self.tiles) / self.columns)
            t = self.tiles[0]
            size = QSize(2 * mx + self.columns * t.width() + (self.columns - 1) * GAP_PX, 2 * my + rows * t.height())
        self._container.setMinimumSize(size)
        self._container.resize(size.expandedTo(self.viewport().size()))
        self._layout.activate()

    def _quick_zoom(self):
        """Zoom continuo: ogni pagina ingrandisce un'immagine già pronta (vedi CanvasView.quick_zoom)."""
        for tile in self.tiles:
            tile.quick_zoom()
        self._images_timer.start(IMAGES_IDLE_MS)

    def zoom_by(self, factor: float, under_mouse: bool = True):
        self.set_scale(self.scale * factor)

    def zoom_at(self, factor: float, global_pos: QPointF):
        """
        Zoom tenendo fermo sotto il mouse lo stesso punto: della tela, se il mouse è su una pagina,
        altrimenti dello spazio tra le pagine.
        """
        s = max(self.MIN_SCALE, min(self.MAX_SCALE, self.scale * factor))
        if abs(s - self.scale) < 1e-9:
            return
        hold_hires(self)
        self._quick_zoom()
        g = global_pos.toPoint()
        in_view = self.viewport().mapFromGlobal(g)
        in_grid = self._container.mapFromGlobal(g)
        tile = next((t for t in self.tiles if t.geometry().contains(in_grid)), None)
        scene_pt = tile.mapToScene(tile.viewport().mapFromGlobal(g)) if tile else None
        fx = in_grid.x() / max(1, self._container.width())
        fy = in_grid.y() / max(1, self._container.height())
        self.scale = s
        self._rescale()
        self._resize_now()
        if tile is not None:
            target = tile.viewport().mapTo(self._container, tile.mapFromScene(scene_pt))
        else:
            target = QPoint(round(fx * self._container.width()), round(fy * self._container.height()))
        self.horizontalScrollBar().setValue(target.x() - in_view.x())
        self.verticalScrollBar().setValue(target.y() - in_view.y())
        self.prepare_visible()
        self.zoom_changed.emit(self.scale)

    def wheelEvent(self, event):
        # Tra le pagine come sulle pagine: rotella zoom verso il mouse, due dita sul trackpad spostano
        action = wheel_action(event, getattr(self._scene, "wheel_mode", "auto"))
        if action[0] == "zoom":
            self.zoom_at(action[1], event.globalPosition())
        elif action[0] == "pan":
            pan_bars_by(self, self.horizontalScrollBar(), self.verticalScrollBar(), -action[1], -action[2])
        event.accept()

    def viewportEvent(self, event):
        # Pizzico sul trackpad del Mac nello spazio tra le pagine
        if event.type() == QEvent.Type.NativeGesture and event.gestureType() == Qt.NativeGestureType.ZoomNativeGesture:
            self.zoom_at(1.0 + event.value(), event.globalPosition())
            return True
        return super().viewportEvent(event)

    # ---------- Trascinamento dello spazio tra le pagine: sposta la griglia ----------
    def mousePressEvent(self, event):
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton):
            self._drag = (event.button(), event.globalPosition(), event.globalPosition(), False)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        drag = self._drag
        if drag is None:
            super().mouseMoveEvent(event)
            if event.buttons() == Qt.MouseButton.NoButton:
                self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
            return
        button, origin, last, moved = drag
        pos = event.globalPosition()
        if not moved and (pos - origin).manhattanLength() < PageTileView.DRAG_THRESHOLD:
            return
        self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
        delta = pos - last
        pan_bars_by(self, self.horizontalScrollBar(), self.verticalScrollBar(), -delta.x(), -delta.y())
        self._drag = (button, origin, pos, True)
        event.accept()

    def mouseReleaseEvent(self, event):
        drag = self._drag
        if drag is not None and event.button() == drag[0]:
            self._drag = None
            if not drag[3] and event.button() == Qt.MouseButton.LeftButton \
                    and not event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                self._scene.clearSelection()  # Clic semplice tra le pagine: toglie la selezione
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    # ---------- Posizione ----------
    def visible_scene_rects(self) -> list:
        """Parti della tela visibili: una per ogni pagina che si vede nella finestra."""
        rects = []
        for tile in self.tiles:
            r = tile.viewport().visibleRegion().boundingRect()
            if not r.isEmpty():
                rects.append(tile.mapToScene(r).boundingRect())
        return rects

    def visible_center_scene(self) -> QPointF:
        """Punto della tela al centro della zona visibile (nella pagina più vicina al centro)."""
        if not self.tiles:
            return QPointF(0, 0)
        center = self._container.mapFrom(self.viewport(), self.viewport().rect().center())
        tile = min(self.tiles, key=lambda t: (t.geometry().center() - center).manhattanLength())
        local = tile.mapFrom(self._container, center)
        local.setX(max(0, min(tile.width() - 1, local.x())))
        local.setY(max(0, min(tile.height() - 1, local.y())))
        return tile.mapToScene(local)
