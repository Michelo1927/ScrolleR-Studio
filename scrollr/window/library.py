"""Caricamento foto, libreria ed elementi sulla tela."""
import os
from concurrent.futures import Future, ThreadPoolExecutor, wait
from typing import Callable, List, Optional, Tuple

from PyQt6.QtCore import Qt, QFileSystemWatcher, QRectF, QPointF, QTimer
from PyQt6.QtWidgets import QApplication, QFileDialog, QListWidgetItem, QMessageBox, QMenu, QProgressDialog

from scrollr.canvas.caption_item import CaptionItem
from scrollr.canvas.photo_item import PhotoItem
from scrollr.canvas.shape_item import ShapeItem
from scrollr.canvas.text_item import TextItem
from scrollr.canvas.video_item import VideoItem
from scrollr.config import IMAGE_EXTS, MEDIA_EXTS, VIDEO_EXTS, is_video
from scrollr.icons import make_icon, photo_icon, rounded_thumb
from scrollr.imaging import IMAGE_CACHE, ImageCache, normalize_path
from scrollr.keys import kb
from scrollr.theme import THEME


def media_count(photos: int, videos: int) -> str:
    """«8 foto», «2 video», «6 foto · 2 video» ("" se non c'è niente)."""
    parts = []
    if photos:
        parts.append(f"{photos} foto")
    if videos:
        parts.append(f"{videos} video")
    return " · ".join(parts)


def selection_text(photos: int, videos: int) -> str:
    """Quante miniature sono scelte, accordato a foto, video o tutte e due."""
    if not videos:
        return "1 foto scelta" if photos == 1 else f"{photos} foto scelte"
    if not photos:
        return "1 video scelto" if videos == 1 else f"{videos} video scelti"
    return f"{media_count(photos, videos)} scelti"


