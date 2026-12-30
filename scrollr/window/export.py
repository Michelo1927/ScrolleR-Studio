"""Esportazione del collage ad alta risoluzione."""
import os
import re
from collections import deque
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from typing import Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import QRectF, QStandardPaths, Qt, QUrl
from PyQt6.QtGui import QDesktopServices, QImage, QPainter
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox, QProgressDialog

from scrollr.canvas.photo_item import PhotoItem
from scrollr.canvas.video_item import VideoItem
from scrollr.canvas.view import CanvasView
from scrollr.crashlog import log_handled
from scrollr.dialogs import ExportDialog
from scrollr.imaging import IMAGE_CACHE, ImageCache
from scrollr.progress import SmoothProgress
from scrollr.video import VIDEO_FPS, Mp4Writer, max_video_seconds, output_size
from scrollr.window.video_page import VideoPageRenderer, page_audio


class OriginalsAhead:
    """
    Originali per esportare le pagine, letti in parallelo mentre si disegnano quelle prima: in memoria ci
    sono quelli della pagina corrente e pochi delle successive, non tutti quelli del progetto.
    `pages`: per ogni pagina, in ordine, {percorso: lato lungo} (vedi _export_sides).
    """
    WORKERS = max(1, min(8, (os.cpu_count() or 2) - 1))

    def __init__(self, pages: List[Dict[str, int]], progress: SmoothProgress):
        self._pages = pages
        self._progress = progress
        self._sides: Dict[str, int] = {}
        self._first: Dict[str, int] = {}  # Prima e ultima pagina che usa ogni foto
        self._last: Dict[str, int] = {}
        for i, sides in enumerate(pages):
            for path, side in sides.items():
                self._sides[path] = max(side, self._sides.get(path, 0))  # Una sola lettura per tutte le pagine
                self._first.setdefault(path, i)
                self._last[path] = i
        self._todo = deque(self._sides)
        self._pending: Dict[Future, str] = {}
        self._read = 0
        self._taken: List[str] = []
        self._pool = ThreadPoolExecutor(max_workers=self.WORKERS, thread_name_prefix="esportazione")

    def __len__(self) -> int:
        return len(self._sides)

    def ready(self, i: int, label: str) -> bool:
        """Aspetta gli originali della pagina i con la barra che avanza. False se l'utente annulla."""
        while True:
            self._collect()
            self._fill(i)
            if not any(path in self._pages[i] for path in self._pending.values()):
                return True
            self._progress.label(f"{label}\nPreparazione delle foto…  ({self._read} di {len(self)})")
            self._progress.show(force=True)
            if self._progress.canceled():
                return False
            wait(list(self._pending), timeout=0.03, return_when=FIRST_COMPLETED)

    def _fill(self, i: int):
        """Avvia le letture della pagina i e, in anticipo, di un'altra manciata di foto."""
        ahead = sum(1 for path in self._taken if self._first[path] > i)
        while self._todo and (self._first[self._todo[0]] <= i or ahead < self.WORKERS):
            path = self._todo.popleft()
            ahead += self._first[path] > i
            self._taken.append(path)
            self._pending[self._pool.submit(ImageCache.decode_full, path, self._sides[path])] = path

    def _collect(self):
        for future in [f for f in self._pending if f.done()]:
            path = self._pending.pop(future)
            try:
                IMAGE_CACHE.store_full(path, self._sides[path], future.result())
            except Exception:
                pass  # Il disegno riproverà da solo (o userà l'anteprima)
            self._read += 1
            self._progress.add(SmoothProgress.READ)

    def release(self, i: int):
        """Pagina i finita: si liberano gli originali che le pagine dopo non usano."""
        IMAGE_CACHE.release_full(path for path in self._pages[i] if self._last[path] <= i)

    def close(self):
        self._pool.shutdown(wait=False, cancel_futures=True)


