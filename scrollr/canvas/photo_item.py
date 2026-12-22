"""Foto interattiva sulla tela."""
import math
import os
import random
from typing import Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import Qt, QLineF, QPoint, QRectF, QPointF, pyqtSignal
from PyQt6.QtGui import (
    QPixmap, QPainter, QPen, QColor, QBrush, QPainterPath, QCursor, QTransform, QImage, QRadialGradient,
    QLinearGradient, QFont, QFontMetricsF, QPainterPathStroker, QPolygonF
)
from PyQt6.QtWidgets import QGraphicsObject, QGraphicsItem
from PIL import Image, ImageFilter

from scrollr.canvas.snap import is_drag, snap_selection
from scrollr.cutout import (
    DEFAULT_SOFT, Points, apply_mask, bounding_crop, clean_cutout, clean_soft, cut_image, gray_qimage_to_pil,
    mask_image
)
from scrollr.icons import draw_lock_badge, icon_pixmap
from scrollr.imaging import (
    IMAGE_CACHE, NEUTRAL_ADJUST, PIXEL_ADJUST, adjustments_active, apply_adjustments, auto_levels_lut, contrast_mean_of,
    pil_to_qimage, qimage_to_pil
)

_GRAIN_TILE: Optional[QImage] = None


def grain_tile() -> QImage:
    """Riquadro di rumore grigio sempre uguale (stesso seme): la grana non cambia a ogni ridisegno."""
    global _GRAIN_TILE
    if _GRAIN_TILE is None:
        side = 256
        data = random.Random(20261022).randbytes(side * side)
        gray = QImage(data, side, side, side, QImage.Format.Format_Grayscale8)
        _GRAIN_TILE = gray.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    return _GRAIN_TILE
from scrollr.theme import THEME, ui_font

FULL_CROP = (0.0, 0.0, 1.0, 1.0)

# Cornici messe dalle disposizioni «Polaroid» e «Pellicola» (stato `frame` della foto):
# "polaroid" = cartoncino bianco con la striscia larga in basso; "film" = fotogramma di una striscia
# orizzontale (perforazioni sopra e sotto); "film_v" = fotogramma di una striscia verticale.
FRAME_STYLES = ("", "polaroid", "film", "film_v")
FRAME_COLORS = {"polaroid": "#FFFFFF", "film": "#161616", "film_v": "#161616"}
# Polaroid: lati, alto e basso in frazioni del lato corto del cartoncino
POLAROID_SIDE, POLAROID_TOP, POLAROID_BOTTOM = 0.05, 0.065, 0.24
# Proporzioni (larghezza / altezza) del cartoncino con la finestra della foto quadrata
POLAROID_RATIO = 1.0 / (1.0 - 2.0 * POLAROID_SIDE + POLAROID_TOP + POLAROID_BOTTOM)
# Pellicola, in frazioni dello spessore della striscia: fascia delle perforazioni, nero tra due
# fotogrammi (per lato), passo, lunghezza e larghezza dei fori (come una pellicola da 35 mm)
FILM_BAND, FILM_SIDE = 0.16, 0.03
FILM_PITCH, FILM_HOLE_LONG, FILM_HOLE_SHORT = 0.136, 0.08, 0.055


def clean_crop(c) -> Tuple[float, float, float, float]:
    """Ritaglio valido (dentro la foto, non vuoto); se non lo è, la foto intera."""
    try:
        x0, y0, x1, y1 = (max(0.0, min(1.0, float(v))) for v in c)
    except (TypeError, ValueError):
        return FULL_CROP
    if x1 - x0 < 0.005 or y1 - y0 < 0.005:
        return FULL_CROP
    return (x0, y0, x1, y1)


