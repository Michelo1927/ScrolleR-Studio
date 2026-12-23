"""Annulla/Ripeti tramite snapshot dello stato completo, con il pannello Cronologia."""
import os
from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout

from scrollr.icons import make_icon
from scrollr.imaging import IMAGE_CACHE
from scrollr.keys import kb
from scrollr.theme import THEME

# Nome, genere (per l'accordo: spostata/spostato) e plurale degli elementi della tela
_KINDS = {"items": ("Foto", "f", "foto"), "texts": ("Testo", "m", "testi"), "shapes": ("Forma", "f", "forme"),
          "captions": ("Sottotitoli", "mp", "sottotitoli")}


class HistoryMixin:
    """Annulla/Ripeti tramite snapshot dello stato completo."""

    # ================= ANNULLA / RIPETI =================
    def _snapshot(self) -> dict:
        snap = {
            "canvas": {
                "ratio_index": self.combo_ratio.currentIndex(),
                "custom_w": self.spin_custom_w.value(),
                "custom_h": self.spin_custom_h.value(),
                "frame_w": self.scene.frame_w,
                "frame_h": self.scene.frame_h,
                "num_frames": self.scene.num_frames,
                "bg_color": self.scene.bg_color.name(QColor.NameFormat.HexArgb),
                "gap": self.layout_gap,          # Spaziatura e margine comuni (le pagine possono avere i loro)
                "margin": self.layout_margin,
                "per_frame": True,               # Ogni pagina ha le sue foto (la tela continua non c'è più)
                "per_page": 0,
                "page_counts": self._page_photo_counts_snapshot(),
                "page_layouts": [dict(x) if x else None for x in self.scene.page_layouts],
                "page_seams": list(self.scene.page_seams),
                "page_locks": list(self.scene.page_locks),
                "layout_mode": self.current_layout_mode,
                "page_mode": self.page_default_mode,
                "mosaic_style": self.mosaic_style,
                "film_style": self.film_style,
                "tree_style": self.tree_style,
                "cover_page": False,             # Ora la copertina è la disposizione di una pagina
                "polaroid_shadow": self.scene.polaroid_shadow,
                "polaroid_depth": self.scene.polaroid_depth,
                "layout_seed": self._layout_seed,
                "bg_mode": self.scene.bg_mode,
                "bg_color2": self.scene.bg_color2.name(QColor.NameFormat.HexArgb),
                "bg_direction": self.scene.bg_direction,
                "bg_blur_path": self.scene.bg_blur_path,
                "bg_blur_amount": self.scene.bg_blur_amount,
                "bg_dim": self.scene.bg_dim,
                "page_bgs": [dict(x) if x else None for x in self.scene.page_bgs],
                "page_numbers": self.scene.page_numbers,
                "page_number_format": self.scene.page_number_format,
                "page_number_pos": self.scene.page_number_pos,
                "overlay_style": self.scene.overlay_style,
                "swipe_hint": self.scene.swipe_hint,
                "swipe_text": self.scene.swipe_text,
                "swipe_pos": self.scene.swipe_pos,
                "export_name": self.export_name,
                "project_type": self.project_type,
            },
            "items": [p.get_state() for p in self.get_canvas_photos()],
            "texts": [t.get_state() for t in self.get_canvas_texts()],
            "shapes": [sh.get_state() for sh in self.get_canvas_shapes()],
        }
        if any(self.scene.page_notes):  # Come i sottotitoli: senza note il file resta uguale a prima
            snap["canvas"]["page_notes"] = list(self.scene.page_notes)
        captions = self.get_canvas_captions()
        if captions:  # Solo se ci sono: i progetti senza sottotitoli restano identici a prima
            snap["captions"] = [c.get_state() for c in captions]
        return snap

    def _restore_snapshot(self, snap: dict):
        self._restoring = True
        IMAGE_CACHE.new_hires_round()  # Le foto cambiano: le versioni nitide si possono richiedere
        self._seam_added_frames = None
        try:
            c = snap["canvas"]
            widgets = (self.combo_ratio, self.spin_custom_w, self.spin_custom_h, self.spin_frames)
            for w in widgets:
                w.blockSignals(True)
            self.combo_ratio.setCurrentIndex(c["ratio_index"])
            self.spin_custom_w.setValue(c["custom_w"])
            self.spin_custom_h.setValue(c["custom_h"])
            self.spin_frames.setValue(c["num_frames"])
            for w in widgets:
                w.blockSignals(False)
            self.layout_gap = max(0, min(80, int(c.get("gap", 16))))
            self.layout_margin = max(0, min(120, int(c.get("margin", 24))))
            self.custom_size_box.setVisible(self.ASPECT_RATIOS.get(self.combo_ratio.currentText()) is None)

            canvas_changed = (self.scene.frame_w, self.scene.frame_h, self.scene.num_frames) != \
                (c["frame_w"], c["frame_h"], c["num_frames"])
            self.scene.frame_w, self.scene.frame_h = c["frame_w"], c["frame_h"]
            self.scene.num_frames = c["num_frames"]
            self.scene.page_counts = list(c.get("page_counts", []))
            self.scene.page_layouts = [dict(x) if x else None for x in c.get("page_layouts", [])]
            self.scene.page_seams = list(c.get("page_seams", []))
            self.scene.page_locks = list(c.get("page_locks", []))
            notes = c.get("page_notes")
            self.scene.page_notes = [x if isinstance(x, str) and x.strip() else None
                                     for x in (notes if isinstance(notes, list) else [])]
            self.scene.bg_color = QColor(c["bg_color"])
            self.scene.bg_mode = c.get("bg_mode", "solid")
            self.scene.bg_color2 = QColor(c.get("bg_color2", "#FF2680EB"))
            self.scene.bg_direction = c.get("bg_direction", "vertical")
            self.scene.bg_blur_path = c.get("bg_blur_path", "")
            self.scene.bg_blur_amount = c.get("bg_blur_amount", 50)
            self.scene.bg_dim = c.get("bg_dim", 15)
            self.scene.page_bgs = [dict(x) if isinstance(x, dict) and x else None for x in c.get("page_bgs", [])]
            self.scene.page_numbers = c.get("page_numbers", False)
            self.scene.page_number_format = c.get("page_number_format", "slash")
            self.scene.page_number_pos = c.get("page_number_pos", "bc")
            self.scene.overlay_style = c.get("overlay_style", "dark")
            self.scene.swipe_hint = c.get("swipe_hint", False)
            self.scene.swipe_text = c.get("swipe_text", "Scorri →")
            self.scene.swipe_pos = c.get("swipe_pos", "br")
            self.export_name = c.get("export_name", "")
            self.project_type = "reel" if c.get("project_type") == "reel" else "carousel"
            self._apply_project_type_ui()
            self._sync_overlay_widgets()
            self._refresh_bg_swatches()
            self.scene.update_canvas_rect()
            self.current_layout_mode = c["layout_mode"]
            page_mode = c.get("page_mode") or (c["layout_mode"] if c["layout_mode"] not in self.CROSS_PAGE_MODES
                                               else "grid")
            self.page_default_mode = page_mode if page_mode not in self.CROSS_PAGE_MODES else "grid"
            self.mosaic_style = c.get("mosaic_style", "auto")
            film_style = c.get("film_style", "auto")
            self.film_style = film_style if film_style in ("auto", "horizontal", "vertical") else "auto"
            self.tree_style = "golden" if c.get("tree_style") == "golden" else "balanced"
            if c.get("cover_page") and self.project_type != "reel":
                # Progetti di prima: la copertina accesa diventa la disposizione «Copertina» della pagina 1
                layouts = self.scene.page_layouts
                if not self.scene.page_locked(0) and not self.scene.joined(0) and not (layouts and layouts[0]):
                    layouts[:1] = [{"mode": "cover", "style": None, "gap": self.layout_gap,
                                    "margin": self.layout_margin, "shadow": 0, "depth": 0}]
            self.scene.polaroid_shadow = max(0, min(100, int(c.get("polaroid_shadow", 0) or 0)))
            self.scene.polaroid_depth = max(0, min(100, int(c.get("polaroid_depth", 0) or 0)))
            self._layout_seed = c["layout_seed"]
            self.scene.active_page = min(self.scene.active_page, self.scene.num_frames - 1)

            existing = {p.uid: p for p in self.get_canvas_photos()}
            wanted = set()
            for s in snap["items"]:
                # Anche le foto non trovate restano, come segnaposto «Foto mancante»
                wanted.add(s["uid"])
                item = existing.get(s["uid"]) or self._spawn_photo_item(s["path"], uid=s["uid"])
                item.set_state(s)
            for uid, item in existing.items():
                if uid not in wanted:
                    self.scene.removeItem(item)
            existing_texts = {t.uid: t for t in self.get_canvas_texts()}
            wanted_texts = set()
            for st in snap.get("texts", []):
                wanted_texts.add(st["uid"])
                t = existing_texts.get(st["uid"]) or self._spawn_text_item(uid=st["uid"])
                t.set_state(st)
            for uid, t in existing_texts.items():
                if uid not in wanted_texts:
                    self.scene.removeItem(t)
            self._restore_captions(snap.get("captions", []))
            existing_shapes = {sh.uid: sh for sh in self.get_canvas_shapes()}
            wanted_shapes = set()
            for ss in snap.get("shapes", []):
                wanted_shapes.add(ss["uid"])
                sh = existing_shapes.get(ss["uid"]) or self._spawn_shape_item(ss.get("kind", "rect"), uid=ss["uid"])
                sh.set_state(ss)
            for uid, sh in existing_shapes.items():
                if uid not in wanted_shapes:
                    self.scene.removeItem(sh)
            self.scene.update()
            if canvas_changed:
                self.fit_canvas_in_view()
        finally:
            self._restoring = False
        self._sync_page_panel()
        self._sync_inspector_from_item(self._get_primary_selected())

    def _describe_page_settings(self, before: list, after: list) -> str:
        """Nome del passaggio quando cambiano le impostazioni di una o più pagine."""
        n = max(len(before), len(after))
        pages = [k for k in range(n) if (before[k] if k < len(before) else None) != (after[k] if k < len(after) else None)]
        if len(pages) != 1:
            return "Impostazioni delle pagine"
        k = pages[0]
        old = (before[k] if k < len(before) else None) or {}
        new = (after[k] if k < len(after) else None) or {}
        keys = {key for key in set(old) | set(new) if old.get(key) != new.get(key)}
        if not new:
            what = "impostazioni comuni"
        elif "mode" in keys or "seed" in keys:
            what = self.scene.layout_names.get(new.get("mode"), new.get("mode") or "")
        elif "style" in keys:
            what = "stile"
        elif keys <= {"gap"}:
            what = "spaziatura"
        elif keys <= {"margin"}:
            what = "margine"
        elif keys <= {"shadow", "depth"}:
            what = "Polaroid"
        else:
            what = "impostazioni"
        return f"Pagina {k + 1}: {what}"

    def _schedule_commit(self):
        if not self._restoring:
            IMAGE_CACHE.new_hires_round()
            self._commit_timer.start()

    def _commit_history(self):
        self._commit_timer.stop()
        self._keep_videos_in_pages()
        self._keep_videos_in_limit()
        self._drop_orphan_captions()
        snap = self._snapshot()
        if self._history and self._history[self._history_index] == snap:
            return
        if self._history:
            label = self._describe_change(self._history[self._history_index], snap)
        else:
            label = self._history_start_label
        del self._history[self._history_index + 1:]
        del self._history_labels[self._history_index + 1:]
        self._history.append(snap)
        self._history_labels.append(label)
        if len(self._history) > self.HISTORY_LIMIT:
            self._history.pop(0)
            self._history_labels.pop(0)
        self._history_index = len(self._history) - 1
        self._update_undo_actions()
        self._update_title()
        self._update_canvas_count()
        self._refresh_history_panel()

    def _reset_history(self, label: str):
        """Cronologia nuova (progetto aperto o nuovo): il primo passaggio è lo stato attuale."""
        self._pages_before_cross = None
        self._history = []
        self._history_labels = []
        self._history_index = -1
        self._history_start_label = label
        self._commit_history()

    def _flush_pending_commit(self):
        if self._commit_timer.isActive():
            self._commit_history()

    def undo(self):
        self._flush_pending_commit()
        if self._history_index > 0:
            self._go_to_history(self._history_index - 1)

    def redo(self):
        self._flush_pending_commit()
        if self._history_index < len(self._history) - 1:
            self._go_to_history(self._history_index + 1)

    def _go_to_history(self, index: int):
        """Torna (o va avanti) a un passaggio qualsiasi della cronologia, anche di molti passi."""
        self._flush_pending_commit()
        if not (0 <= index < len(self._history)) or index == self._history_index:
            return
        self._history_index = index
        self._restore_snapshot(self._history[index])
        self._update_undo_actions()
        self._update_title()
        self._update_canvas_count()
        self._refresh_history_panel()

    # ---------- Descrizione dei passaggi ----------
    @staticmethod
    def _agree(gender: str, word: str) -> str:
        """Participio accordato: «spostat» → spostata (Foto, Forma), spostato (Testo), spostati (Sottotitoli)."""
        return word + {"f": "a", "mp": "i"}.get(gender, "o")

    def _describe_change(self, a: dict, b: dict) -> str:
        """Nome breve della modifica tra due stati, per il pannello Cronologia."""
        ca, cb = a["canvas"], b["canvas"]
        added, removed, changed = [], [], []
        for key in _KINDS:
            before = {s["uid"]: s for s in a.get(key, [])}
            after = {s["uid"]: s for s in b.get(key, [])}
            added += [key] * len(after.keys() - before.keys())
            removed += [key] * len(before.keys() - after.keys())
            for uid in before.keys() & after.keys():
                diff = {k for k in set(before[uid]) | set(after[uid]) if before[uid].get(k) != after[uid].get(k)}
                if diff:
                    changed.append((key, diff, after[uid]))

        fa, fb = ca["num_frames"], cb["num_frames"]
        if fb == fa + 1:
            return "Pagina duplicata" if added else "Pagina aggiunta"
        if fb == fa - 1:
            return "Pagina eliminata"

        def count_label(kinds, verb: str) -> str:
            if len(set(kinds)) > 1:
                return f"{len(kinds)} elementi {verb}i"
            name, gender, plural = _KINDS[kinds[0]]
            if len(kinds) == 1:
                return f"{name} {self._agree(gender, verb)}"
            return f"{len(kinds)} {plural} {verb}" + ("e" if gender == "f" else "i")

        if added and removed:
            return "Foto sostituite" if set(added) == set(removed) == {"items"} else "Elementi cambiati"
        if added:
            return count_label(added, "aggiunt")
        if removed:
            return count_label(removed, "eliminat")

        if fb != fa:
            return f"Pagine: {fa} → {fb}"
        canvas_diff = {k for k in set(ca) | set(cb) if ca.get(k) != cb.get(k)}
        canvas_names = [
            ({"project_type"}, "Convertito in reel" if cb.get("project_type") == "reel" else "Convertito in carosello"),
            ({"ratio_index", "frame_w", "frame_h", "custom_w", "custom_h"}, "Formato della pagina"),
            ({"layout_mode"}, f"Disposizione: {self.scene.layout_names.get(cb['layout_mode'], cb['layout_mode'])}"),
            ({"mosaic_style"}, "Stile mosaico"),
            ({"film_style"}, "Verso della pellicola"),
            ({"tree_style"}, "Stile albero"),
            ({"polaroid_shadow"}, "Ombra delle Polaroid"),
            ({"polaroid_depth"}, "Rilievo delle Polaroid"),
            ({"layout_seed"}, "Foto rimescolate"),
            ({"page_locks"}, "Lucchetto delle pagine"),
            ({"page_seams"}, "Pagine a cavallo"),
            ({"page_notes"}, "Nota della pagina"),
            ({"page_layouts"}, self._describe_page_settings(ca.get("page_layouts") or [], cb.get("page_layouts") or [])),
            ({"page_mode"}, "Disposizione comune"),
            ({"gap"}, "Spaziatura"),
            ({"margin"}, "Margine"),
            ({"bg_color", "bg_mode", "bg_color2", "bg_direction", "bg_blur_path", "bg_blur_amount", "bg_dim"}, "Sfondo"),
            ({"page_bgs"}, "Sfondo della pagina"),
            ({"page_numbers", "page_number_format", "page_number_pos", "overlay_style"}, "Numeri di pagina"),
            ({"swipe_hint", "swipe_text", "swipe_pos"}, "Indicatore «scorri»"),
            ({"export_name"}, "Nome dei file"),
        ]
        for keys, name in canvas_names:
            if canvas_diff & keys:
                return name

        if not changed:
            return "Modifica"
        all_keys = set().union(*(d for _, d, _ in changed))
        if all_keys == {"group"}:
            return "Elementi raggruppati" if all(s.get("group") for _, _, s in changed) else "Gruppo separato"
        if all_keys <= {"layout_index"}:
            return "Ordine delle foto"
        if all_keys <= {"z"}:
            return "Livello cambiato"
        if all_keys <= {"locked"}:
            return "Blocco della posizione"
        moved = all_keys <= {"x", "y"}
        if len(changed) > 1:
            if moved:
                return f"{len(changed)} elementi spostati"
            if all_keys & {"w", "h"} and all_keys <= {"x", "y", "w", "h", "rotation", "layout_index"}:
                return "Disposizione aggiornata"
            return f"{len(changed)} elementi modificati"
        key, diff, _ = changed[0]
        name, gender, _ = _KINDS[key]
        if moved:
            return f"{name} {self._agree(gender, 'spostat')}"
        if diff <= {"x", "y", "w", "h"}:
            return f"{name} {self._agree(gender, 'ridimensionat')}"
        if diff <= {"x", "y", "rotation"}:
            return f"{name} {self._agree(gender, 'ruotat')}"
        if diff & {"phrases"}:
            return "Sottotitoli modificati"
        if diff & {"text"}:
            return "Testo modificato"
        if diff & {"adjust"}:
            return "Colori del video" if changed[0][2].get("kind") == "video" else "Colori della foto"
        if diff & {"trim_start", "trim_end"}:
            return "Taglio del video"
        if diff & {"poster"}:
            return "Copertina del video"
        if diff & {"muted"}:
            return "Audio del video"
        if diff <= {"inner_zoom", "pan_x", "pan_y", "inner_rotation"}:
            return "Inquadratura della foto"
        if diff & {"free"}:
            return "Foto libera" if any(s.get("free") for s in b.get("items", [])) else "Foto nella disposizione"
        return {"items": "Stile della foto", "texts": "Stile del testo", "shapes": "Stile della forma",
                "captions": "Stile dei sottotitoli"}[key]

    # ---------- Pannello Cronologia ----------
    def show_history_panel(self):
        """Finestrella con l'elenco delle modifiche: un clic su un passaggio ci torna."""
        if self._history_panel is None:
            dlg = QDialog(self, Qt.WindowType.Tool)
            dlg.setWindowTitle("Cronologia")
            dlg.resize(280, 420)
            lay = QVBoxLayout(dlg)
            lay.setContentsMargins(12, 12, 12, 10)
            lay.setSpacing(8)
            hint = QLabel("Clicca un passaggio per tornarci. I passaggi dopo restano in grigio: "
                          "puoi ancora tornare avanti finché non fai una modifica nuova.")
            hint.setObjectName("Hint")
            hint.setWordWrap(True)
            lay.addWidget(hint)
            self._history_list = QListWidget()
            self._history_list.itemClicked.connect(
                lambda it: self._go_to_history(it.data(Qt.ItemDataRole.UserRole)))
            lay.addWidget(self._history_list, 1)
            row = QHBoxLayout()
            for text, icon, tip, slot in (("Annulla", "rot_left", kb("Un passo indietro (Ctrl+Z)"), self.undo),
                                          ("Ripeti", "rot_right", kb("Un passo avanti (Ctrl+Y)"), self.redo)):
                b = QPushButton(text)
                b.setIcon(make_icon(icon, THEME["text"], 16))
                b.setToolTip(tip)
                b.clicked.connect(slot)
                row.addWidget(b)
            lay.addLayout(row)
            self._history_panel = dlg
            self._refresh_history_panel()
        self._history_panel.show()
        self._history_panel.raise_()
        self._history_panel.activateWindow()

    def _refresh_history_panel(self):
        panel: Optional[QDialog] = getattr(self, "_history_panel", None)
        if panel is None:
            return
        lst = self._history_list
        lst.clear()
        muted = QColor(THEME["muted"])
        for i, label in enumerate(self._history_labels):
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, i)
            if i > self._history_index:
                item.setForeground(muted)
                font = QFont(lst.font())
                font.setItalic(True)
                item.setFont(font)
            lst.addItem(item)
        if 0 <= self._history_index < lst.count():
            lst.setCurrentRow(self._history_index)
            lst.scrollToItem(lst.currentItem())

    def _update_undo_actions(self):
        if hasattr(self, "act_undo"):
            self.act_undo.setEnabled(self._history_index > 0)
            self.act_redo.setEnabled(self._history_index < len(self._history) - 1)
            self.btn_undo.setEnabled(self.act_undo.isEnabled())
            self.btn_redo.setEnabled(self.act_redo.isEnabled())

    def _is_dirty(self) -> bool:
        if not self._history:
            return False
        return (self._history[self._history_index] != self._saved_snapshot
                or self.library_folder != self._saved_library_folder)

    def _update_title(self):
        name = os.path.basename(self.project_path) if self.project_path else "Senza titolo"
        star = " •" if self._is_dirty() else ""
        kind = " · Reel" if self.project_type == "reel" else ""
        self.setWindowTitle(f"{name}{star}{kind} — ScrolleR Studio")
        self._update_doc_tab()
        self._schedule_project_autosave()  # Ogni cambio di "salvato / da salvare" passa da qui
