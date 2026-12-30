"""L'assistente AI apre progetti nuovi, prende foto ed esporta, solo nelle cartelle scelte dall'utente."""
import os
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Optional

from PyQt6.QtWidgets import QFileDialog, QMessageBox

from scrollr.imaging import ImageCache, normalize_path, shot_date
from scrollr.window.assistant import AssistantError, _choice, _clean_text, _dicts, _flag, _number, _strings


class AssistantFilesMixin:
    """
    Azioni dell'assistente che toccano i file. Le cartelle le sceglie l'utente dal menu File e valgono
    finché l'assistente è collegato; lui ne vede solo il nome, mai il percorso. Non sovrascrive niente.
    """

    ASSISTANT_MAX_LIST = 300   # Foto di una cartella elencate per volta
    ASSISTANT_MAX_ADD = 100    # Foto aggiunte per volta
    ASSISTANT_MAX_NOTE = 2000  # Caratteri di una nota
    _assistant_folders: List[str] = []    # Cartelle da cui l'assistente può prendere foto
    _assistant_export_folder: str = ""    # Cartella in cui può esportare
    _assistant_folder_ids: Dict[str, str] = {}  # {id: percorso} delle foto elencate

    # ---------- Cartelle scelte dall'utente ----------
    def _forget_assistant_folders(self):
        self._assistant_folders, self._assistant_export_folder, self._assistant_folder_ids = [], "", {}
        self._assistant_model_path = ""

    def _choose_assistant_photos(self, *_):
        """File → Assistente AI → Cartella di foto…: si aggiunge a quelle già scelte."""
        start = os.path.dirname(self.loaded_library[-1]) if self.loaded_library else self.library_folder
        folder = QFileDialog.getExistingDirectory(self, "Cartella di foto per l'assistente", start)
        if not folder:
            return
        folder = normalize_path(folder)
        count = len(self._folder_media(folder))
        name = os.path.basename(folder) or folder
        if not count:
            QMessageBox.information(self, "Cartella di foto per l'assistente",
                                    f"In «{name}» non ci sono foto. Le sottocartelle non contano: "
                                    "scegline una direttamente.")
            return
        if folder not in self._assistant_folders:
            self._assistant_folders = self._assistant_folders + [folder]
            self._refresh_assistant_guide()
        self.statusBar().showMessage(f"L'assistente può vedere e usare le foto di «{name}» ({count}) "
                                     "finché non lo scolleghi", 8000)

    def _choose_assistant_export(self, *_):
        """File → Assistente AI → Cartella in cui esportare…"""
        folder = QFileDialog.getExistingDirectory(self, "Cartella in cui l'assistente può esportare",
                                                  self._assistant_export_folder or self._export_dir())
        if not folder:
            return
        self._assistant_export_folder = normalize_path(folder)
        self._refresh_assistant_guide()
        name = os.path.basename(self._assistant_export_folder) or self._assistant_export_folder
        self.statusBar().showMessage(f"L'assistente può esportare in «{name}», senza sostituire i file che ci sono", 8000)

    # ---------- Foto di una cartella ----------
    def _assistant_list_folder(self, args: dict) -> dict:
        """Foto delle cartelle scelte dall'utente, in ordine di scatto (quelle senza data in fondo)."""
        if not self._assistant_folders:
            raise AssistantError("L'utente non ha scelto nessuna cartella: chiedigli di usare "
                                 "File → Assistente AI → Cartella di foto…")
        start = _number(args, "da", 1, 1_000_000, 1, whole=True)
        several = len(self._assistant_folders) > 1
        ids = {path: photo_id for photo_id, path in self._assistant_folder_ids.items()}
        found = []
        for folder in self._assistant_folders:
            paths = self._folder_media(folder)
            with ThreadPoolExecutor(max_workers=8, thread_name_prefix="date") as pool:
                dates = list(pool.map(shot_date, paths))
            for date, path in sorted(zip(dates, paths), key=lambda x: (not x[0], x[0])):
                info = {"id": ids.setdefault(path, f"c{len(ids) + 1}"), "file": os.path.basename(path)}
                if date:
                    info["scattata"] = date
                if several:
                    info["cartella"] = os.path.basename(folder) or folder
                if path in self.loaded_library:
                    info["in_libreria"] = self._assistant_library_id(path)
                found.append(info)
        self._assistant_folder_ids = {photo_id: path for path, photo_id in ids.items()}
        end = start - 1 + self.ASSISTANT_MAX_LIST
        answer = {"cartelle": [os.path.basename(f) or f for f in self._assistant_folders], "totale": len(found),
                  "foto": found[start - 1:end]}
        if end < len(found):
            answer["continua_da"] = end + 1
        return {"dati": answer}

    def _assistant_folder_photo(self, photo_id: str) -> str:
        """Percorso di una foto elencata (c…), se è ancora in una cartella scelta dall'utente."""
        path = self._assistant_folder_ids.get(photo_id)
        if path is None or os.path.dirname(path) not in self._assistant_folders:
            raise AssistantError(f"La foto «{photo_id}» non c'è: usa foto_cartella per gli id")
        if not os.path.isfile(path):
            raise AssistantError(f"Il file della foto «{photo_id}» non si trova più")
        return path

    def _assistant_folder_images(self, ids: List[str]) -> dict:
        """Anteprime delle foto della cartella tra `ids`, lette in parallelo senza tenerle in memoria: {id: immagine}."""
        paths = {photo_id: self._assistant_folder_photo(photo_id) for photo_id in ids}
        with ThreadPoolExecutor(max_workers=max(1, min(8, (os.cpu_count() or 2) - 1)),
                                thread_name_prefix="anteprime") as pool:
            jobs = {photo_id: pool.submit(ImageCache.decode_preview, path) for photo_id, path in paths.items()}
        images = {}
        for photo_id, job in jobs.items():
            try:
                images[photo_id] = job.result()
            except Exception:
                raise AssistantError(f"La foto «{photo_id}» non si riesce a leggere") from None
        return images

    def _assistant_add_photos(self, args: dict) -> dict:
        """Foto della cartella nella libreria (non sulla tela: poi le mette disponi_foto)."""
        ids = _strings(args, "foto")
        if not ids or len(ids) > self.ASSISTANT_MAX_ADD:
            raise AssistantError(f"Indica in «foto» da 1 a {self.ASSISTANT_MAX_ADD} id")
        paths = [self._assistant_folder_photo(photo_id) for photo_id in ids]
        before = len(self.loaded_library)
        loaded, errors = self._load_into_library(paths, "L'assistente aggiunge le foto…")
        if len(self.loaded_library) > before:
            # La libreria si salva col progetto ma non è nella cronologia: senza questo sembrerebbe già salvato
            self._saved_snapshot = None
            self._update_title()
        self.statusBar().showMessage(f"L'assistente ha aggiunto {len(loaded)} foto alla libreria", 6000)
        answer = {"libreria": [{"id": self._assistant_library_id(path), **self._assistant_photo(path)} for path in loaded]}
        if errors:
            answer["non_lette"] = [e.split(":")[0] for e in errors]
        if len(loaded) + len(errors) < len(paths):
            answer["avviso"] = "L'utente ha interrotto il caricamento: mancano le ultime foto"
        return {"dati": answer}

    # ---------- Progetto nuovo e formato ----------
    def _assistant_formats(self) -> Dict[str, int]:
        """Formati di pagina pronti: {«3:4»: posizione nell'elenco}."""
        return {label.split()[0]: i for i, (label, size) in enumerate(self.ASPECT_RATIOS.items()) if size}

    def _assistant_new_project(self, args: dict) -> dict:
        """Progetto nuovo, solo se quello aperto non ha niente da perdere: non si torna indietro con Annulla."""
        kind = _choice(args, "tipo", ("carosello", "reel")) or "carosello"
        formats = self._assistant_formats()
        name = _choice(args, "formato", formats) or ("9:16" if kind == "reel" else "3:4")
        pages = _number(args, "numero_pagine", 1, 1 if kind == "reel" else self.MAX_PAGES, 1, whole=True)
        if not self.project_path and (self.loaded_library or self._all_elements() or any(self.scene.page_notes)):
            raise AssistantError("Il progetto aperto non è mai stato salvato: chiedi all'utente di salvarlo (Ctrl+S), "
                                 "oppure lavora su questo con gestisci_pagine")
        if self.project_path and self._is_dirty() and not (self._project_autosave_enabled()
                                                           and self._write_project(self.project_path, automatic=True)):
            raise AssistantError("Il progetto aperto ha modifiche non salvate: chiedi all'utente di salvarlo (Ctrl+S)")
        if self.project_path:
            self._finish_thumbnail()
        index = formats[name]
        self._start_new_project("reel" if kind == "reel" else "carousel", index,
                                list(self.ASPECT_RATIOS.values())[index], pages)
        self._assistant_steps = []
        self.statusBar().showMessage("L'assistente ha iniziato un progetto nuovo", 6000)
        return self._assistant_read({})

    def _assistant_format(self, args: dict) -> dict:
        """Formato delle pagine. Testi, forme e foto libere restano nella loro pagina, nello stesso punto."""
        formats = self._assistant_formats()
        name = _choice(args, "formato", formats)
        if name is None:
            raise AssistantError("Manca «formato»: " + ", ".join(formats))
        sc = self.scene
        if (sc.frame_w, sc.frame_h) == list(self.ASPECT_RATIOS.values())[formats[name]]:
            raise AssistantError(f"Il progetto è già in {name}")
        if self._any_page_locked():
            raise AssistantError("Ci sono pagine bloccate dall'utente: il formato non si può cambiare")
        self._assistant_set_frame(*list(self.ASPECT_RATIOS.values())[formats[name]])
        return self._assistant_done(set(range(sc.num_frames)), f"ha cambiato il formato in {name}", numbers=False)

    def _assistant_set_frame(self, w: int, h: int):
        """Cambia le misure delle pagine: ciò che è messo a mano resta nella sua pagina, nello stesso punto."""
        sc, by_hand = self.scene, []
        for it in self.get_canvas_texts() + self.get_canvas_captions() + self.get_canvas_shapes() \
                + [p for p in self.get_canvas_photos() if p.free]:
            center, k = self._element_rect(it).center(), self._page_of(it)
            by_hand.append((it, k, center.x() / sc.frame_w - k, center.y() / sc.frame_h))
        self._set_frame_size(w, h)
        self._show_current_frame_size()
        for it, k, x, y in by_hand:
            center = self._element_rect(it).center()
            it.moveBy((k + x) * sc.frame_w - center.x(), y * sc.frame_h - center.y())

    # ---------- Note di pagina ----------
    def _assistant_notes(self, args: dict) -> dict:
        """Scrive o toglie (testo vuoto) le note delle pagine. Come nell'app, anche di quelle bloccate."""
        entries = _dicts(args, "note")
        if not entries:
            raise AssistantError("«note» è vuoto")
        notes = self.scene.page_notes
        notes.extend([None] * (self.scene.num_frames - len(notes)))
        touched = set()
        for entry in entries:
            k = self._assistant_page(entry)
            text = _clean_text(entry.get("testo"), "testo", self.ASSISTANT_MAX_NOTE, True)
            if k in touched:
                raise AssistantError(f"La pagina {k + 1} è indicata due volte")
            notes[k] = text.strip() or None
            touched.add(k)
        self._trim_page_lists()
        return self._assistant_done(touched, "ha cambiato le note:")

    # ---------- Esporta ----------
    def _assistant_export(self, args: dict) -> dict:
        """Le pagine come file separati, nella cartella scelta dall'utente e con nomi mai usati."""
        folder = self._assistant_export_folder
        if not folder:
            raise AssistantError("L'utente non ha scelto dove esportare: chiedigli di usare "
                                 "File → Assistente AI → Cartella in cui esportare…")
        if not os.path.isdir(folder):
            raise AssistantError("La cartella di esportazione non si trova più: chiedi all'utente di sceglierla di nuovo")
        wanted = args.get("pagine")
        if wanted is None:
            pages = list(range(self.scene.num_frames))
        elif isinstance(wanted, list) and wanted:
            pages = sorted({self._assistant_page({"pagina": n}) for n in wanted})
        else:
            raise AssistantError("«pagine» deve essere un elenco di numeri")
        ext = "." + (_choice(args, "tipo_file", ("jpg", "png")) or "jpg")
        scale = 2 if _flag(args, "alta_definizione") is not False else 1
        base = self._assistant_export_name(args)
        if not self._all_elements():
            raise AssistantError("Il progetto è vuoto: non c'è niente da esportare")
        missing = [k + 1 for k in pages if any(p.is_missing and self._photo_page(p) == k for p in self.get_canvas_photos())]
        if missing:
            raise AssistantError(f"Nelle pagine {', '.join(map(str, missing))} mancano dei file: chiedi all'utente di usare "
                                 "File → Ricollega foto mancanti…")

        # Nomi mai usati: se anche uno solo dei file c'è già, si passa a nome_2, nome_3…
        endings = [f"_{k + 1:02d}{'.mp4' if self._page_videos(k) else ext}" for k in pages]
        tries = 1
        while True:
            name = base if tries == 1 else f"{base}_{tries}"
            paths = [os.path.join(folder, name + ending) for ending in endings]
            if not any(os.path.lexists(path) for path in paths):
                break
            tries += 1
        saved, failed, canceled = self._write_pages(pages, paths, ext, scale)
        if canceled and not saved:
            raise AssistantError("L'utente ha annullato l'esportazione")
        where = os.path.basename(folder) or folder
        self.statusBar().showMessage(f"L'assistente ha esportato {len(saved)} pagine in «{where}»", 10000)
        answer = {"cartella": where, "file": [os.path.basename(path) for path in saved]}
        if failed:
            answer["non_salvate"] = failed
        if canceled:
            answer["avviso"] = "L'utente ha interrotto l'esportazione: mancano le ultime pagine"
        return {"dati": answer}

    def _assistant_export_name(self, args: dict) -> str:
        name: Optional[str] = args.get("nome")
        if name is None:
            return self._clean_file_name(self.export_name) or "pagina"
        clean = self._clean_file_name(name) if isinstance(name, str) else ""
        if not clean or len(clean) > 60 or not clean.isprintable():
            raise AssistantError("«nome» deve essere un nome di file, al massimo di 60 caratteri")
        return clean
