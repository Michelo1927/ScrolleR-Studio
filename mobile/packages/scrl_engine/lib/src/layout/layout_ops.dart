/// Operazioni della disposizione su uno snapshot immutabile (`scrollr/window/layouts.py` del desktop 1.15):
/// disposizione e impostazioni di ogni pagina, «A cavallo» e «Scala» su tutto il progetto, Ridistribuisci,
/// Svuota pagina, rimescola, scambia, foto libere, foto spostate o aggiunte in una pagina.
library;

import '../model/canvas_state.dart';
import '../model/context.dart';
import '../model/elements.dart';
import '../model/result.dart';
import '../model/scene.dart';
import '../model/snapshot.dart';
import '../pages/pages.dart' show insertPageAtIn;
import '../util/py_random.dart';
import 'layout.dart';

/// `apply_auto_layout(mode)`: tutte le pagine con la disposizione [mode] (quella comune, oppure «A cavallo» o
/// «Scala» su tutto il progetto).
EngineResult applyAutoLayout(Snapshot s, String mode, EngineContext ctx) {
  final sc = Scene(s, ctx);
  applyAutoLayoutIn(sc, mode);
  return EngineResult.done(sc);
}

/// `_relayout_keep`: ridispone tutte le pagine, ognuna con le sue impostazioni.
EngineResult relayout(Snapshot s, EngineContext ctx) {
  final sc = Scene(s, ctx);
  relayoutKeep(sc);
  return EngineResult.done(sc);
}

// ---------- Impostazioni della pagina ----------
/// Valore da scrivere nel progetto: intero quando non ha decimali (il desktop salva gli slider come interi).
num _numero(double v) => v == v.roundToDouble() ? v.toInt() : v;

/// Le impostazioni in uso nella pagina [f], nella forma di quelle proprie (`{mode, style, gap, margin, shadow,
/// depth}`): così parte la prima scelta propria di una pagina.
Map<String, Object?> _impostazioniInUso(Scene sc, int f) {
  final s = pageSettings(sc, f);
  return {
    'mode': s.mode,
    'style': pageStyle(sc, f),
    'gap': _numero(s.gap),
    'margin': _numero(s.margin),
    'shadow': s.shadow,
    'depth': s.depth,
  };
}

/// Le impostazioni proprie della pagina [f] con [changes] sopra (la prima volta partono da quelle in uso).
void _cambiaImpostazioni(Scene sc, int f, Map<String, Object?> changes) {
  final own = <String, Object?>{...?sc.pageLayouts[f]?.toJson()};
  if (!own.containsKey('mode')) own.addAll(_impostazioniInUso(sc, f));
  own.addAll(changes);
  sc.pageLayouts[f] = PageLayout.fromJson(own);
}

/// `_set_page_settings`: cambia le impostazioni della pagina [k] e ridispone solo lei (con le pagine «a cavallo»
/// del suo gruppo): le altre pagine non si toccano. Spaziatura e margine valgono per tutto il gruppo.
bool setPageSettingsIn(Scene sc, int k, Map<String, Object?> changes) {
  if (!(0 <= k && k < sc.numFrames)) return false;
  if (sc.pageLocked(k)) {
    sc.notice(NoticeKind.pageLocked, [k + 1]);
    return false;
  }
  if (changes.containsKey('mode') && !changes.containsKey('style')) {
    changes = {
      ...changes,
      'style': null,
    }; // Una disposizione nuova parte dal suo stile di sempre
  }
  final (a, b) = sc.pageGroup(k);
  Scene.padTo(sc.pageLayouts, b + 1);
  final spazi = {
    for (final MapEntry(:key, :value) in changes.entries)
      if (key == 'gap' || key == 'margin') key: value,
  };
  for (var f = a; f <= b; f++) {
    _cambiaImpostazioni(sc, f, f == k ? changes : spazi);
  }
  sc.trimPageLists();
  applyAutoLayoutIn(sc, null, [for (var f = a; f <= b; f++) f]);
  return true;
}

