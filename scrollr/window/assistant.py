"""Un assistente AI esterno (via MCP) legge e modifica il progetto aperto. Vedi docs/assistente-ai.md."""
import base64
import json
import math
import os
import random
import re
import time
from typing import Dict, List, Optional

from PyQt6 import sip
from PyQt6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFontDatabase, QPixmap
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import QApplication, QMessageBox

from scrollr.assistant_dialog import AssistantGuide
from scrollr.canvas.photo_item import PhotoItem
from scrollr.canvas.shape_item import ShapeItem
from scrollr.canvas.text_item import TextItem
from scrollr.canvas.video_item import VideoItem
from scrollr.config import ASSISTANT_CHANNEL
from scrollr.crashlog import log_handled
from scrollr.imaging import IMAGE_CACHE, NEUTRAL_ADJUST, PRESETS, preset_adjust, shot_date
from scrollr.keys import kb
from scrollr.shapes import LINE_KINDS
from scrollr.theme import font_family, is_light


class AssistantError(Exception):
    """Richiesta che non si può eseguire: il messaggio torna all'assistente, che può correggersi."""


def _number(args: dict, key: str, low: float, high: float, default=None, whole: bool = False):
    """Il numero args[key] tra low e high; se manca, `default`."""
    value = args.get(key)
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise AssistantError(f"«{key}» deve essere un numero tra {low:g} e {high:g}")
    if whole and value != int(value):
        raise AssistantError(f"«{key}» deve essere un numero intero")
    return int(value) if whole else float(value)


def _choice(args: dict, key: str, options) -> Optional[str]:
    value = args.get(key)
    if value is not None and (not isinstance(value, str) or value not in options):
        raise AssistantError(f"«{key}» non valido: {value!r}. Valori possibili: {', '.join(options)}")
    return value


def _flag(args: dict, key: str) -> Optional[bool]:
    value = args.get(key)
    if value is not None and not isinstance(value, bool):
        raise AssistantError(f"«{key}» deve essere true o false")
    return value


def _dicts(args: dict, key: str) -> List[dict]:
    value = args.get(key) or []
    if not isinstance(value, list) or not all(isinstance(x, dict) for x in value):
        raise AssistantError(f"«{key}» deve essere un elenco di oggetti")
    return value


def _strings(args: dict, key: str) -> List[str]:
    value = args.get(key) or []
    if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
        raise AssistantError(f"«{key}» deve essere un elenco di id")
    if len(set(value)) != len(value):
        raise AssistantError(f"«{key}» contiene lo stesso id più volte")
    return value


def _clean_text(value, key: str, limit: int, empty: bool = False) -> str:
    """Un testo dell'assistente, controllato: con gli a capo dell'app e senza righe vuote attorno."""
    if not isinstance(value, str) or len(value) > limit or not (empty or value.strip()):
        raise AssistantError(f"«{key}» deve essere un testo{'' if empty else ' non vuoto'}, al massimo di {limit} "
                             "caratteri")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise AssistantError(f"«{key}» contiene un carattere non valido (un'emoji spezzata?)") from None
    return value.replace("\r\n", "\n").strip("\n") if value.strip() else ""


def _alone(args: dict, *keys: str):
    """Rifiuta gli argomenti diversi da `keys`: insieme non si capirebbe cosa fare prima."""
    others = [key for key, value in args.items() if key not in keys and value not in (None, [], False)]
    if others:
        raise AssistantError(f"«{keys[0]}» non si usa insieme a {', '.join(f'«{key}»' for key in others)}: "
                             "fai due richieste")


def _color(args: dict, key: str) -> Optional[QColor]:
    value = args.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        raise AssistantError(f"«{key}» deve essere nella forma #RRGGBB")
    return QColor(value)


