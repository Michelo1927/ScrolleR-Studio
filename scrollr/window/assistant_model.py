"""L'assistente AI riprende lo stile di un progetto salvato, scelto dall'utente come modello."""
import json
import os
from collections import Counter
from types import SimpleNamespace
from typing import Dict, List, Optional

from PyQt6.QtGui import QColor, QPixmap
from PyQt6.QtWidgets import QFileDialog, QMessageBox

from scrollr.canvas.photo_item import PhotoItem
from scrollr.canvas.shape_item import ShapeItem
from scrollr.canvas.text_item import TextItem
from scrollr.config import PROJECT_EXT
from scrollr.imaging import NEUTRAL_ADJUST, normalize_path
from scrollr.start_dialog import thumbnail_path
from scrollr.window.assistant import AssistantError


class AssistantModel:
    """Un progetto letto dal file, senza aprirlo: la tela, e gli elementi divisi per pagina."""

    def __init__(self, path: str, parse):
        with open(path, "r", encoding="utf-8") as f:
            snap = parse(json.load(f), os.path.dirname(path))["snapshot"]
        self.name = os.path.splitext(os.path.basename(path))[0]
        self.canvas = c = snap["canvas"]
        self.w, self.h = int(c["frame_w"]), int(c["frame_h"])
        self.pages = max(1, int(c["num_frames"]))
        if self.w <= 0 or self.h <= 0:
            raise ValueError("misure della pagina")
        self.photos: Dict[int, List[dict]] = {}
        self.texts: Dict[int, List[TextItem]] = {}
        self.shapes: Dict[int, List[ShapeItem]] = {}
        for s in snap["items"]:
            self._add(self.photos, float(s["x"]) + float(s["w"]) / 2.0, s)
        kinds = ((snap["texts"], self.texts, lambda: TextItem("", 0)),
                 (snap["shapes"], self.shapes, lambda: ShapeItem("rect", 0)))
        for states, items, make in kinds:
            for s in states:
                it = make()  # Fuori dalla tela: serve per misurarlo e per copiarne lo stile
                it.set_state(s)
                rect = it.text_rect() if isinstance(it, TextItem) else it.frame_rect()
                self._add(items, it.mapRectToScene(rect).center().x(), it)

    def _add(self, items: dict, x: float, it):
        items.setdefault(max(0, min(self.pages - 1, int(x // self.w))), []).append(it)

    def _own(self, key: str, m: int) -> dict:
        values = self.canvas.get(key)
        own = values[m] if isinstance(values, list) and m < len(values) else None
        return {name: v for name, v in own.items() if v is not None} if isinstance(own, dict) else {}

    def background(self, m: int) -> dict:
        c = self.canvas
        bg = {"mode": c.get("bg_mode", "solid"), "color": c.get("bg_color", "#FFFFFFFF"),
              "color2": c.get("bg_color2", "#FF2680EB"), "direction": c.get("bg_direction", "vertical"),
              "blur_path": c.get("bg_blur_path", ""), "blur_amount": int(c.get("bg_blur_amount", 50)),
              "dim": int(c.get("bg_dim", 15))}
        bg.update({key: v for key, v in self._own("page_bgs", m).items() if key in bg})
        return bg

    def layout(self, m: int) -> dict:
        c = self.canvas
        s = {"mode": c.get("page_mode") or c.get("layout_mode", "grid"), "gap": c.get("gap", 16),
             "margin": c.get("margin", 24), "shadow": c.get("polaroid_shadow", 0), "depth": c.get("polaroid_depth", 0)}
        s.update({key: v for key, v in self._own("page_layouts", m).items() if key in s or key == "style"})
        if s.get("style") is None:
            s["style"] = c.get({"mosaic": "mosaic_style", "film": "film_style", "tree": "tree_style"}.get(s["mode"], ""))
        for key, high in (("gap", 80), ("margin", 120), ("shadow", 100), ("depth", 100)):
            s[key] = max(0, min(high, int(s[key] or 0)))
        return s

    STYLE = {"border_radius": 0.0, "border_width": 0.0, "border_color": "#FFFFFFFF", "auto_border": True,
             "opacity": 100, "shadow": 0}

    def photo_style(self, m: int) -> Optional[dict]:
        """Bordi, angoli, ombra e opacità più usati tra le foto della pagina (None = pagina senza foto)."""
        found = Counter(json.dumps({key: s.get(key, v) for key, v in self.STYLE.items()}) for s in self.photos.get(m, []))
        return json.loads(found.most_common(1)[0][0]) if found else None

    def adjust(self) -> dict:
        """Regolazioni comuni a più di metà delle foto: quelle di una foto sola la correggono, non sono uno stile."""
        photos = [s for page in self.photos.values() for s in page]
        found = Counter(json.dumps({**NEUTRAL_ADJUST, **(s.get("adjust") or {})}, sort_keys=True) for s in photos)
        if not found:
            return dict(NEUTRAL_ADJUST)
        best, count = found.most_common(1)[0]
        return json.loads(best) if count * 2 > len(photos) else dict(NEUTRAL_ADJUST)

    def page_for(self, k: int, count: int) -> int:
        """Pagina del modello per la pagina k di un progetto di `count`: prima con prima, ultima con ultima."""
        if k == 0 or self.pages == 1:
            return 0
        if k == count - 1:
            return self.pages - 1
        return 1 + (k - 1) % (self.pages - 2) if self.pages > 2 else 1


class AssistantModelMixin:
    """Il modello lo sceglie solo l'utente, dal menu File, e vale finché l'assistente è collegato. Non viene mai cambiato."""

    ASSISTANT_MODEL_PARTS = ("formato", "disposizioni", "sfondi", "foto", "testi", "forme", "numeri")
    _assistant_model_path = ""

    def _choose_assistant_model(self, *_):
        """File → Assistente AI → Progetto modello…"""
        start = self._assistant_model_path or self.project_path or ""
        path, _ = QFileDialog.getOpenFileName(self, "Progetto modello per l'assistente", os.path.dirname(start),
                                              f"Progetto ScrolleR (*{PROJECT_EXT})")
        if not path:
            return
        path = normalize_path(path)
        try:
            model = self._read_assistant_model(path)
        except AssistantError as e:
            QMessageBox.warning(self, "Progetto modello per l'assistente", str(e))
            return
        self._assistant_model_path = path
        self._refresh_assistant_guide()
        self.statusBar().showMessage(f"L'assistente può leggere «{model.name}» e riprenderne lo stile, senza cambiarlo", 8000)

    def _read_assistant_model(self, path: str) -> AssistantModel:
        try:
            return AssistantModel(path, self._parse_project)
        except OSError:
            raise AssistantError("Il file del progetto modello non si trova o non si può leggere") from None
        except (ValueError, KeyError, TypeError, AttributeError, IndexError, OverflowError):
            raise AssistantError("Il progetto modello è rovinato: non si riesce a leggere") from None

    def _assistant_model(self) -> AssistantModel:
        if not self._assistant_model_path:
            raise AssistantError("L'utente non ha scelto un modello: chiedigli di usare "
                                 "File → Assistente AI → Progetto modello…")
        return self._read_assistant_model(self._assistant_model_path)

    # ---------- Leggi ----------
    def _assistant_read_model(self) -> dict:
        """Lo stile del modello, pagina per pagina, con la miniatura della prima se c'è."""
        model = self._assistant_model()
        c = model.canvas
        frame = (model.w, model.h)
        cross = {mode: name for name, mode in self.ASSISTANT_CANVAS_MODES.items()}.get(c.get("layout_mode"))
        overlay = SimpleNamespace(**{key: c.get(key, v) for key, v in self.ASSISTANT_OVERLAY.items()})
        pages, room, left = [], self.ASSISTANT_MAX_TEXT, []
        for m in range(model.pages):
            layout, style = model.layout(m), model.photo_style(m)
            page = {"pagina": m + 1, "disposizione": layout["mode"], "stile": layout["style"], "spaziatura": layout["gap"],
                    "margine": layout["margin"], "sfondo": self._assistant_background_info(model.background(m)),
                    "numero_foto": len(model.photos.get(m, []))}
            if style:
                page["stile_foto"] = self._assistant_photo_style(SimpleNamespace(
                    adjust={}, border_radius=style["border_radius"], border_width=style["border_width"],
                    border_color=QColor(style["border_color"]), photo_opacity=style["opacity"], shadow=style["shadow"]))
            private = ("id", "avviso", "bloccato", "bloccata")  # Valgono solo sulla tela
            for key, items, describe in (("testi", model.texts, self._assistant_text),
                                         ("forme", model.shapes, self._assistant_shape)):
                page[key] = [{name: v for name, v in describe(it, m, frame).items() if name not in private}
                             for it in items.get(m, [])]
            seams = c.get("page_seams") or []
            if m < min(len(seams), model.pages - 1) and seams[m]:
                page["unita_alla_successiva"] = True
            size = len(json.dumps(page, ensure_ascii=False, separators=(",", ":")))
            if pages and size > room:
                left = list(range(m + 1, model.pages + 1))
                break
            room -= size
            pages.append(page)
        common = self._assistant_photo_style(SimpleNamespace(
            adjust=model.adjust(), border_radius=0, border_width=0, border_color=QColor(), photo_opacity=100, shadow=0))
        answer = {"dati": {"modello": model.name, "tipo": "reel" if c.get("project_type") == "reel" else "carosello",
                           "formato": f"{model.w}×{model.h}", "numero_pagine": model.pages,
                           **({"tutta_la_tela": cross} if cross else {}), "ritocchi_comuni": common,
                           "numeri_e_scorri": self._assistant_overlay(overlay), "pagine": pages,
                           **({"pagine_non_descritte": left} if left else {})}}
        pix = QPixmap(thumbnail_path(self._assistant_model_path))
        if not pix.isNull():
            answer["immagini"] = [self._assistant_jpeg(pix, f"Prima pagina di «{model.name}»", 1)]
        return answer

    # ---------- Applica ----------
    def _assistant_apply_model(self, args: dict) -> dict:
        """
        Lo stile del modello sulle pagine di adesso: prima con prima, ultima con ultima, quelle in mezzo a giro.
        Foto e parole restano quelle del progetto.
        """
        model, sc = self._assistant_model(), self.scene
        parts = args.get("cosa")
        if parts is None:
            parts = [p for p in self.ASSISTANT_MODEL_PARTS if p != "formato"]
        elif not isinstance(parts, list) or not parts or not all(p in self.ASSISTANT_MODEL_PARTS for p in parts):
            raise AssistantError("«cosa» deve essere un elenco tra: " + ", ".join(self.ASSISTANT_MODEL_PARTS))
        wanted = args.get("pagine")
        if wanted is None:
            pages = [k for k in range(sc.num_frames) if not sc.page_locked(k)]
            if not pages:
                raise AssistantError("Tutte le pagine sono bloccate dall'utente")
        elif isinstance(wanted, list) and wanted:
            pages = sorted({self._assistant_free_page({"pagina": n}) for n in wanted})
            whole = [p for p in ("formato", "numeri") if p in parts and args.get("cosa") is not None]
            if whole:
                raise AssistantError(f"«{whole[0]}» vale per tutto il progetto: chiedilo senza «pagine»")
        else:
            raise AssistantError("«pagine» deve essere un elenco di numeri")
        source = {k: model.page_for(k, sc.num_frames) for k in pages}
        notes = []

        if "formato" in parts and (sc.frame_w, sc.frame_h) != (model.w, model.h):
            if self._any_page_locked():
                raise AssistantError("Ci sono pagine bloccate dall'utente: il formato non si può cambiare")
            if not all(spin.minimum() <= side <= spin.maximum()
                       for spin, side in ((self.spin_custom_w, model.w), (self.spin_custom_h, model.h))):
                raise AssistantError("Il formato del modello non è tra quelli possibili")
            self._assistant_set_frame(model.w, model.h)
        elif (sc.frame_w, sc.frame_h) != (model.w, model.h):
            notes.append(f"Il modello ha un altro formato, {model.w}×{model.h}: qui è rimasto quello di prima")
        if "disposizioni" in parts:
            notes += self._assistant_model_layouts(model, source, wanted is None)
        if "sfondi" in parts:
            notes += self._assistant_model_backgrounds(model, source)
        if "foto" in parts:
            adjust = model.adjust()
            for p in self.get_canvas_photos():
                style = model.photo_style(source[self._photo_page(p)]) if self._photo_page(p) in source else None
                if style is None or p.locked or p.page_locked:
                    continue
                p.prepareGeometryChange()
                p.border_radius, p.border_width = float(style["border_radius"]), float(style["border_width"])
                p.border_color, p.auto_border = QColor(style["border_color"]), bool(style["auto_border"])
                p.set_photo_opacity(int(style["opacity"]))
                p.set_shadow(int(style["shadow"]))
                if adjust != NEUTRAL_ADJUST:
                    p.adjust = dict(adjust)
                p.update()
        if "forme" in parts:
            notes += self._assistant_model_shapes(model, source)
        if "testi" in parts:
            self._assistant_model_texts(model, source)
        if "numeri" in parts and wanted is None:
            for key, default in self.ASSISTANT_OVERLAY.items():
                value = model.canvas.get(key, default)
                if isinstance(value, type(default)):
                    setattr(sc, key, value)
            self._sync_overlay_widgets()
        self._sync_page_panel()
        self._refresh_bg_swatches()
        self._sync_inspector_from_item(self._get_primary_selected())
        answer = self._assistant_done(set(pages), f"ha ripreso lo stile di «{model.name}»", numbers=False)
        if notes:
            answer["dati"]["note"] = notes
        return answer

    def _assistant_model_layouts(self, model: AssistantModel, source: Dict[int, int], everywhere: bool) -> List[str]:
        """Disposizione, stile, spaziatura e margine; «A cavallo» e «Scala» solo su tutto il progetto."""
        sc, notes = self.scene, []
        cross = model.canvas.get("layout_mode")
        cross = cross if cross in self.CROSS_PAGE_MODES else None
        if cross != self._canvas_mode():
            if not everywhere or self._any_page_locked():
                raise AssistantError("Il modello e questo progetto usano la tela in modo diverso («A cavallo» o «Scala»): "
                                     "si può riprendere solo su tutte le pagine, e senza pagine bloccate")
            if cross and (sc.num_frames < 2 or not self._layout_photos()):
                return ["Il modello usa una disposizione su tutta la tela: qui servono almeno 2 pagine e delle foto"]
            self._on_canvas_mode_button(cross or self._canvas_mode())
        if cross:
            if not everywhere or self._any_page_locked():
                return ["La disposizione su tutta la tela è rimasta quella di prima: si riprende solo su tutte le pagine, "
                        "e senza pagine bloccate"]
            self.layout_gap, self.layout_margin = model.layout(0)["gap"], model.layout(0)["margin"]
            self._relayout_keep()
            return notes
        modes = {mode for mode, _, _ in self.LAYOUTS if mode not in self.CROSS_PAGE_MODES}
        photos = self._layout_page_map()
        for k, m in source.items():
            s = model.layout(m)
            if s["mode"] not in modes:
                notes.append(f"Pagina {k + 1}: la disposizione del modello non c'è in questa versione dell'app")
                del s["mode"], s["style"]
            elif s["mode"] == "cover" and len(photos.get(k, [])) > 1:
                notes.append(f"Pagina {k + 1}: nel modello è una copertina con una foto sola, qui ce ne sono di più: "
                             "la disposizione è rimasta quella di prima")
                del s["mode"], s["style"]
            elif s["style"] not in [key for key, _, _ in self._assistant_styles().get(s["mode"], ())]:
                s["style"] = None
            self._set_page_settings(k, **s)
        return notes

    def _assistant_model_backgrounds(self, model: AssistantModel, source: Dict[int, int]) -> List[str]:
        sc, notes = self.scene, []
        sc.page_bgs.extend([None] * (sc.num_frames - len(sc.page_bgs)))
        found = {}
        for k, m in source.items():
            bg = model.background(m)
            if bg["mode"] not in self.ASSISTANT_BACKGROUNDS.values():
                continue
            bg["blur_amount"], bg["dim"] = max(0, min(100, bg["blur_amount"])), max(0, min(80, bg["dim"]))
            if bg["mode"] == "blur":
                # La foto sfocata era del modello: qui si usa la prima di questa pagina
                photo = next((p for p in self.get_canvas_photos()
                              if self._photo_page(p) == k and not p.is_missing), None)
                if photo is None:
                    notes.append(f"Pagina {k + 1}: lo sfondo del modello è una foto sfocata, ma qui non ci sono foto")
                    continue
                bg["blur_path"] = photo.image_path
            else:
                bg["blur_path"] = sc.page_background(k)["blur_path"]
            found[k] = bg
        for k, bg in found.items():
            sc.page_bgs[k] = None if bg == sc.common_background() else bg
        if len(found) == sc.num_frames and all(bg == found[0] for bg in found.values()):
            sc.page_bgs[0], sc.active_page = found[0], 0
            self._apply_background_to_all()  # Uguale dappertutto: vale anche per le pagine che verranno
        self._trim_page_lists()
        return notes

    TEXT_STYLE = ("font_family", "bold", "italic", "align", "shadow", "box", "outline", "line_height", "letter_spacing")

    def _assistant_model_texts(self, model: AssistantModel, source: Dict[int, int]):
        """Stile e posto dei testi, dal più grande al più piccolo: il titolo prende quello del titolo."""
        sc = self.scene
        scale = sc.frame_w / model.w
        for k, m in source.items():
            styles = sorted(model.texts.get(m, []), key=lambda t: -t.font_size)
            place = len(styles)  # Oltre questi il posto resta quello di adesso
            if not styles:
                styles = sorted((t for page in model.texts.values() for t in page), key=lambda t: -t.font_size)
            if not styles:
                return
            texts = sorted((t for t in self.get_canvas_texts() if self._page_of(t) == k), key=lambda t: -t.font_size)
            for i, t in enumerate(texts):
                if t.locked or t.page_locked:
                    continue
                like = styles[min(i, len(styles) - 1)]
                for attr in self.TEXT_STYLE:
                    setattr(t, attr, getattr(like, attr))
                t.color, t.box_color = QColor(like.color), QColor(like.box_color)
                t.outline_color, t.outline = QColor(like.outline_color), like.outline * scale
                t.font_size = float(max(8, round(like.font_size * scale)))
                t.set_text_opacity(like.text_opacity)
                t.setRotation(like.rotation())
                t.relayout()
                if i < place:
                    box, now = like.mapRectToScene(like.text_rect()), t.mapRectToScene(t.text_rect())
                    side = {"left": "left", "right": "right"}.get(like.align)
                    x = getattr(box, side)() if side else box.center().x()
                    t.moveBy((k + x / model.w - m) * sc.frame_w - (getattr(now, side)() if side else now.center().x()),
                             box.center().y() / model.h * sc.frame_h - now.center().y())

    def _assistant_model_shapes(self, model: AssistantModel, source: Dict[int, int]) -> List[str]:
        """Copia le forme del modello nelle pagine che non ne hanno: così ripetere la richiesta non le raddoppia."""
        sc, notes = self.scene, []
        rx, ry = sc.frame_w / model.w, sc.frame_h / model.h
        busy = {self._page_of(sh) for sh in self.get_canvas_shapes()}
        for k, m in source.items():
            shapes = sorted(model.shapes.get(m, []), key=lambda sh: sh.zValue())
            if shapes and k in busy:
                notes.append(f"Pagina {k + 1}: ha già delle forme, quelle del modello non sono state aggiunte")
                continue
            photos = [float(s.get("z", 0.0)) for s in model.photos.get(m, [])]
            texts = [t.zValue() for t in model.texts.get(m, [])]
            for like in shapes:
                center = like.mapToScene(like.frame_rect().center())
                sh = self._spawn_shape_item(like.kind)
                sh.set_state({**like.get_state(), "locked": False, "page_locked": False, "group": 0})
                straight = not like.is_line and like.rotation() % 180 == 0
                sh.stroke_width, sh.corner_radius = like.stroke_width * rx, like.corner_radius * rx
                sh.set_size(like.w * rx, like.h * (ry if straight else rx))
                sh.refresh_geometry()
                here = sh.mapToScene(sh.frame_rect().center())
                sh.moveBy((k + center.x() / model.w - m) * sc.frame_w - here.x(),
                          center.y() / model.h * sc.frame_h - here.y())
                if photos and like.zValue() < min(photos):
                    below = [it.zValue() for it in self._all_elements() if isinstance(it, PhotoItem)]
                    sh.setZValue(min(below, default=0.0) - 1.0)
                else:
                    self._assistant_shape_level(sh, k, "sotto_testi" if texts and like.zValue() < min(texts) else "sopra")
        return notes