/// `_on_layout_button`: riquadro di una disposizione, per la pagina [k] (ogni tocco la rimescola: seme nuovo).
/// Con «A cavallo» o «Scala» su tutto il progetto si torna prima alle pagine separate.
EngineResult choosePageLayout(
  Snapshot s,
  int k,
  String mode,
  EngineContext ctx, {
  int? seed,
}) {
  final sc = Scene(s, ctx);
  seed ??= CanvasState.newLayoutSeed();
  var cambiato = false;
  if (sc.canvasMode != null) {
    // Si torna alle pagine separate: ognuna con la sua disposizione, questa con quella scelta
    sc.layoutMode = sc.pageMode;
    applyAutoLayoutIn(sc);
    sc.notice(NoticeKind.pagesSeparated, [k + 1]);
    cambiato = true;
  }
  if (mode == LayoutModes.cover) makeRoomForCover(sc, k);
  if (setPageSettingsIn(sc, k, {'mode': mode, 'seed': seed}) || cambiato) {
    return EngineResult.done(sc);
  }
  return EngineResult.refused(s, sc);
}

/// `_make_room_for_cover`: la copertina tiene la prima foto della pagina [k]; le altre passano nella pagina dopo
/// (se non c'è posto, una pagina nuova; al massimo di pagine restano in copertina, a tutta pagina).
void makeRoomForCover(Scene sc, int k) {
  if (sc.pageLocked(k)) return;
  final photos = sc.layoutPageMap()[k] ?? const <PhotoItem>[];
  if (photos.length < 2) return;
  final extra = photos.sublist(1);
  final target = k + 1;
  if (target >= sc.numFrames || sc.pageLocked(target)) {
    // Nessun posto: restano in copertina, a tutta pagina
    if (sc.numFrames >= sc.maxPages) return;
    insertPageAtIn(sc, target);
  }
  movePhotosToPageIn(sc, [for (final p in extra) p.uid], target, quiet: true);
  sc.notice(NoticeKind.coverMovedPhotos, [extra.length, target + 1]);
}

/// `_on_page_style_changed`: stile del mosaico, verso della pellicola o stile dell'albero della pagina [k]
/// (se la pagina usa quella disposizione).
EngineResult setPageStyle(
  Snapshot s,
  int k,
  String mode,
  String style,
  EngineContext ctx,
) {
  final sc = Scene(s, ctx);
  final valido = switch (mode) {
    LayoutModes.mosaic => style.isEmpty ? 'auto' : style,
    LayoutModes.film => FilmStyles.all.contains(style) ? style : 'auto',
    LayoutModes.tree => TreeStyles.normalize(style),
    _ => style,
  };
  if (pageSettings(sc, k).mode != mode ||
      !setPageSettingsIn(sc, k, {'style': valido})) {
    return EngineResult.refused(s, sc);
  }
  return EngineResult.done(sc);
}

/// `_on_page_spacing_changed`: spaziatura (0–80) e margine (0–120) della pagina [k]; con «A cavallo» o «Scala»
/// su tutto il progetto, quelli comuni a tutta la tela.
EngineResult setPageSpacing(
  Snapshot s,
  int k,
  EngineContext ctx, {
  int? gap,
  int? margin,
}) {
  final sc = Scene(s, ctx);
  if (sc.canvasMode != null) {
    if (gap != null) sc.gap = gap.clamp(0, 80);
    if (margin != null) sc.margin = margin.clamp(0, 120);
    relayoutKeep(sc);
    return EngineResult.done(sc);
  }
  final ora = pageSettings(sc, k);
  final g = gap?.clamp(0, 80) ?? _numero(ora.gap);
  final m = margin?.clamp(0, 120) ?? _numero(ora.margin);
  if ((g, m) == (ora.gap, ora.margin) ||
      !setPageSettingsIn(sc, k, {'gap': g, 'margin': m})) {
    return EngineResult.refused(s, sc);
  }
  return EngineResult.done(sc);
}

