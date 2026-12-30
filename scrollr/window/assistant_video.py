"""Prototipo: l'assistente AI guarda e taglia i video, e ne scrive i sottotitoli."""
import json
import os
import re
from typing import Dict, List, Optional, Tuple

from PyQt6.QtGui import QFontMetricsF, QPixmap

from scrollr.canvas.caption_item import CaptionItem
from scrollr.canvas.video_item import VideoItem
from scrollr.captions import (
    MIN_PHRASE, envelope, find_pauses, fits_two_lines, is_synced, make_phrase, merge_lines, retime, speech_spans, split_text,
)
from scrollr.config import is_video
from scrollr.crashlog import log_handled
from scrollr.imaging import pil_to_qimage
from scrollr.video import AUDIO_RATE, VIDEO_FPS, FrameReader, read_audio, video_info
from scrollr.window.assistant import AssistantError, _clean_text, _color, _dicts, _flag, _number
from scrollr.window.video_page import VideoPageRenderer


def _seconds(args: dict, key: str, duration: float, default: Optional[float] = None) -> Optional[float]:
    """Un secondo del video. All'assistente la durata arriva arrotondata, anche in su: un centesimo in più va bene."""
    value = _number(args, key, 0, round(duration + 0.01, 3), default)
    return None if value is None else min(value, duration)


