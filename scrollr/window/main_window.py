"""Finestra principale di ScrolleR Studio."""
import random
from typing import List, Optional, Tuple

from PyQt6.QtCore import Qt, QPointF, QTimer
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication, QMainWindow, QColorDialog

from scrollr.canvas.page_grid import PageGridView
from scrollr.canvas.scene import CollageScene
from scrollr.canvas.view import CanvasView
from scrollr.dialogs import BackgroundDialog
from scrollr.icons import app_icon
from scrollr.imaging import IMAGE_CACHE, image_paths_from_mime
from scrollr.theme import build_stylesheet
from scrollr.widgets import WheelGuard
from scrollr.window.captions import CaptionsMixin
from scrollr.window.export import ExportMixin
from scrollr.window.history import HistoryMixin
from scrollr.window.inspector import InspectorMixin
from scrollr.window.layouts import LayoutMixin
from scrollr.window.library import LibraryMixin
from scrollr.window.missing import MissingMixin
from scrollr.window.pages import PagesMixin
from scrollr.window.panels import PanelsMixin
from scrollr.window.project import ProjectMixin
from scrollr.window.shapes import ShapesMixin
from scrollr.window.text import TextMixin
from scrollr.window.ui import UiMixin
from scrollr.window.updates import UpdatesMixin
from scrollr.window.video import VideoMixin