/// `_on_polaroid_look_changed`: ombra e rilievo (0–100) delle Polaroid della pagina [k]. Cambia solo il
/// disegno: le foto restano dove sono.
EngineResult setPagePolaroidLook(
  Snapshot s,
  int k,
  EngineContext ctx, {
  int? shadow,
  int? depth,
}) {
  final sc = Scene(s, ctx);
  if (!(0 <= k && k < sc.numFrames) || sc.pageLocked(k)) {
    return EngineResult.refused(s, sc);
  }
  final ora = pageSettings(sc, k);
  Scene.padTo(sc.pageLayouts, k + 1);
  _cambiaImpostazioni(sc, k, {
    'shadow': (shadow ?? ora.shadow).clamp(0, 100),
    'depth': (depth ?? ora.depth).clamp(0, 100),
  });
  return EngineResult.done(sc);
}

/// `_apply_page_to_all`: «Applica a tutte le pagine», le impostazioni della pagina [k] diventano quelle di tutte
/// (le pagine bloccate tengono le loro).
EngineResult applyPageToAll(Snapshot s, int k, EngineContext ctx) {
  final sc = Scene(s, ctx);
  final ora = pageSettings(sc, k);
  final stile = pageStyle(sc, k);
  // Le pagine bloccate tengono le impostazioni che hanno adesso (anche ombra e rilievo delle Polaroid)
  Scene.padTo(sc.pageLayouts, sc.numFrames);
  for (var f = 0; f < sc.numFrames; f++) {
    if (sc.pageLocked(f) && sc.pageLayouts[f] == null) {
      sc.pageLayouts[f] = PageLayout.fromJson(_impostazioniInUso(sc, f));
    }
  }
  sc.layoutMode = sc.pageMode = ora.mode;
  if (stile != null) {
    switch (ora.mode) {
      case LayoutModes.mosaic:
        sc.mosaicStyle = stile;
      case LayoutModes.film:
        sc.filmStyle = stile;
      case LayoutModes.tree:
        sc.treeStyle = stile;
    }
  }
  sc.gap = ora.gap.round();
  sc.margin = ora.margin.round();
  sc.polaroidShadow = ora.shadow;
  sc.polaroidDepth = ora.depth;
  for (var f = 0; f < sc.pageLayouts.length && f < sc.numFrames; f++) {
    if (!sc.pageLocked(f)) sc.pageLayouts[f] = null;
  }
  sc.trimPageLists();
  if (ora.mode == LayoutModes.cover) {
    sc.notice(NoticeKind.coverOnlyOnePage);
    sc.layoutMode = sc.pageMode = LayoutModes.grid;
  }
  relayoutKeep(sc);
  return EngineResult.done(sc);
}

/// `_on_canvas_mode_button`: «A cavallo» o «Scala» su tutto il progetto; di nuovo sullo stesso si torna alle
/// pagine separate.
EngineResult toggleCanvasMode(
  Snapshot s,
  String mode,
  EngineContext ctx, {
  int? seed,
}) {
  final sc = Scene(s, ctx);
  if (sc.layoutMode == mode) {
    sc.layoutMode = sc.pageMode;
    sc.notice(NoticeKind.pagesSeparated);
  } else {
    sc.layoutSeed = seed ?? CanvasState.newLayoutSeed();
    sc.layoutMode = mode;
  }
  relayoutKeep(sc);
  return EngineResult.done(sc);
}

// ---------- Foto e pagine ----------
/// `_place_in_pages`: porta le foto nelle pagine indicate, {pagina: foto}, in fondo alle foto che ci sono già
/// (la disposizione poi le mette al loro posto).
void placeInPages(Scene sc, Map<int, List<PhotoItem>> chunks) {
  final fw = sc.frameW.toDouble(), fh = sc.frameH.toDouble();
  var index =
      sc.photos.values.fold<int>(
        0,
        (m, p) => p.layoutIndex > m ? p.layoutIndex : m,
      ) +
      1;
  for (final page in chunks.keys.toList()..sort()) {
    for (final q in chunks[page]!) {
      final p = sc.photo(q.uid);
      sc.put(
        p.copyWith(
          rotation: 0.0,
          x: (page + 0.5) * fw - p.w / 2.0,
          y: fh / 2.0 - p.h / 2.0,
          layoutIndex: index++,
        ),
      );
    }
  }
}

