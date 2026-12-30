"""Finestra principale di ScrolleR Studio."""
import random
from typing import List, Optional, Tuple

from PyQt6.QtCore import Qt, QEvent, QPointF, QTimer
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication, QMainWindow

from scrollr.canvas.page_grid import PageGridView
from scrollr.canvas.scene import CollageScene
from scrollr.canvas.view import CanvasView
from scrollr.dialogs import BackgroundDialog
from scrollr.icons import app_icon
from scrollr.imaging import IMAGE_CACHE, image_paths_from_mime
from scrollr.theme import build_stylesheet
from scrollr.widgets import InputGuard
from scrollr.window.assistant import AssistantMixin
from scrollr.window.assistant_files import AssistantFilesMixin
from scrollr.window.assistant_model import AssistantModelMixin
from scrollr.window.assistant_video import AssistantVideoMixin
from scrollr.window.captions import CaptionsMixin
from scrollr.window.colors import ColorsMixin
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
                 CaptionsMixin, ColorsMixin, AssistantMixin, AssistantFilesMixin, AssistantVideoMixin,
                 AssistantModelMixin, QMainWindow):
    """Finestra principale. Le funzioni sono divise nei mixin del pacchetto window."""

    ASPECT_RATIOS = {
        "3:4 verticale Instagram (1080×1440)": (1080, 1440),
        "4:3 orizzontale (1440×1080)": (1440, 1080),
        "4:5 ritratto (1080×1350)": (1080, 1350),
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
        ("cover", "Copertina", "Una foto sola, a tutta pagina e senza margini: la slide che fa fermare chi scorre.\n"
                               "Le altre foto della pagina passano alla pagina dopo"),
        ("scrl_seam", "A cavallo", "Una fila unica su tutto il carosello: le foto passano da una pagina all'altra\n"
                                    "senza divisioni. Per tenere ogni foto nella sua pagina unisci le pagine con la catena"),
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
        self.library_folder = ""                        # Cartella collegata alla libreria (vuota = nessuna)
        self._saved_library_folder = ""                 # Quella salvata nel file del progetto
        self._folder_pending: dict = {}                 # File nuovi della cartella in attesa che la copia finisca
        self._folder_tries: dict = {}                   # Tentativi di lettura dei file che non si aprono
        self.current_layout_mode = "grid"  # una chiave di LAYOUTS («A cavallo» o «Scala» = su tutta la tela)
        self.page_default_mode = "grid"    # Disposizione delle pagine senza una propria (mai su tutta la tela)
        self.layout_gap = 16               # Spaziatura e margine delle pagine senza impostazioni proprie
        self.layout_margin = 24
        self._syncing_page_panel = False   # Il pannello Pagina si sta allineando: i suoi segnali non valgono
        self.mosaic_style = "auto"  # chiave di MOSAIC_STYLES
        self.film_style = "auto"  # chiave di FILM_STYLES
        self.tree_style = "balanced"  # chiave di TREE_STYLES
        self._layout_seed = random.randrange(1 << 30)
        # Pagine aggiunte in automatico da "A cavallo": (pagine di prima, pagine impostate dal layout)
        self._seam_added_frames: Optional[Tuple[int, int]] = None
        # Pagina di ogni foto prima di «A cavallo» o «Scala»: (numero di pagine, [(uid, pagina)])
        self._pages_before_cross: Optional[tuple] = None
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
        self.scene.page_mode_of = lambda k: self._canvas_mode() or self._page_settings(k)["mode"]
        self.scene.page_clicked.connect(self._set_active_page)
        self.scene.page_control.connect(self._on_page_control)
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
        self._loading_project = False                  # Apertura di un progetto in corso: niente salvataggi automatici
        self._load_canceled = False                    # L'ultima apertura è stata annullata
        self._thumbnail_stale = False                  # Miniatura del progetto da rifare (vedi _write_project)
        self._thumbnail_at = 0.0                       # Quando è stata fatta (time.monotonic)
        self._recovery_lock = None                     # Blocco della copia di recupero di questa finestra (QLockFile)
        self._recovery_file = ""                       # Percorso di quella copia

        # Rotella sopra tendine, slider e caselle numeriche: scorre il pannello, non cambia il valore.
        # Segna anche i pulsanti raggiunti con Tab
        self._input_guard = InputGuard(self)
        QApplication.instance().installEventFilter(self._input_guard)

        self._apply_theme()
        self._build_ui()
        self._build_status_bar()
        self._build_update_notice()
        self._build_actions()
        self._update_library_ui()
        self._sync_page_panel()
        self._sync_inspector_from_item(None)
        self.props_dock.setVisible(False)  # Proprietà: compare quando si seleziona qualcosa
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
        by_page = {} if self._canvas_mode() else self._layout_page_map()  # Ogni foto resta nella sua pagina
        self.scene.frame_w, self.scene.frame_h = w, h
        self.scene.update_canvas_rect()
        self._place_in_pages(by_page)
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
        before = self.scene.num_frames
        self._trim_page_lists_to_frames()  # Le pagine nuove non ereditano impostazioni di pagine tolte
        if self._canvas_mode():
            self.scene.num_frames = value
            self.scene.update_canvas_rect()
            self._relayout_keep()  # «A cavallo» e «Scala» si stendono sulle pagine nuove
        elif value > before:
            # Pagine nuove in fondo, vuote: le altre restano come sono
            self.scene.num_frames = value
            self.scene.update_canvas_rect()
        else:
            # Le foto delle pagine tolte vanno nell'ultima pagina che resta (non bloccata)
            moving = [p for k, photos in self._layout_page_map().items() if k >= value for p in photos]
            keep = [k for k in range(value) if not self.scene.page_locked(k) and not self.scene.joined(k)]
            if moving and not keep:
                self.spin_frames.blockSignals(True)
                self.spin_frames.setValue(before)
                self.spin_frames.blockSignals(False)
                self.statusBar().showMessage("Le pagine che restano sono tutte bloccate: non c'è posto per le "
                                             "foto delle pagine da togliere", 6000)
                return
            self.scene.num_frames = value
            self.scene.update_canvas_rect()
            self._trim_page_lists_to_frames()
            if moving:
                self._place_in_pages({keep[-1]: moving})
                self.apply_auto_layout(pages=[keep[-1]])
                self.statusBar().showMessage(
                    f"Le foto delle pagine tolte ({len(moving)}) sono passate nella pagina {keep[-1] + 1}", 6000)
        self.scene.active_page = min(self.scene.active_page, self.scene.num_frames - 1)
        self._sync_page_panel()
        self.fit_canvas_in_view()
        self._schedule_commit()

    def _open_background_dialog(self):
        k = self._current_page()
        if self.scene.page_locked(k):
            self.statusBar().showMessage(f"La pagina {k + 1} è bloccata: sbloccala prima", 5000)
            return
        before = self._snapshot()["canvas"]
        BackgroundDialog(self).exec()
        if self._snapshot()["canvas"] != before:
            self._schedule_commit()

    def _background_page(self) -> Optional[int]:
        """Pagina di cui la finestra Sfondo cambia lo sfondo (None = quello comune, con una pagina sola)."""
        return self._current_page() if self.scene.num_frames > 1 else None

    def _apply_background(self, mode: str, color: QColor, color2: QColor, direction: str,
                          blur_path: str, blur_amount: int, dim: int):
        """Sfondo scelto nella finestra Sfondo: della pagina corrente (con una pagina sola, quello comune)."""
        sc = self.scene
        k = self._background_page()
        if k is None:
            sc.bg_mode = mode
            sc.bg_color = QColor(color)
            sc.bg_color2 = QColor(color2)
            sc.bg_direction = direction
            sc.bg_blur_path = blur_path if mode == "blur" else (sc.bg_blur_path or "")
            sc.bg_blur_amount = int(blur_amount)
            sc.bg_dim = int(dim)
        elif not sc.page_locked(k):
            before = sc.page_background(k)
            bg = {"mode": mode, "color": QColor(color).name(QColor.NameFormat.HexArgb),
                  "color2": QColor(color2).name(QColor.NameFormat.HexArgb), "direction": direction,
                  "blur_path": blur_path if mode == "blur" else (before.get("blur_path") or ""),
                  "blur_amount": int(blur_amount), "dim": int(dim)}
            own = None if bg == sc.common_background() else bg  # Uguale a quello comune: niente sfondo proprio
            sc.page_bgs.extend([None] * (k + 1 - len(sc.page_bgs)))
            sc.page_bgs[k] = own
            self._trim_page_lists()
        self._refresh_bg_swatches()
        sc.update()

    def _apply_background_to_all(self):
        """Lo sfondo della pagina corrente diventa quello di tutte le pagine (non di quelle bloccate)."""
        sc = self.scene
        k = self._current_page()
        bg = sc.page_background(k)
        # Le pagine bloccate tengono lo sfondo che hanno adesso
        sc.page_bgs.extend([None] * (sc.num_frames - len(sc.page_bgs)))
        for f in range(sc.num_frames):
            if sc.page_locked(f) and not sc.own_background(f):
                sc.page_bgs[f] = sc.page_background(f)
        sc.bg_mode = bg["mode"]
        sc.bg_color = QColor(bg["color"])
        sc.bg_color2 = QColor(bg["color2"])
        sc.bg_direction = bg["direction"]
        sc.bg_blur_path = bg["blur_path"] or ""
        sc.bg_blur_amount = int(bg["blur_amount"])
        sc.bg_dim = int(bg["dim"])
        for f in range(len(sc.page_bgs)):
            if not sc.page_locked(f):
                sc.page_bgs[f] = None
        self._trim_page_lists()
        self._refresh_bg_swatches()
        sc.update()
        locked = " (non quelle bloccate)" if self._any_page_locked() else ""
        self.statusBar().showMessage(f"Stesso sfondo su tutte le pagine{locked}", 4000)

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
        self._settings().setValue("show_guides", checked)  # Resta così anche al prossimo avvio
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

    def event(self, event):
        done = super().event(event)
        if event.type() == QEvent.Type.UpdateRequest and getattr(self, "frame_meter", None) is not None:
            self.frame_meter.frame_done()  # Tutto ciò che era da ridisegnare è sullo schermo
        return done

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

    def _on_hires_ready(self, key: tuple, _image=None):
        path = key[0]
        if self.scene.hires_on_hold:
            # Vista in movimento: ridisegnare ora tutta la foto farebbe scattare lo spostamento
            self.scene.hires_wanted.add(path)
            return
        for it in self.get_canvas_photos():
            if it.image_path == path and key in it.sharp_keys():
                it.update()

    def _on_zoom_changed(self, scale: float):
        self.lbl_zoom.setText(f"{round(scale * 100)}%")
        if self._active_view().zooming():
            # Zoom continuo: si sta ingrandendo un'immagine, e a zoom fermo la vista si ridisegna tutta.
            # Avvisare ora ogni elemento farebbe disegnare due volte ogni scatto
            self.scene.display_scale = scale
            self._update_doc_tab()
            return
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