class PhotoItem(QGraphicsObject):
    """
    Elemento grafico interattivo che rappresenta una foto sul canvas.
    Supporta:
    - Ridimensionamento cella tramite maniglie agli angoli (con object-fit: cover automatico),
      corretto anche su foto ruotate
    - Zoom interno e Pan interno (Alt + Trascina, Alt + Rotella o tramite slider)
    - Angoli arrotondati, bordo interno personalizzabile e rotazione
    - Snap magnetico a bordi/centri della tela, dei frame e delle altre foto
    """
    geometry_changed = pyqtSignal(object)  # Modifica in corso (per aggiornare l'Inspector)
    edit_finished = pyqtSignal()           # Modifica completata (per Annulla/Ripeti)
    dropped = pyqtSignal(object)           # Rilasciata dopo un trascinamento (forse su un'altra pagina)
    crop_requested = pyqtSignal(object)    # Doppio clic: apre la finestra del ritaglio
    HANDLE_PX = 11.0  # Maniglie di dimensione costante sullo schermo, a qualsiasi zoom
    EXPORT_RESAMPLE = Image.Resampling.LANCZOS  # Ricampionamento in esportazione
    MISSING_LABEL = "Foto mancante"
    MIN_CELL = 40.0
    SUPPORTS_CUTOUT = True  # La sagoma (scontorno a mano) vale per le foto, non per i video
    # Mentre si trascina uno slider dei colori le regolazioni si calcolano su una copia piccola della foto
    # (pronta subito); al rilascio si torna alla qualità piena (vedi _adjusted_pixmap)
    draft_adjust = False
    DRAFT_SIDE = 640

    _next_uid = 1

    def __init__(self, image_path: str, cell_w: float = 400.0, cell_h: float = 500.0, uid: Optional[int] = None):
        super().__init__()
        self.image_path = image_path
        if uid is None:
            uid = PhotoItem._next_uid
        self.uid = uid
        PhotoItem._next_uid = max(PhotoItem._next_uid, uid + 1)

        # Dimensioni del riquadro/cella della foto sul canvas
        self.cell_w = float(cell_w)
        self.cell_h = float(cell_h)

        # Ordine della foto nei layout automatici (indipendente dallo Z-index)
        self.layout_index = 0

        # Parametri di trasformazione interna (ritaglio / zoom dentro la cella)
        self.inner_zoom = 1.0       # 1.0 = riempie esattamente la cella (object-fit: cover)
        self.pan_x = 0.0            # Offset orizzontale interno (-1.0 a +1.0)
        self.pan_y = 0.0            # Offset verticale interno (-1.0 a +1.0)
        self.inner_rotation = 0.0   # Rotazione del contenuto dentro la cella (gradi), il riquadro resta fermo
        # Ritaglio della foto: parte dell'originale usata (sinistra, alto, destra, basso in frazioni 0..1,
        # sulla foto non specchiata). (0, 0, 1, 1) = foto intera.
        self.crop: Tuple[float, float, float, float] = FULL_CROP
        # Stiramento orizzontale della foto rispetto alle sue proporzioni vere (1.0 = non deformata):
        # cambia quando si tirano i quadratini sui lati
        self.stretch = 1.0

        # Stile cornice
        self.border_radius = 0.0
        self.border_width = 0.0
        self.border_color = QColor("#FFFFFF")
        self.auto_border = False    # Bordo aggiunto automaticamente dal layout Polaroid (progetti vecchi)
        self.frame = ""             # Cornice delle disposizioni Polaroid e Pellicola (vedi FRAME_STYLES)
        # Sagoma: contorno del soggetto da tenere (punti 0..1 sulla foto non specchiata, vedi scrollr/cutout.py);
        # fuori diventa trasparente. Con la sagoma bordo e ombra seguono il soggetto (effetto adesivo).
        self.cutout: Optional[Points] = None
        self.cutout_soft = DEFAULT_SOFT  # Morbidezza del bordo della sagoma 0..100

        # Colore, specchio, riempimento, opacità, ombra, blocco
        self.adjust = dict(NEUTRAL_ADJUST)
        self.flip_h = False
        self.flip_v = False
        self.fit_mode = "cover"     # "cover" = riempie il riquadro, "contain" = foto intera senza tagli
        self.photo_opacity = 100
        self.shadow = 0             # Intensità dell'ombra 0..100
        self.locked = False
        self.page_locked = False  # Pagina bloccata col lucchetto: l'elemento resta com'è
        self.group = 0              # Gruppo di elementi che si selezionano insieme (0 = nessuno)
        self.free = False           # Foto libera: fuori dalla disposizione automatica, si muove a mano
        # Riquadro prima di "Proporzioni foto", per poterci tornare con un clic
        self.saved_cell: Optional[dict] = None
        # Regolazioni colore già applicate all'anteprima (False) e alla sua bozza ("draft")
        self._adjusted_cache: Dict[object, Tuple[tuple, QPixmap]] = {}
        self._lod_cache: Dict[int, Tuple[int, QPixmap]] = {}  # Copie ridotte per la foto vista piccola
        self._shadow_cache: Optional[Tuple[tuple, QPixmap]] = None  # Ombra pronta per la tela
        self._brect_cache: Optional[Tuple[tuple, QRectF]] = None   # Ingombro (vedi boundingRect)
        self._auto_lut: Optional[Tuple[int, List[int]]] = None  # Livelli automatici (chiave dell'anteprima)
        self._mean_cache: Optional[Tuple[tuple, int]] = None  # Grigio medio del contrasto (vedi contrast_mean)
        self._color_thumb: Optional[Tuple[int, Image.Image]] = None  # Copia piccola su cui si calcolano i due sopra
        self._cut_cache: Optional[Tuple[tuple, QPixmap]] = None  # Anteprima scontornata
        self._sticker_cache: Optional[Tuple[tuple, QPainterPath]] = None  # Sagoma con il contorno, sulla cella

        # Stato interazione maniglie
        self._resizing_handle: Optional[str] = None
        self._resize_anchor_scene = QPointF()
        self._resize_ratio = 1.0
        self._resize_start = (1.0, 1.0, 1.0)  # Larghezza, altezza e stiramento all'inizio del trascinamento
        self._panning_inner = False
        self._dragging = False
        self._press_screen = QPoint()  # Dove è stato premuto il mouse, sullo schermo
        self._drag_moved = False  # Trascinamento vero, non un semplice clic (vedi is_drag)
        self._hovered = False
        self._last_mouse_scene_pos = QPointF()
        self.snap_enabled = True

        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsMovable |
            QGraphicsItem.GraphicsItemFlag.ItemIsSelectable |
            QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )
        self.setAcceptHoverEvents(True)
        self._update_transform_origin()

    @property
    def pixmap(self) -> QPixmap:
        return IMAGE_CACHE.preview(self.image_path)

    @property
    def is_missing(self) -> bool:
        """Il file non è stato trovato (spostato o rinominato): la foto resta sulla tela come segnaposto."""
        return not IMAGE_CACHE.has(self.image_path)

    def display_pixmap(self, sharp: bool = False) -> QPixmap:
        """
        Anteprima con le regolazioni colore applicate e la sagoma, se c'è (ricalcolata solo quando cambiano).
        Con sharp=True usa la versione nitida per lo zoom, se è già pronta.
        """
        if sharp and self.has_cutout and not self._drafting():
            ready = IMAGE_CACHE.hires(self._sharp_key(True))
            if ready is not None:
                return ready
            sharp = False
        pm = self._adjusted_pixmap(sharp)
        if not self.has_cutout or pm.isNull():
            return pm
        key = (pm.cacheKey(), tuple(self.cutout), self.cutout_soft)
        if self._cut_cache is None or self._cut_cache[0] != key:
            out = cut_image(qimage_to_pil(pm.toImage()), self.cutout, self.cutout_soft)
            self._cut_cache = (key, QPixmap.fromImage(pil_to_qimage(out)))
        return self._cut_cache[1]

    def _drafting(self) -> bool:
        """Slider dei colori trascinato: si vedono le regolazioni calcolate su una copia piccola."""
        return PhotoItem.draft_adjust and not self.pixmap.isNull() and adjustments_active(self.adjust) \
            and not self._showing_original()

    def _adjusted_pixmap(self, sharp: bool = False) -> QPixmap:
        """Anteprima (o versione nitida) con le sole regolazioni colore, senza la sagoma."""
        if self._drafting():
            return self._draft_pixmap()
        if sharp:
            ready = IMAGE_CACHE.hires(self._sharp_key(False))
            if ready is not None:
                return ready
        pm = self.pixmap
        if pm.isNull() or not adjustments_active(self.adjust) or self._showing_original():
            return pm
        key = self._adjust_key(pm)
        cached = self._adjusted_cache.get(False)
        if cached is None or cached[0] != key:
            out = apply_adjustments(qimage_to_pil(pm.toImage()), self.adjust, detail_scale=pm.width() / 1000.0,
                                    auto_lut=self.auto_lut(), contrast_mean=self.contrast_mean())
            cached = self._adjusted_cache[False] = (key, QPixmap.fromImage(pil_to_qimage(out)))
        return cached[1]

    # ---------- Versione nitida per lo zoom (calcolata in sottofondo, vedi ImageCache.request_hires) ----------
    def _sharp_key(self, cut: bool) -> tuple:
        """Versione nitida che serve ora: foto, regolazioni colore e, con cut=True, sagoma."""
        adjusted = adjustments_active(self.adjust) and not self._showing_original()
        return (self.image_path, tuple(self.adjust.get(k) for k in PIXEL_ADJUST) if adjusted else None,
                (tuple(tuple(p) for p in self.cutout), self.cutout_soft) if cut and self.has_cutout else None)

    def sharp_keys(self) -> List[tuple]:
        """Versioni nitide che il disegno userà: con sagoma ed effetti anche la foto intera (vedi _paint_cut_layer)."""
        keys = [self._sharp_key(True)]
        if self.has_cutout and self._effects_active():
            keys.append(self._sharp_key(False))
        return keys

    def request_sharp(self, key: tuple):
        """Chiede in sottofondo la versione nitida `key` (una di sharp_keys)."""
        if self._drafting() or not IMAGE_CACHE.wants_hires(key):
            return
        adj = dict(self.adjust) if key[1] is not None else None
        lut, mean = (self.auto_lut(), self.contrast_mean()) if adj else (None, None)
        cutout, soft = (list(self.cutout), self.cutout_soft) if key[2] is not None else (None, 0)

        def finish(img: Image.Image) -> Image.Image:
            if adj:
                img = apply_adjustments(img, adj, detail_scale=img.width / 1000.0, auto_lut=lut, contrast_mean=mean)
            return cut_image(img, cutout, soft) if cutout else img

        IMAGE_CACHE.request_hires(key, finish if adj or cutout else None)

    def _adjust_key(self, pm: QPixmap) -> tuple:
        return pm.cacheKey(), tuple((k, self.adjust.get(k)) for k in PIXEL_ADJUST)

    # ---------- Regolazioni preparate in anticipo (apertura di un progetto) ----------
    def adjusted_job(self) -> Optional[tuple]:
        """
        Ciò che serve per calcolare in un altro thread l'anteprima con le regolazioni colore, o None se
        non servono o sono già pronte. Senza, il primo disegno della tela le calcola tutte una dopo l'altra
        e la finestra resta ferma qualche secondo. Solo nel thread principale (legge la QPixmap).
        """
        if not self.needs_adjusted():
            return None
        pm = self.pixmap
        return (self._adjust_key(pm), qimage_to_pil(pm.toImage()), dict(self.adjust), pm.width() / 1000.0,
                self.auto_lut(), self.contrast_mean())

    def needs_adjusted(self) -> bool:
        """Ha regolazioni colore e l'anteprima regolata non è ancora pronta (controllo veloce)."""
        pm = self.pixmap
        if pm.isNull() or not adjustments_active(self.adjust):
            return False
        cached = self._adjusted_cache.get(False)
        return cached is None or cached[0] != self._adjust_key(pm)

    @staticmethod
    def compute_adjusted(job: tuple) -> QImage:
        """Calcolo di adjusted_job(): utilizzabile da più thread insieme (QImage sì, QPixmap no)."""
        _key, img, adj, detail_scale, auto_lut, mean = job
        return pil_to_qimage(apply_adjustments(img, adj, detail_scale=detail_scale, auto_lut=auto_lut,
                                               contrast_mean=mean))

    def store_adjusted(self, key: tuple, image: QImage):
        """Solo nel thread principale: conserva l'anteprima regolata, pronta per il primo disegno."""
        self._adjusted_cache[False] = (key, QPixmap.fromImage(image))

    def _draft_pixmap(self) -> QPixmap:
        """Regolazioni su una copia piccola, riportata alla misura dell'anteprima (slider trascinato)."""
        pm = self.pixmap
        key = (pm.cacheKey(), tuple((k, self.adjust.get(k)) for k in PIXEL_ADJUST))
        cached = self._adjusted_cache.get("draft")
        if cached is None or cached[0] != key:
            small = pm
            if max(pm.width(), pm.height()) > self.DRAFT_SIDE:
                small = pm.scaled(self.DRAFT_SIDE, self.DRAFT_SIDE, Qt.AspectRatioMode.KeepAspectRatio,
                                  Qt.TransformationMode.FastTransformation)
            out = apply_adjustments(qimage_to_pil(small.toImage()), self.adjust, detail_scale=small.width() / 1000.0,
                                    auto_lut=self.auto_lut(), contrast_mean=self.contrast_mean())
            draft = QPixmap.fromImage(pil_to_qimage(out))
            if draft.size() != pm.size():
                draft = draft.scaled(pm.size(), Qt.AspectRatioMode.IgnoreAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation)
            cached = self._adjusted_cache["draft"] = (key, draft)
        return cached[1]

    def color_source_pixmap(self) -> QPixmap:
        """Immagine su cui si calcolano livelli automatici e miniature dei filtri (un video usa la copertina)."""
        return self.pixmap

    def _color_source_small(self) -> Optional[Image.Image]:
        """Copia piccola dell'immagine su cui si calcolano livelli automatici e grigio medio."""
        pm = self.color_source_pixmap()
        if pm.isNull():
            return None
        if self._color_thumb is None or self._color_thumb[0] != pm.cacheKey():
            small = qimage_to_pil(pm.toImage()).convert("RGB")
            small.thumbnail((400, 400))
            self._color_thumb = (pm.cacheKey(), small)
        return self._color_thumb[1]

    def contrast_mean(self) -> Optional[int]:
        """
        Grigio attorno a cui si allarga il contrasto: quello della foto intera (di un video: della copertina),
        lo stesso sulla tela e in esportazione, che legge solo la parte visibile. In un video vale per tutti i
        fotogrammi: con la media di ciascuno la luminosità «pulserebbe» quando la scena cambia.
        """
        if not self.adjust.get("contrast"):
            return None
        small = self._color_source_small()
        if small is None:
            return None
        key = (self._color_thumb[0], bool(self.adjust.get("auto")), self.adjust.get("brightness", 0))
        if self._mean_cache is None or self._mean_cache[0] != key:
            self._mean_cache = (key, contrast_mean_of(small, self.adjust, self.auto_lut()))
        return self._mean_cache[1]

    def auto_lut(self) -> Optional[List[int]]:
        """Livelli automatici calcolati una volta sull'anteprima della foto intera (None se non servono)."""
        if not self.adjust.get("auto"):
            return None
        small = self._color_source_small()
        if small is None:
            return None
        if self._auto_lut is None or self._auto_lut[0] != self._color_thumb[0]:
            self._auto_lut = (self._color_thumb[0], auto_levels_lut(small))
        return self._auto_lut[1]

    def _showing_original(self) -> bool:
        """Pulsante Prima/dopo tenuto premuto: si vede la foto senza regolazioni (mai in esportazione)."""
        scene = self.scene()
        return bool(scene) and getattr(scene, "show_original", False) and not getattr(scene, "is_exporting", False)

    LOD_STEPS = 3  # Copie ridotte a 1/2, 1/4, 1/8 dell'anteprima

    def _lod_pixmap(self, pm: QPixmap, painter: QPainter, src_w: float, draw_w: float) -> QPixmap:
        """
        Foto piccola sullo schermo (molte pagine, zoom indietro): disegnarla dall'anteprima intera costa
        molto ed è inutile. Si usa la copia ridotta più piccola che ha ancora almeno un pixel per pixel
        dello schermo, calcolata una volta e tenuta finché l'anteprima non cambia.
        """
        t = painter.worldTransform()
        device = painter.device()
        ratio = device.devicePixelRatioF() if device is not None else 1.0
        on_screen = math.hypot(t.m11(), t.m12()) * draw_w * ratio  # Larghezza disegnata, in pixel dello schermo
        density = on_screen / max(1e-6, src_w)                    # Pixel dello schermo per pixel dell'anteprima
        k = 0
        while k < self.LOD_STEPS and density * (2 ** (k + 1)) <= 1.0 and min(pm.width(), pm.height()) >> (k + 1) >= 16:
            k += 1
        if k == 0:
            return pm
        cached = self._lod_cache.get(k)
        if cached is None or cached[0] != pm.cacheKey():
            small = pm.scaled(max(1, pm.width() >> k), max(1, pm.height() >> k),
                              Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            cached = self._lod_cache[k] = (pm.cacheKey(), small)
        return cached[1]

    def _needs_sharp(self, painter: QPainter) -> bool:
        """La foto è mostrata più grande dell'anteprima (zoom forte): serve la versione nitida."""
        pm = self.pixmap
        if pm.width() <= 0 or pm.height() <= 0:
            return False
        src = self._crop_rect(pm.width(), pm.height())
        draw_w, draw_h = self._cover_geometry(src.width(), src.height())[3:5]
        device = painter.device()
        ratio = device.devicePixelRatioF() if device is not None else 1.0
        enlarge = max(draw_w / max(1e-6, src.width()), draw_h / max(1e-6, src.height()))
        return enlarge * self._view_scale() * ratio > 1.15

    def set_locked(self, locked: bool):
        self.locked = bool(locked)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, not (self.locked or self.page_locked))
        self.update()

    def set_page_locked(self, on: bool):
        """
        Pagina bloccata: l'elemento non si seleziona, non si sposta e non riceve i clic
        (trascinandoci sopra si sposta la vista, come sul vuoto).
        """
        self.page_locked = bool(on)
        if self.page_locked:
            self.setSelected(False)
            self.unsetCursor()
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, not self.page_locked)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, not (self.locked or self.page_locked))
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton if self.page_locked else Qt.MouseButton.AllButtons)
        self.setAcceptHoverEvents(not self.page_locked)

    def set_free(self, free: bool):
        self.free = bool(free)
        self.setToolTip("Foto libera: non segue la disposizione automatica" if self.free else "")

    def set_photo_opacity(self, value: int):
        self.photo_opacity = int(value)
        self.setOpacity(self.photo_opacity / 100.0)

    def set_shadow(self, value: int):
        self.prepareGeometryChange()
        self.shadow = int(value)
        self.update()

    # ---------- Sagoma ----------
    @property
    def has_cutout(self) -> bool:
        return self.SUPPORTS_CUTOUT and self.cutout is not None

    def apply_cutout(self, points, soft: int = DEFAULT_SOFT):
        """
        Imposta la sagoma (None la toglie). Con una sagoma il ritaglio si stringe attorno al soggetto
        e il riquadro ne prende la forma, come con «Ritaglia».
        """
        had_cutout = self.cutout is not None
        self.cutout = clean_cutout(points) if self.SUPPORTS_CUTOUT else None
        self.cutout_soft = clean_soft(soft)
        self._sticker_cache = None
        self.prepareGeometryChange()
        # Con la sagoma il soggetto deve entrare sempre tutto nel riquadro, qualunque forma gli dia la
        # disposizione (attorno è trasparente, non si vedono bande); senza, si torna a riempire il riquadro
        if self.cutout is not None:
            self.fit_mode = "contain"
        elif had_cutout:
            self.fit_mode = "cover"
        if self.cutout is not None:
            pm = self.pixmap
            w, h = (pm.width(), pm.height()) if not pm.isNull() else (1000, 1000)
            self.apply_crop(bounding_crop(self.cutout, self.cutout_soft, w, h), fit_cell=True)
        self.update()

    def cutout_image(self) -> Optional[Image.Image]:
        """
        Il soggetto scontornato alla risoluzione dell'originale, per «Salva sagoma come PNG»: ritagliato
        attorno alla sagoma, con le regolazioni colore e lo specchio, sfondo trasparente. None se non si può.
        """
        if not self.has_cutout or self.is_missing:
            return None
        full = IMAGE_CACHE.decode_full(self.image_path)
        x0, y0, x1, y1 = bounding_crop(self.cutout, self.cutout_soft, full.width, full.height)
        box = (math.floor(x0 * full.width), math.floor(y0 * full.height),
               math.ceil(x1 * full.width), math.ceil(y1 * full.height))
        part = full.crop(box)
        part = apply_adjustments(part, self.adjust, detail_scale=full.width / 1000.0, auto_lut=self.auto_lut(),
                                 contrast_mean=self.contrast_mean())
        out = apply_mask(part, mask_image(self.cutout, self.cutout_soft, full.width, full.height,
                                          tuple(float(v) for v in box), part.size))
        if self.flip_h:
            out = out.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        if self.flip_v:
            out = out.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        return out

    def _sticker(self) -> bool:
        """Sagoma su una foto senza cornice: bordo e ombra seguono il soggetto invece del riquadro."""
        return self.has_cutout and not self.frame and not self.is_missing

    def silhouette_path(self) -> Optional[QPainterPath]:
        """Sagoma nelle coordinate della cella, così come si vede (ritaglio, zoom, rotazione, specchio),
        tagliata dal riquadro con i suoi angoli arrotondati. None se non c'è."""
        pm = self.pixmap
        if not self.has_cutout or pm.width() <= 0 or pm.height() <= 0:
            return None
        src = self._crop_rect(pm.width(), pm.height())
        _, dx, dy, dw, dh = self._cover_geometry(src.width(), src.height())
        x0, y0, x1, y1 = self.crop
        kx, ky = dw / max(1e-9, x1 - x0), dh / max(1e-9, y1 - y0)
        path = QPainterPath()
        path.addPolygon(QPolygonF([QPointF(dx + (u - x0) * kx, dy + (v - y0) * ky) for u, v in self.cutout]))
        path.closeSubpath()
        path.setFillRule(Qt.FillRule.WindingFill)  # Come la maschera (scrollr/cutout.py)
        path = self._image_transform().map(path)
        radius = min(self.border_radius, self.cell_w / 2.0, self.cell_h / 2.0)
        box = QPainterPath()
        box.addRoundedRect(self.window_rect(), radius, radius)
        return path.intersected(box)

    def _sticker_key(self) -> tuple:
        return (tuple(self.cutout or ()), self.crop, self.cell_w, self.cell_h, self.inner_zoom, self.pan_x, self.pan_y,
                self.inner_rotation, self.flip_h, self.flip_v, self.stretch, self.fit_mode, self.border_radius,
                self.border_width, self.pixmap.cacheKey())

    def sticker_shape(self) -> Optional[QPainterPath]:
        """Sagoma più il contorno «adesivo» largo quanto il bordo (in coordinate della cella)."""
        key = self._sticker_key()
        if self._sticker_cache is not None and self._sticker_cache[0] == key:
            return self._sticker_cache[1]
        sil = self.silhouette_path()
        if sil is None:
            return None
        shape = sil
        if self.border_width > 0:
            stroker = QPainterPathStroker()
            stroker.setWidth(self.border_width * 2.0)
            stroker.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
            shape = stroker.createStroke(sil).united(sil)
        self._sticker_cache = (key, shape)
        return shape

    # ---------- Stato (per Annulla/Ripeti e salvataggio progetto) ----------
    def get_state(self) -> dict:
        return {
            "uid": self.uid,
            "path": self.image_path,
            "x": round(self.pos().x(), 3),
            "y": round(self.pos().y(), 3),
            "w": round(self.cell_w, 3),
            "h": round(self.cell_h, 3),
            "rotation": round(self.rotation(), 3),
            "z": self.zValue(),
            "layout_index": self.layout_index,
            "inner_zoom": round(self.inner_zoom, 4),
            "pan_x": round(self.pan_x, 4),
            "pan_y": round(self.pan_y, 4),
            "inner_rotation": round(self.inner_rotation, 3),
            "crop": [round(v, 5) for v in self.crop],
            "stretch": round(self.stretch, 5),
            "border_radius": self.border_radius,
            "border_width": self.border_width,
            "border_color": self.border_color.name(QColor.NameFormat.HexArgb),
            "auto_border": self.auto_border,
            "frame": self.frame,
            "cutout": [[round(x, 5), round(y, 5)] for x, y in self.cutout] if self.cutout else None,
            "cutout_soft": self.cutout_soft,
            "adjust": dict(self.adjust),
            "flip_h": self.flip_h,
            "flip_v": self.flip_v,
            "fit_mode": self.fit_mode,
            "opacity": self.photo_opacity,
            "shadow": self.shadow,
            "locked": self.locked,
            "page_locked": self.page_locked,
            "free": self.free,
            "saved_cell": dict(self.saved_cell) if self.saved_cell else None,
            "group": self.group,
        }

    def set_state(self, s: dict):
        self.set_cell_size(s["w"], s["h"])
        self.setPos(s["x"], s["y"])
        self.setRotation(s["rotation"])
        self.setZValue(s["z"])
        self.layout_index = s["layout_index"]
        self.inner_zoom = s["inner_zoom"]
        self.pan_x = s["pan_x"]
        self.pan_y = s["pan_y"]
        self.inner_rotation = s.get("inner_rotation", 0.0)
        self.crop = clean_crop(s.get("crop", FULL_CROP))
        self.stretch = min(20.0, max(0.05, float(s.get("stretch", 1.0))))
        self.border_radius = s["border_radius"]
        self.border_width = s["border_width"]
        self.border_color = QColor(s["border_color"])
        self.auto_border = s.get("auto_border", False)
        frame = s.get("frame", "")
        self.frame = frame if frame in FRAME_STYLES else ""
        self.prepareGeometryChange()  # Con la sagoma il contorno adesivo esce dal riquadro
        self.cutout = clean_cutout(s.get("cutout")) if self.SUPPORTS_CUTOUT else None
        self.cutout_soft = clean_soft(s.get("cutout_soft", DEFAULT_SOFT))
        self._sticker_cache = None
        self.adjust = dict(NEUTRAL_ADJUST, **s.get("adjust", {}))
        self.flip_h = s.get("flip_h", False)
        self.flip_v = s.get("flip_v", False)
        self.fit_mode = s.get("fit_mode", "cover")
        self.set_photo_opacity(s.get("opacity", 100))
        self.set_shadow(s.get("shadow", 0))
        self.set_locked(s.get("locked", False))
        self.set_page_locked(s.get("page_locked", False))
        self.set_free(s.get("free", False))
        self.saved_cell = dict(s["saved_cell"]) if s.get("saved_cell") else None
        self.group = int(s.get("group", 0))
        self.update()

    # ---------- Geometria ----------
    def _update_transform_origin(self):
        self.setTransformOriginPoint(self.cell_w / 2.0, self.cell_h / 2.0)

    def set_cell_size(self, w: float, h: float):
        self.prepareGeometryChange()
        self.cell_w = max(self.MIN_CELL, float(w))
        self.cell_h = max(self.MIN_CELL, float(h))
        self._update_transform_origin()
        self.update()

    def view_scale_changed(self):
        # Le maniglie hanno dimensione costante sullo schermo: il boundingRect cambia con lo zoom
        self.prepareGeometryChange()
        self.update()

    def _view_scale(self) -> float:
        # Zoom della vista attiva (in fila o a scacchiera), impostato dalla finestra
        scene = self.scene()
        return max(0.01, getattr(scene, "display_scale", 1.0)) if scene else 1.0

    def _handle_size(self) -> float:
        return self.HANDLE_PX / self._view_scale()

    def _pos_for_local_point(self, local: QPointF, scene_target: QPointF) -> QPointF:
        """Posizione dell'item tale che il punto locale `local` cada su `scene_target` (rotazione inclusa)."""
        origin = QPointF(self.cell_w / 2.0, self.cell_h / 2.0)
        rotated = QTransform().rotate(self.rotation()).map(local - origin)
        return scene_target - origin - rotated

    def reset_aspect_to_original(self):
        """
        Adatta il riquadro alle proporzioni originali della foto, restando DENTRO il riquadro attuale
        (così non copre le foto vicine) e mantenendo fisso il centro. Il riquadro di prima viene
        ricordato: restore_saved_cell() lo ripristina.
        """
        pm = self.pixmap
        if pm.width() > 0 and pm.height() > 0:
            if self.saved_cell is None:
                self.saved_cell = {"x": self.pos().x(), "y": self.pos().y(), "w": self.cell_w, "h": self.cell_h,
                                   "inner_zoom": self.inner_zoom, "pan_x": self.pan_x, "pan_y": self.pan_y,
                                   "stretch": self.stretch}
            self.stretch = 1.0
            center = self.mapToScene(QPointF(self.cell_w / 2.0, self.cell_h / 2.0))
            ratio = self.source_ratio()
            new_w = min(self.cell_w, self.cell_h * ratio)
            new_h = new_w / ratio
            self.set_cell_size(new_w, new_h)
            self.setPos(center - QPointF(self.cell_w / 2.0, self.cell_h / 2.0))
            self.pan_x = 0.0
            self.pan_y = 0.0
            self.inner_zoom = 1.0
            self.update()

    def restore_saved_cell(self):
        """Torna al riquadro com'era prima di "Proporzioni foto"."""
        sc = self.saved_cell
        if sc is None:
            return
        self.set_cell_size(sc["w"], sc["h"])
        self.setPos(sc["x"], sc["y"])
        self.inner_zoom, self.pan_x, self.pan_y = sc["inner_zoom"], sc["pan_x"], sc["pan_y"]
        self.stretch = sc.get("stretch", self.stretch)
        self.saved_cell = None
        self.update()

    # ---------- Ritaglio ----------
    def has_crop(self) -> bool:
        return self.crop != FULL_CROP

    def _crop_rect(self, img_w: float, img_h: float) -> QRectF:
        """Parte ritagliata, in pixel di un'immagine di img_w × img_h (foto non specchiata)."""
        x0, y0, x1, y1 = self.crop
        return QRectF(x0 * img_w, y0 * img_h, (x1 - x0) * img_w, (y1 - y0) * img_h)

    def source_ratio(self) -> float:
        """Proporzioni (larghezza / altezza) della foto ritagliata: le usano i layout e «Proporzioni foto»."""
        pm = self.pixmap
        if pm.width() <= 0 or pm.height() <= 0:
            return 1.0
        src = self._crop_rect(pm.width(), pm.height())
        return src.width() * self.stretch / src.height() if src.height() > 0 else 1.0

    def apply_crop(self, crop, fit_cell: bool = True):
        """
        Imposta il ritaglio e riparte da un'inquadratura pulita (zoom 100%, centrata).
        Con fit_cell il riquadro prende la forma del ritaglio, tenendo fermo il centro: una foto libera
        mantiene circa la stessa area, una foto nella disposizione resta dentro il suo spazio.
        """
        self.crop = clean_crop(crop)
        self.inner_zoom = 1.0
        self.pan_x = self.pan_y = 0.0
        self.saved_cell = None
        if fit_cell and not self.is_missing:
            ratio = self.source_ratio()
            center = self.mapToScene(QPointF(self.cell_w / 2.0, self.cell_h / 2.0))
            if self.free:
                area = self.cell_w * self.cell_h
                new_w, new_h = math.sqrt(area * ratio), math.sqrt(area / ratio)
            else:
                new_w = min(self.cell_w, self.cell_h * ratio)
                new_h = new_w / ratio
            self.set_cell_size(new_w, new_h)
            self.setPos(center - QPointF(self.cell_w / 2.0, self.cell_h / 2.0))
        self.update()

    def zoom_by(self, step: float):
        self.inner_zoom = max(1.0, min(4.0, self.inner_zoom + step))
        self.update()
        self.geometry_changed.emit(self)
        self.edit_finished.emit()

    def _rotated_cell_extent(self) -> Tuple[float, float]:
        """Ingombro della cella vista nel sistema di riferimento ruotato dell'immagine."""
        th = math.radians(self.inner_rotation)
        c, s = abs(math.cos(th)), abs(math.sin(th))
        win = self.window_rect()  # Con la cornice conta solo la sua finestra
        return win.width() * c + win.height() * s, win.width() * s + win.height() * c

    def _image_transform(self) -> QTransform:
        """Dal sistema dell'immagine (origine al centro della cella, o della finestra della cornice, assi
        ruotati) alle coordinate della cella."""
        t = QTransform()
        center = self.window_rect().center()
        t.translate(center.x(), center.y())
        t.rotate(self.inner_rotation)
        t.scale(-1.0 if self.flip_h else 1.0, -1.0 if self.flip_v else 1.0)
        return t

    def _cover_geometry(self, img_w: float, img_h: float) -> Tuple[float, float, float, float, float]:
        """
        Restituisce (scala, dx, dy, draw_w, draw_h) per object-fit: cover + zoom + pan + rotazione interna.
        Il rettangolo (dx, dy, draw_w, draw_h) è nel sistema di _image_transform(): la foto ruotata
        copre sempre l'intera cella, così non compaiono mai angoli vuoti.
        """
        img_w = img_w * self.stretch
        need_w, need_h = self._rotated_cell_extent()
        if self.fit_mode == "contain":
            # Foto intera: l'immagine (ruotata) entra tutta nel riquadro
            th = math.radians(self.inner_rotation)
            c, s = abs(math.cos(th)), abs(math.sin(th))
            box_w, box_h = img_w * c + img_h * s, img_w * s + img_h * c
            win = self.window_rect()
            scale_cover = min(win.width() / box_w, win.height() / box_h) * self.inner_zoom
        else:
            scale_cover = max(need_w / img_w, need_h / img_h) * self.inner_zoom
        draw_w = img_w * scale_cover
        draw_h = img_h * scale_cover
        max_dx = max(0.0, (draw_w - need_w) / 2.0)
        max_dy = max(0.0, (draw_h - need_h) / 2.0)
        dx = -draw_w / 2.0 + (self.pan_x * max_dx)
        dy = -draw_h / 2.0 + (self.pan_y * max_dy)
        return scale_cover, dx, dy, draw_w, draw_h

    def _pan_margins(self) -> Tuple[float, float]:
        pm = self.pixmap
        if pm.width() <= 0 or pm.height() <= 0:
            return 0.0, 0.0
        src = self._crop_rect(pm.width(), pm.height())
        _, _, _, draw_w, draw_h = self._cover_geometry(src.width(), src.height())
        need_w, need_h = self._rotated_cell_extent()
        return max(0.0, (draw_w - need_w) / 2.0), max(0.0, (draw_h - need_h) / 2.0)

    def boundingRect(self) -> QRectF:
        # Qt lo chiede molte volte a ogni ridisegno: si ricalcola solo se cambia qualcosa da cui dipende
        scene = self.scene()
        vs = max(0.01, getattr(scene, "display_scale", 1.0)) if scene else 1.0
        shadow = self.effective_shadow() if self.frame == "polaroid" else self.shadow
        # Con la sagoma il contorno adesivo esce dal riquadro di quanto è largo il bordo
        sticker = self.border_width if self.has_cutout and not self.frame else 0.0
        key = (self.cell_w, self.cell_h, vs, shadow, sticker)
        cached = self._brect_cache
        if cached is not None and cached[0] == key:
            return QRectF(cached[1])
        ext = 0.0 if shadow <= 0 else min(self.cell_w, self.cell_h) * 0.05 + 8.0  # Come _shadow_extent()
        margin = max(self.HANDLE_PX / vs + 4.0 / vs, ext * 1.4 + sticker, sticker + 2.0)
        rect = QRectF(-margin, -margin, self.cell_w + margin * 2, self.cell_h + margin * 2)
        self._brect_cache = (key, rect)
        return QRectF(rect)

    def shape(self) -> QPainterPath:
        # Area cliccabile = solo la foto (+ maniglie se selezionata), non tutto il boundingRect
        path = QPainterPath()
        path.addRect(QRectF(0, 0, self.cell_w, self.cell_h))
        if self.isSelected():
            grow = self._handle_size() * 0.4
            for rect in self._get_handle_rects().values():
                path.addEllipse(rect.adjusted(-grow, -grow, grow, grow))
        return path

    def _get_handle_rects(self) -> dict:
        hs = self._handle_size()
        half = hs / 2.0
        w, h = self.cell_w, self.cell_h
        # Prima gli angoli (mantengono le proporzioni), poi i lati (cambiano la forma)
        return {
            "tl": QRectF(-half, -half, hs, hs),
            "tr": QRectF(w - half, -half, hs, hs),
            "bl": QRectF(-half, h - half, hs, hs),
            "br": QRectF(w - half, h - half, hs, hs),
            "t": QRectF(w / 2.0 - half, -half, hs, hs),
            "b": QRectF(w / 2.0 - half, h - half, hs, hs),
            "l": QRectF(-half, h / 2.0 - half, hs, hs),
            "r": QRectF(w - half, h / 2.0 - half, hs, hs),
        }

    def _handle_at(self, pos: QPointF) -> Optional[str]:
        if not self.isSelected() or self.locked:
            return None
        grow = self._handle_size() * 0.4
        # Su una foto piccola i quadratini si sovrappongono: vince quello più vicino al puntatore
        hits = [(QLineF(rect.center(), pos).length(), name) for name, rect in self._get_handle_rects().items()
                if rect.adjusted(-grow, -grow, grow, grow).contains(pos)]
        return min(hits)[1] if hits else None

    # ---------- Cornice Polaroid / Pellicola ----------
    def frame_insets(self) -> Tuple[float, float, float, float]:
        """Spessori della cornice (sinistra, alto, destra, basso), in misure della tela."""
        w, h = self.cell_w, self.cell_h
        if self.frame == "polaroid":
            m = min(w, h)
            return POLAROID_SIDE * m, POLAROID_TOP * m, POLAROID_SIDE * m, POLAROID_BOTTOM * m
        if self.frame == "film":
            return FILM_SIDE * h, FILM_BAND * h, FILM_SIDE * h, FILM_BAND * h
        if self.frame == "film_v":
            return FILM_BAND * w, FILM_SIDE * w, FILM_BAND * w, FILM_SIDE * w
        return 0.0, 0.0, 0.0, 0.0

    def window_rect(self) -> QRectF:
        """Parte del riquadro in cui si vede la foto: tutto il riquadro, o la finestra della cornice."""
        left, top, right, bottom = self.frame_insets()
        return QRectF(left, top, max(0.0, self.cell_w - left - right), max(0.0, self.cell_h - top - bottom))

    def film_holes(self) -> List[QRectF]:
        """Perforazioni di un fotogramma di pellicola: distribuite lungo il fotogramma, così fotogrammi
        attaccati formano una striscia continua."""
        if self.frame not in ("film", "film_v"):
            return []
        vertical = self.frame == "film_v"
        thick, length = (self.cell_w, self.cell_h) if vertical else (self.cell_h, self.cell_w)
        count = max(1, round(length / (FILM_PITCH * thick)))
        pitch = length / count
        along = min(FILM_HOLE_LONG * thick, pitch * 0.6)
        across = FILM_HOLE_SHORT * thick
        holes = []
        for i in range(count):
            a = (i + 0.5) * pitch - along / 2.0
            for c in (FILM_BAND * thick / 2.0, thick - FILM_BAND * thick / 2.0):
                b = c - across / 2.0
                holes.append(QRectF(b, a, across, along) if vertical else QRectF(a, b, along, across))
        return holes

    def _paint_frame(self, painter: QPainter, outer: QPainterPath):
        """Cartoncino o pellicola intorno alla finestra; i fori lasciano vedere quello che c'è sotto."""
        path = QPainterPath(outer)
        path.setFillRule(Qt.FillRule.OddEvenFill)
        path.addRect(self.window_rect())
        for hole in self.film_holes():
            r = hole.width() * 0.22 if self.frame == "film" else hole.height() * 0.22
            path.addRoundedRect(hole, r, r)
        painter.fillPath(path, QColor(FRAME_COLORS[self.frame]))

    def _depth_edge(self) -> float:
        """Spessore del filo che fa vedere il bordo del cartoncino e della finestra (rilievo)."""
        return max(0.8, 0.004 * min(self.cell_w, self.cell_h))

    def _paint_depth_window(self, painter: QPainter, win: QRectF, depth: float):
        """Rilievo, dentro la finestra: riflesso lucido in diagonale e ombra del cartoncino sulla foto
        (in alto e a sinistra), così la foto sembra incassata sotto il bordo."""
        if win.isEmpty():
            return
        gloss = QLinearGradient(win.topLeft(), win.bottomRight())
        gloss.setColorAt(0.0, QColor(255, 255, 255, round(255 * 0.18 * depth)))
        gloss.setColorAt(0.45, QColor(255, 255, 255, 0))
        gloss.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillRect(win, QBrush(gloss))
        s = 0.045 * min(self.cell_w, self.cell_h)
        top = QLinearGradient(QPointF(0.0, win.top()), QPointF(0.0, win.top() + s))
        top.setColorAt(0.0, QColor(0, 0, 0, round(255 * 0.45 * depth)))
        top.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(QRectF(win.left(), win.top(), win.width(), s), QBrush(top))
        left = QLinearGradient(QPointF(win.left(), 0.0), QPointF(win.left() + s, 0.0))
        left.setColorAt(0.0, QColor(0, 0, 0, round(255 * 0.30 * depth)))
        left.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(QRectF(win.left(), win.top(), s, win.height()), QBrush(left))

    def _paint_depth_card(self, painter: QPainter, outer: QPainterPath, win: QRectF, depth: float):
        """Rilievo, sul cartoncino: luce dall'alto a sinistra (più scuro verso il basso a destra) e fili
        sottili sul bordo esterno e su quello della finestra, che danno lo spessore della carta."""
        card = QPainterPath(outer)
        card.setFillRule(Qt.FillRule.OddEvenFill)
        card.addRect(win)
        shade = QLinearGradient(QPointF(0.0, 0.0), QPointF(self.cell_w, self.cell_h))
        shade.setColorAt(0.0, QColor(0, 0, 0, 0))
        shade.setColorAt(1.0, QColor(0, 0, 0, round(255 * 0.10 * depth)))
        painter.fillPath(card, QBrush(shade))
        e = self._depth_edge()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        pen = QPen(QColor(0, 0, 0, round(255 * 0.22 * depth)), e)
        pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
        painter.setPen(pen)
        painter.drawRect(win)
        pen.setColor(QColor(0, 0, 0, round(255 * 0.20 * depth)))
        painter.setPen(pen)
        radius = min(self.border_radius, self.cell_w / 2.0, self.cell_h / 2.0)
        edge = QRectF(e / 2.0, e / 2.0, self.cell_w - e, self.cell_h - e)
        if radius > 0:
            r = max(0.0, radius - e / 2.0)
            painter.drawRoundedRect(edge, r, r)
        else:
            painter.drawRect(edge)

    # ---------- Disegno ----------
    def _shadow_extent(self) -> float:
        return 0.0 if self.effective_shadow() <= 0 else min(self.cell_w, self.cell_h) * 0.05 + 8.0

    def effective_shadow(self) -> int:
        """Ombra disegnata: quella della foto o, per le Polaroid, quella della disposizione se è più forte."""
        scene = self.scene()
        if self.frame == "polaroid" and hasattr(scene, "polaroid_look"):
            return max(self.shadow, scene.polaroid_look(self)[0])  # Della pagina in cui si trova
        return self.shadow

    def polaroid_depth(self) -> float:
        """Rilievo 3D delle Polaroid (0..1), dalla disposizione; 0 per le altre foto."""
        scene = self.scene()
        if self.frame != "polaroid" or not hasattr(scene, "polaroid_look"):
            return 0.0
        return max(0, min(100, scene.polaroid_look(self)[1])) / 100.0

    SHADOW_STEPS = 12
    SHADOW_MAX_PX = 512  # Lato massimo dell'ombra pronta (~1 MB): è sfumata, ingrandita non si nota

    def _shadow_rect(self) -> QRectF:
        """Ingombro dell'ombra, nelle coordinate della foto."""
        ext = self._shadow_extent()
        g = ext * 0.6
        return QRectF(-g, -g + ext * 0.35, self.cell_w + 2 * g, self.cell_h + 2 * g)

    def _draw_shadow_rings(self, painter: QPainter, radius: float):
        """Ombra morbida sotto la foto: rettangoli arrotondati sempre più piccoli e trasparenti."""
        ext = self._shadow_extent()
        steps = self.SHADOW_STEPS
        alpha = max(1, min(255, round(255 * (self.effective_shadow() / 100.0) * 0.075)))
        off = ext * 0.35
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, alpha))
        for i in range(steps):
            g = ext * (1.0 - i / steps) * 0.6
            painter.drawRoundedRect(QRectF(-g, -g + off, self.cell_w + 2 * g, self.cell_h + 2 * g), radius + g, radius + g)
        painter.restore()

    def _paint_shadow(self, painter: QPainter, radius: float, exact: bool = False):
        """
        Ombra della foto. Sulla tela si disegna da un'immagine pronta (i dodici rettangoli sfumati costano
        molto a ogni ridisegno, anche solo scorrendo); in esportazione (`exact`) si disegna sempre da capo.
        """
        if exact:
            self._draw_shadow_rings(painter, radius)
            return
        rect = self._shadow_rect()
        t = painter.worldTransform()
        device = painter.device()
        ratio = device.devicePixelRatioF() if device is not None else 1.0
        res = math.hypot(t.m11(), t.m12()) * ratio  # Pixel dello schermo per unità della foto
        res = min(res, self.SHADOW_MAX_PX / max(1.0, rect.width(), rect.height()))
        res = 2.0 ** (math.ceil(math.log2(max(1e-4, res)) * 4) / 4)  # A gradini: lo zoom non la rifà sempre
        key = (round(self.cell_w, 2), round(self.cell_h, 2), round(radius, 2), self.effective_shadow(), res)
        cached = self._shadow_cache
        if cached is None or cached[0] != key:
            w = max(1, math.ceil(rect.width() * res))
            h = max(1, math.ceil(rect.height() * res))
            img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(Qt.GlobalColor.transparent)
            p = QPainter(img)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.scale(w / rect.width(), h / rect.height())
            p.translate(-rect.left(), -rect.top())
            self._draw_shadow_rings(p, radius)
            p.end()
            cached = self._shadow_cache = (key, QPixmap.fromImage(img))
        pm = cached[1]
        painter.drawPixmap(rect, pm, QRectF(0, 0, pm.width(), pm.height()))

    def paint(self, painter: QPainter, option, widget=None):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        cell_rect = QRectF(0, 0, self.cell_w, self.cell_h)
        scene = self.scene()
        is_exporting = getattr(scene, "is_exporting", False) if scene else False
        clean = is_exporting or (getattr(scene, "clean_render", False) if scene else False)

        # Creazione percorso con angoli arrotondati
        path = QPainterPath()
        radius = min(self.border_radius, self.cell_w / 2.0, self.cell_h / 2.0)
        path.addRoundedRect(cell_rect, radius, radius)
        sticker = self._sticker()

        if self.effective_shadow() > 0:
            if sticker:
                self._paint_sticker_shadow(painter, exact=is_exporting)
            else:
                self._paint_shadow(painter, radius, exact=is_exporting)
        if sticker and self.border_width > 0:
            shape = self.sticker_shape()
            if shape is not None:
                painter.fillPath(shape, self.border_color)  # Contorno adesivo, sotto la foto

        painter.save()
        if radius > 0:
            painter.setClipPath(path)
        else:
            painter.setClipRect(cell_rect)  # Angoli vivi: il ritaglio rettangolare è molto più veloce
        image_rect = cell_rect
        if self.frame:
            # Con la cornice la foto si vede solo nella finestra. Sotto la foto la finestra (mezza unità in
            # più, coperta dalla cornice) prende il colore della cornice: così sui bordi sfumati non
            # traspare lo sfondo come un filo chiaro
            image_rect = self.window_rect()
            painter.setClipRect(image_rect.adjusted(-0.5, -0.5, 0.5, 0.5), Qt.ClipOperation.IntersectClip)
            painter.fillRect(image_rect.adjusted(-0.5, -0.5, 0.5, 0.5), QColor(FRAME_COLORS[self.frame]))
        # Zoom forte e versione nitida non ancora pronta: si vede l'anteprima (con l'etichetta)
        if self.has_cutout and not self.is_missing and self._effects_active():
            waiting_hires = self._paint_cut_layer(painter, image_rect, is_exporting, clean)
        else:
            waiting_hires = self._paint_photo(painter, image_rect, is_exporting, clean)[0]
            if not self.is_missing:
                self._paint_effects(painter, image_rect)
        depth = self.polaroid_depth()
        if depth > 0:
            self._paint_depth_window(painter, image_rect, depth)
        painter.restore()
        if is_exporting and getattr(scene, "paint_tick", None) is not None:
            scene.paint_tick()  # Esportazione: una foto disegnata, la barra avanza
        if self.frame:
            self._paint_frame(painter, path)
        if depth > 0:
            self._paint_depth_card(painter, path, image_rect, depth)

        # Bordo interno: non sborda nel gap e non viene tagliato ai margini della tela
        # (con la sagoma il bordo è il contorno adesivo, disegnato sotto la foto)
        if self.border_width > 0 and not sticker:
            bw = min(self.border_width, self.cell_w / 2.0, self.cell_h / 2.0)
            inner = cell_rect.adjusted(bw / 2.0, bw / 2.0, -bw / 2.0, -bw / 2.0)
            inner_radius = max(0.0, radius - bw / 2.0)
            border_path = QPainterPath()
            border_path.addRoundedRect(inner, inner_radius, inner_radius)
            pen = QPen(self.border_color, bw)
            pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin if inner_radius == 0 else Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(border_path)

        if clean:
            return
        if waiting_hires:
            self._paint_preview_badge(painter)

        accent = QColor(THEME["accent"])
        if self.isSelected():
            # Riquadro di trasformazione: filo sottile sul bordo + maniglie quadrate bianche
            sel_pen = QPen(accent, 1.5)
            sel_pen.setCosmetic(True)
            painter.setPen(sel_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(cell_rect)
            if radius > 0:
                soft = QColor(accent)
                soft.setAlpha(120)
                soft_pen = QPen(soft, 1.0, Qt.PenStyle.DashLine)
                soft_pen.setCosmetic(True)
                painter.setPen(soft_pen)
                painter.drawPath(path)

            if self.locked:
                draw_lock_badge(painter, self._view_scale())
            else:
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
                handle_pen = QPen(QColor("#1A1A1A"), 1.0)
                handle_pen.setCosmetic(True)
                painter.setPen(handle_pen)
                painter.setBrush(QBrush(QColor("#FFFFFF")))
                for rect in self._get_handle_rects().values():
                    c = rect.center()
                    s = rect.width() * 0.36
                    painter.drawRect(QRectF(c.x() - s, c.y() - s, 2 * s, 2 * s))
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        elif self._hovered:
            hover = QColor(accent)
            hover.setAlpha(170)
            hover_pen = QPen(hover, 1.0)
            hover_pen.setCosmetic(True)
            painter.setPen(hover_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)

    def _paint_photo(self, painter: QPainter, image_rect: QRectF, is_exporting: bool, clean: bool,
                     cut: bool = True) -> Tuple[bool, Optional[Callable[[QPainter], None]]]:
        """
        Disegna la foto nel riquadro (in esportazione dall'originale). Con cut=False senza la sagoma.
        Restituisce (si aspetta la versione nitida, funzione che ridisegna la foto scontornata nello stesso
        punto: serve a ritagliare con la sagoma un livello che ha anche vignettatura e grana).
        """
        if is_exporting:
            painter.save()
            redraw = self._paint_full_resolution(painter, image_rect, cut)
            painter.restore()
            return False, redraw
        waiting = False
        sharp = self._needs_sharp(painter)
        if sharp:
            key = self._sharp_key(cut)
            if IMAGE_CACHE.hires(key) is None:
                scene = self.scene()
                waiting = not self.is_missing
                if getattr(scene, "hires_on_hold", False):
                    scene.hires_wanted.add(self.image_path)  # Vista in movimento: si chiede quando si ferma
                else:
                    self.request_sharp(key)  # In sottofondo: per ora si usa l'anteprima
                    if not cut:
                        self.request_sharp(self._sharp_key(True))  # La ridisegna la sagoma
        pm = self.display_pixmap(sharp) if cut else self._adjusted_pixmap(sharp)
        redraw = None
        if pm.width() > 0 and pm.height() > 0:
            src = self._crop_rect(pm.width(), pm.height())
            _, dx, dy, draw_w, draw_h = self._cover_geometry(src.width(), src.height())
            target = QRectF(dx, dy, draw_w, draw_h)
            painter.save()
            painter.setTransform(self._image_transform(), True)
            if cut and not sharp:
                small = self._lod_pixmap(pm, painter, src.width(), draw_w)
                if small is not pm:
                    pm, src = small, self._crop_rect(small.width(), small.height())
            painter.drawPixmap(target, pm, src)
            if self.has_cutout:
                wt = painter.worldTransform()
                masked = pm if cut else self.display_pixmap(sharp)
                msrc = self._crop_rect(masked.width(), masked.height())

                def redraw(p: QPainter):
                    p.save()
                    p.setWorldTransform(wt)
                    p.drawPixmap(target, masked, msrc)
                    p.restore()
            painter.restore()
        elif not clean and self.is_missing:
            self._paint_missing(painter, QRectF(0, 0, self.cell_w, self.cell_h))
        return waiting, redraw

    def _effects_active(self) -> bool:
        return bool(self.adjust.get("vignette") or self.adjust.get("grain")) and not self._showing_original()

    def _paint_cut_layer(self, painter: QPainter, image_rect: QRectF, is_exporting: bool, clean: bool) -> bool:
        """
        Foto con sagoma, vignettatura e grana: foto intera ed effetti si disegnano su un livello a parte,
        che poi la sagoma ritaglia. Così gli effetti restano sul soggetto e non sporcano lo sfondo.
        """
        device = painter.device()
        dpr = device.devicePixelRatioF() if device is not None else 1.0
        t = painter.worldTransform()
        dev = t.mapRect(image_rect)
        if device is not None:
            dev = dev.intersected(QRectF(0, 0, device.width(), device.height()))
        box = dev.toAlignedRect()
        layer = QImage(max(1, math.ceil(box.width() * dpr)), max(1, math.ceil(box.height() * dpr)),
                       QImage.Format.Format_ARGB32_Premultiplied) if not box.isEmpty() else QImage()
        if layer.isNull():
            return False
        layer.setDevicePixelRatio(dpr)
        layer.fill(Qt.GlobalColor.transparent)
        lp = QPainter(layer)
        lp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        lp.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        lp.setWorldTransform(t * QTransform.fromTranslate(-box.x(), -box.y()))
        lp.setClipRect(image_rect)
        waiting, redraw = self._paint_photo(lp, image_rect, is_exporting, clean, cut=False)
        if redraw is not None:
            self._paint_effects(lp, image_rect)
            # La trasparenza della foto scontornata, su un livello grande quanto l'altro: applicata su tutti
            # i pixel, così fuori dalla foto non resta niente degli effetti (nemmeno un filo sui bordi)
            alpha = QImage(layer.size(), QImage.Format.Format_ARGB32_Premultiplied)
            alpha.setDevicePixelRatio(dpr)
            alpha.fill(Qt.GlobalColor.transparent)
            ap = QPainter(alpha)
            ap.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            ap.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            ap.setClipRect(lp.worldTransform().mapRect(image_rect))
            redraw(ap)
            ap.end()
            lp.resetTransform()
            lp.setClipping(False)
            lp.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
            lp.drawImage(QPointF(0.0, 0.0), alpha)
        lp.end()
        if redraw is not None:
            painter.save()
            painter.resetTransform()
            painter.drawImage(QPointF(box.x(), box.y()), layer)
            painter.restore()
        return waiting

    def _paint_sticker_shadow(self, painter: QPainter, exact: bool = False):
        """Ombra che segue la sagoma (e il contorno adesivo): la forma sfumata, spostata un po' in basso."""
        shape = self.sticker_shape()
        if shape is None or shape.isEmpty():
            return
        ext = self._shadow_extent()
        off, sigma = ext * 0.35, ext * 0.25
        rect = shape.boundingRect().adjusted(-sigma * 3, -sigma * 3, sigma * 3, sigma * 3)
        t = painter.worldTransform()
        device = painter.device()
        ratio = device.devicePixelRatioF() if device is not None else 1.0
        res = math.hypot(t.m11(), t.m12()) * ratio  # Pixel dello schermo per unità della foto
        res = min(res, (2048 if exact else self.SHADOW_MAX_PX) / max(1.0, rect.width(), rect.height()))
        if not exact:
            res = 2.0 ** (math.ceil(math.log2(max(1e-4, res)) * 4) / 4)  # A gradini: lo zoom non la rifà sempre
        key = ("sagoma", self._sticker_key(), self.effective_shadow(), res)
        cached = self._shadow_cache
        if cached is None or cached[0] != key:
            w = max(1, math.ceil(rect.width() * res))
            h = max(1, math.ceil(rect.height() * res))
            img = QImage(w, h, QImage.Format.Format_Grayscale8)
            img.fill(0)
            p = QPainter(img)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.scale(w / rect.width(), h / rect.height())
            p.translate(-rect.left(), -rect.top())
            p.fillPath(shape, QColor(255, 255, 255))
            p.end()
            strength = 1.0 - (1.0 - 0.075 * self.effective_shadow() / 100.0) ** self.SHADOW_STEPS
            alpha = gray_qimage_to_pil(img).filter(ImageFilter.GaussianBlur(sigma * res))
            alpha = alpha.point(lambda v: round(v * strength))
            shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            shadow.putalpha(alpha)
            cached = self._shadow_cache = (key, QPixmap.fromImage(pil_to_qimage(shadow)))
        pm = cached[1]
        painter.drawPixmap(rect.translated(0.0, off), pm, QRectF(0, 0, pm.width(), pm.height()))

    PREVIEW_BADGE = "Anteprima"

    def _paint_preview_badge(self, painter: QPainter):
        """
        Etichetta in basso a destra, a misura costante sullo schermo: la foto è più grande della sua
        anteprima e la versione nitida non è ancora pronta (si carica quando la vista resta ferma).
        Sparisce quando la foto si ridisegna con la versione nitida.
        """
        k = 1.0 / self._view_scale()
        font = ui_font(10, QFont.Weight.DemiBold)
        fm = QFontMetricsF(font)
        h = 18.0
        w = 22.0 + fm.horizontalAdvance(self.PREVIEW_BADGE) + 8.0
        inset = 8.0  # Lontana dalla maniglia dell'angolo
        if (w + 2 * inset) * k > self.cell_w or (h + 2 * inset) * k > self.cell_h:
            return
        painter.save()
        painter.translate(self.cell_w - (w + inset) * k, self.cell_h - (h + inset) * k)
        painter.scale(k, k)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 165))
        painter.drawRoundedRect(QRectF(0, 0, w, h), h / 2.0, h / 2.0)
        ink = QColor(THEME["accent_ink"])
        # Cerchio aperto: «in attesa di caricamento»
        pen = QPen(ink, 1.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(QRectF(7.0, 4.5, 9.0, 9.0), 90 * 16, 270 * 16)
        painter.setPen(ink)
        painter.setFont(font)
        painter.drawText(QRectF(20.0, 0, w - 24.0, h),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.PREVIEW_BADGE)
        painter.restore()

    def _paint_missing(self, painter: QPainter, cell_rect: QRectF):
        """Segnaposto di una foto non trovata: tiene il posto e ricorda il nome del file."""
        painter.fillRect(cell_rect, QColor(THEME["raised"]))
        pen = QPen(QColor(THEME["muted"]), 1.5, Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.drawRect(cell_rect.adjusted(1, 1, -1, -1))
        side = min(self.cell_w, self.cell_h)
        icon = max(24, int(side * 0.16))
        c = cell_rect.center()
        icon_pm = icon_pixmap("image", THEME["muted"], icon)
        painter.drawPixmap(QRectF(c.x() - icon / 2.0, c.y() - icon * 1.1, icon, icon), icon_pm, QRectF(icon_pm.rect()))
        px = int(max(12, min(56, side * 0.065)))
        painter.setPen(QColor(THEME["text"]))
        painter.setFont(ui_font(px))
        text_rect = QRectF(cell_rect.left() + 8, c.y() + icon * 0.1, cell_rect.width() - 16, px * 3.2)
        name = os.path.basename(self.image_path)
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                         self.MISSING_LABEL + "\n" + painter.fontMetrics().elidedText(
                             name, Qt.TextElideMode.ElideMiddle, int(text_rect.width())))

    def export_side(self, out_scale: float) -> Optional[int]:
        """
        Lato lungo (in pixel) a cui serve leggere l'originale per esportare a `out_scale` pixel
        per unità della tela: la foto intera disegnata, con un po' di margine. None se mancante.
        """
        pm = self.pixmap
        if pm.width() <= 0 or pm.height() <= 0:
            return None
        src = self._crop_rect(pm.width(), pm.height())
        draw_w, draw_h = self._cover_geometry(src.width(), src.height())[3:5]
        # Con un ritaglio serve l'originale più grande: la parte ritagliata deve arrivare a draw_w × draw_h
        x0, y0, x1, y1 = self.crop
        whole_w, whole_h = draw_w / max(1e-6, x1 - x0), draw_h / max(1e-6, y1 - y0)
        # Lato lungo dell'originale che dà almeno whole_w px in larghezza e whole_h px in altezza
        long_side = max(pm.width(), pm.height())
        need = max(whole_w * long_side / pm.width(), whole_h * long_side / pm.height())
        return max(64, math.ceil(need * out_scale * 1.1))

    def _resample(self, full: Image.Image, size: Tuple[int, int], box: tuple) -> Image.Image:
        """La porzione `box` dell'originale portata a `size` pixel (esportazione)."""
        return full.resize(size, self.EXPORT_RESAMPLE, box=box)

    def _export_source(self, side: Optional[int]) -> Optional[Image.Image]:
        """Immagine da cui ricampionare in esportazione: l'originale letto almeno a `side` px."""
        return IMAGE_CACHE.full(self.image_path, side)

    def _paint_full_resolution(self, painter: QPainter, cell_rect: QRectF,
                               cut: bool = True) -> Optional[Callable[[QPainter], None]]:
        """
        In esportazione ricampiona dall'originale solo la porzione visibile, alla risoluzione di uscita.
        Con la sagoma restituisce una funzione che ridisegna la porzione scontornata (vedi _paint_photo).
        """
        t0 = painter.worldTransform()
        full = self._export_source(self.export_side(math.hypot(t0.m11(), t0.m12()) or 1.0))
        img_t = self._image_transform()
        painter.setTransform(img_t, True)
        if full is None:
            pm = self.display_pixmap() if cut else self._adjusted_pixmap()
            if pm.width() > 0 and pm.height() > 0:
                src = self._crop_rect(pm.width(), pm.height())
                _, dx, dy, dw, dh = self._cover_geometry(src.width(), src.height())
                painter.drawPixmap(QRectF(dx, dy, dw, dh), pm, src)
                if self.has_cutout:
                    wt, masked = painter.worldTransform(), self.display_pixmap()

                    def redraw_preview(p: QPainter):
                        p.save()
                        p.setWorldTransform(wt)
                        p.drawPixmap(QRectF(dx, dy, dw, dh), masked, self._crop_rect(masked.width(), masked.height()))
                        p.restore()
                    return redraw_preview
            return None

        src = self._crop_rect(full.width, full.height)
        img_w, img_h = src.width(), src.height()
        _, dx, dy, draw_w, draw_h = self._cover_geometry(img_w, img_h)
        kx, ky = draw_w / max(1e-6, img_w), draw_h / max(1e-6, img_h)
        cell_in_img = img_t.inverted()[0].mapRect(cell_rect)
        visible = QRectF(dx, dy, draw_w, draw_h).intersected(cell_in_img)
        if visible.isEmpty():
            return None

        t = painter.worldTransform()
        device_scale = math.hypot(t.m11(), t.m12()) or 1.0
        out_w = max(1, round(visible.width() * device_scale))
        out_h = max(1, round(visible.height() * device_scale))

        # Porzione dell'originale da leggere (dentro il ritaglio)
        box = (
            src.left() + max(0.0, (visible.left() - dx) / kx),
            src.top() + max(0.0, (visible.top() - dy) / ky),
            src.left() + min(img_w, (visible.right() - dx) / kx),
            src.top() + min(img_h, (visible.bottom() - dy) / ky),
        )
        resized = self._resample(full, (out_w, out_h), box)
        # Larghezza che avrebbe la foto intera a questa risoluzione: la nitidezza resta come in anteprima
        whole_w = out_h * full.height / max(1e-6, box[3] - box[1]) * full.width / full.height
        resized = apply_adjustments(resized, self.adjust, detail_scale=whole_w / 1000.0, auto_lut=self.auto_lut(),
                                    contrast_mean=self.contrast_mean())
        if not self.has_cutout:
            painter.drawImage(visible, pil_to_qimage(resized))
            return None
        masked = apply_mask(resized, mask_image(self.cutout, self.cutout_soft, full.width, full.height, box,
                                                (out_w, out_h)))
        masked_q = pil_to_qimage(masked)
        painter.drawImage(visible, masked_q if cut else pil_to_qimage(resized))
        wt = painter.worldTransform()

        def redraw(p: QPainter):
            p.save()
            p.setWorldTransform(wt)
            p.drawImage(visible, masked_q)
            p.restore()
        return redraw

    # ---------- Vignettatura e grana ----------
    def _visible_image_rect(self, cell_rect: QRectF) -> QRectF:
        """Parte del riquadro coperta dalla foto (con «Foto intera» resta fuori lo spazio vuoto)."""
        pm = self.pixmap
        if pm.width() <= 0 or pm.height() <= 0:
            return cell_rect
        src = self._crop_rect(pm.width(), pm.height())
        _, dx, dy, dw, dh = self._cover_geometry(src.width(), src.height())
        return self._image_transform().mapRect(QRectF(dx, dy, dw, dh)).intersected(cell_rect)

    def _paint_effects(self, painter: QPainter, cell_rect: QRectF):
        """
        Vignettatura e grana disegnate sopra la parte visibile della foto, in misure della tela:
        sono uguali sulla tela, nell'anteprima e nell'esportazione a qualsiasi risoluzione.
        """
        vignette = self.adjust.get("vignette", 0)
        grain = self.adjust.get("grain", 0)
        if not (vignette or grain) or self._showing_original():
            return
        area = self._visible_image_rect(cell_rect)
        if area.isEmpty():
            return
        if vignette:
            # Ellisse che tocca gli angoli: bordi più scuri (−) o più chiari (+), centro intatto
            strength = min(1.0, abs(vignette) / 100.0)
            base = QColor(0, 0, 0) if vignette < 0 else QColor(255, 255, 255)
            grad = QRadialGradient(QPointF(0, 0), 1.0)
            for stop, k in ((0.0, 0.0), (0.42, 0.0), (0.72, 0.38), (1.0, 0.9)):
                c = QColor(base)
                c.setAlphaF(strength * k)
                grad.setColorAt(stop, c)
            painter.save()
            painter.translate(area.center())
            painter.scale(area.width() / 2.0 * math.sqrt(2.0), area.height() / 2.0 * math.sqrt(2.0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(grad))
            painter.drawRect(QRectF(-1.0, -1.0, 2.0, 2.0))
            painter.restore()
        if grain:
            painter.save()
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Overlay)
            painter.setOpacity(painter.opacity() * min(1.0, grain / 100.0) * 0.6)
            brush = QBrush(grain_tile())
            brush.setTransform(QTransform.fromScale(1.3, 1.3))  # Un granello ≈ 1,3 px della tela
            painter.fillRect(area, brush)
            painter.restore()

    # ---------- Interazione ----------
    def hoverEnterEvent(self, event):
        self._hovered = True
        self.update()
        super().hoverEnterEvent(event)

    def hoverLeaveEvent(self, event):
        self._hovered = False
        self.update()
        super().hoverLeaveEvent(event)

    def hoverMoveEvent(self, event):
        handle = self._handle_at(event.pos())
        if handle:
            # Il cursore segue la rotazione della foto (diagonale sugli angoli, dritto sui lati)
            offset = {"tl": 45, "br": 45, "tr": -45, "bl": -45, "l": 0, "r": 0, "t": 90, "b": 90}[handle]
            angle = (self.rotation() + offset) % 180
            if 22.5 <= angle < 67.5:
                diag = Qt.CursorShape.SizeFDiagCursor
            elif 67.5 <= angle < 112.5:
                diag = Qt.CursorShape.SizeVerCursor
            elif 112.5 <= angle < 157.5:
                diag = Qt.CursorShape.SizeBDiagCursor
            else:
                diag = Qt.CursorShape.SizeHorCursor
            self.setCursor(QCursor(diag))
        else:
            self.setCursor(QCursor(Qt.CursorShape.ArrowCursor if self.locked else Qt.CursorShape.OpenHandCursor))
        super().hoverMoveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self._handle_at(event.pos())
            if handle:
                self._resizing_handle = handle
                anchor_local = QPointF(
                    0.0 if "r" in handle else self.cell_w,
                    0.0 if "b" in handle else self.cell_h,
                )
                self._resize_anchor_scene = self.mapToScene(anchor_local)
                self._resize_ratio = self.cell_w / self.cell_h if self.cell_h > 0 else 1.0
                self._resize_start = (self.cell_w, self.cell_h, self.stretch)
                event.accept()
                return
            elif self.locked:
                # Foto bloccata: si può selezionare, ma non spostare né ridimensionare
                super().mousePressEvent(event)
                return
            elif event.modifiers() & Qt.KeyboardModifier.AltModifier:
                # Alt + Trascina sposta l'inquadratura interna della foto (Pan interno)
                self._panning_inner = True
                self._last_mouse_scene_pos = event.scenePos()
                max_dx, max_dy = self._pan_margins()
                if max_dx < 0.5 and max_dy < 0.5:
                    # Foto con le stesse proporzioni della cella: serve un po' di zoom per poterla spostare
                    self.inner_zoom = max(self.inner_zoom, 1.15)
                self.setCursor(QCursor(Qt.CursorShape.SizeAllCursor))
                event.accept()
                return
            self._dragging = True
            self._drag_moved = False
            self._press_screen = event.screenPos()
            self.setCursor(QCursor(Qt.CursorShape.ClosedHandCursor))
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._resizing_handle:
            # Angoli: proporzioni bloccate. Lati: la foto si stira. Con Shift si cambia solo il riquadro.
            self._resize_to(event.scenePos(), not (event.modifiers() & Qt.KeyboardModifier.ShiftModifier))
            event.accept()
            return

        if self._panning_inner:
            delta = event.scenePos() - self._last_mouse_scene_pos
            self._last_mouse_scene_pos = event.scenePos()
            # Il pan segue esattamente il cursore, nel sistema di riferimento (ruotato) della foto
            local = QTransform().rotate(-(self.rotation() + self.inner_rotation)).map(delta)
            sx = -1.0 if self.flip_h else 1.0
            sy = -1.0 if self.flip_v else 1.0
            max_dx, max_dy = self._pan_margins()
            if max_dx > 0.5:
                self.pan_x = max(-1.0, min(1.0, self.pan_x + sx * local.x() / max_dx))
            if max_dy > 0.5:
                self.pan_y = max(-1.0, min(1.0, self.pan_y + sy * local.y() / max_dy))
            self.update()
            self.geometry_changed.emit(self)
            event.accept()
            return

        if self._dragging and not self._drag_moved:
            if not is_drag(event, self._press_screen):
                event.accept()
                return
            self._drag_moved = True
        super().mouseMoveEvent(event)
        if self._dragging:
            self._apply_snap()
            self.geometry_changed.emit(self)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and not self.is_missing:
            self.crop_requested.emit(self)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def _resize_to(self, scene_pos: QPointF, keep_ratio: bool):
        handle = self._resizing_handle
        sx = 1.0 if "r" in handle else -1.0
        sy = 1.0 if "b" in handle else -1.0
        local = QTransform().rotate(-self.rotation()).map(scene_pos - self._resize_anchor_scene)
        new_w = max(self.MIN_CELL, sx * local.x())
        new_h = max(self.MIN_CELL, sy * local.y())

        if handle in ("l", "r", "t", "b"):
            # Lato: cambia una sola misura, l'altra resta com'era. Senza Shift la foto si stira insieme
            # al riquadro (stesso contenuto visibile, deformato); con Shift riempie la nuova forma.
            start_w, start_h, start_stretch = self._resize_start
            if handle in ("l", "r"):
                new_h = start_h
            else:
                new_w = start_w
            if keep_ratio:
                self.stretch = start_stretch * (new_w / start_w) * (start_h / new_h)
            else:
                self.stretch = start_stretch
        elif keep_ratio:
            ratio = self._resize_ratio
            if new_w / ratio >= new_h:
                new_h = new_w / ratio
            else:
                new_w = new_h * ratio

        self.set_cell_size(new_w, new_h)
        anchor_local = QPointF(0.0 if sx > 0 else self.cell_w, 0.0 if sy > 0 else self.cell_h)
        self.setPos(self._pos_for_local_point(anchor_local, self._resize_anchor_scene))
        self.geometry_changed.emit(self)

    def snap_rect(self) -> QRectF:
        """Riquadro in scena usato come riferimento dallo snap degli altri elementi."""
        return self.mapRectToScene(QRectF(0, 0, self.cell_w, self.cell_h))

    def _apply_snap(self):
        """Snap magnetico ai bordi/centri di tela, frame e altri elementi. Sposta insieme tutta la selezione."""
        snap_selection(self, self.snap_rect(), self._view_scale())

    def mouseReleaseEvent(self, event):
        if self._resizing_handle:
            self.saved_cell = None  # Ridimensionata a mano: il riquadro "di prima" non vale più
        was_editing = self._resizing_handle or self._panning_inner or self._dragging
        was_dragged = self._dragging
        self._resizing_handle = None
        self._panning_inner = False
        self._dragging = False
        self.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))
        scene = self.scene()
        if scene is not None and hasattr(scene, "set_snap_lines"):
            scene.set_snap_lines([], [])
        super().mouseReleaseEvent(event)
        if was_editing:
            self.geometry_changed.emit(self)
            if was_dragged:
                self.dropped.emit(self)
            self.edit_finished.emit()