/// `_add_photos_to_pages`: foto appena messe sulla tela ([uids]) nella pagina [page]; con [page] null, su una
/// tela senza altre foto si dividono tra tutte le pagine. Ritorna la pagina usata (null se divise).
int? addPhotosToPagesIn(Scene sc, List<int> uids, int? page) {
  final nuove = [
    for (final u in uids)
      if (sc.photos[u] != null && !sc.photos[u]!.free) sc.photos[u]!,
  ];
  if (nuove.isEmpty) return null;
  if (sc.canvasMode != null) {
    applyAutoLayoutIn(sc);
    return null;
  }
  final ids = {for (final p in nuove) p.uid};
  final altre = sc.layoutPhotos().where((p) => !ids.contains(p.uid));
  if (page == null && altre.isEmpty && sc.numFrames > 1) {
    distributeIn(sc, nuove, 0);
    return null;
  }
  final k = (page ?? 0).clamp(0, sc.numFrames - 1);
  placeInPages(sc, {k: nuove});
  applyAutoLayoutIn(sc, null, [k]);
  return k;
}

/// `_distribute`: divide le foto tra le pagine non bloccate, nell'ordine: [perPage] foto per pagina (le pagine
/// si calcolano da sole) oppure, con 0, in parti uguali tra le pagine che ci sono. La copertina ne ha una.
void distributeIn(Scene sc, List<PhotoItem> photos, int perPage) {
  if (perPage > 0) {
    final needed = pagePhotoCounts(sc, photos.length, perPage).length;
    // Restano anche le pagine con testi, forme, foto libere o bloccate
    final keep = <int>[
      for (final t in [...sc.canvasTexts(), ...sc.canvasShapes()])
        sc.pageOf(t) + 1,
      for (final p in sc.canvasPhotos())
        if (p.free || p.pageLocked) sc.pageOf(p) + 1,
      for (var k = 0; k < sc.numFrames; k++)
        if (sc.pageLocked(k)) k + 1,
    ];
    final frames = [
      1,
      needed,
      ...keep.where((p) => p <= sc.maxPages),
    ].reduce((a, b) => a > b ? a : b);
    if (frames != sc.numFrames) sc.setFramesSilently(frames);
  }
  final counts = pagePhotoCounts(sc, photos.length, perPage);
  if (counts.length > sc.numFrames) {
    // Tutte le pagine bloccate o piene: le foto in più vanno in una pagina nuova
    sc.setFramesSilently(counts.length);
  }
  final chunks = <int, List<PhotoItem>>{};
  var start = 0;
  for (var page = 0; page < counts.length; page++) {
    final count = counts[page];
    if (count > 0) {
      final fine = start + count < photos.length
          ? start + count
          : photos.length;
      if (start < fine) chunks[page] = photos.sublist(start, fine);
    }
    start += count;
  }
  placeInPages(sc, chunks);
  applyAutoLayoutIn(sc);
}

/// `redistribute_photos`: Tutto il progetto → Ridistribuisci, tutte le foto ordinate di nuovo divise in parti
/// uguali tra le pagine.
EngineResult redistributePhotos(
  Snapshot s,
  EngineContext ctx, {
  int perPage = 0,
}) {
  final sc = Scene(s, ctx);
  final photos = sc.layoutPhotos()
    ..sort((p, q) {
      final c = sc.photoPage(p).compareTo(sc.photoPage(q));
      if (c != 0) return c;
      final d = p.layoutIndex.compareTo(q.layoutIndex);
      return d != 0 ? d : p.uid.compareTo(q.uid);
    });
  if (photos.isEmpty) {
    sc.notice(NoticeKind.noPhotosToRedistribute);
    return EngineResult.refused(s, sc);
  }
  if (sc.canvasMode != null) {
    sc.notice(NoticeKind.photosAlreadyAcrossPages);
    return EngineResult.refused(s, sc);
  }
  distributeIn(sc, photos, perPage.clamp(0, 20));
  return EngineResult.done(sc);
}

