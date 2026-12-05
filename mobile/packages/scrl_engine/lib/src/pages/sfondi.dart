/// Sfondo della pagina, portato da `scrollr/window/main_window.py` del desktop 1.15 (`_apply_background`,
/// `_apply_background_to_all`): con più pagine si cambia lo sfondo della pagina corrente, con una sola quello
/// comune. Le pagine bloccate tengono il loro.
library;

import '../model/argb.dart';
import '../model/canvas_state.dart';
import '../model/context.dart';
import '../model/result.dart';
import '../model/sfondo.dart';
import '../model/snapshot.dart';

/// Lo sfondo nella forma di uno sfondo di pagina (`page_bgs`), con la foto sfocata (`blur_rel` e il collegamento
/// alla galleria solo se ci sono).
Map<String, Object?> sfondoInJson(Sfondo b) => {
  'mode': b.mode,
  'color': formatArgb(b.color),
  'color2': formatArgb(b.color2),
  'direction': b.direction,
  'blur_path': b.blurPath,
  'blur_amount': b.blurAmount,
  'dim': b.dim,
  if (b.blurRel != null) 'blur_rel': b.blurRel,
  if (b.blurAsset != null) campoSfondoPaginaAsset: b.blurAsset!.toJson(),
};

/// [c] con lo sfondo comune [b] (modo, colori, verso, foto sfocata, sfocatura, scurimento).
CanvasState conSfondoComune(CanvasState c, Sfondo b) {
  final extra = {...c.extra};
  if (b.blurAsset != null) {
    extra[campoSfondoAsset] = b.blurAsset!.toJson();
  } else {
    extra.remove(campoSfondoAsset);
  }
  return c.copyWith(
    bgMode: b.mode,
    bgColor: b.color,
    bgColor2: b.color2,
    bgDirection: b.direction,
    bgBlurPath: b.blurPath,
    bgBlurRel: () => b.blurRel,
    bgBlurAmount: b.blurAmount,
    bgDim: b.dim,
    extra: extra,
  );
}

/// [c] con gli sfondi propri delle pagine [bgs] (senza i null in fondo).
CanvasState conSfondiPagine(CanvasState c, List<Map<String, Object?>?> bgs) {
  final l = [...bgs];
  while (l.isNotEmpty && l.last == null) {
    l.removeLast();
  }
  return c.copyWith(extra: {...c.extra, 'page_bgs': l});
}

/// Pagina di cui si cambia lo sfondo: [k] con più pagine, null (quello comune) con una sola
/// (`_background_page`).
int? paginaSfondo(CanvasState c, int k) =>
    c.numFrames > 1 ? k.clamp(0, c.numFrames - 1).toInt() : null;

/// Lo sfondo che si vede e si cambia stando sulla pagina [k]: il suo con più pagine, quello comune con una sola.
Sfondo sfondoDaCambiare(CanvasState c, int k) {
  final p = paginaSfondo(c, k);
  return p == null ? c.sfondoComune : c.sfondoPagina(p);
}

/// `_apply_background`: lo sfondo [cambia] (a partire da quello in uso) diventa quello della pagina [k]; con una
/// pagina sola, quello comune. Uno sfondo uguale a quello comune non resta come sfondo proprio. Fuori dal modo
/// «blur» la foto sfocata scelta prima resta, per quando si torna a quel modo.
EngineResult applicaSfondo(
  Snapshot s,
  int k,
  Sfondo Function(Sfondo attuale) cambia,
) {
  final c = s.canvas;
  final p = paginaSfondo(c, k);
  if (p == null) {
    final prima = c.sfondoComune;
    final b = _tieniFoto(cambia(prima), prima);
    return EngineResult(s.copyWith(canvas: conSfondoComune(c, b)));
  }
  if (c.pageLocked(p)) {
    return EngineResult(
      s,
      notices: [
        Notice(NoticeKind.pageLocked, [p + 1]),
      ],
      applied: false,
    );
  }
  final prima = c.sfondoPagina(p);
  final b = _tieniFoto(cambia(prima), prima);
  final bgs = [...c.pageBgs];
  while (bgs.length < p + 1) {
    bgs.add(null);
  }
  // Uguale a quello comune: niente sfondo proprio
  bgs[p] = b == c.sfondoComune ? null : sfondoInJson(b);
  return EngineResult(s.copyWith(canvas: conSfondiPagine(c, bgs)));
}

/// Fuori dal modo «blur» la foto sfocata resta quella di prima (`blur_path if mode == "blur" else before`).
Sfondo _tieniFoto(Sfondo b, Sfondo prima) => b.mode == 'blur'
    ? b
    : Sfondo(
        mode: b.mode,
        color: b.color,
        color2: b.color2,
        direction: b.direction,
        blurPath: prima.blurPath,
        blurRel: prima.blurRel,
        blurAsset: prima.blurAsset,
        blurAmount: b.blurAmount,
        dim: b.dim,
      );

/// `_apply_background_to_all`: lo sfondo della pagina [k] diventa quello di tutte le pagine (le pagine bloccate
/// tengono quello che hanno adesso).
EngineResult applicaSfondoATutte(Snapshot s, int k) {
  final c = s.canvas;
  final b = c.sfondoPagina(k.clamp(0, c.numFrames - 1).toInt());
  final bgs = [...c.pageBgs];
  while (bgs.length < c.numFrames) {
    bgs.add(null);
  }
  for (var f = 0; f < c.numFrames; f++) {
    if (c.pageLocked(f) && !c.haSfondoProprio(f)) {
      bgs[f] = sfondoInJson(c.sfondoPagina(f));
    }
  }
  for (var f = 0; f < bgs.length; f++) {
    if (!c.pageLocked(f)) bgs[f] = null;
  }
  final dopo = conSfondiPagine(conSfondoComune(c, b), bgs);
  return EngineResult(s.copyWith(canvas: dopo));
}