class ExportMixin:
    """Esportazione del collage ad alta risoluzione."""

    # ================= ESPORTAZIONE AD ALTA RISOLUZIONE =================
    # Formato, risoluzione e qualità JPG si scelgono nella finestra Esporta e si ricordano per la volta dopo
    def _get_export_scale(self) -> int:
        return 1 if self._settings().value("export_scale", 2, type=int) == 1 else 2

    def _export_ext(self) -> str:
        return ".jpg" if self._settings().value("export_format", ".png", type=str) == ".jpg" else ".png"

    def _jpg_quality(self) -> int:
        return max(1, min(100, self._settings().value("jpg_quality", 92, type=int)))

    @staticmethod
    def _write_image(img: QImage, path: str, jpg_quality: int) -> bool:
        """Scrive l'immagine nel file: utilizzabile da un altro thread (QImage sì, le impostazioni no)."""
        if path.lower().endswith((".jpg", ".jpeg")):
            return img.convertToFormat(QImage.Format.Format_RGB32).save(path, "JPG", jpg_quality)
        # PNG resta senza perdite; con una compressione un po' più bassa si salva in circa metà tempo
        return img.save(path, "PNG", 80)

    def _save_image_moving(self, img: QImage, path: str, progress: SmoothProgress) -> bool:
        """
        Salva in un altro thread: il PNG di un collage grande chiede decine di secondi, e intanto la
        finestra resta viva e la barra continua a scorrere.
        """
        ext = os.path.splitext(path)[1]
        pixels = img.width() * img.height()
        pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="salvataggio")
        try:
            future = pool.submit(self._write_image, img, path, self._jpg_quality())
            return bool(progress.wait(future, SmoothProgress.save_units(pixels, ext),
                                      SmoothProgress.save_seconds(pixels, ext)))
        except Exception:
            log_handled(f"Salvataggio di {os.path.basename(path)}")
            return False  # Come un file non scritto: lo dice il messaggio finale
        finally:
            pool.shutdown(wait=False)

    def _render_moving(self, render: Callable[[], Optional[QImage]], progress: SmoothProgress, units: float):
        """
        Disegna con render(): la barra avanza a ogni foto disegnata (vedi PhotoItem.paint), senza
        superare i `units` previsti per questo disegno.
        """
        cap = progress.done + units * 0.98

        def tick():
            progress.done = min(cap, progress.done + SmoothProgress.PAINT)
            progress.show()

        self.scene.paint_tick = tick
        try:
            return render()
        finally:
            self.scene.paint_tick = None

    def _painted_photos(self, source: QRectF) -> List[PhotoItem]:
        """
        Foto (non video) che Qt disegnerà rendendo `source`: quelle il cui riquadro (maniglie comprese) lo
        tocca, anche se poi si vedono solo nella pagina accanto. Ognuna legge il suo originale.
        """
        items = self.scene.items(source, Qt.ItemSelectionMode.IntersectsItemBoundingRect)
        return [it for it in items if isinstance(it, PhotoItem) and not isinstance(it, VideoItem) and it.isVisible()]

    def _paint_units(self, source: QRectF) -> float:
        """Peso del disegno di `source` in uscita: un'unità di disegno per foto disegnata."""
        return SmoothProgress.PAINT * max(1, len(self._painted_photos(source)))

    def _page_paint_units(self, k: int) -> float:
        fw, fh = self.scene.frame_w, self.scene.frame_h
        return self._paint_units(QRectF(k * fw, 0, fw, fh))

    def _render_region(self, source: QRectF, out_w: int, out_h: int) -> Optional[QImage]:
        img = QImage(out_w, out_h, QImage.Format.Format_ARGB32_Premultiplied)
        if img.isNull():
            return None
        img.fill(self.scene.bg_color)
        painter = QPainter(img)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        self.scene.render(painter, QRectF(0, 0, out_w, out_h), source)
        painter.end()
        return img

    def _render_layer(self, source: QRectF, out_w: int, out_h: int, show: Callable,
                      background: bool, overlays: bool, elements: Optional[list] = None) -> Optional[QImage]:
        """
        Solo gli elementi per cui show(elemento) è vero, su fondo trasparente (con background=True
        anche lo sfondo della tela, con overlays=True anche numeri di pagina e «scorri»).
        Gli altri si rendono invisibili per un attimo con l'opacità, che non tocca la selezione.
        `elements`: quelli da considerare, se si sa già quali toccano `source` (gli altri non si disegnano
        comunque): a ogni fotogramma di un video non si passano tutti quelli della tela.
        """
        hidden = []
        for it in (self._all_elements() if elements is None else elements):
            if not show(it) and it.opacity() > 0:
                hidden.append((it, it.opacity()))
                it.setOpacity(0.0)
        self.scene.skip_background = not background
        self.scene.skip_overlays = not overlays
        try:
            img = QImage(out_w, out_h, QImage.Format.Format_ARGB32_Premultiplied)
            if img.isNull():
                return None
            img.fill(self.scene.bg_color if background else Qt.GlobalColor.transparent)
            painter = QPainter(img)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            self.scene.render(painter, QRectF(0, 0, out_w, out_h), source)
            painter.end()
            return img
        finally:
            for it, opacity in hidden:
                it.setOpacity(opacity)
            self.scene.skip_background = self.scene.skip_overlays = False

    def _video_page_frames(self, k: int) -> int:
        """
        Fotogrammi dell'MP4 della pagina k: dura quanto il video più lungo, al massimo 5 minuti in un reel
        e 60 s in un carosello.
        """
        longest = max((v.clip_length() for v in self._page_videos(k)), default=0.0)
        return max(1, round(min(longest, max_video_seconds(self.project_type)) * VIDEO_FPS))

    VIDEO_FRAME_UNITS = 0.8  # Peso di un fotogramma di una pagina video, ~0,04 s (vedi SmoothProgress)

    def _export_video_page(self, k: int, path: str, progress: SmoothProgress, step: float) -> Optional[bool]:
        """
        Pagina k come MP4 (vedi VideoPageRenderer): i video più corti ripartono da capo, con i loro
        sottotitoli; l'audio dei video non muti si sovrappone. None = annullata dall'utente.
        """
        out_w, out_h = output_size(self.scene.frame_w, self.scene.frame_h)
        page = VideoPageRenderer(self, k, out_w, out_h)
        writer = None
        ok = False
        prep = self._page_paint_units(k)  # Strati fissi della pagina, disegnati dagli originali
        try:
            if not self._render_moving(page.prepare, progress, prep):
                return False
            progress.reach(step + prep)
            audio = page_audio(page.audio_jobs(), page.seconds)
            writer = Mp4Writer(path, out_w, out_h, VIDEO_FPS, audio)
            for i in range(page.frames):
                frame = page.frame(i / VIDEO_FPS)
                if frame is None:
                    return False
                rgba = frame.convertToFormat(QImage.Format.Format_RGBA8888)
                ptr = rgba.constBits()
                ptr.setsize(rgba.sizeInBytes())
                writer.add_frame(bytes(ptr))
                progress.done = max(progress.done, step + prep + (i + 1) * self.VIDEO_FRAME_UNITS)
                progress.show()
                if progress.canceled():
                    return None
            writer.close()
            writer = None
            ok = True
            return True
        except Exception:
            log_handled(f"Esportazione MP4 della pagina {k + 1}")
            return False
        finally:
            page.close()
            if writer is not None:
                writer.abort()
            if not ok and os.path.exists(path):
                try:
                    os.remove(path)  # Niente MP4 a metà
                except OSError:
                    pass

    def _begin_export(self):
        self._flush_pending_commit()
        self._stop_all_videos()
        self.scene.is_exporting = True
        self._freeze_views(True)
        # La barra lascia passare gli eventi anche a metà di una pagina: la tela non deve ridisegnarsi
        # intanto (lo farebbe dagli originali, come un'esportazione)
        CanvasView.hold_painting(True)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)

    def _end_export(self):
        self.scene.is_exporting = False
        CanvasView.hold_painting(False, self.scene)
        self._freeze_views(False)
        IMAGE_CACHE.release_full()
        QApplication.restoreOverrideCursor()
        self.scene.update()

    def _freeze_views(self, on: bool):
        """
        Tela (e pagine a scacchiera) ferme mentre si esporta o gira un video nell'anteprima: disegnare una
        pagina con video tocca gli elementi della scena a ogni fotogramma e la tela si ridisegnerebbe ogni
        volta, per niente (la copre la barra di avanzamento o l'anteprima). Si riprende con on=False.
        """
        if on:
            self._frozen_viewports = [v.viewport() for v in self.scene.views() if v.viewport().updatesEnabled()]
            for vp in self._frozen_viewports:
                vp.setUpdatesEnabled(False)
        else:
            for vp in getattr(self, "_frozen_viewports", []):
                try:
                    vp.setUpdatesEnabled(True)
                    vp.update()
                except RuntimeError:
                    pass  # Vista chiusa nel frattempo (scacchiera ricostruita)
            self._frozen_viewports = []

    def _warn_if_empty(self) -> bool:
        missing = self._missing_on_canvas()
        if missing:
            answer = QMessageBox.question(
                self, "Foto mancanti",
                ("1 foto sulla tela non è stata trovata e resterà vuota" if missing == 1
                 else f"{missing} foto sulla tela non sono state trovate e resteranno vuote")
                + " nell'immagine esportata.\n\nPuoi ricollegarle con File → Ricollega foto mancanti. "
                "Esportare comunque?")
            if answer != QMessageBox.StandardButton.Yes:
                return False
        if self.get_canvas_photos():
            return True
        answer = QMessageBox.question(self, "Tela vuota", "Non ci sono foto sulla tela. Esportare comunque?")
        return answer == QMessageBox.StandardButton.Yes

    # ---------- Nome dei file ----------
    @staticmethod
    def _clean_file_name(name: str) -> str:
        """Nome usabile come file su Windows e Mac: niente caratteri vietati, spazi ai bordi o estensione."""
        name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "", name).strip().strip(".")
        return re.sub(r"\.(png|jpe?g)$", "", name, flags=re.IGNORECASE).strip()

    def _page_file_name(self, k: int, ext: str) -> str:
        """Nome del file della pagina k: «viaggio_01.jpg» col nome scelto, altrimenti «pagina_01.jpg»."""
        return f"{self._clean_file_name(self.export_name) or 'pagina'}_{k + 1:02d}{ext}"

    def _set_export_name(self, name: str):
        name = self._clean_file_name(name)
        if name != self.export_name:
            self.export_name = name  # Vale per il progetto: si salva con lui
            self._schedule_commit()

    # ---------- Cartella di esportazione ----------
    def _export_dir(self) -> str:
        """Ultima cartella usata per esportare (la prima volta: Immagini)."""
        last = self._settings().value("export_dir", "", type=str)
        if last and os.path.isdir(last):
            return last
        pictures = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
        return pictures or os.path.expanduser("~")

    def _remember_export_dir(self, folder: str):
        self._settings().setValue("export_dir", folder)

    def _save_cutout_png(self, item=None):
        """Salva il soggetto della foto con la sagoma come PNG trasparente, alla risoluzione originale."""
        if not isinstance(item, PhotoItem):
            item = self._get_primary_selected()
        if item is None or not item.has_cutout:
            self.statusBar().showMessage("Seleziona una foto con la sagoma (Ritaglia o scontorna › Sagoma)", 5000)
            return
        if item.is_missing:
            self.statusBar().showMessage("La foto è mancante: ricollegala prima di salvare la sagoma", 5000)
            return
        base = self._clean_file_name(os.path.splitext(os.path.basename(item.image_path))[0]) or "foto"
        path, _ = QFileDialog.getSaveFileName(self, "Salva sagoma come PNG",
                                              os.path.join(self._export_dir(), f"{base}_sagoma.png"),
                                              "Immagine PNG (*.png)")
        if not path:
            return
        if not path.lower().endswith(".png"):
            path += ".png"
        self._remember_export_dir(os.path.dirname(path))
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            img = item.cutout_image()
            if img is None:
                raise ValueError("sagoma non disponibile")
            img.save(path, "PNG")
            ok = True
        except Exception:
            log_handled("Salvataggio della sagoma come PNG")
            ok = False
        finally:
            QApplication.restoreOverrideCursor()
        if ok:
            self.statusBar().showMessage(f"Sagoma salvata: {os.path.basename(path)}", 5000)
        else:
            QMessageBox.warning(self, "Salva sagoma come PNG",
                                "Non sono riuscito a salvare l'immagine. Controlla che la cartella sia scrivibile "
                                "e che ci sia spazio sul disco.")

    def _confirm_replace(self, paths: List[str]) -> bool:
        """Se qualcuno dei file esiste già, chiede se sostituirlo (True = si può scrivere)."""
        existing = [p for p in paths if os.path.exists(p)]
        if not existing:
            return True
        answer = QMessageBox.question(
            self, "Sostituire i file?",
            (f"Nella cartella c'è già il file {os.path.basename(existing[0])}. Vuoi sostituirlo?"
             if len(existing) == 1 else
             f"Nella cartella ci sono già {len(existing)} file con questi nomi "
             f"({os.path.basename(existing[0])}…). Vuoi sostituirli?")
        )
        return answer == QMessageBox.StandardButton.Yes

    def _export_done(self, title: str, text: str, folder: str, warning: bool = False):
        """Messaggio finale con «Apri cartella», così si vede subito dove sono i file."""
        box = QMessageBox(self)
        box.setWindowTitle(title)
        box.setIcon(QMessageBox.Icon.Warning if warning else QMessageBox.Icon.Information)
        box.setText(text)
        btn_open = box.addButton("Apri cartella", QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Ok)
        box.exec()
        if box.clickedButton() is btn_open:
            QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    # ---------- Lettura degli originali ----------
    def _export_progress(self, title: str, units: float) -> SmoothProgress:
        """Barra dell'esportazione (e dell'anteprima): `units` è il peso di tutto il lavoro (vedi SmoothProgress)."""
        dialog = QProgressDialog("Preparazione delle foto…", "Annulla", 0, 1, self)
        dialog.setWindowTitle(title)
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
        dialog.setMinimumDuration(0)
        progress = SmoothProgress(dialog, units)
        dialog.setValue(0)
        QApplication.processEvents()
        return progress

    @staticmethod
    def _finish_progress(progress: SmoothProgress):
        progress.dialog.setValue(progress.dialog.maximum())  # Il massimo la chiude

    def _export_sides(self, scale: float, photos: Optional[list] = None) -> Dict[str, int]:
        """
        Originali da leggere per le foto sulla tela (o solo per `photos`): {percorso: lato lungo},
        ognuno solo grande quanto serve all'uscita.
        """
        sides: Dict[str, int] = {}
        for p in (self.get_canvas_photos() if photos is None else photos):
            if isinstance(p, VideoItem):
                continue  # Il fotogramma si legge al momento del disegno
            side = p.export_side(scale * 1.001)  # Un filo più grande: il disegno lo trova già pronto
            if side is not None:
                sides[p.image_path] = max(side, sides.get(p.image_path, 0))
        return sides

    def _prefetch_originals(self, sides: Dict[str, int], progress: SmoothProgress) -> bool:
        """
        Legge in parallelo gli originali (vedi _export_sides). La barra avanza a ogni lettura finita e la
        finestra resta viva anche mentre si aspetta la prossima. False se l'utente annulla.
        """
        pool = ThreadPoolExecutor(max_workers=max(1, min(8, (os.cpu_count() or 2) - 1)),
                                  thread_name_prefix="esportazione")
        pending = {pool.submit(ImageCache.decode_full, path, side): (path, side) for path, side in sides.items()}
        total, done = len(pending), 0
        try:
            while pending:
                finished, _ = wait(list(pending), timeout=0.03, return_when=FIRST_COMPLETED)
                for future in finished:
                    path, side = pending.pop(future)
                    try:
                        IMAGE_CACHE.store_full(path, side, future.result())
                    except Exception:
                        pass  # Il disegno riproverà da solo (o userà l'anteprima)
                    done += 1
                    progress.done += SmoothProgress.READ
                progress.label(f"Preparazione delle foto…  ({done} di {total})")
                progress.show(force=True)
                if progress.canceled():
                    return False
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        return True

    # ---------- Esportazioni ----------
    def export(self, pages: Optional[List[int]] = None):
        """
        File → Esporta (Ctrl+E) e il pulsante Esporta: una sola finestra per pagine separate o collage intero,
        formato, risoluzione, nome dei file e cartella. `pages`: pagine già scelte (clic destro su una pagina).
        """
        if not self._warn_if_empty():
            return
        self._flush_pending_commit()
        n = self.scene.num_frames
        fw, fh = self.scene.frame_w, self.scene.frame_h
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            thumbs = self._render_page_previews(max_side=260)
        finally:
            QApplication.restoreOverrideCursor()
        settings = self._settings()
        mode = "pages" if pages is not None else settings.value("export_mode", "pages", type=str)
        dialog = ExportDialog(
            thumbs, [self.scene.page_label(i) for i in range(n)], [k for k in range(n) if self._page_videos(k)],
            (fw, fh), output_size(fw, fh), self.export_name, mode, self._export_ext(), self._get_export_scale(),
            self._jpg_quality(), self._export_dir(), pages, self)
        if not dialog.exec():
            return
        if n > 1:
            settings.setValue("export_mode", dialog.mode())
        settings.setValue("export_format", dialog.ext())
        settings.setValue("export_scale", dialog.scale())
        settings.setValue("jpg_quality", dialog.jpg_quality())
        self._set_export_name(dialog.file_name())
        folder = dialog.folder()
        self._remember_export_dir(folder)
        if dialog.mode() == "collage":
            self._export_collage(folder)
        else:
            self._export_pages(dialog.pages(), folder)

    def _export_collage(self, folder: str):
        """Tutta la tela in un'unica immagine, nella cartella scelta."""
        scale = self._get_export_scale()
        canvas = self.scene.canvas_rect()
        out_w = int(canvas.width() * scale)
        out_h = int(canvas.height() * scale)
        frames = self.scene.num_frames
        frames_tag = f"_{frames}pagine" if frames > 1 else ""
        ext = self._export_ext()
        base = self._clean_file_name(self.export_name)
        name = (f"{base}{ext}" if base else
                f"collage_{self.scene.frame_w}x{self.scene.frame_h}{frames_tag}_{out_w}x{out_h}{ext}")
        path = os.path.join(folder, name)
        if not self._confirm_replace([path]):
            return

        sides = self._export_sides(scale)
        read_units = SmoothProgress.READ * len(sides)
        paint_units = self._paint_units(canvas)
        progress = self._export_progress("Esportazione", read_units + paint_units
                                         + SmoothProgress.save_units(out_w * out_h, ext))
        img, ok, canceled = None, False, False
        self._begin_export()
        try:
            if not self._prefetch_originals(sides, progress):
                canceled = True
            else:
                progress.label(f"Composizione del collage ({out_w}×{out_h} px)…")
                progress.show(force=True)
                img = self._render_moving(lambda: self._render_region(canvas, out_w, out_h), progress, paint_units)
                progress.reach(read_units + paint_units)
                if img is not None:
                    progress.label("Salvataggio del file…")
                    ok = self._save_image_moving(img, path, progress)
        finally:
            self._finish_progress(progress)
            self._end_export()

        if canceled:
            self.statusBar().showMessage("Esportazione annullata", 4000)
        elif img is None:
            QMessageBox.critical(
                self, "Collage non esportato",
                f"Memoria insufficiente per creare un'immagine di {out_w}×{out_h} px.\n"
                "Nella finestra Esporta scegli la risoluzione Standard (1×) oppure Pagine separate."
            )
        elif not ok:
            QMessageBox.critical(self, "Collage non esportato", f"Impossibile salvare il file:\n{path}")
        else:
            self._export_done("Collage esportato", f"Salvato in:\n{path}\n\nRisoluzione: {out_w}×{out_h} px",
                              os.path.dirname(path))

    def _export_pages(self, pages: List[int], folder: str):
        """Un'immagine per pagina (un MP4 per le pagine con un video), nella cartella scelta."""
        pages = [k for k in pages if 0 <= k < self.scene.num_frames]
        if not pages:
            return
        ext = self._export_ext()
        file_paths = [os.path.join(folder, self._page_file_name(k, ".mp4" if self._page_videos(k) else ext))
                      for k in pages]
        if not self._confirm_replace(file_paths):
            return

        fw, fh, scale = self.scene.frame_w, self.scene.frame_h, self._get_export_scale()
        out_w, out_h = int(fw * scale), int(fh * scale)
        saved_files, failed, canceled = self._write_pages(pages, file_paths, ext, scale)
        if canceled and not saved_files:
            self.statusBar().showMessage("Esportazione annullata", 4000)
            return
        if len(saved_files) == 1:
            msg = f"Pagina esportata ({out_w}×{out_h} px):\n{saved_files[0]}"
        else:
            msg = f"{len(saved_files)} pagine esportate ({out_w}×{out_h} px ciascuna) in:\n{folder}"
        n_mp4 = sum(1 for p in saved_files if p.endswith(".mp4"))
        if n_mp4:
            vw, vh = output_size(fw, fh)
            msg += ("\n\nLa pagina con video è un MP4" if n_mp4 == 1 else f"\n\nLe {n_mp4} pagine con video sono MP4") \
                + f" ({vw}×{vh} px, {VIDEO_FPS} fps)."
        if canceled:
            msg += "\n\nEsportazione interrotta: le pagine successive non sono state salvate."
        if failed:
            self._export_done("Esportazione incompleta", msg + "\n\nNon salvate: " + ", ".join(failed), folder, True)
        else:
            self._export_done("Pagine esportate", msg, folder)

    def _write_pages(self, pages: List[int], file_paths: List[str], ext: str,
                     scale: int) -> Tuple[List[str], List[str], bool]:
        """
        Scrive le pagine nei file indicati, con la barra di avanzamento e senza domande: (file salvati, nomi di
        quelli non riusciti, True se l'utente ha annullato). Le pagine con un video diventano MP4.
        """
        num_frames = len(pages)
        video_frames = {k: self._video_page_frames(k) for k in pages if self._page_videos(k)}
        fw = self.scene.frame_w
        fh = self.scene.frame_h
        out_w = int(fw * scale)
        out_h = int(fh * scale)

        # Solo gli originali che il disegno delle pagine scelte userà: esportandone una non si leggono tutte
        # le foto del progetto, ma nemmeno ne manca una (si leggerebbe durante il disegno, una alla volta)
        sides = [self._export_sides(scale, self._painted_photos(QRectF(k * fw, 0, fw, fh))) for k in pages]
        # Peso di ogni pagina: le foto da disegnare e il file da salvare, o i fotogrammi del video
        save_units = SmoothProgress.save_units(out_w * out_h, ext)
        page_units = {k: self._page_paint_units(k) + (video_frames[k] * self.VIDEO_FRAME_UNITS if k in video_frames
                                                      else save_units) for k in pages}
        n_photos = len({path for page in sides for path in page})
        progress = self._export_progress("Esportazione", SmoothProgress.READ * n_photos + sum(page_units.values()))
        saved_files: List[str] = []
        failed: List[str] = []
        canceled = False
        self._begin_export()
        originals = OriginalsAhead(sides, progress)
        try:
            for i, (k, file_path) in enumerate(zip(pages, file_paths)):
                label = f"Pagina {k + 1} ({i + 1} di {num_frames})" + ("  ·  video MP4…" if k in video_frames else "…")
                if not originals.ready(i, label):
                    canceled = True
                    break
                progress.label(label)
                progress.show(force=True)
                if progress.canceled():
                    canceled = True
                    break
                step = progress.done
                if k in video_frames:
                    result = self._export_video_page(k, file_path, progress, step)
                    if result is None:
                        canceled = True
                        break
                    if result:
                        saved_files.append(file_path)
                    else:
                        failed.append(os.path.basename(file_path))
                else:
                    paint_units = page_units[k] - save_units
                    img = self._render_moving(lambda: self._render_region(QRectF(k * fw, 0, fw, fh), out_w, out_h),
                                              progress, paint_units)
                    originals.release(i)  # Già prima di salvare: il file si scrive con la memoria libera
                    progress.reach(step + paint_units)
                    if img is not None and self._save_image_moving(img, file_path, progress):
                        saved_files.append(file_path)
                    else:
                        failed.append(os.path.basename(file_path))
                originals.release(i)
                progress.reach(step + page_units[k])
        finally:
            originals.close()
            self._finish_progress(progress)
            self._end_export()
        return saved_files, failed, canceled