/// `_clear_page`: Svuota pagina, toglie foto, testi, forme e sottotitoli della pagina [k] (Annulla li riporta).
EngineResult clearPage(Snapshot s, int k, EngineContext ctx) {
  final sc = Scene(s, ctx);
  if (sc.pageLocked(k)) {
    sc.notice(NoticeKind.pageLocked, [k + 1]);
    return EngineResult.refused(s, sc);
  }
  final inside = [
    for (final e in sc.allElements())
      if (sc.pageOf(e) == k && !e.pageLocked) e,
  ];
  if (inside.isEmpty) {
    sc.notice(NoticeKind.pageAlreadyEmpty, [k + 1]);
    return EngineResult.refused(s, sc);
  }
  inside.forEach(sc.remove);
  return EngineResult.done(sc);
}

/// `shuffle_canvas_photos`: rimescola l'ordine delle foto della pagina [page] (con il suo gruppo «a cavallo»;
/// con «A cavallo» o «Scala» su tutto il progetto, di tutta la tela) tenendo posizioni e misure. Le pagine unite
/// «a cavallo» si rimescolano insieme, ma ogni foto resta nella sua pagina.
EngineResult shufflePhotos(
  Snapshot s,
  EngineContext ctx, {
  int page = 0,
  PyRandom? rng,
}) {
  final sc = Scene(s, ctx);
  final List<List<PhotoItem>> tutte;
  if (sc.canvasMode != null) {
    tutte = [sc.layoutPhotos()];
  } else {
    final (a, b) = sc.pageGroup(page);
    final byPage = sc.layoutPageMap();
    tutte = [for (var f = a; f <= b; f++) byPage[f] ?? const []];
  }
  final gruppi = [
    for (final photos in tutte)
      if (photos.length >= 2) photos,
  ];
  if (gruppi.isEmpty) {
    sc.notice(NoticeKind.notEnoughPhotosToShuffle);
    return EngineResult.refused(s, sc);
  }
  final r = rng ?? PyRandom(DateTime.now().microsecondsSinceEpoch);
  var cambiato = false;
  for (final photos in gruppi) {
    final slots = [for (final p in photos) _Slot.of(p)];
    // Tutti i posti uguali: nessun ordine diverso è possibile (il desktop qui girerebbe all'infinito)
    if (slots.every((x) => x == slots.first)) continue;
    final shuffled = [...slots];
    // Garantisce che qualcosa cambi davvero
    while (_sameSlots(shuffled, slots)) {
      r.shuffle(shuffled);
    }
    for (var i = 0; i < photos.length; i++) {
      sc.put(shuffled[i].applyTo(sc.photo(photos[i].uid)));
    }
    cambiato = true;
  }
  if (!cambiato) return EngineResult.refused(s, sc);
  return EngineResult.done(sc);
}

/// `swap_two_selected_photos`: scambia posto, misure, rotazione, livello e ordine di due foto.
EngineResult swapPhotos(Snapshot s, int uidA, int uidB, EngineContext ctx) {
  final sc = Scene(s, ctx);
  final a = sc.photos[uidA], b = sc.photos[uidB];
  if (a == null || b == null || uidA == uidB) {
    sc.notice(NoticeKind.swapNeedsTwo);
    return EngineResult.refused(s, sc);
  }
  sc.put(_Slot.of(b).applyTo(a));
  sc.put(_Slot.of(a).applyTo(b));
  return EngineResult.done(sc);
}

/// `_toggle_free_selected`: foto libera ↔ foto nella disposizione; si ridispongono le loro pagine.
EngineResult toggleFree(Snapshot s, List<int> uids, EngineContext ctx) {
  final sc = Scene(s, ctx);
  final photos = [for (final u in uids) ?sc.photos[u]];
  if (photos.isEmpty) return EngineResult.refused(s, sc);
  final makeFree = !photos.every((p) => p.free);
  final pages = {for (final p in photos) sc.photoPage(p)};
  for (final p in photos) {
    var cur = sc.photo(p.uid).copyWith(free: makeFree);
    if (makeFree) {
      sc.put(cur);
      cur = cur.copyWith(z: sc.maxZ() + 1.0); // Davanti alle foto ordinate
    }
    sc.put(cur);
  }
  relayoutPages(sc, pages);
  return EngineResult.done(sc);
}