class AssistantVideoMixin:
    """
    Azioni dell'assistente sui video. Lui vede i fotogrammi ma non sente l'audio: dei punti in cui si parla
    conosce solo l'inizio e la fine.
    """

    ASSISTANT_MAX_FRAMES = 12     # Fotogrammi per richiesta
    ASSISTANT_MAX_SPEECH = 300.0  # Secondi di audio analizzati per volta (il massimo di un reel)
    ASSISTANT_MAX_PHRASES = 500
    # Stile dei sottotitoli: queste voci si scrivono come in scrivi_testi
    ASSISTANT_CAPTION_STYLE = (
        "colore", "allineamento", "dimensione", "grassetto", "corsivo", "etichetta", "colore_etichetta", "carattere",
        "contorno", "colore_contorno", "ombra", "interlinea", "opacita", "x", "y",
    )
    _assistant_pauses: Dict[tuple, list] = {}  # Pause già cercate: {(file, ultima modifica, da, a): pause}

    # ---------- Informazioni ----------
    def _assistant_video_info(self, v: VideoItem) -> dict:
        """Cosa ha in più un video rispetto a una foto, per leggi_progetto."""
        if v.is_missing:
            return {"video": True}
        info = {"video": True, "durata": round(v.duration, 2), "inizio": round(v.trim_start, 2),
                "fine": round(v.clip_end(), 2), "copertina": round(v.poster, 2),
                "audio": (not v.muted) if v.has_audio else "assente"}
        c = self._captions_of(v)
        if c is not None:
            info["sottotitoli"] = {"frasi": len(c.phrases), "riquadro": self._assistant_box(c, self._page_of(v))}
            waiting = sum(1 for p in c.phrases if not is_synced(p))
            if waiting:
                info["sottotitoli"]["senza_tempi"] = waiting
            if c.locked:
                info["sottotitoli"]["bloccati"] = True
        return info

    def _assistant_phrases(self, c: CaptionItem, start: int = 1) -> dict:
        """Le frasi dalla numero `start`, finché stanno in una risposta; se ne restano, il numero da cui continuare."""
        out, room = [], self.ASSISTANT_MAX_TEXT // 2  # L'altra metà resta per pagina, stile e parlato
        for i, p in enumerate(c.phrases[start - 1:], start):
            info = {"numero": i, "testo": p.get("text", "")}
            if is_synced(p):
                info.update(inizio=round(p["start"], 2), fine=round(p["end"], 2))
                if not p.get("auto"):
                    info["tempi_fissati"] = True  # Messi a mano: quelli automatici non li spostano
            if p.get("tr", "").strip():
                info["traduzione"] = p["tr"]
            room -= len(json.dumps(info, ensure_ascii=False, separators=(",", ":"))) + 1
            if out and room < 0:
                return {"frasi": out, "frasi_continuano_da": i}
            out.append(info)
        return {"frasi": out}

    def _assistant_caption_style(self, c: CaptionItem) -> dict:
        info = self._assistant_text(c, self._page_of(c))
        for key in ("id", "testo"):
            info.pop(key, None)
        return {**info, "larghezza": round(c.wrap_w * 100 / self.scene.frame_w), "colore_traduzione": c.tr_color.name(),
                "dimensione_traduzione": c.tr_size, "mostra_traduzione": c.tr_show}

    def _assistant_speech_pauses(self, path: str, lo: float, hi: float) -> Optional[list]:
        """Pause dell'audio tra lo e hi, in secondi del video (None = senza audio, o audio illeggibile)."""
        if not video_info(path)["audio"]:
            return None
        key = (path, os.stat(path).st_mtime_ns, round(lo, 2), round(hi, 2))
        if key not in self._assistant_pauses:
            try:
                pcm = read_audio(path, lo, hi)
            except Exception:
                log_handled("Audio di un video per l'assistente")
                pcm = None
            if not pcm:
                return None
            # I due canali si leggono di seguito: per i picchi del volume vale come un solo canale al doppio dei campioni
            self._assistant_pauses[key] = [(lo + a, lo + b) for a, b in find_pauses(envelope(pcm, AUDIO_RATE * 2))]
        return self._assistant_pauses[key]

    # ---------- Guarda ----------
    def _assistant_watch(self, args: dict) -> dict:
        """Fotogrammi di un video (o della pagina in quei momenti), tratti di parlato e sottotitoli."""
        video_id = args.get("id")
        if not isinstance(video_id, str):
            raise AssistantError("Manca «id», quello del video")
        found = self._assistant_folder_photo(video_id) if video_id.startswith("c") else self._assistant_find_photo(video_id)
        v = found if isinstance(found, VideoItem) else None
        path = v.image_path if v is not None else found
        if not isinstance(path, str) or not is_video(path):
            raise AssistantError(f"«{video_id}» è una foto, non un video: guardala con anteprima")
        try:
            info = video_info(path)
        except Exception:
            raise AssistantError(f"Il video «{video_id}» non si riesce a leggere") from None
        duration = info["duration"]
        in_page = bool(_flag(args, "nella_pagina"))
        if in_page and v is None:
            raise AssistantError("Con «nella_pagina» il video deve essere sulla tela (id f…)")
        first = _number(args, "frasi_da", 1, self.ASSISTANT_MAX_PHRASES, 1, whole=True)
        lo = _seconds(args, "da", duration, v.trim_start if v is not None else 0.0)
        hi = _seconds(args, "a", duration, v.clip_end() if v is not None else duration)
        if hi <= lo:
            raise AssistantError("«a» deve venire dopo «da»")
        times = args.get("momenti")
        if times is not None:
            if not isinstance(times, list) or not 0 < len(times) <= self.ASSISTANT_MAX_FRAMES:
                raise AssistantError(f"«momenti» deve essere un elenco di secondi, al massimo {self.ASSISTANT_MAX_FRAMES}")
            times = [_seconds({"momenti": t}, "momenti", duration) for t in times]
            if None in times:
                raise AssistantError("«momenti» deve essere un elenco di secondi")
        else:
            n = _number(args, "quanti", 0, self.ASSISTANT_MAX_FRAMES, 6, whole=True)
            times = [lo + (hi - lo) * (i + 0.5) / n for i in range(n)]
        times = sorted(times)
        if in_page and any(not v.trim_start - 0.01 <= t < v.clip_end() + 0.01 for t in times):
            raise AssistantError(f"Nella pagina si vede solo la parte usata, da {v.trim_start:.2f} a "
                                 f"{v.clip_end():.2f} secondi")

        answer = {"file": os.path.basename(path), "durata": round(duration, 2), "larghezza": info["width"],
                  "altezza": info["height"], "audio": info["audio"]}
        if v is not None:
            answer.update(self._assistant_video_info(v))
        end = min(hi, lo + self.ASSISTANT_MAX_SPEECH)
        pauses = self._assistant_speech_pauses(path, lo, end)
        if pauses is not None:
            answer["parlato"] = [[round(a, 2), round(b, 2)] for a, b in speech_spans(pauses, lo, end) if b - a >= 0.05]
            if end < hi:
                answer["parlato_fino_a"] = round(end, 2)
        c = self._captions_of(v) if v is not None else None
        if c is not None:
            answer["sottotitoli"] = {**self._assistant_phrases(c, first), "stile": self._assistant_caption_style(c)}
        images = self._assistant_page_frames(v, times) if in_page else self._assistant_video_frames(path, times)
        return {"dati": answer, "immagini": [
            self._assistant_jpeg(pix, f"{video_id} · {t:.2f} s", len(images)) for t, pix in zip(times, images)]}

    def _assistant_video_frames(self, path: str, times: List[float]) -> List[QPixmap]:
        reader = None
        try:
            reader = FrameReader(path, 480)
            frames = [reader.frame_at(t) for t in times]
            return [QPixmap.fromImage(pil_to_qimage(f)) for f in frames if f is not None]
        except Exception:
            raise AssistantError("I fotogrammi del video non si riescono a leggere") from None
        finally:
            if reader is not None:
                reader.close()

    def _assistant_page_frames(self, v: VideoItem, times: List[float]) -> List[QPixmap]:
        """La pagina del video in quei momenti, con testi e sottotitoli, come nel file esportato."""
        self._stop_all_videos()
        scale = 640 / max(self.scene.frame_w, self.scene.frame_h)
        page = VideoPageRenderer(self, self._photo_page(v), round(self.scene.frame_w * scale),
                                 round(self.scene.frame_h * scale), sharp_layers=False)
        last = max(0.0, v.clip_length() - 1.0 / VIDEO_FPS)  # Alla fine esatta il video riparte da capo
        self._freeze_views(True)
        try:
            frames = [page.frame(max(0.0, min(last, t - v.trim_start))) for t in times] if page.prepare() else [None]
        finally:
            page.close()
            self._freeze_views(False)
        if None in frames:
            raise AssistantError("La pagina non si riesce a disegnare")
        return [QPixmap.fromImage(f) for f in frames]

    # ---------- Taglia ----------
    def _assistant_find_video(self, video_id) -> VideoItem:
        v = self._assistant_find_photo(video_id)
        if not isinstance(v, VideoItem):
            raise AssistantError(f"«{video_id}» non è un video sulla tela: se è in libreria, prima mettilo in una pagina")
        if v.locked or v.page_locked:
            raise AssistantError(f"Il video «{video_id}» è bloccato dall'utente")
        return v

    def _assistant_trim(self, args: dict) -> dict:
        """Inizio, fine, audio e copertina dei video sulla tela. Il file del video non cambia."""
        entries = _dicts(args, "video")
        if not entries:
            raise AssistantError("«video» è vuoto")
        touched, subtitled, limit = set(), [], self._video_max_seconds()
        for entry in entries:
            video_id = entry.get("id")
            v = self._assistant_find_video(video_id)
            duration = v.duration
            start, end = _seconds(entry, "inizio", duration), _seconds(entry, "fine", duration)
            sound, poster = _flag(entry, "audio"), _seconds(entry, "copertina", duration)
            if (start, end, sound, poster) == (None,) * 4:
                raise AssistantError(f"Per il video «{video_id}» indica «inizio», «fine», «audio» o «copertina»")
            if start is not None or end is not None:
                lo, hi = v.trim_start if start is None else start, v.clip_end() if end is None else end
                if hi - lo < 0.1:
                    raise AssistantError(f"Nel video «{video_id}» la fine ({hi:.2f}) deve venire dopo l'inizio "
                                         f"({lo:.2f})")
                if hi - lo > limit + 0.05:
                    raise AssistantError(f"Del video «{video_id}» si possono usare al massimo {limit:.0f} secondi: "
                                         "indica anche l'altro estremo")
                v.set_trim(lo, hi)
                if self._captions_of(v) is not None:
                    subtitled.append(video_id)
            if sound is not None:
                if sound and not v.has_audio:
                    raise AssistantError(f"Il video «{video_id}» non ha audio")
                v.muted = not sound
            if poster is not None:
                if not v.trim_start - 0.01 <= poster <= v.clip_end() + 0.01:
                    raise AssistantError(f"La copertina deve stare nella parte usata, da {v.trim_start:.2f} a "
                                         f"{v.clip_end():.2f} secondi")
                v.poster = v.clamp_poster(poster)
            v.update()
            v.notify_captions()  # Sulla tela i sottotitoli mostrano la frase della copertina
            touched.add(self._photo_page(v))
        self._sync_inspector_from_item(self._get_primary_selected())
        answer = self._assistant_done(touched, "ha cambiato i video:")
        if subtitled:
            answer["dati"]["avviso"] = ("I sottotitoli hanno ancora i tempi di prima, controllali con guarda_video: "
                                        + ", ".join(subtitled))
        return answer

    # ---------- Sottotitoli ----------
    def _assistant_captions(self, args: dict) -> dict:
        """Scrive, corregge, sincronizza, stila o toglie i sottotitoli di un video della tela."""
        v = self._assistant_find_video(args.get("video"))
        k, c = self._photo_page(v), self._captions_of(v)
        if c is not None and (c.locked or c.page_locked):
            raise AssistantError("I sottotitoli di questo video sono bloccati dall'utente")
        text, phrases, fixes = args.get("testo"), _dicts(args, "frasi"), _dicts(args, "correggi")
        style, reset = args.get("stile") or {}, bool(_flag(args, "tempi_automatici"))
        if not isinstance(style, dict):
            raise AssistantError("«stile» deve essere un oggetto")
        ways = [text is not None, bool(phrases), bool(fixes)]
        if _flag(args, "togli"):
            if c is None:
                raise AssistantError("Questo video non ha sottotitoli")
            if any(ways) or style or reset:
                raise AssistantError("«togli» va da solo")
            self.scene.removeItem(c)
            return self._assistant_done({k}, "ha tolto i sottotitoli:")
        if sum(ways) > 1:
            raise AssistantError("Usa uno solo tra «testo», «frasi» e «correggi»")
        langs = {key: args[key] for key in ("lingua", "lingua_traduzione") if args.get(key) is not None}
        if not any(ways) and not style and not reset and not langs:
            raise AssistantError("Niente da cambiare: indica «testo», «frasi», «correggi», «stile» o «tempi_automatici»")
        if c is None:
            if text is None and not phrases:
                raise AssistantError("Questo video non ha ancora sottotitoli: scrivili con «testo» o «frasi»")
            c = self._spawn_caption_item(v.uid)
            self._place_new_caption(c, v)
            c.setZValue(self._max_z() + 1.0)
        for key, attr in (("lingua", "lang"), ("lingua_traduzione", "tr_lang")):
            if key in langs:
                if not isinstance(langs[key], str) or not re.fullmatch(r"[a-zA-Z]{2,3}(-[a-zA-Z]{2,4})?", langs[key]):
                    raise AssistantError(f"«{key}» deve essere una sigla, per esempio it o en")
                setattr(c, attr, langs[key])
        self._assistant_style_captions(c, k, style)

        if any(ways) or reset:
            if text is not None:
                fm = QFontMetricsF(c._font())
                lines = split_text(_clean_text(text, "testo", 20_000),
                                   lambda s: fits_two_lines(s, fm.horizontalAdvance, c.wrap_w))
                new = merge_lines(c.phrases, lines)
            elif phrases:
                new = self._assistant_new_phrases(phrases, v)
            else:
                new = self._assistant_fixed_phrases(c.phrases, fixes, v)
            if not new:
                raise AssistantError("Non resta nessuna frase: per togliere i sottotitoli usa «togli»")
            if len(new) > self.ASSISTANT_MAX_PHRASES:
                raise AssistantError(f"Le frasi possono essere al massimo {self.ASSISTANT_MAX_PHRASES}")
            lo, hi = v.trim_start, v.clip_end()
            retime(new, self._assistant_speech_pauses(v.image_path, lo, hi) or [], lo, hi, reset)
            c.set_phrases(new)
        c.update()
        self._sync_inspector_from_item(self._get_primary_selected())
        answer = self._assistant_done({k}, "ha cambiato i sottotitoli:")
        answer["dati"]["sottotitoli"] = self._assistant_phrases(c)
        out = [i for i, p in enumerate(c.phrases, 1)
               if is_synced(p) and (p["end"] <= v.trim_start or p["start"] >= v.clip_end())]
        if out:
            answer["dati"]["avviso"] = ("Fuori dalla parte usata del video, quindi non si vedono: frasi "
                                        + ", ".join(map(str, out)))
        elif any(not is_synced(p) for p in c.phrases):
            answer["dati"]["avviso"] = "Alcune frasi non hanno trovato posto e non si vedono: sono troppe per questo video"
        return answer

    def _assistant_style_captions(self, c: CaptionItem, k: int, style: dict):
        width = _number(style, "larghezza", 20, 100)
        if width is not None:
            c.wrap_w = round(self.scene.frame_w * width / 100.0)
        color, size = _color(style, "colore_traduzione"), _number(style, "dimensione_traduzione", 40, 100, whole=True)
        show = _flag(style, "mostra_traduzione")
        if color is not None:
            c.tr_color = color
        if size is not None:
            c.tr_size = size
        if show is not None:
            c.tr_show = show
        c.relayout()
        self._assistant_style_text(c, k, {key: style[key] for key in self.ASSISTANT_CAPTION_STYLE if key in style}, False)

    @staticmethod
    def _assistant_phrase_times(entry: dict, name: str, v: VideoItem, start: Optional[float],
                                end: Optional[float]) -> Tuple[Optional[float], Optional[float]]:
        """Tempi scritti in una frase (quello che manca resta `start` o `end`), controllati."""
        a, b = _seconds(entry, "inizio", v.duration, start), _seconds(entry, "fine", v.duration, end)
        if (a is None) != (b is None):
            raise AssistantError(f"{name}: servono sia «inizio» sia «fine»")
        if a is not None and b - a < MIN_PHRASE - 1e-6:
            raise AssistantError(f"{name}: deve durare almeno {MIN_PHRASE:g} secondi")
        return a, b

    def _assistant_new_phrases(self, entries: List[dict], v: VideoItem) -> List[dict]:
        out, last = [], 0.0
        for i, entry in enumerate(entries, 1):
            name = f"Frase {i}"
            start, end = self._assistant_phrase_times(entry, name, v, None, None)
            if start is not None:
                if start < last:
                    raise AssistantError(f"{name}: comincia prima di quella precedente. Mettile in ordine di tempo")
                last = start
            tr = entry.get("traduzione")
            out.append(make_phrase(_clean_text(entry.get("testo"), "testo", 500).replace("\n", " "), start, end,
                                   "" if tr is None else _clean_text(tr, "traduzione", 500, True).replace("\n", " ")))
        return out

    def _assistant_fixed_phrases(self, phrases: List[dict], entries: List[dict], v: VideoItem) -> List[dict]:
        """Le frasi con le correzioni indicate per numero; un testo vuoto toglie la frase."""
        out: List[Optional[dict]] = [dict(p) for p in phrases]
        seen = set()
        for entry in entries:
            i = _number(entry, "numero", 1, max(1, len(phrases)), whole=True)
            if i is None or not phrases:
                raise AssistantError("Manca «numero», quello della frase da correggere")
            if i in seen:
                raise AssistantError(f"La frase {i} è indicata due volte")
            seen.add(i)
            p, name = out[i - 1], f"Frase {i}"
            if all(entry.get(key) is None for key in ("testo", "traduzione", "inizio", "fine")):
                raise AssistantError(f"{name}: indica «testo», «traduzione», «inizio» o «fine»")
            if entry.get("testo") is not None:
                text = _clean_text(entry["testo"], "testo", 500, True).replace("\n", " ")
                if not text:
                    out[i - 1] = None
                    continue
                p["text"] = text
                p.pop("words", None)  # I tempi delle parole erano del testo di prima
            if entry.get("traduzione") is not None:
                p["tr"] = _clean_text(entry["traduzione"], "traduzione", 500, True).replace("\n", " ")
            if entry.get("inizio") is not None or entry.get("fine") is not None:
                p["start"], p["end"] = self._assistant_phrase_times(entry, name, v, p.get("start"), p.get("end"))
                p.pop("auto", None)
        kept = [p for p in out if p is not None]
        starts = [p["start"] for p in kept if is_synced(p) and not p.get("auto")]
        if starts != sorted(starts):
            raise AssistantError("Con questi tempi le frasi non sarebbero più in ordine")
        return kept
