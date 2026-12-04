"""Scena del collage: pagine, sfondo, numeri di pagina, guide e snap."""
from typing import Dict, List, Optional, Tuple

from PyQt6.QtCore import Qt, QRectF, QPointF, pyqtSignal
from PyQt6.QtGui import (
    QPixmap, QPainter, QPen, QColor, QBrush, QFont, QFontMetricsF, QPainterPath, QPolygonF, QTransform, QLinearGradient
)
from PyQt6.QtWidgets import QGraphicsScene
from PIL import ImageEnhance, ImageFilter

from scrollr.canvas.photo_item import PhotoItem
from scrollr.canvas.shape_item import ShapeItem
from scrollr.canvas.text_item import TextItem
from scrollr.icons import icon_pixmap
from scrollr.imaging import IMAGE_CACHE, pil_to_qimage, qimage_to_pil
from scrollr.keys import kb
from scrollr.theme import THEME, font_family, is_light, ui_font

# Zona sicura dei reel: nelle pagine 9:16 Instagram copre con la sua interfaccia l'11% in alto (titolo,
# fotocamera), il 16% in basso (nome, didascalia, audio) e il 6% ai lati; dal 61% dell'altezza in giù la colonna
# dei pulsanti (mi piace, commenti, condividi) copre il 21% a destra. Misure da una guida diffusa, non ufficiali.
REEL_SAFE_MARGINS = (0.06, 0.11, 0.06, 0.16)  # Sinistra, alto, destra, basso, in frazioni della pagina
REEL_SAFE_BUTTONS = (0.21, 0.61)  # Margine destro della colonna dei pulsanti e altezza da cui comincia


def reel_safe_polygon(w: float, h: float) -> Optional[QPolygonF]:
    """
    Zona sicura di una pagina w × h nelle sue coordinate, solo se la pagina è 9:16 (altrimenti None):
    un rettangolo con il rientro in basso a destra, in senso orario dall'angolo in alto a sinistra.
    """
    if h <= 0 or abs(w / h - 9.0 / 16.0) > 0.01:
        return None
    left, top, right, bottom = REEL_SAFE_MARGINS
    btn_right, btn_top = REEL_SAFE_BUTTONS
    return QPolygonF([QPointF(w * left, h * top), QPointF(w * (1.0 - right), h * top),
                      QPointF(w * (1.0 - right), h * btn_top), QPointF(w * (1.0 - btn_right), h * btn_top),
                      QPointF(w * (1.0 - btn_right), h * (1.0 - bottom)), QPointF(w * left, h * (1.0 - bottom))])