// ---------- Foto spostate da una pagina all'altra ----------
/// `_move_photos_to_page`: mette le foto nella pagina [target] (in fondo alle sue foto) e ridispone solo le
/// pagine toccate.
EngineResult movePhotosToPage(
  Snapshot s,
  List<int> uids,
  int target,
  EngineContext ctx,
) {
  final sc = Scene(s, ctx);
  return movePhotosToPageIn(sc, uids, target)
      ? EngineResult.done(sc)
      : EngineResult.refused(s, sc);
}

bool movePhotosToPageIn(
  Scene sc,
  List<int> uids,
  int target, {
  bool quiet = false,
}) {
  if (sc.canvasMode != null || !(0 <= target && target < sc.numFrames)) {
    return false;
  }
  if (sc.pageLocked(target)) {
    sc.notice(NoticeKind.pageLocked, [target + 1]);
    return false;
  }
  final movers = <PhotoItem>[
    for (final u in uids)
      if (sc.photos[u] case final p?
          when !p.free && !p.pageLocked && sc.photoPage(p) != target)
        p,
  ];
  if (movers.isEmpty) return false;
  final sources = {for (final p in movers) sc.photoPage(p)};
  placeInPages(sc, {target: movers});
  applyAutoLayoutIn(sc, null, {...sources, target});
  return true;
}

/// `_on_photo_dropped`: foto rilasciate (già spostate a mano in [s]) su un'altra pagina: passano a quella pagina
/// e ci restano. [dragged] sono le foto trascinate, [prima] lo stato all'inizio del trascinamento (da cui si
/// legge la pagina di partenza di ogni foto).
///
/// Diverso dal desktop: le pagine sistemate a mano ([pagineSistemateAMano]) non si riordinano, e su una di
/// queste la foto resta dove è stata lasciata.
EngineResult photosDropped(
  Snapshot s,
  List<int> dragged,
  EngineContext ctx, {
  required Snapshot prima,
}) {
  final sc = Scene(s, ctx);
  if (sc.canvasMode != null) return EngineResult(s);
  final origine = Scene(prima, ctx);
  final photos = [
    for (final u in dragged)
      if (sc.photos[u] case final p? when !p.free) p,
  ];
  if (photos.isEmpty) return EngineResult(s);
  // Pagine già sistemate a mano prima del trascinamento
  final aMano = pagineSistemateAMano(prima, ctx, escluse: dragged.toSet());
  final n = sc.numFrames;
  final sources = <int>{}, targets = <int>{};
  final back = <int, List<PhotoItem>>{};
  var lockedHit = 0;
  for (final p in photos) {
    final page = sc.pageOf(p);
    final q = origine.photos[p.uid];
    final old = q == null ? page : origine.pageOf(q);
    if (!(0 <= page && page < n) || !(0 <= old && old < n)) {
      continue; // Lasciata fuori dalla tela: resta dov'è
    }
    if (sc.pageGroup(page) == sc.pageGroup(old)) {
      continue; // Stessa pagina (o stesso gruppo «a cavallo»): la foto resta dove l'hai messa
    }
    if (sc.pageLocked(page)) {
      // Su una pagina bloccata non entra niente: torna indietro
      back.putIfAbsent(old, () => []).add(p);
      lockedHit = page;
      continue;
    }
    sources.add(old);
    targets.add(page);
    final ultimo = sc.photos.values.fold<int>(
      0,
      (m, x) => x.layoutIndex > m ? x.layoutIndex : m,
    );
    sc.put(
      sc.photo(p.uid).copyWith(layoutIndex: ultimo + 1),
    ); // In fondo alla pagina
  }
  if (back.isNotEmpty) {
    placeInPages(sc, back);
    sources.addAll(back.keys);
  }
  if (sources.isEmpty && targets.isEmpty) return EngineResult(s);
  applyAutoLayoutIn(sc, null, {...sources, ...targets});
  ripristinaPagine(
    sc,
    s,
    aMano,
    tranne: {
      for (final l in back.values)
        for (final p in l) p.uid,
    },
  );
  if (back.isNotEmpty) sc.notice(NoticeKind.pageLocked, [lockedHit + 1]);
  return EngineResult.done(sc);
}