class AssistantMixin:
    """
    Canale locale per il server MCP (mcp_server.py): una riga JSON di richiesta, una di risposta.
    È spento a ogni avvio e lo può usare solo l'utente di questo computer; ogni richiesta che cambia
    qualcosa è un solo passo di Annulla.
    """

    ASSISTANT_WHOLE_CANVAS = ("Il progetto usa «A cavallo» o «Scala» su tutta la tela: prima torna alle pagine separate "
                              "con gestisci_pagine, tutta_la_tela «no», se l'utente è d'accordo")
    ASSISTANT_MAX_REQUEST = 1_000_000  # Byte di una richiesta
    ASSISTANT_MAX_TEXT = 40_000        # Caratteri delle pagine in una risposta: di più, alcuni client la rifiutano
    ASSISTANT_MAX_PAGES = 6            # Immagini per richiesta: i client limitano la grandezza delle risposte
    ASSISTANT_MAX_PHOTOS = 12
    ASSISTANT_MAX_IMAGES = 700_000     # Caratteri di tutte le immagini di una risposta (alcuni client si fermano a 1 MB)
    _assistant_server: Optional[QLocalServer] = None
    _assistant_busy = False            # Una richiesta è in corso
    _assistant_last: Optional[time.struct_time] = None  # Ora dell'ultima richiesta, da quando è acceso
    _assistant_guide: Optional[AssistantGuide] = None
    ASSISTANT_BACKGROUNDS = {"colore": "solid", "sfumatura": "gradient", "foto": "blur"}
    ASSISTANT_DIRECTIONS = {"verticale": "vertical", "orizzontale": "horizontal", "diagonale": "diagonal"}
    # Regolazioni e filtri delle foto: nome per l'assistente → chiave dell'app
    ASSISTANT_ADJUST = {
        "luminosita": "brightness", "contrasto": "contrast", "ombre": "shadows", "luci": "highlights",
        "saturazione": "saturation", "calore": "warmth", "tinta": "tint", "nitidezza": "sharpness",
        "vignettatura": "vignette", "sbiadito": "fade", "grana": "grain", "bianco_e_nero": "bw", "automatico": "auto",
    }
    ASSISTANT_FROM_ZERO = ("sharpness", "fade", "grain")  # Regolazioni che non vanno sotto lo zero
    ASSISTANT_SHAPES = {
        "rettangolo": "rect", "ellisse": "ellipse", "triangolo": "triangle", "rombo": "diamond", "stella": "star",
        "cuore": "heart", "linea": "line", "freccia": "arrow", "doppia_freccia": "double_arrow",
    }
    ASSISTANT_STROKES = {"continuo": "solid", "tratteggio": "dash", "punti": "dot"}
    ASSISTANT_CANVAS_MODES = {"a_cavallo": "scrl_seam", "scala": "stair"}
    ASSISTANT_NUMBERS = {"1/5": "slash", "1 di 5": "of", "01/05": "padded", "1": "plain"}
    ASSISTANT_NUMBER_PLACES = {
        "basso_centro": "bc", "basso_destra": "br", "basso_sinistra": "bl",
        "alto_centro": "tc", "alto_destra": "tr", "alto_sinistra": "tl",
    }
    ASSISTANT_SWIPE_PLACES = {"basso_destra": "br", "centro_destra": "cr"}
    ASSISTANT_BADGES = {"scura": "dark", "chiara": "light", "solo_testo": "plain"}
    # Caratteri da proporre (quelli installati): pochi e diversi tra loro, l'elenco intero sarebbe troppo lungo
    ASSISTANT_FONTS = (
        "Segoe UI Variable Display", "Segoe UI", "Bahnschrift", "Arial", "Arial Black", "Impact", "Trebuchet MS", "Verdana",
        "Helvetica Neue", "Avenir Next", "Futura", "Georgia", "Cambria", "Constantia", "Palatino Linotype", "Didot",
        "Times New Roman", "Courier New", "Consolas", "Segoe Print", "Segoe Script", "Ink Free", "Gabriola", "Comic Sans MS",
    )
    _assistant_seen: Optional[list] = None  # Cronologia del progetto letto per ultimo: cambia con il progetto

    # ---------- Collegamento ----------
    def _toggle_assistant(self, on: bool):
        """File → Assistente AI → Accendi il collegamento."""
        if not on:
            self._stop_assistant()
            self._sync_assistant_menu()
            self.statusBar().showMessage("Assistente scollegato", 4000)
            return
        error = self._start_assistant() if self._confirm_assistant() else ""
        if error:
            QMessageBox.warning(self, "Assistente non collegato", error)
        elif self._assistant_server is not None:
            self.statusBar().showMessage("Pronto per l'assistente AI", 5000)
        self._sync_assistant_menu()

    def _confirm_assistant(self) -> bool:
        """Il consenso dell'utente: Invio e Esc annullano, per accendere si deve scegliere."""
        box = QMessageBox(
            QMessageBox.Icon.Question, "Accendere il collegamento?",
            "Un assistente AI su questo computer (per esempio Claude) potrà leggere e modificare il progetto aperto, "
            "finché non spegni il collegamento o chiudi ScrolleR Studio.\n\n"
            "Le foto e i testi che guarda vengono inviati al servizio dell'assistente.\n"
            "Può prendere altre foto, esportare e leggere un progetto modello solo da dove scegli tu, dal menu File.\n"
            + kb("Ogni sua modifica si annulla con Ctrl+Z."), parent=self)
        turn_on = box.addButton("Accendi", QMessageBox.ButtonRole.AcceptRole)
        cancel = box.addButton("Annulla", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        return box.clickedButton() is turn_on

    def _sync_assistant_menu(self):
        """Cartelle e modello si scelgono solo con l'assistente collegato: quando si scollega vengono dimenticate."""
        on = self._assistant_server is not None
        self.act_assistant.setChecked(on)
        self.act_assistant.setText("Collegamento acceso" if on else "Accendi il collegamento")
        self.btn_assistant.setVisible(on)
        for act in (self.act_assistant_photos, self.act_assistant_model, self.act_assistant_export):
            act.setEnabled(on)
        self._refresh_assistant_guide()

    def show_assistant_guide(self, *_):
        """File → Assistente AI → Come funziona…"""
        if self._assistant_guide is None:
            self._assistant_guide = AssistantGuide(self)
        self._refresh_assistant_guide()
        self._assistant_guide.show()
        self._assistant_guide.raise_()
        self._assistant_guide.activateWindow()

    def _refresh_assistant_guide(self):
        if self._assistant_guide is not None:
            self._assistant_guide.refresh()

    def _assistant_chosen(self) -> tuple:
        """Nomi di ciò che l'utente ha scelto per l'assistente: (cartelle di foto, dove esportare, modello)."""
        return tuple([os.path.basename(p) or p for p in paths if p] for paths in (
            self._assistant_folders, [self._assistant_export_folder], [self._assistant_model_path]))

    def _start_assistant(self) -> str:
        """Apre il canale; ritorna il motivo se non ci riesce (vuoto = aperto)."""
        # Su Windows due finestre possono aprire lo stesso canale, e le richieste andrebbero a una a caso
        probe = QLocalSocket()
        probe.connectToServer(ASSISTANT_CHANNEL)
        if probe.waitForConnected(300):
            probe.abort()
            return "L'assistente è già collegato a un'altra finestra di ScrolleR Studio. Scollegalo prima da lì."
        QLocalServer.removeServer(ASSISTANT_CHANNEL)  # Su Mac resta un file, se l'app si era chiusa male
        server = QLocalServer(self)
        server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        server.newConnection.connect(self._on_assistant_connection)
        if not server.listen(ASSISTANT_CHANNEL):
            return f"Non si riesce ad aprire il canale: {server.errorString()}"
        self._assistant_server = server
        self._assistant_serving: List[QLocalSocket] = []  # Collegamenti con una richiesta in corso
        self._forget_assistant_folders()
        self._assistant_seen = None
        self._assistant_last = None
        self._assistant_steps: List[dict] = []  # Passaggi della cronologia fatti dall'assistente
        self._assistant_library: Dict[str, str] = {}  # Id delle foto della libreria: {percorso: id}
        return ""

    def _stop_assistant(self):
        server, self._assistant_server = self._assistant_server, None
        self._forget_assistant_folders()
        if server is not None:
            for sock in server.findChildren(QLocalSocket):
                sock.abort()
            server.close()
            server.deleteLater()

    def _on_assistant_connection(self):
        server = self._assistant_server
        while server is not None and server.hasPendingConnections():
            sock = server.nextPendingConnection()
            sock.disconnected.connect(lambda s=sock: self._drop_assistant_socket(s))
            # Fuori dal segnale del socket: durante una richiesta lunga il client può andarsene
            sock.readyRead.connect(lambda s=sock: self._queue_assistant_data(s))
            if sock.bytesAvailable():
                self._queue_assistant_data(sock)

    def _queue_assistant_data(self, sock: QLocalSocket):
        QTimer.singleShot(0, lambda: None if sip.isdeleted(sock) else self._on_assistant_data(sock))

    def _drop_assistant_socket(self, sock: QLocalSocket):
        """Collegamento chiuso: si distrugge, ma non mentre si sta ancora servendo la sua richiesta."""
        if sock not in self._assistant_serving:
            sock.deleteLater()

    def _on_assistant_data(self, sock: QLocalSocket):
        if sock in self._assistant_serving:
            return  # La richiesta dopo si legge quando questa è finita
        self._assistant_serving.append(sock)
        try:
            self._serve_assistant(sock)
        finally:
            self._assistant_serving.remove(sock)
            if sock.state() == QLocalSocket.LocalSocketState.UnconnectedState:
                sock.deleteLater()

    def _serve_assistant(self, sock: QLocalSocket):
        while sock.canReadLine():
            line = bytes(sock.readLine())
            answer = json.dumps(self._assistant_answer(line)).encode("ascii") + b"\n"
            if sock.state() != QLocalSocket.LocalSocketState.ConnectedState:
                return  # Non ha aspettato la fine (un'esportazione lunga), o l'utente ha scollegato l'assistente
            sock.write(answer)
            sock.flush()
        if sock.bytesAvailable() > self.ASSISTANT_MAX_REQUEST:
            sock.abort()

    # ---------- Richieste ----------
    def _assistant_answer(self, line: bytes) -> dict:
        """Esegue una richiesta {"azione", "argomenti"}; ritorna {"dati", "immagini"} oppure {"errore"}."""
        # Le prime non aggiungono un passo di Annulla: leggono, o toccano file, libreria e progetto aperto
        reads = {"leggi": self._assistant_read, "anteprima": self._assistant_preview, "annulla": self._assistant_undo,
                 "cartella": self._assistant_list_folder, "aggiungi": self._assistant_add_photos,
                 "nuovo": self._assistant_new_project, "esporta": self._assistant_export,
                 "guarda": self._assistant_watch}
        edits = {"disponi": self._assistant_layout, "scrivi": self._assistant_write,
                 "sfondo": self._assistant_background, "pagine": self._assistant_manage_pages,
                 "ritocca": self._assistant_retouch, "forme": self._assistant_shapes,
                 "numeri": self._assistant_numbers, "note": self._assistant_notes, "taglia": self._assistant_trim,
                 "sottotitoli": self._assistant_captions, "applica": self._assistant_apply_model}
        try:
            request = json.loads(line)
            name = request["azione"]
            action = edits.get(name) or reads[name]
            args = request.get("argomenti") or {}
            if not isinstance(args, dict):
                raise TypeError
        except (ValueError, KeyError, TypeError):
            return {"errore": "Richiesta non valida"}
        self._assistant_last = time.localtime()
        self._refresh_assistant_guide()
        app = QApplication.instance()
        if (app.activeModalWidget() is not None or app.activePopupWidget() is not None or self._restoring
                or self._loading_project or self.scene.is_exporting or self._assistant_busy
                or app.mouseButtons() != Qt.MouseButton.NoButton):
            return {"errore": "ScrolleR Studio è occupato (una finestra aperta, un trascinamento o "
                              "un'esportazione): chiedi all'utente di finire, poi riprova"}
        if name != "leggi" and self._assistant_seen is not self._history:
            # Gli id ripartono da capo in ogni progetto: quelli di un altro indicherebbero elementi sbagliati
            return {"errore": "Il progetto aperto è cambiato o non è ancora stato letto: usa prima leggi_progetto"}
        self._flush_pending_commit()  # Le ultime modifiche dell'utente restano un passo a parte
        self._assistant_busy = True  # Caricare ed esportare lasciano passare gli eventi, quindi altre richieste
        try:
            answer = action(args)
            if name in edits:
                before = self._history[self._history_index]
                self._commit_history()
                if self._history[self._history_index] is not before:
                    self._assistant_steps = [s for s in self._assistant_steps if any(s is h for h in self._history)]
                    self._assistant_steps.append(self._history[self._history_index])
            return answer
        except AssistantError as e:
            self._assistant_rollback()
            return {"errore": str(e)}
        except Exception:
            log_handled(f"Richiesta dell'assistente: {name}")
            self._assistant_rollback()
            return {"errore": "Errore interno di ScrolleR Studio: il progetto è rimasto com'era"}
        finally:
            self._assistant_busy = False

    def _assistant_rollback(self):
        """Richiesta non riuscita: la tela torna com'era, anche se era già cambiata in parte."""
        self._commit_timer.stop()
        if self._snapshot() != self._history[self._history_index]:
            self._restore_snapshot(self._history[self._history_index])

    def _assistant_page(self, args: dict, key: str = "pagina") -> int:
        k = _number(args, key, 1, self.scene.num_frames, whole=True)
        if k is None:
            raise AssistantError(f"Manca «{key}»")
        return k - 1

    def _assistant_free_page(self, args: dict) -> int:
        """Come _assistant_page, ma solo se la pagina non è bloccata."""
        k = self._assistant_page(args)
        if self.scene.page_locked(k):
            raise AssistantError(f"La pagina {k + 1} è bloccata dall'utente")
        return k

    # ---------- Leggi ----------
    def _assistant_box(self, it, k: int, frame: Optional[tuple] = None) -> dict:
        """Riquadro di un elemento in percentuale della pagina k (`frame`: misure della pagina, se non è di questa tela)."""
        fw, fh = frame or (self.scene.frame_w, self.scene.frame_h)
        r = self._element_rect(it)
        return {"sinistra": round((r.x() - k * fw) * 100 / fw, 1), "alto": round(r.y() * 100 / fh, 1),
                "larghezza": round(r.width() * 100 / fw, 1), "altezza": round(r.height() * 100 / fh, 1)}

    def _assistant_photo(self, path: str) -> dict:
        info = {"file": os.path.basename(path)}
        if IMAGE_CACHE.has(path):
            pix = IMAGE_CACHE.preview(path)
            info["proporzioni"] = round(pix.width() / max(1, pix.height()), 2)
        else:
            info["mancante"] = True
        date = shot_date(path)
        if date:
            info["scattata"] = date
        return info

    def _assistant_library_id(self, path: str) -> str:
        return self._assistant_library.setdefault(path, f"lib{len(self._assistant_library) + 1}")

    def _assistant_visible(self, p: PhotoItem) -> Optional[dict]:
        """Parte della foto originale che si vede nel suo riquadro, in percentuale (None = file mancante)."""
        pm = p.pixmap
        if pm.width() <= 0 or pm.height() <= 0:
            return None
        src = p._crop_rect(pm.width(), pm.height())
        _, dx, dy, draw_w, draw_h = p._cover_geometry(src.width(), src.height())
        need_w, need_h = p._rotated_cell_extent()
        x0, y0, x1, y1 = p.crop

        def part(offset: float, need: float, draw: float, low: float, high: float) -> tuple:
            a, b = (-need / 2.0 - offset) / draw, (need / 2.0 - offset) / draw
            return tuple(round((low + max(0.0, min(1.0, v)) * (high - low)) * 100, 1) for v in (a, b))

        left, right = part(dx, need_w, draw_w, x0, x1)
        top, bottom = part(dy, need_h, draw_h, y0, y1)
        return {"sinistra": left, "alto": top, "destra": right, "basso": bottom}

    def _assistant_page_background(self, k: int) -> dict:
        return self._assistant_background_info(self.scene.page_background(k))

    def _assistant_background_info(self, bg: dict) -> dict:
        kind = next((name for name, mode in self.ASSISTANT_BACKGROUNDS.items() if mode == bg["mode"]), "colore")
        info = {"tipo": kind, "scuro": kind == "foto" or not is_light(QColor(bg["color"]))}
        if kind == "foto":
            info.update(file=os.path.basename(bg["blur_path"] or ""), sfocatura=bg["blur_amount"], scurisci=bg["dim"])
        else:
            info["colore"] = QColor(bg["color"]).name()
        if kind == "sfumatura":
            info["colore2"] = QColor(bg["color2"]).name()
            info["direzione"] = next((name for name, d in self.ASSISTANT_DIRECTIONS.items() if d == bg["direction"]),
                                     "verticale")
        return info

    def _assistant_text(self, t: TextItem, k: int, frame: Optional[tuple] = None) -> dict:
        box = self._assistant_box(t, k, frame)
        info = {"id": f"t{t.uid}", "testo": t.text, "riquadro": box,
                "dimensione": round(t.font_size * 100 / (frame or (self.scene.frame_w,))[0], 1),
                "colore": t.color.name(), "allineamento": t.align, "etichetta": t.box}
        if (box["sinistra"] < 0 or box["alto"] < 0 or box["sinistra"] + box["larghezza"] > 100
                or box["alto"] + box["altezza"] > 100):
            info["avviso"] = "Il testo esce dalla pagina: vai a capo, riducilo o spostalo"
        extras = {
            "carattere": t.font_family if t.font_family != font_family("display") else None,
            "contorno": t.outline, "colore_contorno": t.outline_color.name() if t.outline else None,
            "colore_etichetta": t.box_color.name() if t.box else None,
            "interlinea": t.line_height if t.line_height != 100 else None, "spaziatura_lettere": t.letter_spacing,
            "rotazione": round(t.rotation(), 1), "opacita": t.text_opacity if t.text_opacity != 100 else None,
            "bloccato": t.locked,
        }
        return {**info, **{key: value for key, value in extras.items() if value}}  # Solo ciò che non è normale

    def _assistant_photo_style(self, p: PhotoItem) -> dict:
        """Ritocchi e bordi di una foto: solo ciò che ha di diverso da una foto appena aggiunta."""
        adjust = dict(NEUTRAL_ADJUST, **p.adjust)
        info = {}
        if adjust != NEUTRAL_ADJUST:
            preset = next((key for key, _, _ in PRESETS if preset_adjust(key) == adjust), None)
            if preset:
                info["filtro"] = preset
            else:
                info["regolazioni"] = {name: adjust[key] for name, key in self.ASSISTANT_ADJUST.items() if adjust[key]}
        extras = {"angoli": p.border_radius, "bordo": p.border_width,
                  "colore_bordo": p.border_color.name() if p.border_width else None,
                  "opacita": p.photo_opacity if p.photo_opacity != 100 else None, "ombra": p.shadow}
        return {**info, **{key: value for key, value in extras.items() if value}}

    def _assistant_shape(self, sh: ShapeItem, k: int, frame: Optional[tuple] = None) -> dict:
        fw, fh = frame or (self.scene.frame_w, self.scene.frame_h)
        info = {"id": f"s{sh.uid}", "riquadro": self._assistant_box(sh, k, frame),
                "tipo": next((name for name, kind in self.ASSISTANT_SHAPES.items() if kind == sh.kind), sh.kind)}
        if sh.is_line:
            ends = [sh.mapToScene(QPointF(x, sh.h / 2.0)) for x in (0.0, sh.w)]
            for i, end in enumerate(ends, 1):
                info[f"x{i}"] = round((end.x() / fw - k) * 100, 1)
                info[f"y{i}"] = round(end.y() / fh * 100, 1)
        elif sh.fill_color.alpha():
            info["riempimento"] = sh.fill_color.name()
        if sh.is_line or sh.stroke_width:
            info.update(tratto=sh.stroke_color.name(), spessore=round(sh.line_width(), 1))
        extras = {"angoli": sh.corner_radius if sh.kind == "rect" else None,
                  "rotazione": None if sh.is_line else round(sh.rotation(), 1),
                  "opacita": sh.shape_opacity if sh.shape_opacity != 100 else None, "bloccata": sh.locked}
        return {**info, **{key: value for key, value in extras.items() if value}}

    def _assistant_pages(self, wanted=None) -> List[dict]:
        photos, texts, shapes = self.get_canvas_photos(), self.get_canvas_texts(), self.get_canvas_shapes()
        cross = self._canvas_mode()
        out = []
        for k in range(self.scene.num_frames) if wanted is None else sorted(wanted):
            s = self._page_settings(k)
            page = {"pagina": k + 1, "disposizione": cross or s["mode"], "stile": s["style"],
                    "spaziatura": s["gap"], "margine": s["margin"], "sfondo": self._assistant_page_background(k),
                    "foto": [], "testi": [self._assistant_text(t, k) for t in texts if self._page_of(t) == k]}
            for p in photos:
                if self._photo_page(p) == k:
                    info = {"id": f"f{p.uid}", **self._assistant_photo(p.image_path),
                            "riquadro": self._assistant_box(p, k), **self._assistant_photo_style(p)}
                    visible = self._assistant_visible(p)
                    if visible:
                        info["parte_visibile"] = visible
                    if isinstance(p, VideoItem):
                        info.update(self._assistant_video_info(p))
                    if p.free:
                        info["libera"] = True  # Fuori dalla disposizione, messa a mano
                    if p.locked:
                        info["bloccata"] = True
                    page["foto"].append(info)
            drawn = [self._assistant_shape(sh, k) for sh in shapes if self._page_of(sh) == k]
            if drawn:
                page["forme"] = drawn
            if self.scene.page_locked(k):
                page["bloccata"] = True
            if self.scene.joined(k):
                page["unita_alla_successiva"] = True
            if self.scene.page_note(k):
                page["nota"] = self.scene.page_note(k)
            out.append(page)
        return out

    def _assistant_pages_answer(self, wanted=None) -> dict:
        """Le pagine che stanno nel limite di una risposta; delle altre dice i numeri, per chiederle a parte."""
        pages = self._assistant_pages(wanted)
        out, room = [], self.ASSISTANT_MAX_TEXT
        for page in pages:
            size = len(json.dumps(page, ensure_ascii=False, separators=(",", ":")))
            if size > self.ASSISTANT_MAX_TEXT:
                # Una pagina sola con centinaia di foto: di ognuna resta l'essenziale
                keep = ("id", "file", "scattata", "proporzioni", "mancante", "video", "libera", "bloccata")
                page["foto"] = [{key: p[key] for key in keep if key in p} for p in page["foto"]]
                page["avviso"] = "Troppe foto per dare misure e stile di ognuna: dividile in più pagine"
                size = len(json.dumps(page, ensure_ascii=False, separators=(",", ":")))
            if out and size > room:
                break
            out.append(page)
            room -= size
        left = [page["pagina"] for page in pages[len(out):]]
        return {"pagine": out, **({"altre_pagine": left, "avviso": "Risposta troppo lunga: per le «altre_pagine» usa "
                                   "leggi_progetto con «pagine»"} if left else {})}

    def _assistant_library_answer(self, start: int, room: int) -> dict:
        """Foto della libreria non ancora usate, dalla numero `start`, finché stanno in `room` caratteri."""
        on_canvas = {p.image_path for p in self.get_canvas_photos()}
        paths = [path for path in self.loaded_library if path not in on_canvas]  # Le altre sono nelle pagine
        out = []
        for path in paths[start - 1:]:
            info = {"id": self._assistant_library_id(path), **self._assistant_photo(path)}
            room -= len(json.dumps(info, ensure_ascii=False, separators=(",", ":"))) + 1
            if out and room < 0:
                break
            out.append(info)
        end = start + len(out)
        return {"libreria": out, **({"libreria_continua_da": end} if end <= len(paths) else {})}

    def _assistant_read(self, args: dict) -> dict:
        if _flag(args, "modello"):
            _alone(args, "modello")
            return self._assistant_read_model()
        wanted = args.get("pagine")
        if wanted is not None:
            if not isinstance(wanted, list) or not wanted:
                raise AssistantError("«pagine» deve essere un elenco di numeri")
            wanted = {self._assistant_page({"pagina": n}) for n in wanted}
            if self._assistant_seen is self._history:
                return {"dati": self._assistant_pages_answer(wanted)}  # Il resto lo sa già
        start = _number(args, "libreria_da", 1, 1_000_000, whole=True)
        if start is not None and self._assistant_seen is self._history:
            return {"dati": self._assistant_library_answer(start, self.ASSISTANT_MAX_TEXT)}
        self._assistant_seen = self._history
        for path in self.loaded_library:
            self._assistant_library_id(path)  # Id nell'ordine della libreria
        pages = self._assistant_pages_answer(wanted)
        used = len(json.dumps(pages, ensure_ascii=False, separators=(",", ":")))
        installed = set(QFontDatabase.families())
        styles = {mode: [key for key, _, _ in items] for mode, items in self._assistant_styles().items()}
        return {"dati": {
            "progetto": os.path.basename(self.project_path) if self.project_path else "Senza nome",
            "tipo": "reel" if self.project_type == "reel" else "carosello",
            "formato": f"{self.scene.frame_w}×{self.scene.frame_h}",
            "pagine_massime": self.spin_frames.maximum(),
            **({"tutta_la_tela": next(name for name, mode in self.ASSISTANT_CANVAS_MODES.items()
                                      if mode == self._canvas_mode())} if self._canvas_mode() else {}),
            "numeri_e_scorri": self._assistant_overlay(),
            **pages,
            **self._assistant_library_answer(1, max(10_000, self.ASSISTANT_MAX_TEXT - used)),
            "cartelle_di_foto": [os.path.basename(f) or f for f in self._assistant_folders],
            "modello": os.path.splitext(os.path.basename(self._assistant_model_path))[0] or None,
            "cartella_di_esportazione": os.path.basename(self._assistant_export_folder) or None,
            "disposizioni": [{"chiave": mode, "nome": name, "descrizione": tip.replace("\n", " "),
                              **({"stili": styles[mode]} if mode in styles else {})}
                             for mode, name, tip in self.LAYOUTS if mode not in self.CROSS_PAGE_MODES],
            "caratteri": [name for name in self.ASSISTANT_FONTS if name in installed],
        }}

    def _assistant_styles(self) -> dict:
        return {"mosaic": self.MOSAIC_STYLES, "film": self.FILM_STYLES, "tree": self.TREE_STYLES}

    # ---------- Anteprima ----------
    def _assistant_jpeg(self, pix: QPixmap, title: str, count: int) -> dict:
        """Immagine per l'assistente, una di `count`: la qualità scende finché la risposta sta nel limite."""
        for quality in (82, 60, 35):
            buf = QBuffer()
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            if not pix.save(buf, "JPG", quality):
                raise AssistantError(f"Non si riesce a preparare l'immagine: {title}")
            jpeg = base64.b64encode(bytes(buf.data())).decode("ascii")
            if len(jpeg) <= self.ASSISTANT_MAX_IMAGES / count:
                break
        return {"titolo": title, "jpeg": jpeg}

    def _assistant_preview(self, args: dict) -> dict:
        ids = _strings(args, "foto")
        if ids:
            if len(ids) > self.ASSISTANT_MAX_PHOTOS:
                raise AssistantError(f"Al massimo {self.ASSISTANT_MAX_PHOTOS} foto per volta")
            images = []
            in_folder = self._assistant_folder_images([photo_id for photo_id in ids if photo_id.startswith("c")])
            for photo_id in ids:
                if photo_id in in_folder:
                    path, pix = self._assistant_folder_ids[photo_id], QPixmap.fromImage(in_folder[photo_id])
                else:
                    found = self._assistant_find_photo(photo_id)
                    path = found.image_path if isinstance(found, PhotoItem) else found
                    pix = IMAGE_CACHE.preview(path)
                pix = pix.scaled(
                    420, 420, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                images.append(self._assistant_jpeg(pix, f"{photo_id} · {os.path.basename(path)}", len(ids)))
            return {"immagini": images}
        wanted = args.get("pagine") or list(range(1, min(self.scene.num_frames, self.ASSISTANT_MAX_PAGES) + 1))
        if not isinstance(wanted, list) or len(wanted) > self.ASSISTANT_MAX_PAGES:
            raise AssistantError(f"«pagine» deve essere un elenco di al massimo {self.ASSISTANT_MAX_PAGES} numeri")
        pages = [self._assistant_page({"pagina": n}) for n in wanted]
        pixmaps = self._render_page_previews(1000 if len(pages) == 1 else 720, pages)
        return {"immagini": [self._assistant_jpeg(pix, f"Pagina {k + 1} di {self.scene.num_frames}", len(pages))
                             for k, pix in zip(pages, pixmaps)]}

    # ---------- Disponi ----------
    def _assistant_find_photo(self, photo_id: str):
        """La foto sulla tela (f…) oppure il percorso di quella della libreria (lib…), purché si possa leggere."""
        found = next((p for p in self.get_canvas_photos() if f"f{p.uid}" == photo_id), None)
        if found is None:
            found = next((path for path in self.loaded_library
                          if self._assistant_library.get(path) == photo_id), None)
        if found is None:
            raise AssistantError(f"La foto «{photo_id}» non c'è: rileggi il progetto per gli id aggiornati")
        if not IMAGE_CACHE.has(found.image_path if isinstance(found, PhotoItem) else found):
            raise AssistantError(f"Il file della foto «{photo_id}» non si trova")
        return found

    def _assistant_layout_photo(self, photo_id: str):
        """Come _assistant_find_photo, ma solo se la disposizione può toccarla."""
        found = self._assistant_find_photo(photo_id)
        if isinstance(found, PhotoItem) and (found.locked or found.page_locked):
            raise AssistantError(f"La foto «{photo_id}» è bloccata dall'utente")
        if isinstance(found, PhotoItem) and found.free:
            raise AssistantError(f"La foto «{photo_id}» è libera (messa a mano dall'utente): non si dispone")
        return found

    def _assistant_layout(self, args: dict) -> dict:
        """Foto e disposizione delle pagine. Prima si controlla tutto, poi si cambia la tela."""
        sc = self.scene
        if self._canvas_mode():
            raise AssistantError(self.ASSISTANT_WHOLE_CANVAS)
        entries = _dicts(args, "pagine")
        frames = _number(args, "numero_pagine", sc.num_frames, self.spin_frames.maximum(), sc.num_frames, whole=True)
        remove = [self._assistant_layout_photo(photo_id) for photo_id in _strings(args, "togli_foto")]
        for p in remove:
            if not isinstance(p, PhotoItem) or p.image_path not in self.loaded_library:
                raise AssistantError("Si tolgono solo le foto della tela (f…) che restano anche nella libreria")
        if not entries and not remove and frames == sc.num_frames:
            raise AssistantError("Niente da cambiare: indica «pagine», «togli_foto» o un «numero_pagine» più alto")
        modes = [mode for mode, _, _ in self.LAYOUTS if mode not in self.CROSS_PAGE_MODES]
        photos: Dict[int, list] = {}   # Foto indicate per ogni pagina, nell'ordine
        changes: Dict[int, dict] = {}  # Impostazioni da cambiare per ogni pagina
        used = set(args.get("togli_foto") or [])
        for entry in entries:
            k = _number(entry, "pagina", 1, frames, whole=True)
            if k is None:
                raise AssistantError("Manca «pagina»")
            k -= 1
            if k in changes:
                raise AssistantError(f"La pagina {k + 1} è indicata due volte")
            if sc.page_locked(k):
                raise AssistantError(f"La pagina {k + 1} è bloccata dall'utente")
            mode = _choice(entry, "disposizione", modes)
            style = entry.get("stile")
            if style is not None:
                styles = self._assistant_styles().get(mode or self._page_settings(k)["mode"])
                if not styles:
                    raise AssistantError(f"La disposizione della pagina {k + 1} non ha stili")
                _choice(entry, "stile", [key for key, _, _ in styles])
            wanted = {"mode": mode, "seed": random.randrange(1 << 30) if mode else None, "style": style,
                      "gap": _number(entry, "spaziatura", 0, 80, whole=True),
                      "margin": _number(entry, "margine", 0, 120, whole=True)}
            changes[k] = {key: value for key, value in wanted.items() if value is not None}
            photos[k] = []
            for photo_id in _strings(entry, "foto"):
                if photo_id in used:
                    raise AssistantError(f"La foto «{photo_id}» è indicata due volte")
                used.add(photo_id)
                photos[k].append(self._assistant_layout_photo(photo_id))

        # Le foto già nella pagina e non indicate restano, dopo quelle indicate
        by_page = self._layout_page_map()
        moving = remove + [p for found in photos.values() for p in found if isinstance(p, PhotoItem)]
        for k, found in photos.items():
            stay = [p for p in by_page.get(k, []) if p not in moving]
            if (found or "mode" in changes[k]) and (changes[k].get("mode") or self._page_settings(k)["mode"]) == "cover" \
                    and len(found) + len(stay) > 1:
                extra = f" (ci sono già {', '.join(f'f{p.uid}' for p in stay)}: spostale)" if stay else ""
                raise AssistantError(f"La copertina (pagina {k + 1}) tiene una foto sola{extra}")
            if found:
                photos[k] = found + stay
        touched = set(photos) | {self._photo_page(p) for p in moving}

        for p in remove:
            sc.removeItem(p)
        if frames != sc.num_frames:
            self._seam_added_frames = None
            self._trim_page_lists_to_frames()
            touched |= set(range(sc.num_frames, frames))
            self._set_frames_silently(frames)
        self._place_in_pages({k: [p if isinstance(p, PhotoItem) else self._spawn_photo_item(p) for p in found]
                              for k, found in photos.items() if found})
        self.apply_auto_layout(pages=touched)
        for k, wanted in changes.items():
            if wanted:
                self._set_page_settings(k, **wanted)
        return self._assistant_done(touched, "ha disposto le foto:")

    # ---------- Scrivi ----------
    def _assistant_write(self, args: dict) -> dict:
        """Testi nuovi (con «pagina») o già sulla tela (con «id»), e testi da togliere."""
        entries, remove = _dicts(args, "testi"), _strings(args, "togli_testi")
        if not entries and not remove:
            raise AssistantError("Niente da cambiare: indica «testi» o «togli_testi»")
        touched = set()
        for text_id in remove:
            t = self._assistant_find_text(text_id)
            touched.add(self._page_of(t))
            self.scene.removeItem(t)
        for entry in entries:
            new = entry.get("id") is None
            if not new:
                t = self._assistant_find_text(entry["id"])
                k = self._page_of(t)
                if entry.get("pagina") is not None:
                    target = self._assistant_free_page(entry)
                    t.moveBy((target - k) * self.scene.frame_w, 0.0)  # Stesso posto, in un'altra pagina
                    touched.add(k)
                    k = target
            else:
                k = self._assistant_free_page(entry)
                if entry.get("testo") is None:
                    raise AssistantError("Manca «testo»")
                t = self._spawn_page_text(k)
                t.setPos(self._page_center(k) - t.text_rect().center())
            self._assistant_style_text(t, k, entry, new)
            touched.add(k)
        self._sync_inspector_from_item(self._get_primary_selected())
        return self._assistant_done({k for k in touched if 0 <= k < self.scene.num_frames}, "ha cambiato i testi:")

    def _assistant_find_text(self, text_id) -> TextItem:
        t = next((t for t in self.get_canvas_texts() if f"t{t.uid}" == text_id), None)
        if t is None:
            raise AssistantError(f"Il testo «{text_id}» non c'è: rileggi il progetto")
        if t.locked or t.page_locked:
            raise AssistantError(f"Il testo «{text_id}» è bloccato dall'utente")
        return t

    def _page_center(self, k: int) -> QPointF:
        return QRectF(k * self.scene.frame_w, 0, self.scene.frame_w, self.scene.frame_h).center()

    def _assistant_style_text(self, t: TextItem, k: int, entry: dict, new: bool):
        fw, fh = self.scene.frame_w, self.scene.frame_h
        had_box = t.box
        text = entry.get("testo")
        if text is not None:
            t.text = _clean_text(text, "testo", 2000)
        t.color = _color(entry, "colore") or t.color
        t.align = _choice(entry, "allineamento", ("left", "center", "right")) or t.align
        size = _number(entry, "dimensione", 1, 50)
        if size is not None:
            t.font_size = float(round(fw * size / 100.0))
        for key, attr in (("grassetto", "bold"), ("corsivo", "italic"), ("etichetta", "box")):
            value = _flag(entry, key)
            if value is not None:
                setattr(t, attr, value)
        font = entry.get("carattere")
        if font is not None:
            t.font_family = self._assistant_font(font)
        for key, attr, low, high in (("contorno", "outline", 0, 40), ("interlinea", "line_height", 60, 250),
                                     ("spaziatura_lettere", "letter_spacing", -10, 60)):
            value = _number(entry, key, low, high, whole=True)
            if value is not None:
                setattr(t, attr, type(getattr(t, attr))(value))
        outline_color, box_color = _color(entry, "colore_contorno"), _color(entry, "colore_etichetta")
        if outline_color is not None:
            t.outline_color = outline_color
            if t.outline <= 0 and entry.get("contorno") is None:
                t.outline = max(2.0, round(t.font_size * 0.05))  # Come nell'app: scelto il colore, si vede subito
        if box_color is not None:
            t.box = entry.get("etichetta") is not False
            if new and entry.get("colore") is None:
                t.color = QColor("#1A1A1A" if is_light(box_color) else "#FFFFFF")
        rotation, opacity = _number(entry, "rotazione", -180, 180), _number(entry, "opacita", 5, 100, whole=True)
        if rotation is not None:
            t.setRotation(rotation)
        if opacity is not None:
            t.set_text_opacity(opacity)
        light = t.color.lightness() > 127
        if new:
            t.shadow = light  # Come i testi dell'app: ombra solo sotto le lettere chiare
        if new or (t.box and not had_box):
            t.box_color = QColor(0, 0, 0, 150) if light else QColor(255, 255, 255, 215)  # In contrasto col testo
        if box_color is not None:
            t.box_color = box_color
        shadow = _flag(entry, "ombra")
        if shadow is not None:
            t.shadow = shadow
        t.relayout()
        # x segue l'allineamento (bordo sinistro, centro o bordo destro del testo), y è il centro
        x, y = _number(entry, "x", 0, 100), _number(entry, "y", 0, 100)
        r = t.mapRectToScene(t.text_rect())
        anchor = {"left": r.left(), "right": r.right()}.get(t.align, r.center().x())
        t.moveBy(0.0 if x is None else (k + x / 100.0) * fw - anchor,
                 0.0 if y is None else y / 100.0 * fh - r.center().y())

    @staticmethod
    def _assistant_font(name) -> str:
        """Il nome giusto di un carattere installato (maiuscole e minuscole non contano)."""
        found = next((f for f in QFontDatabase.families() if isinstance(name, str) and f.lower() == name.lower()), None)
        if found is None:
            raise AssistantError(f"Il carattere {name!r} non è installato: scegline uno da «caratteri» di leggi_progetto")
        return found

    # ---------- Sfondo ----------
    def _assistant_background(self, args: dict) -> dict:
        """Sfondo delle pagine indicate; senza «pagine», quello comune a tutto il progetto."""
        sc = self.scene
        kind = _choice(args, "tipo", tuple(self.ASSISTANT_BACKGROUNDS))
        if kind is None:
            raise AssistantError("Manca «tipo»")
        color, color2 = _color(args, "colore"), _color(args, "colore2")
        photo_id = args.get("foto")
        needed = {"colore": color, "sfumatura": color and color2, "foto": photo_id}[kind]
        if needed is None:
            raise AssistantError({"colore": "Manca «colore»", "foto": "Manca «foto»",
                                  "sfumatura": "Una sfumatura vuole «colore» e «colore2»"}[kind])
        changes = {"mode": self.ASSISTANT_BACKGROUNDS[kind]}
        if color is not None:
            changes["color"] = color.name(QColor.NameFormat.HexArgb)
        if color2 is not None:
            changes["color2"] = color2.name(QColor.NameFormat.HexArgb)
        direction = _choice(args, "direzione", tuple(self.ASSISTANT_DIRECTIONS))
        if direction is not None:
            changes["direction"] = self.ASSISTANT_DIRECTIONS[direction]
        if kind == "foto":
            found = self._assistant_find_photo(photo_id)
            changes["blur_path"] = found.image_path if isinstance(found, PhotoItem) else found
        for key, name, high in (("sfocatura", "blur_amount", 100), ("scurisci", "dim", 80)):
            value = _number(args, key, 0, high, whole=True)
            if value is not None:
                changes[name] = value

        wanted = args.get("pagine")
        if wanted is not None and (not isinstance(wanted, list) or not wanted):
            raise AssistantError("«pagine» deve essere un elenco di numeri (senza, lo sfondo vale per tutte)")
        everywhere = wanted is None or sc.num_frames == 1  # Con una pagina sola lo sfondo è quello comune
        if wanted is None:
            pages = [k for k in range(sc.num_frames) if not sc.page_locked(k)]
            if not pages:
                raise AssistantError("Tutte le pagine sono bloccate dall'utente")
        else:
            pages = sorted({self._assistant_free_page({"pagina": n}) for n in wanted})
        sc.page_bgs.extend([None] * (sc.num_frames - len(sc.page_bgs)))
        for k in pages[:1] if everywhere else pages:
            bg = {**sc.page_background(k), **changes}
            sc.page_bgs[k] = None if bg == sc.common_background() else bg
        if everywhere:
            sc.active_page = pages[0]
            self._apply_background_to_all()  # Da questa pagina a tutte, tranne quelle bloccate
        self._trim_page_lists()
        self._refresh_bg_swatches()
        return self._assistant_done(set(pages), "ha cambiato lo sfondo:")

    # ---------- Pagine ----------
    def _assistant_manage_pages(self, args: dict) -> dict:
        """Ordine, unioni o formato delle pagine: una cosa per volta, perché dopo i numeri possono cambiare."""
        for keys, action in ((("ordine", "elimina"), self._assistant_arrange),
                             (("unisci", "separa"), self._assistant_join),
                             (("tutta_la_tela",), self._assistant_whole_canvas),
                             (("formato",), self._assistant_format)):
            if any(args.get(key) for key in keys):
                _alone(args, *keys)
                return action(args)
        raise AssistantError("Indica «ordine», «unisci», «separa», «tutta_la_tela» oppure «formato»")

    def _assistant_arrange(self, args: dict) -> dict:
        """
        Le pagine nell'ordine voluto: «ordine» elenca i numeri di adesso (ripetuto = duplicata, 0 = pagina
        nuova). Una pagina si elimina solo se è scritta anche in «elimina», mai per dimenticanza.
        """
        sc = self.scene
        if self._canvas_mode():
            raise AssistantError(self.ASSISTANT_WHOLE_CANVAS)
        n, high = sc.num_frames, self.spin_frames.maximum()
        lists = {}
        for key, low in (("ordine", 0), ("elimina", 1)):
            values = args.get(key) or []
            if not isinstance(values, list):
                raise AssistantError(f"«{key}» deve essere un elenco di numeri")
            lists[key] = [_number({key: v}, key, low, n, whole=True) for v in values]
            if None in lists[key]:
                raise AssistantError(f"«{key}» deve essere un elenco di numeri")
        order, delete = lists["ordine"], set(lists["elimina"])
        if not order:
            raise AssistantError("Manca «ordine»")
        kept = {v for v in order if v}
        if kept & delete:
            raise AssistantError(f"La pagina {min(kept & delete)} è sia in «ordine» sia in «elimina»")
        forgotten = set(range(1, n + 1)) - kept - delete
        if forgotten:
            raise AssistantError("Pagine non indicate: " + ", ".join(map(str, sorted(forgotten)))
                                 + ". Mettile in «ordine», oppure in «elimina» se vanno tolte")
        if not kept:
            raise AssistantError("Deve restare almeno una delle pagine di adesso")
        if len(order) > high:
            raise AssistantError(f"Le pagine possono essere al massimo {high}")
        for v in sorted(delete):
            self._assistant_free_page({"pagina": v})
        if order == list(range(1, n + 1)):
            raise AssistantError("Le pagine sono già in quest'ordine")

        joins = {(v, v + 1) for v in range(1, n) if sc.joined(v - 1)}  # Pagine unite adesso
        now = list(range(1, n + 1))  # Numero di partenza di ogni pagina (0 = nuova), passo dopo passo
        for v in sorted(delete, reverse=True):
            self._delete_page(v - 1)
            now.remove(v)
        for v in sorted(kept):
            for _ in range(order.count(v) - 1):
                self._commit_timer.stop()  # Duplicare chiude il passo di Annulla in corso: qui è uno solo
                self._duplicate_page(now.index(v))
                now.insert(now.index(v), v)
                if sc.num_frames != len(now):
                    raise AssistantError(f"La pagina {v} non si può duplicare: è unita a un'altra e bloccata")
        for _ in range(order.count(0)):
            self._insert_page_at(len(now))
            now.append(0)
        places, left = [], list(enumerate(now))
        for v in order:
            pair = next(p for p in left if p[1] == v)
            left.remove(pair)
            places.append(pair[0])
        if places != list(range(len(now))) and not self._reorder_pages(places):
            raise AssistantError("Quest'ordine separa due pagine unite e bloccate dall'utente: tienile vicine")
        # Le pagine rimaste senza la loro unione si ridispongono: le foto non sconfinano più in quella accanto
        still = {(order[k], order[k + 1]) for k in range(sc.num_frames - 1) if sc.joined(k)}
        split = {v for pair in joins - still for v in pair}
        self.apply_auto_layout(pages=[k for k, v in enumerate(order) if v in split])
        return self._assistant_done(set(range(sc.num_frames)), "ha cambiato le pagine", numbers=False)

    # ---------- Inquadra ----------
    def _assistant_frame(self, args: dict) -> dict:
        """Zoom e punto della foto da portare al centro del riquadro (per quanto la foto lo permette)."""
        entries = _dicts(args, "inquadra")
        if not entries:
            raise AssistantError("«inquadra» è vuoto")
        touched = set()
        for entry in entries:
            p = self._assistant_find_photo(entry.get("id"))
            if not isinstance(p, PhotoItem):
                raise AssistantError(f"La foto «{entry['id']}» non è sulla tela: prima mettila in una pagina")
            if p.locked or p.page_locked:
                raise AssistantError(f"La foto «{entry['id']}» è bloccata dall'utente")
            zoom = _number(entry, "zoom", 100, 400)
            center = [_number(entry, key, 0, 100) for key in ("centro_x", "centro_y")]
            if zoom is None and center == [None, None]:
                raise AssistantError(f"Per la foto «{entry['id']}» indica «zoom», «centro_x» o «centro_y»")
            if zoom is not None:
                p.inner_zoom = zoom / 100.0
            src = p._crop_rect(p.pixmap.width(), p.pixmap.height())
            _, _, _, draw_w, draw_h = p._cover_geometry(src.width(), src.height())
            x0, y0, x1, y1 = p.crop
            for value, attr, room, draw, low, high in zip(center, ("pan_x", "pan_y"), p._pan_margins(),
                                                          (draw_w, draw_h), (x0, y0), (x1, y1)):
                if value is not None and room > 0:
                    at = (value / 100.0 - low) / (high - low)  # Nella parte ritagliata della foto
                    setattr(p, attr, max(-1.0, min(1.0, draw * (0.5 - at) / room)))
            p.update()
            touched.add(self._photo_page(p))
        self._sync_inspector_from_item(self._get_primary_selected())
        return self._assistant_done(touched, "ha inquadrato le foto:")

    # ---------- Ritocca ----------
    def _assistant_retouch(self, args: dict) -> dict:
        """Filtro, regolazioni, bordi e ombra: delle foto indicate, di quelle delle pagine indicate o di tutte."""
        if args.get("inquadra"):
            _alone(args, "inquadra")
            return self._assistant_frame(args)
        if args.get("foto") is not None:
            photos = []
            for photo_id in _strings(args, "foto"):
                p = self._assistant_find_photo(photo_id)
                if not isinstance(p, PhotoItem):
                    raise AssistantError(f"La foto «{photo_id}» non è sulla tela: prima mettila in una pagina")
                if p.locked or p.page_locked:
                    raise AssistantError(f"La foto «{photo_id}» è bloccata dall'utente")
                photos.append(p)
        else:
            photos = [p for p in self.get_canvas_photos() if not p.locked and not p.page_locked]
            wanted = args.get("pagine")
            if wanted is not None:
                if not isinstance(wanted, list):
                    raise AssistantError("«pagine» deve essere un elenco di numeri")
                pages = {self._assistant_free_page({"pagina": n}) for n in wanted}
                photos = [p for p in photos if self._photo_page(p) in pages]
        if not photos:
            raise AssistantError("Nessuna foto da ritoccare: quelle indicate non ci sono o sono bloccate dall'utente")

        preset = _choice(args, "filtro", [key for key, _, _ in PRESETS])
        given = args.get("regolazioni") or {}
        if not isinstance(given, dict):
            raise AssistantError("«regolazioni» deve essere un oggetto")
        adjust = {}
        for name in given:
            _choice({"regolazioni": name}, "regolazioni", self.ASSISTANT_ADJUST)
            key = self.ASSISTANT_ADJUST[name]
            value = _flag(given, name) if key in ("bw", "auto") else \
                _number(given, name, 0 if key in self.ASSISTANT_FROM_ZERO else -100, 100, whole=True)
            if value is not None:
                adjust[key] = value
        radius, border = _number(args, "angoli", 0, 200, whole=True), _number(args, "bordo", 0, 40, whole=True)
        border_color = _color(args, "colore_bordo")
        opacity, shadow = _number(args, "opacita", 5, 100, whole=True), _number(args, "ombra", 0, 100, whole=True)
        if preset is None and not adjust and (radius, border, border_color, opacity, shadow) == (None,) * 5:
            raise AssistantError("Niente da cambiare: indica un filtro, delle regolazioni o uno stile")
        for p in photos:
            if preset is not None:
                p.adjust = preset_adjust(preset)  # Un filtro prende il posto delle regolazioni di prima
            p.adjust = {**p.adjust, **adjust}
            if radius is not None:
                p.border_radius = float(radius)
            p.prepareGeometryChange()  # Di una foto scontornata il bordo sta fuori dalla sagoma
            if border_color is not None:
                p.border_color = QColor(border_color)
                if p.border_width <= 0:
                    p.border_width, p.auto_border = self._visible_stroke_width(), False  # Come nell'app: si vede subito
            if border is not None:
                p.border_width, p.auto_border = float(border), False
            if opacity is not None:
                p.set_photo_opacity(opacity)
            if shadow is not None:
                p.set_shadow(shadow)
            p.update()
        self._sync_inspector_from_item(self._get_primary_selected())
        return self._assistant_done({self._photo_page(p) for p in photos}, "ha ritoccato le foto:")

    # ---------- Forme ----------
    def _assistant_shapes(self, args: dict) -> dict:
        """Forme nuove (con «pagina» e «tipo») o già sulla tela (con «id»), e forme da togliere."""
        entries, remove = _dicts(args, "forme"), _strings(args, "togli_forme")
        if not entries and not remove:
            raise AssistantError("Niente da cambiare: indica «forme» o «togli_forme»")
        touched = set()
        for shape_id in remove:
            sh = self._assistant_find_shape(shape_id)
            touched.add(self._page_of(sh))
            self.scene.removeItem(sh)
        for entry in entries:
            kind = _choice(entry, "tipo", self.ASSISTANT_SHAPES)
            new = entry.get("id") is None
            if new:
                k = self._assistant_free_page(entry)
                if kind is None:
                    raise AssistantError("Manca «tipo»")
                sh = self._spawn_shape_item(self.ASSISTANT_SHAPES[kind])
                sh.fill_color = QColor(0, 0, 0, 0)
                side = min(self.scene.frame_w, self.scene.frame_h) * 0.3
                sh.set_size(side, side)
                sh.setPos(self._page_center(k) - QPointF(side / 2.0, side / 2.0))
            else:
                sh = self._assistant_find_shape(entry["id"])
                k = self._page_of(sh)
                if kind is not None and self.ASSISTANT_SHAPES[kind] != sh.kind:
                    if sh.is_line != (self.ASSISTANT_SHAPES[kind] in LINE_KINDS):
                        raise AssistantError("Una linea non diventa una forma piena, né il contrario: toglila e rifalla")
                    sh.kind = self.ASSISTANT_SHAPES[kind]
                if entry.get("pagina") is not None:
                    target = self._assistant_free_page(entry)
                    sh.moveBy((target - k) * self.scene.frame_w, 0.0)  # Stesso posto, in un'altra pagina
                    touched.add(k)
                    k = target
            self._assistant_style_shape(sh, entry, new)
            self._assistant_place_shape(sh, k, entry, new)
            level = _choice(entry, "livello", ("sopra", "sotto_testi")) or ("sotto_testi" if new else None)
            if level:
                self._assistant_shape_level(sh, k, level)
            sh.update()
            touched.add(k)
        self._sync_inspector_from_item(self._get_primary_selected())
        return self._assistant_done({k for k in touched if 0 <= k < self.scene.num_frames}, "ha cambiato le forme:")

    def _assistant_find_shape(self, shape_id) -> ShapeItem:
        sh = next((sh for sh in self.get_canvas_shapes() if f"s{sh.uid}" == shape_id), None)
        if sh is None:
            raise AssistantError(f"La forma «{shape_id}» non c'è: rileggi il progetto")
        if sh.locked or sh.page_locked:
            raise AssistantError(f"La forma «{shape_id}» è bloccata dall'utente")
        return sh

    def _assistant_style_shape(self, sh: ShapeItem, entry: dict, new: bool):
        fill = entry.get("riempimento")
        if fill is not None:
            if sh.is_line:
                raise AssistantError("Linee e frecce non hanno «riempimento»: usa «tratto»")
            sh.fill_color = QColor(0, 0, 0, 0) if fill == "nessuno" else _color(entry, "riempimento")
        stroke, width = _color(entry, "tratto"), _number(entry, "spessore", 0, 80, whole=True)
        if stroke is not None:
            sh.stroke_color = stroke
            if width is None and sh.stroke_width <= 0:
                width = self._visible_stroke_width()  # Scegliere il colore del bordo lo mostra
        if width is not None:
            sh.stroke_width = float(width)
        if new and sh.is_line and stroke is None:
            raise AssistantError("Manca «tratto», il colore della linea")
        if not sh.is_line and sh.fill_color.alpha() == 0 and sh.stroke_width <= 0:
            raise AssistantError("Senza «riempimento» né «tratto» la forma non si vede")
        dash = _choice(entry, "stile_tratto", self.ASSISTANT_STROKES)
        if dash is not None:
            sh.stroke_style = self.ASSISTANT_STROKES[dash]
        radius = _number(entry, "angoli", 0, 300, whole=True)
        if radius is not None:
            if sh.kind != "rect":
                raise AssistantError("«angoli» vale solo per il rettangolo")
            sh.corner_radius = float(radius)
        opacity = _number(entry, "opacita", 5, 100, whole=True)
        if opacity is not None:
            sh.set_shape_opacity(opacity)

    def _assistant_place_shape(self, sh: ShapeItem, k: int, entry: dict, new: bool):
        """Posto e misura: due estremi per le linee, centro e lati per le altre forme."""
        fw, fh = self.scene.frame_w, self.scene.frame_h
        ends = [_number(entry, key, 0, 100) for key in ("x1", "y1", "x2", "y2")]
        box = [_number(entry, "x", 0, 100), _number(entry, "y", 0, 100), _number(entry, "larghezza", 0.5, 150),
               _number(entry, "altezza", 0.5, 150), _number(entry, "rotazione", -180, 180)]
        center = sh.mapToScene(QPointF(sh.w / 2.0, sh.h / 2.0))
        if sh.is_line:
            if box != [None] * 5:
                raise AssistantError("Linee e frecce si mettono con i due estremi: x1, y1, x2, y2")
            if None in ends and (new or ends != [None] * 4):
                raise AssistantError("Servono tutti e quattro: x1, y1, x2, y2")
            if None in ends:
                sh.refresh_geometry()  # Con un altro spessore cambia l'altezza del riquadro
                return
            a = QPointF((k + ends[0] / 100.0) * fw, ends[1] / 100.0 * fh)
            b = QPointF((k + ends[2] / 100.0) * fw, ends[3] / 100.0 * fh)
            length = math.hypot(b.x() - a.x(), b.y() - a.y())
            if length < sh.MIN_SIZE:
                raise AssistantError("I due estremi della linea sono nello stesso punto")
            sh.set_size(length, 1.0)
            sh.refresh_geometry()
            sh.setRotation(math.degrees(math.atan2(b.y() - a.y(), b.x() - a.x())))
            center = (a + b) / 2.0
        else:
            if ends != [None] * 4:
                raise AssistantError("x1, y1, x2 e y2 valgono solo per linee e frecce: usa x, y, larghezza e altezza")
            x, y, w, h, rotation = box
            sh.set_size(sh.w if w is None else w / 100.0 * fw, sh.h if h is None else h / 100.0 * fh)
            if rotation is not None:
                sh.setRotation(rotation)
            center = QPointF(center.x() if x is None else (k + x / 100.0) * fw, center.y() if y is None else y / 100.0 * fh)
        if (k + 1) * fw - 1.0 < center.x() <= (k + 1) * fw:
            center.setX((k + 1) * fw - 1.0)  # Sul bordo destro conterebbe nella pagina dopo
        sh.setPos(center - QPointF(sh.w / 2.0, sh.h / 2.0))

    def _assistant_shape_level(self, sh: ShapeItem, k: int, level: str):
        """Davanti a tutto, oppure davanti alle foto ma dietro ai testi della pagina."""
        area = self._element_rect(sh)
        # Anche gli elementi della pagina accanto che arrivano fin qui (pagine unite)
        others = [it for it in self._all_elements()
                  if it is not sh and (self._page_of(it) == k or self._element_rect(it).intersects(area))]
        over_photos = max([it.zValue() for it in others if isinstance(it, PhotoItem)], default=-math.inf)
        texts = sorted((it for it in others if isinstance(it, TextItem) and self._page_of(it) == k),
                       key=lambda it: it.zValue())
        if level == "sopra" or not texts or texts[0].zValue() <= over_photos:
            if sh.zValue() <= max([it.zValue() for it in others], default=-math.inf):
                sh.setZValue(self._max_z() + 1.0)
            if level != "sopra":
                # Un testo sotto alle foto finirebbe coperto dalla forma: passano davanti tutti, nello stesso ordine
                for i, t in enumerate(texts, 1):
                    t.setZValue(sh.zValue() + i)
            return
        above = texts[0].zValue()
        below = max([it.zValue() for it in others if it.zValue() < above], default=above - 2.0)
        sh.setZValue((below + above) / 2.0)

    # ---------- Pagine unite ----------
    def _assistant_join(self, args: dict) -> dict:
        """Unisce o separa una pagina e la successiva."""
        sc = self.scene
        wanted: Dict[int, bool] = {}
        for key, on in (("unisci", True), ("separa", False)):
            values = args.get(key) or []
            if not isinstance(values, list):
                raise AssistantError(f"«{key}» deve essere un elenco di numeri")
            for n in values:
                k = self._assistant_page({"pagina": n})
                if k == sc.num_frames - 1:
                    raise AssistantError(f"La pagina {k + 1} è l'ultima: non ha una pagina dopo")
                if k in wanted:
                    raise AssistantError(f"La pagina {k + 1} è indicata due volte")
                if sc.page_locked(k) or sc.page_locked(k + 1):
                    raise AssistantError(f"La pagina {(k if sc.page_locked(k) else k + 1) + 1} è bloccata dall'utente")
                wanted[k] = on
        if self._canvas_mode():
            raise AssistantError(self.ASSISTANT_WHOLE_CANVAS)
        changes = {k: on for k, on in wanted.items() if sc.joined(k) != on}
        if not changes:
            raise AssistantError("Niente da cambiare: quelle pagine sono già così")
        for k, on in changes.items():
            self._set_page_joined(k, on)
        return self._assistant_done({f for k in changes for f in (k, k + 1)}, "ha unito o separato le pagine:")

    def _assistant_whole_canvas(self, args: dict) -> dict:
        """«A cavallo» o «Scala» su tutta la tela, oppure di nuovo le pagine separate."""
        sc = self.scene
        mode = self.ASSISTANT_CANVAS_MODES.get(_choice(args, "tutta_la_tela", ("no", *self.ASSISTANT_CANVAS_MODES)))
        if mode == self._canvas_mode():
            raise AssistantError("È già così: niente da cambiare")
        if mode and not self._layout_photos():
            raise AssistantError("Non ci sono foto da disporre")
        if mode and sc.num_frames < 2:
            raise AssistantError("Servono almeno 2 pagine: aggiungine con disponi_foto")
        self._on_canvas_mode_button(mode or self._canvas_mode())
        return self._assistant_done(set(range(sc.num_frames)), "ha cambiato la disposizione di tutta la tela",
                                    numbers=False)

    # ---------- Numeri di pagina e «scorri» ----------
    # Come l'app li salva, con il valore di partenza
    ASSISTANT_OVERLAY = {"page_numbers": False, "page_number_format": "slash", "page_number_pos": "bc", "swipe_hint": False,
                         "swipe_text": "Scorri →", "swipe_pos": "br", "overlay_style": "dark"}

    def _assistant_overlay(self, source=None) -> dict:
        sc = source or self.scene

        def name(options: dict, value: str) -> str:
            return next((key for key, v in options.items() if v == value), value)

        return {"numeri": sc.page_numbers, "formato": name(self.ASSISTANT_NUMBERS, sc.page_number_format),
                "posizione": name(self.ASSISTANT_NUMBER_PLACES, sc.page_number_pos), "scorri": sc.swipe_hint,
                "testo_scorri": sc.swipe_text, "posizione_scorri": name(self.ASSISTANT_SWIPE_PLACES, sc.swipe_pos),
                "etichetta": name(self.ASSISTANT_BADGES, sc.overlay_style)}

    def _assistant_numbers(self, args: dict) -> dict:
        """Numeri di pagina e indicatore «scorri»: valgono per tutto il carosello."""
        sc = self.scene
        changes = {"page_numbers": _flag(args, "numeri"), "swipe_hint": _flag(args, "scorri")}
        for key, attr, options in (("formato", "page_number_format", self.ASSISTANT_NUMBERS),
                                   ("posizione", "page_number_pos", self.ASSISTANT_NUMBER_PLACES),
                                   ("posizione_scorri", "swipe_pos", self.ASSISTANT_SWIPE_PLACES),
                                   ("etichetta", "overlay_style", self.ASSISTANT_BADGES)):
            value = _choice(args, key, options)
            changes[attr] = None if value is None else options[value]
        text = args.get("testo_scorri")
        if text is not None:
            if not isinstance(text, str) or not text.strip() or len(text) > 40 or not text.isprintable():
                raise AssistantError("«testo_scorri» deve essere una riga di testo, al massimo di 40 caratteri")
            changes["swipe_text"] = text.strip()
        changes = {attr: value for attr, value in changes.items() if value is not None}
        if not changes:
            raise AssistantError("Niente da cambiare: indica almeno «numeri» o «scorri»")
        for attr, value in changes.items():
            setattr(sc, attr, value)
        self._sync_overlay_widgets()
        self._assistant_done(set(), "ha cambiato i numeri di pagina", numbers=False)
        answer = {"numeri_e_scorri": self._assistant_overlay()}
        if (sc.page_numbers or sc.swipe_hint) and sc.num_frames < 2:
            answer["avviso"] = "Compaiono solo quando il carosello ha almeno 2 pagine"
        return {"dati": answer}

    # ---------- Annulla ----------
    def _assistant_undo(self, _args: dict) -> dict:
        """Annulla l'ultima modifica, solo se l'ha fatta l'assistente: quelle dell'utente non si toccano."""
        now = self._history[self._history_index]
        if self._history_index < 1 or not any(s is now for s in self._assistant_steps):
            raise AssistantError("L'ultima modifica non è tua: la può annullare solo l'utente, con Ctrl+Z")
        self.undo()
        self.statusBar().showMessage("L'assistente ha annullato la sua ultima modifica", 6000)
        return {"dati": self._assistant_pages_answer()}

    def _assistant_done(self, touched: set, what: str, numbers: bool = True) -> dict:
        """Mostra all'utente cosa è cambiato e ritorna le pagine toccate, come sono adesso."""
        self.scene.update()
        if touched:
            self._set_active_page(min(touched), show=True)
        names = ", ".join(str(k + 1) for k in sorted(touched))
        where = f" {'pagina' if len(touched) == 1 else 'pagine'} {names}" if numbers else ""
        self.statusBar().showMessage(kb(f"L'assistente {what}{where} · Ctrl+Z per annullare"), 8000)
        return {"dati": self._assistant_pages_answer(touched)}