class MainWindow(UiMixin, PanelsMixin, LibraryMixin, LayoutMixin, InspectorMixin, TextMixin, ShapesMixin,
                 PagesMixin, HistoryMixin, ProjectMixin, MissingMixin, ExportMixin, UpdatesMixin, VideoMixin,
                 CaptionsMixin, QMainWindow):
    """Finestra principale. Le funzioni sono divise nei mixin del pacchetto window."""

    ASPECT_RATIOS = {
        "3:4 verticale (1080×1440)": (1080, 1440),
        "4:3 orizzontale (1440×1080)": (1440, 1080),
        "4:5 ritratto Instagram (1080×1350)": (1080, 1350),
        "1:1 quadrato (1080×1080)": (1080, 1080),
        "9:16 storia (1080×1920)": (1080, 1920),
        "16:9 panoramico (1920×1080)": (1920, 1080),
        "2:3 foto verticale (1080×1620)": (1080, 1620),
        "3:2 foto orizzontale (1620×1080)": (1620, 1080),
        "Personalizzato": None,
    }
    LAYOUTS = [
        ("grid", "Griglia", "Righe e colonne adattate al formato della pagina"),
        ("mosaic", "Mosaico", "Una foto grande in evidenza e le altre in griglia"),
        ("justified", "Giustificate", "Righe a tutta larghezza con le proporzioni vere delle foto: quasi niente tagli"),
        ("tree", "Albero", "La pagina divisa a metà, e ogni metà ancora, finché ogni foto ha un riquadro\n"
                           "vicino alle sue proporzioni"),
        ("bento", "Bento", "Riquadri di misure diverse su una griglia: grandi, larghi, alti e piccoli"),
        ("strips_h", "Righe", "Una foto per riga, a tutta larghezza"),
        ("strips_v", "Colonne", "Una foto per colonna, a tutta altezza"),
        ("scatter", "Polaroid", "Foto sparse e leggermente inclinate, nel cartoncino bianco delle Polaroid"),
        ("film", "Pellicola", "Fotogrammi su strisce di pellicola fotografica, con le perforazioni"),
        ("scrl_seam", "A cavallo", "Righe continue su tutto il carosello: ogni giunzione tra le pagine\n"
                                    "è attraversata da una foto, così scorrendo le pagine restano legate"),
        ("stair", "Scala", "Foto accavallate in diagonale che scendono pagina dopo pagina:\n"
                           "l'ultima di ogni pagina passa nella successiva e invita a scorrere"),
    ]
    TREE_STYLES = [
        ("balanced", "Equilibrato", "Riquadri di misure simili, ognuno vicino alle proporzioni della sua foto"),
        ("golden", "Aureo", "La prima foto prende il 61,8% della pagina, le altre girano a spirale"),
    ]
    MOSAIC_STYLES = [
        ("auto", "Automatico", "Grande in alto sulle pagine verticali, a sinistra su quelle orizzontali"),
        ("top", "Grande in alto", "La prima foto in alto, le altre sotto"),
        ("bottom", "Grande in basso", "La prima foto in basso, le altre sopra"),
        ("left", "Grande a sinistra", "La prima foto a sinistra, le altre a destra"),
        ("right", "Grande a destra", "La prima foto a destra, le altre a sinistra"),
        ("center", "Grande al centro", "La prima foto al centro, le altre divise ai due lati"),
        ("two", "Due grandi", "Le prime due foto grandi affiancate, le altre in griglia"),
        ("masonry", "Muratura", "Colonne con foto di altezze diverse, sfalsate (stile Pinterest)"),
    ]
    FILM_STYLES = [
        ("auto", "Automatico", "Il verso che taglia meno le foto e riempie meglio la pagina"),
        ("horizontal", "Orizzontali", "Strisce orizzontali, con le perforazioni sopra e sotto"),
        ("vertical", "Verticali", "Strisce verticali, con le perforazioni ai lati"),
    ]
    HISTORY_LIMIT = 100

    def __init__(self):
        super().__init__()
        self.resize(1520, 940)
        self.setMinimumSize(1100, 680)
        self.setAcceptDrops(True)
        self.setWindowIcon(app_icon())

        self.loaded_library: List[str] = []
        self.current_layout_mode = "grid"  # una chiave di LAYOUTS
        self.mosaic_style = "auto"  # chiave di MOSAIC_STYLES
        self.film_style = "auto"  # chiave di FILM_STYLES
        self.tree_style = "balanced"  # chiave di TREE_STYLES
        self.cover_page = False  # Copertina: la prima pagina ha una foto sola, a tutta pagina
        self._layout_seed = random.randrange(1 << 30)
        # Pagine aggiunte in automatico da "A cavallo": (pagine di prima, pagine impostate dal layout)
        self._seam_added_frames: Optional[Tuple[int, int]] = None
        self._updating_inspector = False
        self._restoring = False
        self.project_path: Optional[str] = None
        self._style_clipboard: Optional[dict] = None   # Stile copiato con "Copia stile"
        self._paste_serial = 0                         # Incolla ripetuti nella stessa pagina: copie sfalsate
        self._prev_selection: set = set()              # Selezione precedente (per selezionare i gruppi interi)
        self._expanding_groups = False
        self._last_shape_style: dict = {}              # Ultimo stile usato per forme piene e linee
        self._canvas_paths: set = set()                # Foto già sulla tela (segno nella libreria)
        self._missing_library: List[str] = []          # Foto della libreria non trovate all'apertura
        self.export_name = ""                          # Nome dei file esportati (vuoto = nomi di sempre)
        self.project_type = "carousel"                 # "carousel" (carosello o foto) o "reel" (una pagina, video fino a 5 min)

        # Cronologia Annulla/Ripeti (snapshot dello stato completo)
        self._history: List[dict] = []
        self._history_labels: List[str] = []           # Nome di ogni passaggio, per il pannello Cronologia
        self._history_start_label = "Inizio"
        self._history_panel = None
        self._history_index = -1
        self._saved_snapshot: Optional[dict] = None
        self._commit_timer = QTimer(self)
        self._commit_timer.setSingleShot(True)
        self._commit_timer.setInterval(400)
        self._commit_timer.timeout.connect(self._commit_history)

        # Aggiornamento ritardato per le misure personalizzate (evita relayout a ogni cifra)
        self._custom_ratio_timer = QTimer(self)
        self._custom_ratio_timer.setSingleShot(True)
        self._custom_ratio_timer.setInterval(350)
        self._custom_ratio_timer.timeout.connect(self._apply_custom_ratio)

        self.scene = CollageScene(self)
        self.scene.layout_names = {mode: name for mode, name, _ in self.LAYOUTS}
        self.scene.selectionChanged.connect(self._on_selection_changed)
        self.view = CanvasView(self.scene, self)
        self.view.files_dropped.connect(self._on_files_dropped)
        self.view.library_dropped.connect(self._on_library_dropped)
        self.view.zoom_changed.connect(self._on_zoom_changed)
        self.scene.sceneRectChanged.connect(lambda *_: self.view.update_pan_area())  # Pagine o formato cambiati
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self._show_canvas_context_menu)
        # Pagine a scacchiera: una vista per pagina sulla stessa tela (Vista → Pagine a scacchiera)
        self.page_grid = PageGridView(self.scene, self)
        self.page_grid.files_dropped.connect(self._on_files_dropped)
        self.page_grid.library_dropped.connect(self._on_library_dropped)
        self.page_grid.zoom_changed.connect(self._on_zoom_changed)
        self.page_grid.context_menu_requested.connect(lambda view, pos: self._show_canvas_context_menu(pos, view))
        # Versione nitida di una foto pronta (zoom forte): si ridisegnano solo le foto che la usano
        IMAGE_CACHE.hires_notifier().ready.connect(self._on_hires_ready)

        # Salvataggio automatico ogni minuto, per recuperare il lavoro dopo una chiusura improvvisa
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setInterval(60_000)
        self._autosave_timer.timeout.connect(self._autosave)
        self._autosave_timer.start()
        # Salvataggio automatico nel file del progetto: qualche secondo dopo l'ultima modifica
        self._project_autosave_timer = QTimer(self)
        self._project_autosave_timer.setSingleShot(True)
        self._project_autosave_timer.setInterval(self.PROJECT_AUTOSAVE_DELAY_MS)
        self._project_autosave_timer.timeout.connect(self._autosave_project)
        self._autosave_error = ""                      # Ultimo errore del salvataggio automatico (vuoto = nessuno)
        self._last_saved_at = None                     # Ora dell'ultimo salvataggio, per la barra di stato

        # Rotella sopra tendine, slider e caselle numeriche: scorre il pannello, non cambia il valore
        self._wheel_guard = WheelGuard(self)
        QApplication.instance().installEventFilter(self._wheel_guard)

        self._apply_theme()
        self._build_ui()
        self._build_status_bar()
        self._build_update_notice()
        self._build_actions()
        self._update_library_ui()
        self._sync_layout_tiles()
        self._sync_inspector_from_item(None)
        self._commit_history()
        self._saved_snapshot = self._history[-1]
        self._blank_snapshot = self._history[-1]  # Stato di partenza, per File → Nuovo progetto
        self._update_title()
        self._set_page_view(self._settings().value("pages_grid", False, type=bool), fit=False)
        # La vista ha le dimensioni reali solo dopo show(): adattamento al primo giro dell'event loop
        QTimer.singleShot(0, self.fit_canvas_in_view)

    def _apply_theme(self):
        self.setStyleSheet(build_stylesheet())

    # ================= GESTIONE CANVAS E FORMATO (3:4, ecc.) =================
    def _on_aspect_ratio_changed(self):
        label = self.combo_ratio.currentText()
        dims = self.ASPECT_RATIOS.get(label)
        custom = dims is None
        self.custom_size_box.setVisible(custom)
        if custom:
            dims = (self.spin_custom_w.value(), self.spin_custom_h.value())
        self._set_frame_size(*dims)

    def _apply_custom_ratio(self):
        if self.ASPECT_RATIOS.get(self.combo_ratio.currentText()) is None:
            self._set_frame_size(self.spin_custom_w.value(), self.spin_custom_h.value())

    def _set_frame_size(self, w: int, h: int):
        if (w, h) == (self.scene.frame_w, self.scene.frame_h):
            return
        if self._any_page_locked():
            self._show_current_frame_size()
            self.statusBar().showMessage("Ci sono pagine bloccate: sbloccale prima di cambiare il formato", 6000)
            return
        self.scene.frame_w, self.scene.frame_h = w, h
        self.scene.update_canvas_rect()
        self._relayout_keep()
        self.fit_canvas_in_view()
        self._schedule_commit()

    def _show_current_frame_size(self):
        """Riporta formato e misure del pannello a quelli della tela (dopo un cambio non permesso)."""
        size = (self.scene.frame_w, self.scene.frame_h)
        labels = [self.combo_ratio.itemText(i) for i in range(self.combo_ratio.count())]
        index = next((i for i, t in enumerate(labels) if self.ASPECT_RATIOS.get(t) == size),
                     next((i for i, t in enumerate(labels) if self.ASPECT_RATIOS.get(t) is None), 0))
        for w in (self.combo_ratio, self.spin_custom_w, self.spin_custom_h):
            w.blockSignals(True)
        self.combo_ratio.setCurrentIndex(index)
        self.spin_custom_w.setValue(size[0])
        self.spin_custom_h.setValue(size[1])
        for w in (self.combo_ratio, self.spin_custom_w, self.spin_custom_h):
            w.blockSignals(False)
        self.custom_size_box.setVisible(self.ASPECT_RATIOS.get(self.combo_ratio.currentText()) is None)

    def _on_frames_changed(self, value: int):
        locked = [k for k in range(value, self.scene.num_frames) if self.scene.page_locked(k)]
        if locked:
            # Togliere pagine dalla fine eliminerebbe una pagina bloccata
            self.spin_frames.blockSignals(True)
            self.spin_frames.setValue(self.scene.num_frames)
            self.spin_frames.blockSignals(False)
            self.statusBar().showMessage(f"La pagina {locked[0] + 1} è bloccata: sbloccala prima", 5000)
            return
        self._seam_added_frames = None  # Scelta manuale dell'utente: da ora vale la sua
        if self.spin_per_page.value() > 0:
            # Con un numero fisso di foto per pagina le pagine si calcolano da sole: torna su Auto
            self.spin_per_page.blockSignals(True)
            self.spin_per_page.setValue(0)
            self.spin_per_page.blockSignals(False)
            self.statusBar().showMessage("Pagine scelte a mano: Foto per pagina torna su Auto", 5000)
        self.scene.num_frames = value
        self.scene.update_canvas_rect()
        self._relayout_keep()
        self.fit_canvas_in_view()
        self._schedule_commit()

    def _pick_bg_color(self):
        col = QColorDialog.getColor(self.scene.bg_color, self, "Colore di sfondo della tela")
        if col.isValid():
            self.scene.bg_color = col
            self._refresh_bg_swatches()
            self.scene.update()
            self._schedule_commit()

    def _open_background_dialog(self):
        before = self._snapshot()["canvas"]
        BackgroundDialog(self).exec()
        if self._snapshot()["canvas"] != before:
            self._schedule_commit()

    def _apply_background(self, mode: str, color: QColor, color2: QColor, direction: str,
                          blur_path: str, blur_amount: int, dim: int):
        sc = self.scene
        sc.bg_mode = mode
        sc.bg_color = QColor(color)
        sc.bg_color2 = QColor(color2)
        sc.bg_direction = direction
        sc.bg_blur_path = blur_path if mode == "blur" else (sc.bg_blur_path or "")
        sc.bg_blur_amount = int(blur_amount)
        sc.bg_dim = int(dim)
        self._refresh_bg_swatches()
        sc.update()

    def _default_blur_photo(self) -> str:
        """Foto proposta per lo sfondo sfocato: quella selezionata, altrimenti la prima della tela o della libreria."""
        sel = self._get_primary_selected()
        if sel is not None:
            return sel.image_path
        photos = self.get_canvas_photos()
        if photos:
            return photos[0].image_path
        return self.loaded_library[0] if self.loaded_library else ""

    def _toggle_guides(self, checked: bool):
        self.scene.show_guides = checked
        self.scene.update()

    def _toggle_snap(self, checked: bool):
        for item in self.get_canvas_photos() + self.get_canvas_shapes():
            item.snap_enabled = checked

    # ---------- Pagine in fila o a scacchiera ----------
    def _grid_mode(self) -> bool:
        return self.canvas_stack.currentWidget() is self.page_grid

    def _set_page_view(self, grid: bool, fit: bool = True):
        """Pagine in fila (una striscia continua, come prima) oppure a scacchiera (in griglia)."""
        grid = bool(grid)
        self.scene.grid_mode = grid
        if grid:
            self.page_grid.sync()
            self.canvas_stack.setCurrentWidget(self.page_grid)
        else:
            self.canvas_stack.setCurrentWidget(self.view)
            self.page_grid.detach()  # Le viste delle pagine non restano collegate alla tela
        for w in (self.chk_grid_pages, self.act_grid_pages):
            w.blockSignals(True)
            w.setChecked(grid)
            w.blockSignals(False)
        self._settings().setValue("pages_grid", grid)
        if fit:
            self.fit_canvas_in_view()
        self.scene.update()

    def _active_view(self):
        return self.page_grid if self._grid_mode() else self.view

    def _zoom_view(self, factor: float):
        self._active_view().zoom_by(factor, False)

    def _current_zoom(self) -> float:
        return self._active_view().current_scale()

    def _visible_center_scene(self) -> QPointF:
        """Punto della tela al centro della zona visibile (per nuovi elementi e «pagina corrente»)."""
        if self._grid_mode():
            return self.page_grid.visible_center_scene()
        return self.view.mapToScene(self.view.viewport().rect().center())

    def fit_canvas_in_view(self):
        if self._grid_mode():
            self.page_grid.fit()
            return
        # Fascia di sfondo attorno alla tela, in pixel dello schermo: resta comoda da afferrare per
        # trascinare la vista anche con tante pagine (più spazio in alto per le etichette delle pagine)
        side, top, bottom = 70, 90, 70
        canvas = self.scene.canvas_rect()
        vp = self.view.viewport()
        scale = min(max(50, vp.width() - 2 * side) / canvas.width(),
                    max(50, vp.height() - top - bottom) / canvas.height())
        self.view.fit_to(canvas.adjusted(-side / scale, -top / scale, side / scale, bottom / scale))

    def _zoom_actual_size(self):
        scale = self._current_zoom()
        if scale > 0:
            self._zoom_view(1.0 / scale)

    def _on_hires_ready(self, path: str, _image=None):
        if self.scene.hires_on_hold:
            # Vista in movimento: ridisegnare ora tutta la foto farebbe scattare lo spostamento
            self.scene.hires_wanted.add(path)
            return
        for it in self.get_canvas_photos():
            if it.image_path == path:
                it.update()

    def _on_zoom_changed(self, scale: float):
        self.lbl_zoom.setText(f"{round(scale * 100)}%")
        # Prima si avvisa la scena (riquadro con lo zoom vecchio), poi si cambia lo zoom
        for it in self._all_elements():
            it.view_scale_changed()
        self.scene.display_scale = scale
        self.scene.update()
        self._update_doc_tab()

    # ================= TRASCINAMENTO FILE SULLA FINESTRA =================
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = image_paths_from_mime(event.mimeData())
        if paths:
            event.acceptProposedAction()
            self.load_images_from_paths(paths)