// ---------- Pagine sistemate a mano (solo telefono) ----------

/// Pagine dove almeno una foto della disposizione non sta dove la metterebbe la disposizione: spostata,
/// ridimensionata, ruotata o ritagliata a mano. Le foto [escluse] non contano (per esempio quelle appena
/// trascinate). Le foto libere e le pagine bloccate non contano mai: la disposizione non le tocca. Nemmeno le
/// pagine unite «a cavallo»: quelle disposte da una versione di prima, con le foto in fila unica, sembrerebbero
/// tutte sistemate a mano.
Set<int> pagineSistemateAMano(
  Snapshot s,
  EngineContext ctx, {
  Set<int> escluse = const {},
}) {
  final sc = Scene(s, ctx);
  final prima = {for (final p in sc.layoutPhotos()) p.uid: p};
  if (prima.isEmpty) return const {};
  relayoutKeep(sc);
  final pagine = <int>{};
  for (final p in sc.layoutPhotos()) {
    final q = prima[p.uid];
    if (q == null || escluse.contains(p.uid)) continue;
    final k = sc.pageOf(q);
    if (sc.pageGroup(k).$1 != sc.pageGroup(k).$2) continue;
    if (!_stessaGeometria(p, q)) pagine.add(k);
  }
  return pagine;
}

bool _stessaGeometria(PhotoItem a, PhotoItem b) =>
    (a.x - b.x).abs() < 0.5 &&
    (a.y - b.y).abs() < 0.5 &&
    (a.w - b.w).abs() < 0.5 &&
    (a.h - b.h).abs() < 0.5 &&
    (a.rotation - b.rotation).abs() < 0.01;

/// Dopo una nuova disposizione rimette com'erano in [prima] le foto delle [pagine] sistemate a mano (tranne
/// [tranne]): restano dove l'utente le aveva messe. Cambia solo il loro posto nell'ordine della disposizione.
void ripristinaPagine(
  Scene sc,
  Snapshot prima,
  Set<int> pagine, {
  Set<int> tranne = const {},
}) {
  if (pagine.isEmpty) return;
  for (final q in prima.items) {
    final ora = sc.photos[q.uid];
    if (ora == null || ora.free || q.free || tranne.contains(q.uid)) continue;
    if (!pagine.contains(sc.pageOf(q))) continue;
    sc.put(q.copyWith(layoutIndex: ora.layoutIndex));
  }
}

/// `_slot`: posto di una foto nella disposizione.
class _Slot {
  final double x, y, w, h, rotation, z;
  final int layoutIndex;
  const _Slot(
    this.x,
    this.y,
    this.w,
    this.h,
    this.rotation,
    this.z,
    this.layoutIndex,
  );

  factory _Slot.of(PhotoItem p) =>
      _Slot(p.x, p.y, p.w, p.h, p.rotation, p.z, p.layoutIndex);

  PhotoItem applyTo(PhotoItem p) => p.copyWith(
    w: w,
    h: h,
    x: x,
    y: y,
    rotation: rotation,
    z: z,
    layoutIndex: layoutIndex,
  );

  @override
  bool operator ==(Object other) =>
      other is _Slot &&
      other.x == x &&
      other.y == y &&
      other.w == w &&
      other.h == h &&
      other.rotation == rotation &&
      other.z == z &&
      other.layoutIndex == layoutIndex;

  @override
  int get hashCode => Object.hash(x, y, w, h, rotation, z, layoutIndex);
}

bool _sameSlots(List<_Slot> a, List<_Slot> b) {
  for (var i = 0; i < a.length; i++) {
    if (a[i] != b[i]) return false;
  }
  return true;
}
