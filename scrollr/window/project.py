"""Salvataggio e apertura progetti, recenti e salvataggio automatico."""
import json
import os
import tempfile
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import List, Optional

from PyQt6.QtCore import QRectF, QSettings, QStandardPaths, Qt
from PyQt6.QtGui import QImage, QPainter
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox, QProgressDialog

from scrollr.canvas.view import CanvasView
from scrollr.config import PROJECT_EXT, PROJECT_VERSION
from scrollr.dialogs import NewProjectDialog
from scrollr.imaging import IMAGE_CACHE, adjustments_active, normalize_path
from scrollr.start_dialog import THUMB_SIDE, StartDialog, prune_thumbnails, thumbnail_dir, thumbnail_path


class ProjectMixin:
    """Salvataggio e apertura progetti, recenti e salvataggio automatico."""

    MAX_PAGES = 30  # Pagine di un carosello (un reel ne ha una sola)

    # ================= TIPO DI PROGETTO: CAROSELLO O REEL =================
    def _apply_project_type_ui(self):
        """Il reel ha una sola pagina e la guida della zona sicura; il carosello fino a MAX_PAGES pagine."""
        reel = self.project_type == "reel"
        self.scene.is_reel = reel
        self.spin_frames.setMaximum(1 if reel else self.MAX_PAGES)
        self.scene.max_pages = 1 if reel else self.MAX_PAGES  # Niente «+» tra le pagine di un reel
        self._sync_page_panel()  # Un reel ha una pagina sola: niente copertina né «A cavallo»
        act = getattr(self, "act_convert_type", None)
        if act is not None:
            act.setText("Converti in carosello" if reel else "Converti in reel")
        self.scene.update()

    def _page_limit_message(self) -> str:
        if self.project_type == "reel":
            return "Un reel ha una sola pagina"
        return f"Massimo {self.MAX_PAGES} pagine"

    def toggle_project_type(self):
        """File → Converti in reel / in carosello. Un passo di Annulla."""
        self._flush_pending_commit()
        if self.project_type == "carousel":
            if self.scene.num_frames > 1:
                QMessageBox.information(self, "Converti in reel",
                                        "Un reel ha una sola pagina: togli le altre pagine, poi converti il progetto.")
                return
            self.project_type = "reel"
            self._apply_project_type_ui()
            message = "Progetto convertito in reel: i video arrivano a 5 minuti"
        else:
            self.project_type = "carousel"
            self._apply_project_type_ui()
            if self._keep_videos_in_limit():
                message = ("Progetto convertito in carosello: i video più lunghi di 60 s usano il primo minuto. "
                           "Scegli la parte con Inizio e Fine.")
            else:
                message = "Progetto convertito in carosello"
        sel = self._get_primary_selected()
        if sel is not None and sel in self.get_canvas_videos():
            self._update_video_info(sel)  # La durata massima è cambiata
        self._commit_history()
        self.statusBar().showMessage(message, 8000)

    # ================= PROGETTO (SALVA / APRI) =================
    def save_project(self) -> bool:
        if not self.project_path:
            return self.save_project_as()
        return self._write_project(self.project_path)

    def save_project_as(self) -> bool:
        path, _ = QFileDialog.getSaveFileName(
            self, "Salva progetto", self.project_path or f"collage{PROJECT_EXT}",
            f"Progetto ScrolleR (*{PROJECT_EXT})"
        )
        if not path:
            return False
        if not path.lower().endswith(PROJECT_EXT):
            path += PROJECT_EXT
        return self._write_project(path)

    def _project_data(self, snap: dict, base_dir: str) -> dict:
        def rel(p):
            try:
                # Con "/" il percorso relativo vale sia su Windows sia su Mac
                return os.path.relpath(p, base_dir).replace(os.sep, "/")
            except ValueError:  # Unità diversa su Windows
                return None

        canvas = dict(snap["canvas"])
        if canvas.get("bg_blur_path"):
            canvas["bg_blur_rel"] = rel(canvas["bg_blur_path"])
        if canvas.get("page_bgs"):
            canvas["page_bgs"] = [dict(bg, blur_rel=rel(bg["blur_path"])) if bg and bg.get("blur_path") else bg
                                  for bg in canvas["page_bgs"]]
        return {
            "version": PROJECT_VERSION,
            "canvas": canvas,
            "library": [{"path": p, "rel": rel(p)} for p in self.loaded_library + self._missing_library],
            # Cartella collegata alla libreria: solo se c'è, così i progetti senza restano identici
            **({"library_folder": {"path": self.library_folder, "rel": rel(self.library_folder)}}
               if self.library_folder else {}),
            "items": [dict(s, rel=rel(s["path"])) for s in snap["items"]],
            "texts": snap.get("texts", []),
            "shapes": snap.get("shapes", []),
            **({"captions": snap["captions"]} if snap.get("captions") else {}),
        }

    def _write_project(self, path: str, automatic: bool = False) -> bool:
        """
        Scrive il progetto nel file. Con automatic=True (salvataggio automatico) un errore non apre
        finestre: si vede nella barra di stato, e il prossimo salvataggio riprova.
        """
        self._flush_pending_commit()
        snap = self._history[self._history_index]
        data = self._project_data(snap, os.path.dirname(os.path.abspath(path)))
        # Prima un file accanto, poi lo scambio: un salvataggio interrotto non rovina il progetto
        temp = path + ".salvataggio"
        try:
            with open(temp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
            os.replace(temp, path)
        except OSError as e:
            try:
                os.remove(temp)
            except OSError:
                pass
            if automatic:
                self._autosave_error = str(e)
                self._update_save_status()
                return False
            QMessageBox.critical(self, "Progetto non salvato", f"Impossibile scrivere il file:\n{e}")
            return False
        self.project_path = path
        self._saved_snapshot = snap
        self._saved_library_folder = self.library_folder
        self._autosave_error = ""
        self._last_saved_at = datetime.now()
        self._update_title()
        if not automatic:  # Già tra i recenti: non si riscrivono le impostazioni ogni pochi secondi
            self._add_recent(path)
        self._save_thumbnail(path)
        self._remove_autosave()
        if not automatic:
            self.statusBar().showMessage(f"Progetto salvato: {os.path.basename(path)}", 3000)
        return True

    def new_project(self):
        """File → Nuovo progetto: si sceglie il formato, che dice anche se è un carosello o un reel."""
        if not self._confirm_discard_changes():
            return
        c = self._blank_snapshot["canvas"]
        dlg = NewProjectDialog(self.ASPECT_RATIOS, (c["frame_w"], c["frame_h"]), (c["custom_w"], c["custom_h"]),
                               c["num_frames"], self.MAX_PAGES, self)
        if dlg.exec():
            self._start_new_project(dlg.kind(), dlg.ratio_index(), dlg.frame_size(), dlg.pages())

    def _start_new_project(self, kind: str, ratio_index: int, size: tuple, pages: int):
        """Tela, libreria e impostazioni come all'avvio, con il tipo, il formato e le pagine scelti."""
        snap = json.loads(json.dumps(self._blank_snapshot))  # Copia: il punto di partenza non si tocca
        c = snap["canvas"]
        c["project_type"] = kind
        c["num_frames"] = 1 if kind == "reel" else max(1, min(self.MAX_PAGES, pages))
        c["ratio_index"] = ratio_index
        c["frame_w"], c["frame_h"] = size
        if list(self.ASPECT_RATIOS.values())[ratio_index] is None:
            c["custom_w"], c["custom_h"] = size
        self._restore_snapshot(snap)
        self.loaded_library.clear()
        self.list_library.clear()
        self._missing_library = []
        self._unwatch_library_folder()
        self.library_folder = self._saved_library_folder = ""
        self._update_folder_ui()
        self._update_library_ui()
        self._reset_history("Nuovo progetto")
        self._forget_preview_pages()
        self.project_path = None
        self._saved_snapshot = self._history[-1]
        self._autosave_error = ""
        self._last_saved_at = None
        self._remove_autosave()
        self._update_title()
        self.fit_canvas_in_view()
        self._update_canvas_count()
        self.statusBar().showMessage("Nuovo progetto", 3000)

    def open_project(self):
        if not self._confirm_discard_changes():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Apri progetto", "", f"Progetto ScrolleR (*{PROJECT_EXT})")
        if path:
            self._load_project_file(path)

    def _load_project_file(self, path: str, recovered: bool = False) -> bool:
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            canvas = data["canvas"]
            items = data["items"]
            texts = data.get("texts", [])
            shapes = data.get("shapes", [])
            captions = data.get("captions", [])
            library = data.get("library", [])
        except (OSError, ValueError, KeyError) as e:
            QMessageBox.critical(self, "Progetto non aperto", f"Il file non è un progetto valido:\n{e}")
            return False

        base_dir = os.path.dirname(os.path.abspath(path))

        def resolve(entry) -> str:
            # Prova il percorso assoluto, poi quello relativo al progetto (cartella spostata)
            if os.path.isfile(entry["path"]):
                return normalize_path(entry["path"])
            if entry.get("rel"):
                candidate = os.path.join(base_dir, entry["rel"].replace("\\", "/"))  # Anche progetti salvati su Windows
                if os.path.isfile(candidate):
                    return normalize_path(candidate)
            return normalize_path(entry["path"])

        for s in items:
            s["path"] = resolve(s)
        if canvas.get("bg_blur_path"):
            canvas["bg_blur_path"] = resolve({"path": canvas["bg_blur_path"], "rel": canvas.get("bg_blur_rel")})
        page_bgs = canvas.get("page_bgs") if isinstance(canvas.get("page_bgs"), list) else []
        for bg in page_bgs:
            if isinstance(bg, dict) and bg.get("blur_path"):
                bg["blur_path"] = resolve({"path": bg["blur_path"], "rel": bg.pop("blur_rel", None)})
        lib_paths = [resolve(e) for e in library]
        all_paths = list(dict.fromkeys(lib_paths + [s["path"] for s in items]))

        self._remove_all_photos()
        for t in self.get_canvas_texts() + self.get_canvas_captions() + self.get_canvas_shapes():
            self.scene.removeItem(t)
        self.loaded_library.clear()
        self.list_library.clear()
        # Le foto non trovate (spostate o rinominate) non si perdono: restano come segnaposto
        found = [p for p in all_paths if os.path.isfile(p)]
        for p in all_paths:
            if p not in found:
                IMAGE_CACHE.forget(p)
        self._missing_library = [p for p in dict.fromkeys(lib_paths) if not os.path.isfile(p)]
        # Una sola barra per tutta l'apertura: lettura delle foto, poi le loro regolazioni colore
        adjusted = sum(1 for s in items if s.get("kind") != "video" and isinstance(s.get("adjust"), dict)
                       and adjustments_active(s["adjust"]) and s["path"] in found)
        steps = len(found) + adjusted
        progress = None
        if steps > 2:
            progress = QProgressDialog("Apertura progetto…", "Annulla", 0, steps, self)
            progress.setWindowTitle("ScrolleR Studio")
            progress.setWindowModality(Qt.WindowModality.WindowModal)
            progress.setMinimumDuration(300)
        try:
            _, errors = self._load_into_library(found, "Apertura progetto…", progress)
            if progress is not None and progress.wasCanceled():
                progress = None  # Annullata: la barra è già chiusa, le regolazioni le calcolerà il disegno
            if progress is not None:
                progress.setCancelButton(None)  # Annullare serve solo durante la lettura delle foto
            self._restore_snapshot({"canvas": canvas, "items": items, "texts": texts, "shapes": shapes,
                                    **({"captions": captions} if captions else {})})
            self._prepare_adjusted_photos(progress, len(found))
        finally:
            if progress is not None:
                progress.setValue(steps)
        # Cartella collegata: si rilegge (le foto arrivate nel frattempo entrano in libreria) e si torna a seguirla
        self._unwatch_library_folder()
        self.library_folder = ""
        linked = data.get("library_folder")
        if isinstance(linked, dict) and linked.get("path"):
            folder = linked["path"]
            if not os.path.isdir(folder) and linked.get("rel"):
                candidate = os.path.normpath(os.path.join(base_dir, linked["rel"].replace("\\", "/")))
                if os.path.isdir(candidate):
                    folder = candidate
            if os.path.isdir(folder):
                self.link_library_folder(folder)
            else:
                self.library_folder = normalize_path(folder)  # Resta collegata: si vede «non trovata»
                self._update_folder_ui()
        self._saved_library_folder = self.library_folder
        # Progetti di prima della divisione carosello/reel: sono caroselli, i video oltre 60 s usano il primo minuto
        trimmed = self._keep_videos_in_limit()
        self._reset_history("Lavoro recuperato" if recovered else "Progetto aperto")
        self._forget_preview_pages()
        self._autosave_error = ""
        self._last_saved_at = None
        if recovered:
            # Lavoro recuperato: resta "da salvare", con il nome del progetto originale se c'era
            original = data.get("original_path")
            self.project_path = original if original and os.path.isfile(original) else None
            self._saved_snapshot = None
        else:
            self.project_path = path
            self._saved_snapshot = self._history[-1]
            try:
                self._last_saved_at = datetime.fromtimestamp(os.path.getmtime(path))
            except OSError:
                pass
            self._add_recent(path)
            if not os.path.isfile(thumbnail_path(path)):  # Progetti salvati prima delle miniature
                self._save_thumbnail(path)
        self._update_title()
        self.fit_canvas_in_view()
        self._update_canvas_count()
        self._report_load_errors(errors)
        if trimmed:
            self.statusBar().showMessage("Carosello: i video più lunghi di 60 s usano il primo minuto. "
                                         "Scegli la parte con Inizio e Fine, o converti il progetto in reel.", 10000)
        missing = self._missing_paths()
        if missing:
            self._offer_relink(missing)
        return True

    def _prepare_adjusted_photos(self, progress: Optional[QProgressDialog] = None, start: int = 0):
        """
        Regolazioni colore di tutte le foto calcolate subito, su più core, mentre si vede la barra
        dell'apertura (passi da `start` in poi): altrimenti le calcola il primo disegno della tela,
        una dopo l'altra, e dopo la barra la pagina resta vuota e ferma per qualche secondo.
        """
        photos = [p for p in self.get_canvas_photos() if p.needs_adjusted()]
        if not photos:
            return
        done = 0
        pending = deque()

        def show():
            # Conta anche quelle finite dai thread e non ancora raccolte: la barra non si ferma sulla più lenta
            finished = done + sum(1 for _photo, _key, f in pending if f.done())
            value = max(progress.value(), min(progress.maximum() - 1, start + finished))  # Il massimo la chiude
            progress.setValue(value)
            progress.setLabelText(f"Preparazione delle foto…\n({min(finished + 1, len(photos))} di {len(photos)})")
            QApplication.processEvents()

        workers = max(1, min(4, (os.cpu_count() or 2) - 1))  # Oltre 4 non si guadagna: parte del lavoro tiene il GIL
        pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="regolazioni")
        # Poche alla volta (`pending`): ogni copia da regolare occupa qualche MB
        todo = iter(photos)
        # Intanto la tela non si ridisegna, già prima del primo aggiornamento della barra: un disegno a metà
        # (la barra lascia passare gli eventi) calcolerebbe nel thread principale, una dopo l'altra, proprio
        # le foto che i thread stanno preparando
        CanvasView.hold_painting(True)
        try:
            if progress is not None:
                show()
            while True:
                while len(pending) < workers * 2:
                    photo = next(todo, None)
                    if photo is None:
                        break
                    job = photo.adjusted_job()  # Nel thread principale: legge la QPixmap
                    if job is not None:
                        pending.append((photo, job[0], pool.submit(photo.compute_adjusted, job)))
                    else:
                        done += 1  # Già pronta
                if not pending:
                    break
                photo, key, future = pending[0]
                if progress is not None:
                    self._wait_moving(future, progress, show)
                pending.popleft()
                try:
                    photo.store_adjusted(key, future.result())
                except Exception:
                    pass  # La calcolerà il disegno, come prima
                done += 1
                if progress is not None:
                    show()
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
            CanvasView.hold_painting(False, self.scene)

    # ---------- Progetti recenti ----------
    @staticmethod
    def _settings() -> QSettings:
        return QSettings("SCRL", "SCRL Studio")

    def _recent_projects(self) -> List[str]:
        value = self._settings().value("recent_projects", [])
        if isinstance(value, str):
            value = [value]
        return [p for p in (value or []) if isinstance(p, str)]

    def _add_recent(self, path: str):
        path = os.path.abspath(path)
        recent = [p for p in self._recent_projects() if os.path.normcase(p) != os.path.normcase(path)]
        self._settings().setValue("recent_projects", [path] + recent[:7])
        prune_thumbnails([path] + recent[:7])

    def _rebuild_recent_menu(self):
        menu = self.menu_recent
        menu.clear()
        paths = [p for p in self._recent_projects() if os.path.isfile(p)]
        if not paths:
            empty = menu.addAction("Nessun progetto recente")
            empty.setEnabled(False)
            return
        for i, path in enumerate(paths):
            act = menu.addAction(f"{i + 1}.  {os.path.basename(path)}")
            act.setToolTip(path)
            act.triggered.connect(lambda _c=False, q=path: self._open_recent(q))
        menu.addSeparator()
        menu.addAction("Svuota l'elenco").triggered.connect(lambda: self._settings().setValue("recent_projects", []))

    def _open_recent(self, path: str):
        if self._confirm_discard_changes():
            self._load_project_file(path)

    def _save_thumbnail(self, path: str):
        """Miniatura della prima pagina per la finestra di avvio: a parte, nella cartella dati dell'app."""
        fw, fh = self.scene.frame_w, self.scene.frame_h
        scale = THUMB_SIDE / max(fw, fh)
        w, h = max(1, round(fw * scale)), max(1, round(fh * scale))
        img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
        if img.isNull():
            return
        img.fill(self.scene.bg_color)
        self.scene.clean_render = True  # Niente guide, etichette né selezione
        try:
            painter = QPainter(img)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            self.scene.render(painter, QRectF(0, 0, w, h), QRectF(0, 0, fw, fh))
            painter.end()
        finally:
            self.scene.clean_render = False
            self.scene.update()
        try:
            os.makedirs(thumbnail_dir(), exist_ok=True)
        except OSError:
            return
        img.save(thumbnail_path(path), "PNG")

    # ---------- Finestra di avvio ----------
    def show_start_dialog(self):
        """
        All'avvio: progetti recenti e formati per uno nuovo. Chiusa senza scegliere resta il
        carosello vuoto; se un progetto non si apre, la finestra torna.
        """
        c = self._blank_snapshot["canvas"]
        while True:
            recent = [p for p in self._recent_projects() if os.path.isfile(p)]
            dlg = StartDialog(recent, self.ASPECT_RATIOS, (c["frame_w"], c["frame_h"]),
                              (c["custom_w"], c["custom_h"]), c["num_frames"], self.MAX_PAGES, self)
            if not dlg.exec():
                return
            action, path = dlg.choice()
            if action == "new":
                panel = dlg.panel
                self._start_new_project(panel.kind(), panel.ratio_index(), panel.frame_size(), panel.pages())
                return
            if self._load_project_file(path):
                return

    # ---------- Salvataggio automatico ----------
    @staticmethod
    def _autosave_path() -> str:
        base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation) or tempfile.gettempdir()
        os.makedirs(base, exist_ok=True)
        return os.path.join(base, "salvataggio_automatico" + PROJECT_EXT)

    def _autosave(self):
        self._flush_pending_commit()
        if not self._history or not self._is_dirty() or not self._all_elements():
            return
        path = self._autosave_path()
        data = self._project_data(self._history[self._history_index], os.path.dirname(path))
        data["original_path"] = self.project_path
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
        except OSError:
            pass

    def _remove_autosave(self):
        try:
            os.remove(self._autosave_path())
        except OSError:
            pass

    def offer_recovery(self) -> bool:
        """
        All'avvio: se l'app si era chiusa senza salvare, propone di recuperare il lavoro.
        Dice se il lavoro è stato recuperato (allora la finestra di avvio non serve).
        """
        path = self._autosave_path()
        if not os.path.isfile(path):
            return False
        recovered = False
        answer = QMessageBox.question(
            self, "Recuperare il lavoro?",
            "L'ultima volta ScrolleR Studio si è chiuso senza salvare.\n"
            "Vuoi recuperare il collage su cui stavi lavorando?")
        if answer == QMessageBox.StandardButton.Yes:
            recovered = self._load_project_file(path, recovered=True)
        self._remove_autosave()
        return recovered

    # ---------- Salvataggio automatico nel file del progetto ----------
    PROJECT_AUTOSAVE_DELAY_MS = 3000  # Pausa dopo l'ultima modifica prima di salvare

    def _project_autosave_enabled(self) -> bool:
        return self._settings().value("project_autosave", True, type=bool)

    def _set_project_autosave(self, enabled: bool):
        """File → Salvataggio automatico (ricordato tra un avvio e l'altro)."""
        self._settings().setValue("project_autosave", bool(enabled))
        if enabled and self.project_path and self._is_dirty():
            self.statusBar().showMessage("Salvataggio automatico acceso: il progetto si salva da solo", 4000)
        elif enabled:
            self.statusBar().showMessage("Salvataggio automatico acceso" if self.project_path else
                                         "Salvataggio automatico acceso: vale dopo il primo «Salva progetto»", 5000)
        else:
            self.statusBar().showMessage("Salvataggio automatico spento: salva con Ctrl+S", 4000)
        self._schedule_project_autosave()

    def _schedule_project_autosave(self):
        """Dopo ogni modifica: si salva qualche secondo dopo l'ultima, se il progetto ha già un file."""
        timer = getattr(self, "_project_autosave_timer", None)
        if timer is None:
            return
        if self._project_autosave_enabled() and self.project_path and self._is_dirty():
            timer.start()  # Riparte a ogni modifica: si salva solo quando ci si ferma
        else:
            timer.stop()
        self._update_save_status()

    def _autosave_project(self):
        if not (self._project_autosave_enabled() and self.project_path and self._is_dirty()):
            return
        app = QApplication.instance()
        # Mai a metà di un gesto o con una finestra aperta (ritaglio, sottotitoli, esportazione...):
        # si riprova più tardi, così il file non prende uno stato intermedio
        if (self._commit_timer.isActive() or self._restoring or app.mouseButtons() != Qt.MouseButton.NoButton
                or app.activeModalWidget() is not None or app.activePopupWidget() is not None):
            self._project_autosave_timer.start()
            return
        self._write_project(self.project_path, automatic=True)

    def _update_save_status(self):
        """Scritta nella barra di stato: salvato, da salvare, salvataggio automatico non riuscito."""
        lbl = getattr(self, "lbl_save_status", None)
        if lbl is None:
            return
        auto = self._project_autosave_enabled()
        dirty = self._is_dirty()
        warn = False
        if self._autosave_error and self.project_path and dirty:
            text = "Salvataggio automatico non riuscito"
            tip = (f"Il progetto non si è potuto salvare:\n{self._autosave_error}\n\n"
                   "Riprova con Ctrl+S o salvalo altrove con Ctrl+Shift+S.")
            warn = True
        elif not self.project_path:
            text = "Non salvato" if dirty else ""
            tip = "Salva il progetto (Ctrl+S): da lì in poi si salva da solo" if auto else "Salva il progetto (Ctrl+S)"
        elif dirty:
            text = "Salvataggio…" if auto else "Modifiche non salvate"
            tip = ("Il progetto si salva da solo pochi secondi dopo l'ultima modifica" if auto else
                   "Salvataggio automatico spento: salva con Ctrl+S (si accende da File → Salvataggio automatico)")
        else:
            text = "Salvato"
            when = ""
            if self._last_saved_at:
                day = "" if self._last_saved_at.date() == datetime.now().date() else f" il {self._last_saved_at:%d/%m/%Y}"
                when = f"{day} alle {self._last_saved_at:%H:%M}"
            tip = (f"Progetto salvato{when}. " + ("Salvataggio automatico acceso" if auto else
                                                  "Salvataggio automatico spento (File → Salvataggio automatico)"))
        lbl.setText(text)
        lbl.setToolTip(tip)
        if lbl.property("warn") != warn:
            lbl.setProperty("warn", warn)
            lbl.style().unpolish(lbl)  # Il colore del QSS dipende dalla proprietà
            lbl.style().polish(lbl)
        act = getattr(self, "act_autosave", None)
        if act is not None and act.isChecked() != auto:
            act.setChecked(auto)

    def _confirm_discard_changes(self) -> bool:
        self._flush_pending_commit()
        if not self._is_dirty():
            return True
        # Salvataggio automatico acceso: le ultime modifiche si salvano senza chiedere
        # (anche una tela svuotata, come farebbe il salvataggio automatico qualche secondo dopo)
        if self._project_autosave_enabled() and self.project_path:
            self._project_autosave_timer.stop()
            if self._write_project(self.project_path, automatic=True):
                return True
        if not self._all_elements():
            return True
        answer = QMessageBox.question(
            self, "Modifiche non salvate",
            "Il collage ha modifiche non salvate. Vuoi salvare il progetto?",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
        )
        if answer == QMessageBox.StandardButton.Save:
            return self.save_project()
        return answer == QMessageBox.StandardButton.Discard

    def closeEvent(self, event):
        if self._confirm_discard_changes():
            self._save_panel_widths()
            self._remove_autosave()
            event.accept()
        else:
            event.ignore()
