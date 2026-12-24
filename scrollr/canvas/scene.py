"""Scena del collage: pagine, sfondo, numeri di pagina, guide e snap."""
import html
from typing import Dict, List, Optional, Tuple

from PyQt6.QtCore import Qt, QRectF, QPointF, pyqtSignal
from PyQt6.QtGui import (
    QPixmap, QPainter, QPen, QColor, QBrush, QFont, QFontMetricsF, QPainterPath, QPolygonF, QRegion, QTransform,
    QLinearGradient
)
from PyQt6.QtWidgets import QGraphicsScene
from PIL import ImageEnhance, ImageFilter

from scrollr.canvas.photo_item import PhotoItem
from scrollr.canvas.shape_item import ShapeItem
from scrollr.canvas.text_item import TextItem
from scrollr.config import VIDEO_SUPPORTED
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
    LABEL_HEIGHT = 26  # Pixel sullo schermo sopra la pagina in cui sta la sua etichetta (cliccabile)
    CTRL_PX = 18       # Lato dei pulsanti delle pagine disegnati sulla tela, in pixel dello schermo
    NOTE_GAP = 5       # Stacco tra gli altri pulsanti e quello della nota (accanto c'è «Elimina»)
    EDGE_GAP = 9       # Stacco dal bordo destro della pagina: in fila, subito dopo comincia il nome della seguente
    NAME_PX = 84       # Spazio minimo per il nome accanto ai pulsanti («Pagina 12» col lucchetto)
    page_clicked = pyqtSignal(int)  # Clic su una pagina o sulla sua etichetta: diventa la pagina corrente
    # Pulsante di una pagina sulla tela: ("add", posizione), ("left"/"right"/"duplicate"/"lock"/"delete"/"note",
    # pagina),
    # ("join", pagina a sinistra della giunzione)
    page_control = pyqtSignal(str, int)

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
        # Appunto scritto dall'utente per una pagina (None = nessuno): si vede solo lavorando, mai nell'esportazione
        self.page_notes: List[Optional[str]] = []
        self.layout_names: Dict[str, str] = {}   # Nomi delle disposizioni per le etichette delle pagine
        self.page_mode_of = None                  # Funzione pagina → disposizione in uso (dalla finestra)
        self.active_page = 0                      # Pagina corrente: evidenziata, la modifica il pannello Pagina
        self.press_pages: Dict[int, int] = {}     # Pagina di ogni foto selezionata all'ultimo clic (trascinamenti)
        self.max_pages = 30                       # Pagine possibili (un reel ne ha una): senza «+» al massimo
        self.hover_page: Optional[int] = None     # Pagina sotto il mouse: mostra i suoi pulsanti
        self.hover_ctrl: Optional[Tuple[str, int]] = None  # Pulsante di pagina sotto il mouse
        self._ctrl_icons: Dict[tuple, QPixmap] = {}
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
        self.paint_tick = None           # Esportazione: chiamata dopo ogni foto disegnata (barra di avanzamento)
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
        self.frame_meter = None          # Contatore di fluidità, se la finestra ne ha uno (menu Vista)
        self._empty_pages: Optional[set] = None  # Calcolate una volta e tenute finché la tela non cambia
        self.changed.connect(self._forget_empty_pages)
        self.last_click_page: Optional[int] = None  # Pagina dell'ultimo clic sulla tela (dove incollare)
        self._snap_x: List[float] = []
        self._snap_y: List[float] = []
        self._empty_icon_dark = icon_pixmap("image", "#555555", 44)
        self._lock_icon = None  # Lucchetto accanto all'etichetta delle pagine bloccate (creato al primo uso)
        self._empty_icon_light = icon_pixmap("image", "#C8C8C8", 44)
        self.update_canvas_rect()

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

    def _opaque_background(self) -> bool:
        """Lo sfondo comune copre del tutto ciò che sta sotto la tela (niente trasparenze)."""
        return (self.bg_mode == "solid" and self.bg_color.alpha() == 255) or (
            self.bg_mode == "gradient" and self.bg_color.alpha() == self.bg_color2.alpha() == 255)

    def drawBackground(self, painter: QPainter, rect: QRectF):
        if self.skip_background:
            return
        canvas_rect = self.canvas_rect()
        # A scacchiera la vista della pagina copre tutto ciò che sta fuori dalla pagina: fondo e ombra non servono
        if not (self.is_exporting or self.clean_render or self.grid_mode):
            t = painter.worldTransform()
            painter.save()
            painter.resetTransform()
            view_dev = t.mapRect(rect)
            canvas_dev = t.mapRect(canvas_rect)
            if self._opaque_background():
                # Sotto le pagine non si vede niente: fondo e ombra solo attorno (coprire due volte tutta la
                # finestra è tra le cose che costano di più a ogni ridisegno)
                inner = canvas_dev.toRect().adjusted(2, 2, -2, -2)
                if inner.isValid():
                    painter.setClipRegion(QRegion(view_dev.toAlignedRect()) - QRegion(inner),
                                          Qt.ClipOperation.IntersectClip)
            painter.fillRect(view_dev, QColor(THEME["backdrop"]))  # Grigio neutro, come negli editor professionali

            # Ombra netta e corta sotto il documento, con filo scuro di contorno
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

    def page_note(self, k: int) -> str:
        """Appunto della pagina k (vuoto = nessuno)."""
        return (self.page_notes[k] or "") if 0 <= k < min(self.num_frames, len(self.page_notes)) else ""

    def seam_groups(self) -> List[Tuple[int, int]]:
        """Pagine in ordine raggruppate: (prima, ultima); una pagina non unita è un gruppo da sola."""
        groups, start = [], 0
        for k in range(self.num_frames):
            if not self.joined(k):
                groups.append((start, k))
                start = k + 1
        return groups

    def page_name(self, i: int) -> str:
        return f"Pagina {i + 1}" if self.num_frames > 1 else f"{self.frame_w} × {self.frame_h} px"

    def page_label(self, i: int) -> str:
        """Etichetta sopra la pagina i: numero e disposizione (il lucchetto, se bloccata, lo disegna a parte)."""
        label = self.page_name(i)
        group = next(g for g in self.seam_groups() if g[0] <= i <= g[1])
        mode = self.page_mode_of(i) if self.page_mode_of is not None else None
        if group[0] != group[1] and mode not in ("scrl_seam", "stair"):
            label += f"  ·  A cavallo {group[0] + 1}–{group[1] + 1}"
        elif mode:
            label += "  ·  " + self.layout_names.get(mode, mode)
        return label

    def draw_page_label(self, painter: QPainter, pos: QPointF, i: int, width: float):
        """
        Etichetta della pagina i in pixel dello schermo, nello spazio `width` (vedi label_room): se non ci sta
        tutta perde prima la disposizione, poi resta solo il numero. Una pagina bloccata ha davanti il
        lucchetto, la pagina corrente è evidenziata.
        """
        width -= 4
        if width <= 0:
            return
        current = i == self.active_page and self.num_frames > 1
        font = QFont(painter.font())
        font.setWeight(QFont.Weight.DemiBold if current else QFont.Weight.Normal)
        painter.setFont(font)
        painter.setPen(QColor(THEME["accent_text"] if current else THEME["muted"]))
        fm = QFontMetricsF(font)
        number = str(i + 1)
        if self.page_locked(i) and width >= 16 + fm.horizontalAdvance(number):
            if self._lock_icon is None:
                self._lock_icon = icon_pixmap("lock", THEME["accent"], 12)
            painter.drawPixmap(QPointF(pos.x(), pos.y() - 11), self._lock_icon)
            pos = QPointF(pos.x() + 16, pos.y())
            width -= 16
        text, name = self.page_label(i), self.page_name(i)
        if fm.horizontalAdvance(text) > width:
            if fm.horizontalAdvance(name) + 40 <= width:  # C'è posto per far capire anche la disposizione
                text = fm.elidedText(text, Qt.TextElideMode.ElideRight, width)
            else:
                text = next((s for s in (name, number) if fm.horizontalAdvance(s) <= width), "")
        painter.drawText(pos, text)

    # ---------- Pulsanti delle pagine sulla tela ----------
    CONTROL_TIPS = {
        "add": "Aggiungi una pagina vuota in questo punto",
        "left": "Sposta questa pagina di un posto a sinistra",
        "right": "Sposta questa pagina di un posto a destra",
        "duplicate": "Duplica questa pagina, con foto, testi e impostazioni",
        "lock": "Blocca questa pagina: foto e disposizione non cambiano più finché non la sblocchi",
        "unlock": "Sblocca questa pagina",
        "delete": "Elimina questa pagina (Ctrl+Z per riaverla)",
        "note": "Scrivi un appunto per questa pagina: lo vedi solo tu, non si esporta",
        "join": "Unisci «a cavallo»: ogni pagina tiene la sua disposizione e le foto sul bordo passano in quella accanto",
        "split": "Separa le due pagine «a cavallo»",
    }

    def cross_mode(self) -> bool:
        """«A cavallo» o «Scala» su tutta la tela: le giunzioni non si uniscono una per una."""
        return self.page_mode_of is not None and self.num_frames > 1 \
            and self.page_mode_of(0) in ("scrl_seam", "stair")

    def _page_actions(self, i: int) -> List[Tuple[str, bool]]:
        """Pulsanti accanto all'etichetta della pagina i, da sinistra: (tipo, utilizzabile)."""
        n = self.num_frames
        locked = self.page_locked(i)
        items: List[Tuple[str, bool]] = []
        if n > 1:
            items += [("left", i > 0), ("right", i < n - 1)]
        if self.max_pages > 1:
            items.append(("duplicate", n < self.max_pages))
        items.append(("lock", True))
        if n > 1:
            items.append(("delete", not locked))
        items.append(("note", True))  # Per ultimo: resta allo stesso posto anche quando si vede da solo
        return items

    def _actions_shown(self, i: int, page_w: float) -> Tuple[List[Tuple[str, bool]], bool]:
        """
        Pulsanti da mostrare sopra la pagina i, larga page_w pixel sullo schermo, e se accanto resta posto per
        il nome. Non si sovrappongono mai: su una pagina stretta il nome lascia il posto ai pulsanti solo
        passandoci sopra col mouse, e se non ci stanno neanche da soli resta il nome (ci sono i menu).
        """
        hover = i == self.hover_page
        if hover or i == self.active_page:
            actions = self._page_actions(i)
            need = len(actions) * (self.CTRL_PX + 2) + self.NOTE_GAP + self.EDGE_GAP
            if page_w >= need + self.NAME_PX:
                return actions, True
            if hover and page_w >= need:
                return actions, False
        if self.page_note(i) and page_w >= self.CTRL_PX + self.EDGE_GAP + 26:  # Accanto, almeno il numero della pagina
            return [("note", True)], True
        return [], True

    def page_controls(self, t: QTransform, only: Optional[int] = None) -> List[tuple]:
        """
        Pulsanti delle pagine in pixel dello schermo (t: dalla tela allo schermo): (tipo, pagina, riquadro,
        utilizzabile). Sopra a destra di ogni pagina (la corrente e quella sotto il mouse): sposta, duplica,
        blocca, elimina, nota (il pulsante di una nota scritta si vede sempre, anche sulle altre pagine).
        In fila, sotto ogni giunzione, il «+» e subito sotto la catena «a cavallo»
        (un «+» anche sotto il bordo sinistro della prima pagina e il destro dell'ultima).
        A scacchiera «+» e catena li disegna la griglia, tra le pagine (`only` = la pagina della vista).
        """
        out: List[tuple] = []
        if self.is_exporting or self.clean_render:
            return out
        n, b = self.num_frames, self.CTRL_PX
        for i in range(n):
            if only is not None and i != only:
                continue
            corner = t.map(QPointF(i * self.frame_w, 0))
            top = corner.y()
            x = t.map(QPointF((i + 1) * self.frame_w, 0)).x()
            actions, _name = self._actions_shown(i, x - corner.x())
            x -= self.EDGE_GAP
            for kind, enabled in reversed(actions):
                x -= b
                out.append((kind, i, QRectF(x, top - b - 5, b, b), enabled))
                x -= 2 + (self.NOTE_GAP if kind == "note" else 0)
        if not self.grid_mode:
            top = t.map(QPointF(0, 0)).y()
            bottom = t.map(QPointF(0, self.frame_h)).y()
            if self.max_pages > 1:
                for i in range(n + 1):
                    cx = t.map(QPointF(i * self.frame_w, 0)).x()
                    out.append(("add", i, QRectF(cx - 9, bottom + 6, 18, 18), n < self.max_pages))
            if not self.cross_mode():
                for i in range(1, n):
                    cx = t.map(QPointF(i * self.frame_w, 0)).x()
                    out.append(("join", i - 1, QRectF(cx - 11, bottom + 27, 22, 22), True))
        return out

    def control_at(self, t: QTransform, pos: QPointF, only: Optional[int] = None) -> Optional[Tuple[str, int]]:
        for kind, k, r, enabled in self.page_controls(t, only):
            if enabled and r.adjusted(-2, -2, 2, 2).contains(pos):
                return kind, k
        return None

    def control_tip(self, hit: Tuple[str, int]) -> str:
        kind, k = hit
        if kind == "lock" and self.page_locked(k):
            kind = "unlock"
        elif kind == "join" and self.joined(k):
            kind = "split"
        elif kind == "note" and self.page_note(k):
            return self._note_tip(k)
        tip = self.CONTROL_TIPS.get(kind, "")
        if kind in ("join", "split"):
            tip += f" (pagine {k + 1} e {k + 2})"
        return kb(tip)

    def _note_tip(self, k: int) -> str:
        """La nota si legge passando sul pulsante, senza aprirla (se è lunga, solo l'inizio)."""
        text = self.page_note(k)
        if len(text) > 400:
            text = text[:400].rstrip() + "…"
        body = html.escape(text).replace("\n", "<br>")
        return f"<b>Nota della pagina {k + 1}</b><br>{body}<br><i>Clicca per modificarla</i>"

    def update_page_marks(self, pages, outline: bool = True):
        """
        Ridisegna solo ciò che sta attorno a quelle pagine (nome, pulsanti, «+», catena e, con `outline`, il
        contorno della pagina corrente): cambiare pagina, o passarci sopra col mouse, non tocca le foto.
        """
        px = 1.0 / max(1e-6, self.display_scale)  # Un pixel dello schermo, in unità della tela
        side, top, bottom = 16 * px, 36 * px, 56 * px
        for k in {max(0, min(self.num_frames - 1, k)) for k in pages}:  # Il «+» dopo l'ultima ha il numero seguente
            x, w, h = k * self.frame_w, self.frame_w, self.frame_h
            self.update(QRectF(x - side, -top, w + 2 * side, top + 2 * px))
            self.update(QRectF(x - side, h - 2 * px, w + 2 * side, bottom))
            if outline:
                self.update(QRectF(x - side, 0, side + 2 * px, h))
                self.update(QRectF(x + w - 2 * px, 0, side + 2 * px, h))

    def set_hover(self, t: Optional[QTransform], pos: Optional[QPointF], only: Optional[int] = None):
        """Mouse sopra una vista della tela: pagina e pulsante sotto il mouse (None = uscito dalla vista)."""
        page = ctrl = None
        if t is not None and pos is not None:
            if only is not None:
                page = only
            else:
                inv, _ok = t.inverted()
                pt = inv.map(pos)
                label = self.LABEL_HEIGHT / max(1e-6, self.display_scale)
                if 0 <= pt.x() < self.frame_w * self.num_frames and -label <= pt.y() <= self.frame_h:
                    page = int(pt.x() // self.frame_w)
            ctrl = self.control_at(t, pos, only)
        elif only is not None and self.hover_page != only:
            return None  # Uscito da una pagina della griglia già entrando in un'altra
        if (page, ctrl) != (self.hover_page, self.hover_ctrl):
            touched = {self.hover_page, page} | {c[1] for c in (self.hover_ctrl, ctrl) if c}
            self.hover_page, self.hover_ctrl = page, ctrl
            self.update_page_marks(touched - {None}, outline=False)
        return ctrl

    def ctrl_icon(self, name: str, color: str, size: int = 14) -> QPixmap:
        key = (name, color, size)
        if key not in self._ctrl_icons:
            self._ctrl_icons[key] = icon_pixmap(name, color, size)
        return self._ctrl_icons[key]

    def paint_control(self, painter: QPainter, kind: str, k: int, r: QRectF, enabled: bool, hover: bool):
        """Un pulsante di pagina in pixel dello schermo."""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if kind == "add":
            c = r.center()
            painter.setPen(QPen(QColor(THEME["accent"] if hover else THEME["edge"]), 1.2))
            painter.setBrush(QColor(THEME["accent"]) if hover else QColor(THEME["frame"]))
            painter.drawEllipse(c, 8, 8)
            pen = QPen(QColor(THEME["accent_ink"] if hover else (THEME["muted"] if enabled else THEME["faint"])), 1.6)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawLine(QPointF(c.x() - 4, c.y()), QPointF(c.x() + 4, c.y()))
            painter.drawLine(QPointF(c.x(), c.y() - 4), QPointF(c.x(), c.y() + 4))
            painter.restore()
            return
        on = (kind == "lock" and self.page_locked(k)) or (kind == "join" and self.joined(k)) \
            or (kind == "note" and bool(self.page_note(k)))
        if hover:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(THEME["hover"]))
            painter.drawRoundedRect(r, 3, 3)
        if not enabled:
            color = THEME["faint"]
        elif kind == "delete" and hover:
            color = THEME["danger"]
        elif on:
            color = THEME["accent"]
        else:
            color = THEME["text"] if hover else THEME["muted"]
        name = {"left": "chevron_left", "right": "chevron_right", "delete": "trash",
                "lock": "lock" if on else "unlock", "note": "note_full" if on else "note",
                "join": "link" if on else "unlink"}.get(kind, kind)
        size = 16 if kind == "join" else 14
        if kind == "join" and not on and not hover:
            painter.setOpacity(0.55)  # Giunzione staccata: discreta, si accende passandoci sopra
        pm = self.ctrl_icon(name, color, size)
        painter.drawPixmap(QPointF(r.center().x() - size / 2, r.center().y() - size / 2), pm)
        painter.restore()

    def paint_page_controls(self, painter: QPainter, t: QTransform, only: Optional[int] = None,
                            area: Optional[QRectF] = None):
        """Disegna i pulsanti delle pagine (con `area` solo quelli lì dentro); il painter è già in pixel dello schermo."""
        for kind, k, r, enabled in self.page_controls(t, only):
            if area is not None and not area.intersects(r):
                continue
            self.paint_control(painter, kind, k, r, enabled, self.hover_ctrl == (kind, k))

    def label_room(self, i: int, page_w: float) -> float:
        """Larghezza per il testo dell'etichetta della pagina i, tolti i pulsanti che si vedono (0 = niente nome)."""
        actions, name = self._actions_shown(i, page_w)
        if not name:
            return 0.0
        if actions:
            page_w -= len(actions) * (self.CTRL_PX + 2) + (self.NOTE_GAP if len(actions) > 1 else 0) + self.EDGE_GAP
        return page_w

    def empty_pages(self) -> set:
        """Pagine senza nessun elemento (per l'invito a trascinarci le foto)."""
        if self._empty_pages is None:
            self._empty_pages = self._find_empty_pages()
        return self._empty_pages

    def _forget_empty_pages(self, *_):
        self._empty_pages = None

    def _find_empty_pages(self) -> set:
        full = set()
        for it in self.items():
            if isinstance(it, (PhotoItem, TextItem, ShapeItem)):
                full.add(int(it.sceneBoundingRect().center().x() // self.frame_w))
        return {k for k in range(self.num_frames) if k not in full}

    def paint_empty_page(self, painter: QPainter, page_dev: QRectF, k: int):
        """Invito discreto su una pagina vuota, in pixel dello schermo."""
        if page_dev.width() < 150 or page_dev.height() < 120:
            return
        dark = self.page_is_dark(k)
        painter.save()
        painter.setPen(QColor(255, 255, 255, 150) if dark else QColor(0, 0, 0, 110))
        painter.setFont(ui_font(12, QFont.Weight.DemiBold))
        c = page_dev.center()
        painter.drawText(QRectF(page_dev.left(), c.y() - 22, page_dev.width(), 22),
                         Qt.AlignmentFlag.AlignHCenter, "Pagina vuota")
        painter.setFont(ui_font(11))
        painter.drawText(QRectF(page_dev.left() + 8, c.y() + 2, page_dev.width() - 16, 40),
                         Qt.AlignmentFlag.AlignHCenter.value | Qt.TextFlag.TextWordWrap.value,
                         ("Trascina qui foto e video" if VIDEO_SUPPORTED else "Trascina qui foto")
                         + " dalla libreria o dal computer")
        painter.restore()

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
    @staticmethod
    def paint_current_outline(painter: QPainter, page_dev: QRectF):
        """Contorno della pagina corrente, in pixel dello schermo: 4 pixel fuori dalla pagina, sottile."""
        color = QColor(THEME["accent"])
        color.setAlpha(170)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(QPen(color, 1.5))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(page_dev.adjusted(-4.5, -4.5, 4.5, 4.5), 3, 3)
        painter.restore()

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
            # Pagina corrente: un filo del colore di accento staccato di qualche pixel dalla pagina
            page_dev = t.mapRect(QRectF(self.active_page * self.frame_w, 0, self.frame_w, self.frame_h))
            self.paint_current_outline(painter, page_dev)
        if not self.grid_mode:
            area = t.mapRect(rect).adjusted(-4, -4, 4, 4)  # Parte da ridisegnare: ciò che ne resta fuori si salta
            for i in range(self.num_frames):
                top_left = t.map(QPointF(i * self.frame_w, 0))
                page_w = t.map(QPointF((i + 1) * self.frame_w, 0)).x() - top_left.x()
                if not area.intersects(QRectF(top_left.x(), top_left.y() - self.LABEL_HEIGHT, page_w, self.LABEL_HEIGHT)):
                    continue
                painter.setFont(ui_font(11))
                self.draw_page_label(painter, QPointF(top_left.x() + 1, top_left.y() - 10), i,
                                     self.label_room(i, page_w))
            self.paint_page_controls(painter, t, area=area)
            if has_photos and self.num_frames > 1:
                for k in sorted(self.empty_pages()):
                    self.paint_empty_page(painter, t.mapRect(QRectF(k * self.frame_w, 0, self.frame_w, self.frame_h)), k)

        if not has_photos and not self.grid_mode:
            canvas_dev = t.mapRect(canvas_rect)
            if canvas_dev.width() > 220 and canvas_dev.height() > 160:
                c = canvas_dev.center()
                icon = self._empty_icon_light if not light_bg else self._empty_icon_dark
                painter.drawPixmap(QPointF(c.x() - 22, c.y() - 58), icon)
                painter.setPen(QColor("#3A3A3A") if light_bg else QColor(THEME["text"]))
                painter.setFont(ui_font(19, QFont.Weight.DemiBold, "display"))
                painter.drawText(QRectF(canvas_dev.left(), c.y() - 4, canvas_dev.width(), 30),
                                 Qt.AlignmentFlag.AlignHCenter, "Trascina qui foto e video" if VIDEO_SUPPORTED else "Trascina qui le tue foto")
                painter.setPen(QColor("#7A7A7A") if light_bg else QColor(THEME["muted"]))
                painter.setFont(ui_font(13))
                painter.drawText(QRectF(canvas_dev.left(), c.y() + 28, canvas_dev.width(), 24),
                                 Qt.AlignmentFlag.AlignHCenter, kb("oppure usa Aggiungi foto e video (Ctrl+O)" if VIDEO_SUPPORTED
                                                                      else "oppure usa Aggiungi foto (Ctrl+O)"))
        painter.restore()