class LibraryMixin:
    """Caricamento foto, libreria ed elementi sulla tela."""

    # ================= CARICAMENTO E LIBRERIA FOTO =================
    def open_file_dialog(self):
        images = " ".join(f"*{ext}" for ext in IMAGE_EXTS)
        filters = [f"Foto ({images})"]
        if VIDEO_EXTS:
            videos = " ".join(f"*{ext}" for ext in VIDEO_EXTS)
            filters = [f"Foto e video ({images} {videos})"] + filters + [f"Video ({videos})"]
        paths, _ = QFileDialog.getOpenFileNames(self, "Scegli foto e video", "", ";;".join(filters))
        if paths:
            self.load_images_from_paths(paths)

    def _load_into_library(self, paths: List[str], title: str,
                           progress: Optional[QProgressDialog] = None) -> Tuple[List[str], List[str]]:
        """
        Carica i file nella cache/libreria con barra di avanzamento. Ritorna (caricati, errori).
        Le anteprime si leggono in parallelo su più core; l'ordine della libreria resta quello dei file.
        Con `progress` usa la barra di chi chiama (passi da 0 a len(paths)) e la lascia aperta.
        """
        loaded, errors = [], []
        paths = [normalize_path(p) for p in paths]
        own_progress = progress is None
        if own_progress and len(paths) > 2:
            progress = QProgressDialog(title, "Annulla", 0, len(paths), self)
            progress.setWindowTitle("ScrolleR Studio")
            progress.setWindowModality(Qt.WindowModality.WindowModal)
            progress.setMinimumDuration(300)

        todo = [p for p in dict.fromkeys(paths) if not IMAGE_CACHE.has(p)]
        pool = ThreadPoolExecutor(max_workers=max(1, min(8, (os.cpu_count() or 2) - 1)),
                                  thread_name_prefix="anteprime")
        futures = {p: pool.submit(ImageCache.decode_preview, p) for p in todo}
        finished = []  # Un segno per ogni lettura finita: tenere i Future terrebbe in memoria tutte le foto lette
        for f in futures.values():
            f.add_done_callback(lambda _f: finished.append(1))
        total = len(paths)
        # Già in memoria: contano subito come fatte. La barra segue le letture finite da tutti i thread,
        # non solo quella che si sta aspettando, e non arriva mai al massimo (lo mette chi la chiude)
        ready = total - len(futures)

        def show(name: str):
            value = max(progress.value(), min(total - 1, ready + len(finished)))
            progress.setValue(value)
            progress.setLabelText(f"{title}\n{name}  ({value + 1} di {total})")
            QApplication.processEvents()

        try:
            for p in paths:
                future = futures.pop(p, None)
                if progress is not None:
                    name = os.path.basename(p)
                    show(name)
                    self._wait_moving(future, progress, lambda: show(name))
                    if progress.wasCanceled():
                        break
                try:
                    pixmap = IMAGE_CACHE.store_preview(p, future.result()) if future else IMAGE_CACHE.load(p)
                except Exception as e:
                    errors.append(f"{os.path.basename(p)}: {e}")
                    continue
                if p not in self.loaded_library:
                    self.loaded_library.append(p)
                    # Più grande delle caselle di partenza: resta nitida anche allargando il pannello
                    item = QListWidgetItem(photo_icon(rounded_thumb(pixmap, 120)), "")
                    item.setData(Qt.ItemDataRole.UserRole, p)
                    item.setToolTip(os.path.basename(p))
                    self.list_library.addItem(item)
                loaded.append(p)
        finally:
            # Annullato: le letture non ancora partite si scartano senza aspettarle
            pool.shutdown(wait=False, cancel_futures=True)

        if progress is not None and own_progress:
            progress.setValue(len(paths))
        self._update_library_ui()
        return loaded, errors

    @staticmethod
    def _wait_moving(future: Optional[Future], progress: QProgressDialog, refresh: Callable[[], None]):
        """
        Aspetta un risultato dei thread senza fermare la finestra: ogni pochi centesimi di secondo
        `refresh` aggiorna la barra, che così continua ad avanzare anche su una foto lenta.
        Torna subito se la barra è stata annullata.
        """
        while future is not None and not future.done() and not progress.wasCanceled():
            wait([future], timeout=0.03)
            refresh()

    def _report_load_errors(self, errors: List[str]):
        if errors:
            shown = "\n".join(errors[:15])
            more = f"\n… e altri {len(errors) - 15}" if len(errors) > 15 else ""
            QMessageBox.warning(self, "Alcuni file non sono stati caricati",
                                "Questi file non sono foto o video leggibili:\n\n" + shown + more)

    def _update_library_ui(self):
        n = len(self.loaded_library)
        n_video = sum(1 for p in self.loaded_library if is_video(p))
        self.lbl_library_count.setText(media_count(n - n_video, n_video))
        self.library_stack.setCurrentIndex(1 if n else 0)
        self.btn_add_all.setEnabled(n > 0)
        self._update_library_selection_ui()

    def _on_library_reordered(self, *_):
        """
        Dopo un trascinamento nella libreria l'ordine delle foto segue quello delle miniature, anche
        sulla tela: ogni pagina tiene le sue foto e le ridispone nel nuovo ordine.
        """
        self.loaded_library = [self.list_library.item(i).data(Qt.ItemDataRole.UserRole)
                               for i in range(self.list_library.count())]
        position = {path: i for i, path in enumerate(self.loaded_library)}
        photos = self.get_canvas_photos()
        if not photos:
            return
        ordered = sorted(photos, key=lambda p: (self._photo_page(p), position.get(p.image_path, len(position)),
                                                p.layout_index, p.uid))
        if ordered == photos:
            return
        changed = {self._photo_page(p) for p, q in zip(ordered, photos) if p is not q}
        for i, p in enumerate(ordered):
            p.layout_index = i
        self._relayout_pages(changed)
        self.statusBar().showMessage("Foto riordinate come nella libreria", 3000)
        self._schedule_commit()

    def _library_selected_paths(self) -> List[str]:
        """Percorsi selezionati nella libreria, nell'ordine della libreria (non in quello dei clic)."""
        items = sorted(self.list_library.selectedItems(), key=self.list_library.row)
        return [it.data(Qt.ItemDataRole.UserRole) for it in items]

    def _update_library_selection_ui(self):
        n_lib = len(self.loaded_library)
        n_sel = len(self.list_library.selectedItems())
        self.library_sel_box.setVisible(n_lib > 0)
        self.library_actions_box.setVisible(n_sel > 0)
        self.btn_library_sel_none.setEnabled(n_sel > 0)
        self.btn_library_sel_all.setEnabled(n_sel < n_lib)
        if n_sel:
            sel_video = sum(1 for p in self._library_selected_paths() if is_video(p))
            self.lbl_library_sel.setText(selection_text(n_sel - sel_video, sel_video))
        else:
            self.lbl_library_sel.setText("Clicca le miniature per sceglierle")
        self._update_replace_button()

    def _update_replace_button(self):
        """
        Pulsante che mette sulla tela la selezione (o tutta la libreria). Se sulla tela ci sono già delle foto le
        sostituisce, e il nome lo dice; per aggiungerle c'è «Aggiungi alla tela».
        """
        selected = bool(self.list_library.selectedItems())
        replaces = any(not p.page_locked for p in self.get_canvas_photos())
        what = "la selezione" if selected else "tutta la libreria"
        if replaces:
            self.btn_add_all.setText("Sostituisci le foto")
            self.btn_add_all.setToolTip(kb(f"Toglie le foto che ci sono sulla tela e mette {what}, divisa tra le "
                                           "pagine.\nCtrl+Z per tornare indietro"))
        else:
            self.btn_add_all.setText("Metti tutto sulla tela")
            self.btn_add_all.setToolTip(f"Mette sulla tela {what}, divisa tra le pagine")
        # Tela senza foto e una selezione: basta «Aggiungi alla tela»
        self.btn_add_all.setVisible(replaces or not selected)

    def _update_canvas_count(self):
        self._update_tool_states()
        paths = {p.image_path for p in self.get_canvas_photos()}
        if paths != self._canvas_paths:
            self._canvas_paths = paths
            self.list_library.viewport().update()
        n = len(self.get_canvas_photos())
        n_video = sum(1 for p in self.get_canvas_photos() if is_video(p.image_path))
        others = bool(self.get_canvas_texts() or self.get_canvas_shapes())
        text = ("Nessuna foto sulla tela" if others else "Tela vuota") if n == 0 else \
            media_count(n - n_video, n_video) + " sulla tela"
        missing = self._missing_on_canvas()
        if missing:
            text += f"  ·  {missing} mancant" + ("e" if missing == 1 else "i")
        self.lbl_count.setText(text)
        self.btn_clear_canvas.setEnabled(n > 0 or others)
        self._update_replace_button()

    def load_images_from_paths(self, paths: List[str]):
        loaded, errors = self._load_into_library(paths, "Caricamento foto…")
        if loaded:
            # Nella pagina corrente (su una tela senza foto, divise tra tutte le pagine)
            new = [self._spawn_photo_item(p) for p in loaded]
            used = self._add_photos_to_pages(new)
            if used is not None and len(new) > 1:
                self.statusBar().showMessage(f"{len(new)} foto aggiunte alla pagina {used + 1}. Per dividerle tra "
                                             "le pagine: Tutto il progetto → Ridistribuisci", 6000)
            self.fit_canvas_in_view()
            self._schedule_commit()
        self._report_load_errors(errors)

    # ---------- Cartella collegata alla libreria ----------
    FOLDER_SCAN_DELAY_MS = 700     # Attesa dopo un cambio nella cartella (i file arrivano a raffiche)
    FOLDER_STABLE_MS = 1200        # Un file nuovo si legge quando la sua misura non cambia più (copia finita)
    FOLDER_MAX_TRIES = 5           # Un file che non si riesce a leggere si lascia perdere dopo tanti tentativi

    @staticmethod
    def _folder_media(folder: str) -> List[str]:
        """
        Foto e video della cartella (non delle sottocartelle), in ordine di arrivo nella cartella:
        prima quelli arrivati prima.
        """
        found = []
        try:
            with os.scandir(folder) as entries:
                for e in entries:
                    if e.name.startswith((".", "~$")) or os.path.splitext(e.name)[1].lower() not in MEDIA_EXTS:
                        continue
                    try:
                        if not e.is_file():
                            continue
                        st = e.stat()
                    except OSError:
                        continue
                    # Su Windows st_ctime è il momento in cui il file è stato creato (copiato) nella cartella
                    arrived = getattr(st, "st_birthtime", None) or st.st_ctime
                    found.append((arrived, e.name.lower(), normalize_path(e.path)))
        except OSError:
            return []
        return [p for _, _, p in sorted(found)]

    def link_library_folder(self, folder: Optional[str] = None):
        """
        Collega una cartella: nella libreria compaiono tutte le sue foto e i suoi video, e quelli che ci
        arrivano dopo si aggiungono da soli (solo in libreria, non sulla tela).
        """
        if folder is None:
            start = self.library_folder or (os.path.dirname(self.loaded_library[-1]) if self.loaded_library else "")
            folder = QFileDialog.getExistingDirectory(self, "Collega una cartella alla libreria", start)
            if not folder:
                return
        folder = normalize_path(folder)
        if not os.path.isdir(folder):
            return
        self._unwatch_library_folder()
        self.library_folder = folder
        files = self._folder_media(folder)
        loaded, errors = self._load_into_library([p for p in files if p not in self.loaded_library],
                                                 "Lettura della cartella…")
        self._folder_pending = {}
        self._folder_tries = {}
        for e in errors:
            self.statusBar().showMessage(f"Non leggibile: {e}", 5000)
        self._watch_library_folder()
        self._update_folder_ui()
        name = os.path.basename(folder) or folder
        self.statusBar().showMessage(
            f"Cartella «{name}» collegata: {media_count(*self._split_media(files))} in libreria. "
            "Quelli che ci aggiungi compaiono da soli.", 8000)
        self._update_title()  # Il collegamento si salva col progetto

    def unlink_library_folder(self):
        """Scollega la cartella: la libreria resta com'è, ma non segue più la cartella."""
        if not self.library_folder:
            return
        name = os.path.basename(self.library_folder) or self.library_folder
        self._unwatch_library_folder()
        self.library_folder = ""
        self._update_folder_ui()
        self.statusBar().showMessage(f"Cartella «{name}» scollegata: le foto restano in libreria", 5000)
        self._update_title()

    @staticmethod
    def _split_media(paths: List[str]) -> Tuple[int, int]:
        videos = sum(1 for p in paths if is_video(p))
        return len(paths) - videos, videos

    def _watch_library_folder(self):
        if getattr(self, "_folder_watcher", None) is None:
            self._folder_watcher = QFileSystemWatcher(self)
            self._folder_watcher.directoryChanged.connect(lambda *_: self._folder_timer.start(self.FOLDER_SCAN_DELAY_MS))
            self._folder_timer = QTimer(self)
            self._folder_timer.setSingleShot(True)
            self._folder_timer.timeout.connect(self._rescan_library_folder)
        if self.library_folder and os.path.isdir(self.library_folder):
            self._folder_watcher.addPath(self.library_folder)

    def _unwatch_library_folder(self):
        watcher = getattr(self, "_folder_watcher", None)
        if watcher is not None:
            if watcher.directories():
                watcher.removePaths(watcher.directories())
            self._folder_timer.stop()

    def _rescan_library_folder(self):
        """La cartella è cambiata: aggiunge alla libreria i file arrivati e toglie quelli spariti."""
        folder = self.library_folder
        if not folder:
            return
        if not os.path.isdir(folder):
            self._update_folder_ui()
            self.statusBar().showMessage(f"La cartella collegata «{os.path.basename(folder)}» non si trova più", 8000)
            return
        if folder not in self._folder_watcher.directories():
            self._folder_watcher.addPath(folder)  # Cartella ricreata o rinominata e rimessa a posto
        files = self._folder_media(folder)
        present = set(files)

        # File nuovi: si leggono quando la copia è finita (misura uguale a quella di un attimo prima)
        ready, waiting = [], False
        for p in files:
            if p in self.loaded_library or self._folder_tries.get(p, 0) >= self.FOLDER_MAX_TRIES:
                continue
            try:
                size = os.path.getsize(p)
            except OSError:
                continue
            if size > 0 and self._folder_pending.get(p) == size:
                ready.append(p)
            else:
                self._folder_pending[p] = size
                waiting = True
        loaded = []
        if ready:
            loaded, errors = self._load_into_library(ready, "Nuove foto dalla cartella…")
            for p in ready:
                self._folder_pending.pop(p, None)
            failed = [p for p in ready if p not in loaded]
            for p in failed:  # Ancora in scrittura, o non è davvero una foto: si riprova qualche volta
                self._folder_tries[p] = self._folder_tries.get(p, 0) + 1
                waiting = True
        if waiting:
            self._folder_timer.start(self.FOLDER_STABLE_MS)

        # File spariti dalla cartella: escono dalla libreria se non sono sulla tela
        gone = [p for p in self.loaded_library
                if os.path.dirname(p) == folder and p not in present and not os.path.exists(p)
                and p not in self._canvas_paths]
        if gone:
            self._remove_library_paths(gone)

        parts = []
        if loaded:
            parts.append(f"{media_count(*self._split_media(loaded))} dalla cartella «{os.path.basename(folder)}»")
        if gone:
            parts.append(f"{len(gone)} tolt{'a' if len(gone) == 1 else 'e'} dalla libreria (non sono più nella "
                         "cartella)")
        if parts:
            self.statusBar().showMessage("Libreria aggiornata: " + "; ".join(parts), 6000)

    def _remove_library_paths(self, paths: List[str]):
        drop = set(paths)
        for row in reversed(range(self.list_library.count())):
            if self.list_library.item(row).data(Qt.ItemDataRole.UserRole) in drop:
                self.list_library.takeItem(row)
        self.loaded_library = [p for p in self.loaded_library if p not in drop]
        self._free_unused_previews()
        self._update_library_ui()

    def _update_folder_ui(self):
        """Riga della cartella collegata sotto «Aggiungi foto»: nome, percorso nel suggerimento, Scollega."""
        if not hasattr(self, "folder_box"):
            return
        folder = self.library_folder
        self.folder_box.setVisible(bool(folder))
        self.btn_link_folder.setText("Cambia…" if folder else "Cartella…")
        if folder:
            missing = not os.path.isdir(folder)
            name = os.path.basename(folder) or folder
            self.lbl_folder.setText(f"{name} (non trovata)" if missing else name)
            self.lbl_folder.setToolTip(folder + ("\nLa cartella non si trova più: collegane un'altra o "
                                                 "scollegala" if missing else
                                                 "\nLe foto e i video che ci aggiungi compaiono da soli in libreria"))

    # ---------- Foto trascinate su una pagina ----------
    def _on_files_dropped(self, paths: List[str], scene_pos: QPointF):
        """File dal PC rilasciati sulla tela: entrano nella pagina sotto il punto di rilascio."""
        loaded, errors = self._load_into_library(paths, "Caricamento foto…")
        self._place_dropped(loaded, scene_pos)
        self._report_load_errors(errors)

    def _on_library_dropped(self, paths: List[str], scene_pos: QPointF):
        """Miniature trascinate dalla libreria sulla tela: entrano nella pagina sotto il punto di rilascio."""
        self._place_dropped([p for p in paths if IMAGE_CACHE.has(p)], scene_pos)

    def _place_dropped(self, paths: List[str], scene_pos: QPointF):
        if not paths:
            return
        frames_before = self.scene.num_frames
        page = int(scene_pos.x() // self.scene.frame_w)
        on_canvas = self.scene.canvas_rect().contains(scene_pos)
        if on_canvas and self.scene.page_locked(page):
            self.statusBar().showMessage(f"La pagina {page + 1} è bloccata: sbloccala prima di aggiungere foto", 5000)
            return
        new = [self._spawn_photo_item(p) for p in paths]
        # Rilasciate su una pagina entrano lì; fuori dalla tela, nella pagina corrente
        used = self._add_photos_to_pages(new, page if on_canvas else None)
        if used is not None:
            self._set_active_page(used)
            self.statusBar().showMessage(
                (f"Foto aggiunta alla pagina {used + 1}" if len(new) == 1
                 else f"{len(new)} foto aggiunte alla pagina {used + 1}"), 4000)
        if self.scene.num_frames != frames_before:
            self.fit_canvas_in_view()
        self._schedule_commit()

    def _spawn_photo_item(self, path: str, uid: Optional[int] = None) -> PhotoItem:
        photo_item = (VideoItem if is_video(path) else PhotoItem)(path, 400, 500, uid=uid)
        if isinstance(photo_item, VideoItem):
            photo_item.playing_changed.connect(self._on_video_playing_changed)
        photo_item.snap_enabled = self.chk_snap.isChecked()
        photo_item.geometry_changed.connect(self._on_item_geometry_changed)
        photo_item.edit_finished.connect(self._schedule_commit)
        photo_item.dropped.connect(self._on_photo_dropped)
        photo_item.crop_requested.connect(self._crop_photo)
        # Z-index e ordine di layout crescenti
        existing = self.get_canvas_photos()
        photo_item.setZValue(max([it.zValue() for it in existing], default=0.0) + 1.0)
        photo_item.layout_index = max([it.layout_index for it in existing], default=0) + 1
        self.scene.addItem(photo_item)
        return photo_item

    def _on_library_item_double_clicked(self, item: QListWidgetItem):
        self._add_library_paths_to_canvas([item.data(Qt.ItemDataRole.UserRole)])

    def _add_library_paths_to_canvas(self, paths: List[str], free: bool = False):
        """Aggiunge foto alla pagina corrente: nella sua disposizione, oppure libere al centro della pagina."""
        k = self._current_page()
        center = QPointF((k + 0.5) * self.scene.frame_w, self.scene.frame_h / 2.0)
        self.scene.clearSelection()
        new = []
        for i, path in enumerate(paths):
            if not IMAGE_CACHE.has(path):
                continue
            new_item = self._spawn_photo_item(path)
            if free:
                # Foto libera: dimensione proporzionata alla pagina, fuori dalla disposizione automatica
                new_item.set_free(True)
                side = min(self.scene.frame_w, self.scene.frame_h) * 0.4
                ratio = new_item.source_ratio()
                new_item.set_cell_size(side * min(1.0, ratio), side * min(1.0, 1.0 / ratio))
                new_item.setPos(center - QPointF(new_item.cell_w / 2.0, new_item.cell_h / 2.0)
                                + QPointF(i * 30, i * 30))
            new.append(new_item)
        if not free:
            self._add_photos_to_pages(new, k)
        for it in new:
            it.setSelected(True)
        self._schedule_commit()

    def _show_library_context_menu(self, pos):
        items = self.list_library.selectedItems()
        if not items:
            return
        menu = QMenu(self)
        act_only = menu.addAction(make_icon("grid", THEME["text"], 16), "Metti sulla tela solo la selezione")
        act_add = menu.addAction(make_icon("plus", THEME["text"], 16), "Aggiungi alla tela (tieni il resto)")
        act_free = menu.addAction(make_icon("scatter", THEME["text"], 16), "Aggiungi fuori dalla disposizione")
        menu.addSeparator()
        act_remove = menu.addAction(make_icon("trash", THEME["text"], 16), "Rimuovi dalla libreria")
        chosen = menu.exec(self.list_library.mapToGlobal(pos))
        paths = self._library_selected_paths()
        if chosen == act_only:
            self._put_paths_on_canvas(paths)
        elif chosen == act_add:
            self._add_library_paths_to_canvas(paths)
        elif chosen == act_free:
            self._add_library_paths_to_canvas(paths, free=True)
        elif chosen == act_remove:
            self._remove_selected_from_library()

    def _add_selected_library_to_canvas(self):
        paths = [p for p in self._library_selected_paths() if IMAGE_CACHE.has(p)]
        if not paths:
            return
        new = [self._spawn_photo_item(path) for path in paths]
        self.list_library.clearSelection()
        self._add_photos_to_pages(new)
        self._schedule_commit()

    def _remove_selected_from_library(self):
        items = self.list_library.selectedItems()
        for it in items:
            path = it.data(Qt.ItemDataRole.UserRole)
            if path in self.loaded_library:
                self.loaded_library.remove(path)
            self.list_library.takeItem(self.list_library.row(it))
        self._free_unused_previews()
        self._update_library_ui()

    def add_all_library_to_canvas(self):
        # Con delle foto selezionate nella libreria mette solo quelle, altrimenti tutte
        self._put_paths_on_canvas(self._library_selected_paths() or list(self.loaded_library))

    def _put_paths_on_canvas(self, paths: List[str]):
        """Sostituisce le foto sulla tela con queste, divise in parti uguali tra le pagine non bloccate."""
        paths = [p for p in paths if IMAGE_CACHE.has(p)]
        if not paths:
            return
        replaced = sum(1 for p in self.get_canvas_photos() if not p.page_locked)
        self._remove_all_photos(keep_locked=True)
        new = [self._spawn_photo_item(path) for path in paths]
        if self._canvas_mode():
            self.apply_auto_layout()
        else:
            self._distribute(new, 0)
        if replaced:
            self.statusBar().showMessage(kb(f"Foto sulla tela sostituite: {replaced} tolte, {len(new)} messe · "
                                            "Ctrl+Z per tornare indietro"), 8000)
        self._schedule_commit()

    def _remove_all_photos(self, keep_locked: bool = False):
        for item in self.get_canvas_photos():
            if not (keep_locked and item.page_locked):
                self.scene.removeItem(item)

    def clear_canvas_photos(self):
        """Svuota la tela; le pagine bloccate restano come sono."""
        self._remove_all_photos(keep_locked=True)
        for t in self.get_canvas_texts() + self.get_canvas_captions() + self.get_canvas_shapes():
            if not t.page_locked:
                self.scene.removeItem(t)
        if self._any_page_locked():
            self.statusBar().showMessage("Le pagine bloccate restano come sono", 4000)
        self._update_canvas_count()
        self._schedule_commit()

    def get_canvas_photos(self) -> List[PhotoItem]:
        """Foto sulla tela, nell'ordine di layout (indipendente dai livelli/Z-index)."""
        items = [it for it in self.scene.items() if isinstance(it, PhotoItem)]
        items.sort(key=lambda x: (x.layout_index, x.uid))
        return items

    def _selected_photos(self) -> List[PhotoItem]:
        return [it for it in self.scene.selectedItems() if isinstance(it, PhotoItem)]

    def get_canvas_texts(self) -> List[TextItem]:
        """Caselle di testo, senza i sottotitoli (che hanno un elenco a sé: get_canvas_captions)."""
        items = [it for it in self.scene.items() if isinstance(it, TextItem) and not isinstance(it, CaptionItem)]
        items.sort(key=lambda t: t.uid)
        return items

    def _selected_texts(self) -> List[TextItem]:
        return [it for it in self.scene.selectedItems() if isinstance(it, TextItem)]

    def get_canvas_shapes(self) -> List[ShapeItem]:
        items = [it for it in self.scene.items() if isinstance(it, ShapeItem)]
        items.sort(key=lambda sh: sh.uid)
        return items

    def _selected_shapes(self) -> List[ShapeItem]:
        return [it for it in self.scene.selectedItems() if isinstance(it, ShapeItem)]

    def _selected_elements(self) -> list:
        """Foto, testi e forme selezionati."""
        return [it for it in self.scene.selectedItems() if isinstance(it, (PhotoItem, TextItem, ShapeItem))]

    def _all_elements(self) -> list:
        return self.get_canvas_photos() + self.get_canvas_texts() + self.get_canvas_captions() + self.get_canvas_shapes()

    @staticmethod
    def _element_rect(it) -> QRectF:
        """Ingombro in scena (rotazione inclusa) di una foto, un testo o una forma."""
        if isinstance(it, TextItem):
            local = it.text_rect()
        elif isinstance(it, ShapeItem):
            local = it.frame_rect()
        else:
            local = QRectF(0, 0, it.cell_w, it.cell_h)
        return it.mapRectToScene(local)

    def _max_z(self) -> float:
        return max([it.zValue() for it in self._all_elements()], default=0.0)