class CollageScene(QGraphicsScene):
    """
    Scena grafica che gestisce la tela del collage (in formato 3:4 o altro),
    lo sfondo, i frame multipli del carosello e le linee guida.
    La scena è più grande della tela, così si può fare pan/zoom e recuperare foto finite fuori.
    """
    DOT_SPACING = 24
    LABEL_HEIGHT = 22  # Pixel sullo schermo sopra la pagina in cui sta la sua etichetta (cliccabile)
    page_clicked = pyqtSignal(int)  # Clic su una pagina o sulla sua etichetta: diventa la pagina corrente

    def __init__(self, parent=None):
        super().__init__(parent)
        # Niente indice BSP: il riquadro di foto e testi dipende dallo zoom (maniglie a misura costante)
        # e un indice non aggiornato all'istante fa leggere a Qt elementi già eliminati (crash).
        # Con poche decine di elementi la ricerca lineare è comunque immediata.
        self.setItemIndexMethod(QGraphicsScene.ItemIndexMethod.NoIndex)
        self.frame_w = 1080
        self.frame_h = 1440  # Default 3:4
        self.num_frames = 1
        # Foto ordinate di ogni pagina, scritte nel progetto per chi lo riapre altrove (il desktop non le usa)
        self.page_counts: List[Optional[int]] = []
        # Impostazioni proprie di una pagina, es. {"mode": "mosaic", "style": "left", "gap": 16, "margin": 24,
        # "shadow": 0, "depth": 0} (None = quelle comuni a tutte le pagine)
        self.page_layouts: List[Optional[dict]] = []
        # True in posizione k: le pagine k e k+1 sono unite «a cavallo» (le foto attraversano la giunzione)
        self.page_seams: List[Optional[bool]] = []
        # True in posizione k: pagina k bloccata col lucchetto (niente la cambia finché non si sblocca)
        self.page_locks: List[Optional[bool]] = []
        self.layout_names: Dict[str, str] = {}   # Nomi delle disposizioni per le etichette delle pagine
        self.page_mode_of = None                  # Funzione pagina → disposizione in uso (dalla finestra)
        self.active_page = 0                      # Pagina corrente: evidenziata, la modifica il pannello Pagina
        self.press_pages: Dict[int, int] = {}     # Pagina di ogni foto selezionata all'ultimo clic (trascinamenti)
        self.bg_color = QColor("#FFFFFF")
        # Sfondo: "solid" = tinta unita, "gradient" = sfumatura tra due colori, "blur" = foto sfocata
        self.bg_mode = "solid"
        self.bg_color2 = QColor("#2680EB")
        self.bg_direction = "vertical"   # "vertical", "horizontal", "diagonal"
        self.bg_blur_path = ""
        self.bg_blur_amount = 50
        self.bg_dim = 15
        # Sfondo proprio di una pagina, {"mode", "color", "color2", "direction", "blur_path", "blur_amount", "dim"}
        # con i colori in #AARRGGBB (None = lo sfondo comune, che sotto le altre pagine continua da una all'altra)
        self.page_bgs: List[Optional[dict]] = []
        # Numero di pagina e indicatore «scorri», disegnati sopra tutto ed esportati con le pagine
        self.page_numbers = False
        self.page_number_format = "slash"   # "slash" = 1/5, "of" = 1 di 5, "plain" = 1, "padded" = 01/05
        self.page_number_pos = "bc"         # b/t (basso/alto) + l/c/r (sinistra/centro/destra)
        self.overlay_style = "dark"         # "dark" = etichetta scura, "light" = chiara, "plain" = solo testo
        self.swipe_hint = False             # «Scorri →» su tutte le pagine tranne l'ultima
        self.swipe_text = "Scorri →"
        self.swipe_pos = "br"               # "br" = in basso a destra, "cr" = al centro a destra
        # Disposizione Polaroid: ombra (0..100) e rilievo 3D (0..100) dei cartoncini
        self.polaroid_shadow = 0
        self.polaroid_depth = 0
        self._blur_cache: Dict[tuple, QPixmap] = {}  # Foto sfocate pronte, per foto, sfocatura e scurimento
        self.show_guides = True
        self.is_reel = False             # Progetto reel: sulle pagine 9:16 la guida mostra la zona sicura
        self.is_exporting = False
        # Pagine video disegnate a strati (MP4 e anteprima): sfondo e numeri di pagina solo dove servono.
        # Valgono solo per un attimo, dentro _render_layer
        self.skip_background = False
        self.skip_overlays = False
        self.clean_render = False        # Anteprima: niente guide, etichette né selezione
        self.show_original = False       # Prima/dopo tenuto premuto: foto senza regolazioni
        self.wheel_mode = "auto"         # Rotella: "auto" (trackpad sposta, mouse zooma), "zoom", "pan"
        self.grid_mode = False           # Pagine a scacchiera: etichette disegnate da ogni vista di pagina
        self.display_scale = 1.0         # Zoom della vista attiva (maniglie a misura costante sullo schermo)
        # Spostamento o zoom in corso: le versioni nitide si chiedono quando la vista si ferma (vedi view.py)
        self.hires_on_hold = False
        self.hires_wanted: set = set()
        self.last_click_page: Optional[int] = None  # Pagina dell'ultimo clic sulla tela (dove incollare)
        self._snap_x: List[float] = []
        self._snap_y: List[float] = []
        self._dot_tile = self._make_dot_tile()
        self._empty_icon_dark = icon_pixmap("image", "#555555", 44)
        self._lock_icon = None  # Lucchetto accanto all'etichetta delle pagine bloccate (creato al primo uso)
        self._empty_icon_light = icon_pixmap("image", "#C8C8C8", 44)
        self.update_canvas_rect()

    def _make_dot_tile(self) -> QPixmap:
        # Area di lavoro (pasteboard) a tinta unita, grigio neutro come negli editor professionali
        s = self.DOT_SPACING
        tile = QPixmap(s, s)
        tile.fill(QColor(THEME["backdrop"]))
        return tile

    def canvas_rect(self) -> QRectF:
        return QRectF(0, 0, self.frame_w * self.num_frames, self.frame_h)

    def update_canvas_rect(self):
        canvas = self.canvas_rect()
        pad = max(self.frame_w, self.frame_h)
        self.setSceneRect(canvas.adjusted(-pad, -pad, pad, pad))
        self.update()

    def set_snap_lines(self, xs: List[float], ys: List[float]):
        if xs != self._snap_x or ys != self._snap_y:
            self._snap_x, self._snap_y = xs, ys
            self.update()

    def common_background(self) -> dict:
        """Lo sfondo comune a tutte le pagine, nella forma di uno sfondo di pagina."""
        return {"mode": self.bg_mode, "color": self.bg_color.name(QColor.NameFormat.HexArgb),
                "color2": self.bg_color2.name(QColor.NameFormat.HexArgb), "direction": self.bg_direction,
                "blur_path": self.bg_blur_path, "blur_amount": self.bg_blur_amount, "dim": self.bg_dim}

    def own_background(self, k: int) -> Optional[dict]:
        """Lo sfondo proprio della pagina k (None = usa quello comune)."""
        own = self.page_bgs[k] if 0 <= k < len(self.page_bgs) else None
        return own if own else None

    def page_background(self, k: int) -> dict:
        """Lo sfondo in uso nella pagina k."""
        bg = self.common_background()
        own = self.own_background(k)
        if own:
            bg.update({key: v for key, v in own.items() if key in bg and v is not None})
        return bg

    def page_is_dark(self, k: int) -> bool:
        """La pagina k ha uno sfondo scuro (o una foto sfocata): i testi nuovi vengono bianchi."""
        bg = self.page_background(k)
        return bg["mode"] == "blur" or not is_light(QColor(bg["color"]))

    def blurred_background(self, path: Optional[str] = None, amount: Optional[int] = None,
                           dim: Optional[int] = None) -> Optional[QPixmap]:
        """Foto sfocata e scurita (calcolata su una versione piccola: è sfocata comunque); senza valori, quella comune."""
        path = self.bg_blur_path if path is None else path
        amount = self.bg_blur_amount if amount is None else amount
        dim = self.bg_dim if dim is None else dim
        if not path:
            return None
        key = (path, amount, dim)
        if key in self._blur_cache:
            return self._blur_cache[key]
        src = IMAGE_CACHE.preview(path)
        if src.isNull():
            try:
                src = IMAGE_CACHE.load(path)
            except Exception:
                return None
        img = qimage_to_pil(src.toImage()).convert("RGB")
        img.thumbnail((480, 480))
        if amount > 0:
            img = img.filter(ImageFilter.GaussianBlur(radius=amount / 4.0))
        if dim > 0:
            img = ImageEnhance.Brightness(img).enhance(1.0 - dim / 100.0)
        pm = QPixmap.fromImage(pil_to_qimage(img))
        if len(self._blur_cache) > 24:
            self._blur_cache.clear()
        self._blur_cache[key] = pm
        return pm

    def _paint_background(self, painter: QPainter, rect: QRectF, bg: dict):
        """Disegna lo sfondo `bg` (tinta unita, sfumatura o foto sfocata) che riempie `rect`."""
        color = QColor(bg["color"])
        if bg["mode"] == "gradient":
            if bg["direction"] == "horizontal":
                grad = QLinearGradient(rect.topLeft(), rect.topRight())
            elif bg["direction"] == "diagonal":
                grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
            else:
                grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            grad.setColorAt(0.0, color)
            grad.setColorAt(1.0, QColor(bg["color2"]))
            painter.fillRect(rect, QBrush(grad))
            return
        if bg["mode"] == "blur":
            pm = self.blurred_background(bg["blur_path"], int(bg["blur_amount"]), int(bg["dim"]))
            if pm is not None and pm.width() > 0 and pm.height() > 0:
                # Copre tutto il riquadro (anche un carosello lungo) tagliando il necessario
                scale = max(rect.width() / pm.width(), rect.height() / pm.height())
                src_w, src_h = rect.width() / scale, rect.height() / scale
                src = QRectF((pm.width() - src_w) / 2.0, (pm.height() - src_h) / 2.0, src_w, src_h)
                painter.save()
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
                painter.drawPixmap(rect, pm, src)
                painter.restore()
                return
        painter.fillRect(rect, color)

    def paint_canvas_background(self, painter: QPainter, rect: QRectF, page: Optional[int] = None):
        """
        Sfondo della tela in `rect`: quello comune su tutta la tela e, sopra, quello proprio delle pagine
        che ne hanno uno. Con `page`, solo lo sfondo in uso in quella pagina (il campione del pulsante Sfondo).
        """
        if page is not None:
            self._paint_background(painter, rect, self.page_background(page))
            return
        self._paint_background(painter, rect, self.common_background())
        for k in range(min(self.num_frames, len(self.page_bgs))):
            if self.own_background(k):
                page_rect = QRectF(k * self.frame_w, 0, self.frame_w, self.frame_h)
                self._paint_background(painter, page_rect, self.page_background(k))

    def drawBackground(self, painter: QPainter, rect: QRectF):
        if self.skip_background:
            return
        canvas_rect = self.canvas_rect()
        # A scacchiera la vista della pagina copre tutto ciò che sta fuori dalla pagina: puntini e ombra non servono
        if not (self.is_exporting or self.clean_render or self.grid_mode):
            t = painter.worldTransform()
            painter.save()
            painter.resetTransform()
            # Puntini ancorati alla tela, così scorrono insieme al pan
            brush = QBrush(self._dot_tile)
            origin = t.map(QPointF(0, 0))
            brush.setTransform(QTransform.fromTranslate(origin.x() % self.DOT_SPACING, origin.y() % self.DOT_SPACING))
            painter.fillRect(t.mapRect(rect), brush)

            # Ombra netta e corta sotto il documento, con filo scuro di contorno
            canvas_dev = t.mapRect(canvas_rect)
            painter.setPen(Qt.PenStyle.NoPen)
            for i in range(1, 7):
                painter.setBrush(QColor(0, 0, 0, 22))
                painter.drawRect(canvas_dev.adjusted(-i + 2, -i + 3, i + 2, i + 3))
            painter.setPen(QPen(QColor(0, 0, 0, 200), 1.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(canvas_dev.adjusted(-1, -1, 0, 0))
            painter.restore()
        self.paint_canvas_background(painter, canvas_rect)

    def joined(self, k: int) -> bool:
        """La pagina k è unita «a cavallo» alla successiva."""
        return 0 <= k < self.num_frames - 1 and k < len(self.page_seams) and bool(self.page_seams[k])

    def page_locked(self, k: int) -> bool:
        return 0 <= k < self.num_frames and k < len(self.page_locks) and bool(self.page_locks[k])

    def seam_groups(self) -> List[Tuple[int, int]]:
        """Pagine in ordine raggruppate: (prima, ultima); una pagina non unita è un gruppo da sola."""
        groups, start = [], 0
        for k in range(self.num_frames):
            if not self.joined(k):
                groups.append((start, k))
                start = k + 1
        return groups

    def page_label(self, i: int) -> str:
        """Etichetta sopra la pagina i: numero e disposizione (il lucchetto, se bloccata, lo disegna a parte)."""
        label = f"Pagina {i + 1}" if self.num_frames > 1 else f"{self.frame_w} × {self.frame_h} px"
        group = next(g for g in self.seam_groups() if g[0] <= i <= g[1])
        mode = self.page_mode_of(i) if self.page_mode_of is not None else None
        if group[0] != group[1] and mode not in ("scrl_seam", "stair"):
            label += f"  ·  A cavallo {group[0] + 1}–{group[1] + 1}"
        elif mode:
            label += "  ·  " + self.layout_names.get(mode, mode)
        return label

    def draw_page_label(self, painter: QPainter, pos: QPointF, i: int, width: float = 0.0):
        """
        Etichetta della pagina i in pixel dello schermo, accorciata alla larghezza della pagina; una pagina
        bloccata ha davanti il lucchetto, la pagina corrente è evidenziata.
        """
        current = i == self.active_page and self.num_frames > 1
        font = QFont(painter.font())
        font.setWeight(QFont.Weight.DemiBold if current else QFont.Weight.Normal)
        painter.setFont(font)
        painter.setPen(QColor(THEME["accent"] if current else THEME["muted"]))
        if self.page_locked(i):
            if self._lock_icon is None:
                self._lock_icon = icon_pixmap("lock", THEME["accent"], 12)
            painter.drawPixmap(QPointF(pos.x(), pos.y() - 11), self._lock_icon)
            pos = QPointF(pos.x() + 16, pos.y())
            width -= 16
        text = self.page_label(i)
        if width > 0:
            text = QFontMetricsF(font).elidedText(text, Qt.TextElideMode.ElideRight, max(0.0, width - 4))
        painter.drawText(pos, text)

    def page_at(self, pos: QPointF) -> Optional[int]:
        """Pagina sotto il punto: sulla pagina o sulla sua etichetta, sopra la pagina (None = altrove)."""
        if not 0 <= pos.x() < self.frame_w * self.num_frames:
            return None
        label = self.LABEL_HEIGHT / max(1e-6, self.display_scale)
        if -label <= pos.y() <= self.frame_h:
            return int(pos.x() // self.frame_w)
        return None

    def polaroid_look(self, item) -> Tuple[int, int]:
        """Ombra e rilievo (0..100) delle Polaroid nella pagina dell'elemento: della pagina o comuni."""
        # Il riquadro della foto, non boundingRect: quello dipende dall'ombra, che dipende da qui
        page = int(item.mapRectToScene(QRectF(0, 0, item.cell_w, item.cell_h)).center().x() // self.frame_w)
        own = self.page_layouts[page] if 0 <= page < len(self.page_layouts) else None
        shadow, depth = self.polaroid_shadow, self.polaroid_depth
        if own:
            shadow = own.get("shadow", shadow) if own.get("shadow") is not None else shadow
            depth = own.get("depth", depth) if own.get("depth") is not None else depth
        return int(shadow or 0), int(depth or 0)

    def mousePressEvent(self, event):
        # Ricorda la pagina cliccata (su un elemento o sul vuoto): Incolla mette lì gli elementi copiati
        x = event.scenePos().x()
        if self.canvas_rect().contains(event.scenePos()):
            self.last_click_page = max(0, min(self.num_frames - 1, int(x // self.frame_w)))
        page = self.page_at(event.scenePos())
        on_label = page is not None and event.scenePos().y() < 0
        if page is not None and event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            self.page_clicked.emit(page)
        if on_label and event.button() == Qt.MouseButton.LeftButton:
            event.accept()  # Clic sull'etichetta: sceglie la pagina, non comincia una selezione
            return
        super().mousePressEvent(event)
        # Pagina di partenza delle foto selezionate: dopo un trascinamento si sa da quale pagina vengono
        self.press_pages = {id(it): int(it.mapRectToScene(QRectF(0, 0, it.cell_w, it.cell_h)).center().x()
                                        // self.frame_w)
                            for it in self.selectedItems() if isinstance(it, PhotoItem)}

    # ---------- Numero di pagina e «scorri» ----------
    def page_number_text(self, i: int) -> str:
        n = self.num_frames
        return {"of": f"{i + 1} di {n}", "plain": f"{i + 1}", "padded": f"{i + 1:02d}/{n:02d}"}.get(
            self.page_number_format, f"{i + 1}/{n}")

    def _overlay_badge(self, painter: QPainter, page: QRectF, text: str, pos: str, font: QFont, lift: float = 0.0) -> float:
        """Etichetta arrotondata con `text` nella posizione `pos` della pagina; ritorna la sua altezza."""
        fm = QFontMetricsF(font)
        size = font.pixelSize()
        pad_x, pad_y = size * 0.75, size * 0.38
        w = fm.horizontalAdvance(text) + 2 * pad_x
        h = fm.height() + 2 * pad_y
        margin = min(page.width(), page.height()) * 0.04
        vert, horiz = pos[0], pos[1]
        x = {"l": page.left() + margin, "c": page.center().x() - w / 2.0}.get(horiz, page.right() - margin - w)
        if vert == "t":
            y = page.top() + margin + lift
        elif vert == "c":
            y = page.center().y() - h / 2.0 - lift
        else:
            y = page.bottom() - margin - h - lift
        box = QRectF(x, y, w, h)
        painter.setFont(font)
        if self.overlay_style == "plain":
            # Solo testo: bianco con un'ombra leggera, leggibile sulle foto
            painter.setPen(QColor(0, 0, 0, 120))
            off = max(1.0, size * 0.06)
            painter.drawText(box.translated(off, off), Qt.AlignmentFlag.AlignCenter, text)
            painter.setPen(QColor("#FFFFFF"))
        else:
            light = self.overlay_style == "light"
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 225) if light else QColor(0, 0, 0, 140))
            painter.drawRoundedRect(box, h / 2.0, h / 2.0)
            painter.setPen(QColor("#1A1A1A") if light else QColor("#FFFFFF"))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
        return h

    def paint_page_overlays(self, painter: QPainter, rect: Optional[QRectF] = None):
        """Numeri di pagina e «scorri»; con `rect` solo sulle pagine che lo toccano."""
        if not (self.page_numbers or self.swipe_hint):
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        font = QFont(font_family("display"))
        font.setPixelSize(max(8, round(min(self.frame_w, self.frame_h) * 0.03)))
        font.setWeight(QFont.Weight.DemiBold)
        n = self.num_frames
        for i in range(n):
            page = QRectF(i * self.frame_w, 0, self.frame_w, self.frame_h)
            if rect is not None and not page.intersects(rect):
                continue
            lift = 0.0
            if self.swipe_hint and i < n - 1 and self.swipe_text.strip():
                h = self._overlay_badge(painter, page, self.swipe_text.strip(), self.swipe_pos, font)
                lift = h + font.pixelSize() * 0.5 if self.page_number_pos == self.swipe_pos else 0.0
            if self.page_numbers and n > 1:
                self._overlay_badge(painter, page, self.page_number_text(i), self.page_number_pos, font, lift)
        painter.restore()

    def _paint_reel_safe(self, painter: QPainter, rect: QRectF, safe: QPolygonF):
        """
        Pagine 9:16: fasce coperte dall'interfaccia dei reel appena velate e bordo tratteggiato della zona sicura,
        con la scritta «Zona sicura reel» se c'è posto sullo schermo. Solo sulla tela, mai nell'esportazione.
        """
        veil = QColor(THEME["guide"])
        veil.setAlpha(40)
        line = QColor(THEME["guide"])
        line.setAlpha(170)
        pen = QPen(line, 1.0, Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        t = painter.worldTransform()
        for i in range(self.num_frames):
            page = QRectF(i * self.frame_w, 0, self.frame_w, self.frame_h)
            if not page.intersects(rect):
                continue
            inner = safe.translated(i * self.frame_w, 0)
            band = QPainterPath()
            band.addRect(page)
            hole = QPainterPath()
            hole.addPolygon(inner)
            hole.closeSubpath()
            painter.fillPath(band.subtracted(hole), veil)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPolygon(inner)
            # Scritta in pixel dello schermo, appena sopra il bordo alto della zona
            dev = t.mapRect(inner.boundingRect())
            if dev.width() > 160 and dev.top() - t.mapRect(page).top() > 22:
                painter.save()
                painter.resetTransform()
                painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
                painter.setFont(ui_font(10))
                painter.setPen(line)
                painter.drawText(QRectF(dev.left(), dev.top() - 18, dev.width(), 16),
                                 Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom, "Zona sicura reel")
                painter.restore()

    def drawForeground(self, painter: QPainter, rect: QRectF):
        if not self.skip_overlays:
            self.paint_page_overlays(painter, None if self.is_exporting else rect)
        if self.is_exporting or self.clean_render:
            return

        canvas_rect = self.canvas_rect()

        # Le foto che escono dalla tela restano visibili ma attenuate (a scacchiera fuori dalla pagina
        # la copre già la vista della pagina)
        if not self.grid_mode:
            outer_path = QPainterPath()
            outer_path.addRect(rect)
            inner_path = QPainterPath()
            inner_path.addRect(canvas_rect)
            veil = QColor(THEME["backdrop"])
            veil.setAlpha(175)
            painter.fillPath(outer_path.subtracted(inner_path), veil)

        light_bg = is_light(self.bg_color)
        # Scorre tutti gli elementi: solo se serve (a scacchiera, senza guide, no)
        has_photos = (self.show_guides or not self.grid_mode) and any(
            isinstance(it, (PhotoItem, TextItem, ShapeItem)) for it in self.items())
        if self.show_guides and has_photos:
            # Linee guida centrali leggere
            guide = QColor(THEME["guide"])
            guide.setAlpha(130)
            guide_pen = QPen(guide, 1.0, Qt.PenStyle.DashLine)
            guide_pen.setCosmetic(True)
            painter.setPen(guide_pen)
            painter.drawLine(QPointF(0, self.frame_h / 2.0), QPointF(canvas_rect.width(), self.frame_h / 2.0))
            pad = 3.0 / max(1e-6, painter.worldTransform().m11())  # Il filo sfuma su due pixel
            for i in range(self.num_frames):
                cx = i * self.frame_w + self.frame_w / 2.0
                if rect.left() - pad <= cx <= rect.right() + pad:
                    painter.drawLine(QPointF(cx, 0), QPointF(cx, self.frame_h))

        safe = reel_safe_polygon(self.frame_w, self.frame_h) if self.show_guides and self.is_reel else None
        if safe is not None:
            self._paint_reel_safe(painter, rect, safe)

        # Giunzioni tra le pagine del carosello: sempre visibili, come guide piene
        # (non a scacchiera: lì le pagine sono già separate e la linea resterebbe a metà sul bordo)
        if self.num_frames > 1 and not self.grid_mode:
            sep_pen = QPen(QColor(THEME["guide"]), 1.0, Qt.PenStyle.SolidLine)
            sep_pen.setCosmetic(True)
            painter.setPen(sep_pen)
            joined_pen = QPen(QColor(THEME["guide"]), 1.0, Qt.PenStyle.DashLine)  # Pagine unite «a cavallo»
            joined_pen.setCosmetic(True)
            for i in range(1, self.num_frames):
                x = i * self.frame_w
                painter.setPen(joined_pen if self.joined(i - 1) else sep_pen)
                painter.drawLine(QPointF(x, 0), QPointF(x, self.frame_h))

        # Linee di snap attive durante il trascinamento
        if self._snap_x or self._snap_y:
            snap_pen = QPen(QColor(THEME["snap"]), 1.2)
            snap_pen.setCosmetic(True)
            painter.setPen(snap_pen)
            for x in self._snap_x:
                painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            for y in self._snap_y:
                painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))

        # Etichette delle pagine e stato vuoto, disegnati in coordinate schermo
        t = painter.worldTransform()
        painter.save()
        painter.resetTransform()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setFont(ui_font(11))
        if self.num_frames > 1 and not self.grid_mode and 0 <= self.active_page < self.num_frames:
            # Pagina corrente: un bordo del colore di accento intorno alla pagina
            page_dev = t.mapRect(QRectF(self.active_page * self.frame_w, 0, self.frame_w, self.frame_h))
            painter.setPen(QPen(QColor(THEME["accent"]), 2.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(page_dev.adjusted(-1, -1, 1, 1))
        for i in range(self.num_frames if not self.grid_mode else 0):
            top_left = t.map(QPointF(i * self.frame_w, 0))
            page_w = t.map(QPointF((i + 1) * self.frame_w, 0)).x() - top_left.x()
            painter.setFont(ui_font(11))
            self.draw_page_label(painter, QPointF(top_left.x() + 1, top_left.y() - 8), i, page_w)

        if not has_photos and not self.grid_mode:
            canvas_dev = t.mapRect(canvas_rect)
            if canvas_dev.width() > 220 and canvas_dev.height() > 160:
                c = canvas_dev.center()
                icon = self._empty_icon_light if not light_bg else self._empty_icon_dark
                painter.drawPixmap(QPointF(c.x() - 22, c.y() - 58), icon)
                painter.setPen(QColor("#3A3A3A") if light_bg else QColor(THEME["text"]))
                painter.setFont(ui_font(19, QFont.Weight.DemiBold, "display"))
                painter.drawText(QRectF(canvas_dev.left(), c.y() - 4, canvas_dev.width(), 30),
                                 Qt.AlignmentFlag.AlignHCenter, "Trascina qui le tue foto")
                painter.setPen(QColor("#7A7A7A") if light_bg else QColor(THEME["muted"]))
                painter.setFont(ui_font(13))
                painter.drawText(QRectF(canvas_dev.left(), c.y() + 28, canvas_dev.width(), 24),
                                 Qt.AlignmentFlag.AlignHCenter, kb("oppure usa Aggiungi foto (Ctrl+O)"))
        painter.restore()
