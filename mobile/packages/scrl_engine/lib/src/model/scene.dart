/// Copia di lavoro modificabile di uno [Snapshot]: le operazioni del motore (portate dal desktop, che
/// modifica la scena sul posto) lavorano qui e alla fine producono un nuovo snapshot immutabile.
library;

import 'dart:math' as math;

import '../project/formato.dart';
import 'canvas_state.dart';
import 'context.dart';
import 'elements.dart';
import 'sfondo.dart';
import 'snapshot.dart';

class Scene {
  final EngineContext ctx;
  final CanvasState _base;
  final List<Notice> notices = [];

  int frameW;
  int frameH;
  int numFrames;
  int gap;
  int margin;

  /// Disposizione in uso: quella comune alle pagine oppure «A cavallo» o «Scala» su tutto il progetto.
  String layoutMode;

  /// Disposizione delle pagine che non ne hanno una propria (`page_default_mode`, `page_mode` nel progetto).
  String pageMode;
  String mosaicStyle;
  String filmStyle;
  String treeStyle;
  int polaroidShadow;
  int polaroidDepth;
  int layoutSeed;
  final List<PageLayout?> pageLayouts;
  final List<bool?> pageSeams;
  final List<bool?> pageLocks;

  /// Sfondi propri delle pagine (`page_bgs`: null = quello comune).
  final List<Map<String, Object?>?> pageBgs;

  /// Sfondo comune: modo, colori, verso, foto sfocata (null = invariato rispetto al progetto).
  CanvasState Function(CanvasState)? _sfondoComune;

  /// Elementi per uid, nell'ordine in cui sono entrati nella scena.
  final Map<int, PhotoItem> photos;
  final Map<int, TextItem> texts;
  final Map<int, ShapeItem> shapes;
  final Map<int, CaptionItem> captions;

  Scene(Snapshot s, this.ctx)
    : _base = s.canvas,
      frameW = s.canvas.frameW,
      frameH = s.canvas.frameH,
      numFrames = s.canvas.numFrames,
      gap = s.canvas.gap,
      margin = s.canvas.margin,
      layoutMode = s.canvas.layoutMode,
      pageMode = s.canvas.pageMode,
      mosaicStyle = s.canvas.mosaicStyle,
      filmStyle = s.canvas.filmStyle,
      treeStyle = s.canvas.treeStyle,
      polaroidShadow = s.canvas.polaroidShadow,
      polaroidDepth = s.canvas.polaroidDepth,
      layoutSeed = s.canvas.layoutSeed,
      pageLayouts = [...s.canvas.pageLayouts],
      pageSeams = [...s.canvas.pageSeams],
      pageLocks = [...s.canvas.pageLocks],
      pageBgs = [...s.canvas.pageBgs],
      photos = {for (final p in s.items) p.uid: p},
      texts = {for (final t in s.texts) t.uid: t},
      shapes = {for (final sh in s.shapes) sh.uid: sh},
      captions = {for (final c in s.captions) c.uid: c} {
    ctx.observe(s.allElements);
    _convertiCopertina(s.canvas);
  }

  /// Progetti di prima (`_restore_snapshot`): la «Copertina a tutta pagina» accesa diventa la disposizione
  /// «Copertina» della pagina 1.
  void _convertiCopertina(CanvasState c) {
    if (!c.coverPage || isReel) return;
    if (pageLocked(0) || joined(0)) return;
    if (pageLayouts.isNotEmpty && pageLayouts[0] != null) return;
    if (pageLayouts.isEmpty) pageLayouts.add(null);
    pageLayouts[0] = PageLayout(LayoutModes.cover, null, {
      'gap': gap,
      'margin': margin,
      'shadow': 0,
      'depth': 0,
    });
  }

  /// Cambia lo sfondo comune nello snapshot che si produce (dopo le altre modifiche della tela).
  void cambiaSfondoComune(CanvasState Function(CanvasState) f) {
    final prima = _sfondoComune;
    _sfondoComune = prima == null ? f : (c) => f(prima(c));
  }

  Snapshot toSnapshot({CanvasState Function(CanvasState)? canvas}) {
    final extra = {
      ..._base.extra,
      'page_mode': pageMode,
      'page_bgs': [
        for (final b in pageBgs) b == null ? null : Map<String, Object?>.of(b),
      ],
    };
    var c = _base.copyWith(
      frameW: frameW,
      frameH: frameH,
      numFrames: numFrames,
      // Ogni pagina ha le sue foto: la tela continua, «Foto per pagina» e la copertina comune non ci sono più
      perFrame: true,
      perPage: 0,
      gap: gap,
      margin: margin,
      layoutMode: layoutMode,
      mosaicStyle: mosaicStyle,
      filmStyle: filmStyle,
      treeStyle: treeStyle,
      coverPage: false,
      polaroidShadow: polaroidShadow,
      polaroidDepth: polaroidDepth,
      layoutSeed: layoutSeed,
      pageLayouts: pageLayouts,
      pageSeams: pageSeams,
      pageLocks: pageLocks,
      extra: extra,
    );
    if (_sfondoComune != null) c = _sfondoComune!(c);
    if (canvas != null) c = canvas(c);
    c = c.copyWith(pageCounts: Snapshot.pageCountsSnapshot(c, photos.values));
    return Snapshot(
      canvas: c,
      items: photos.values.toList(),
      texts: texts.values.toList(),
      shapes: shapes.values.toList(),
      captions: captions.values.toList(),
    );
  }

  void notice(NoticeKind kind, [List<int> args = const []]) =>
      notices.add(Notice(kind, args));

  // ---------- Pagine (CollageScene) ----------
  bool joined(int k) =>
      0 <= k &&
      k < numFrames - 1 &&
      k < pageSeams.length &&
      (pageSeams[k] ?? false);

  bool pageLocked(int k) =>
      0 <= k &&
      k < numFrames &&
      k < pageLocks.length &&
      (pageLocks[k] ?? false);

  bool anyPageLocked() {
    for (var k = 0; k < numFrames; k++) {
      if (pageLocked(k)) return true;
    }
    return false;
  }

  List<(int, int)> seamGroups() {
    final groups = <(int, int)>[];
    var start = 0;
    for (var k = 0; k < numFrames; k++) {
      if (!joined(k)) {
        groups.add((start, k));
        start = k + 1;
      }
    }
    return groups;
  }

  (int, int) groupOf(int k) =>
      seamGroups().firstWhere((g) => g.$1 <= k && k <= g.$2);

  /// `_set_frames_silently`.
  /// Pagine al massimo: un reel ne ha una sola.
  int get maxPages => isReel ? 1 : pagineMassime;

  /// Progetto reel (una pagina, niente copertina).
  bool get isReel => _base.projectType == 'reel';

  /// Mai oltre [maxPages] (`_set_frames_silently`).
  void setFramesSilently(int frames) =>
      numFrames = frames.clamp(1, maxPages).toInt();

  /// Elenchi con un valore per pagina, da tenere allineati alle pagine (`_page_lists`).
  List<List<Object?>> get pageLists => [
    pageLayouts,
    pageSeams,
    pageLocks,
    pageBgs,
  ];

  /// `_trim_page_lists_to_frames`: toglie le impostazioni delle pagine che non ci sono più.
  void trimPageListsToFrames() {
    final n = numFrames;
    for (final values in pageLists) {
      if (values.length > n) values.removeRange(n, values.length);
    }
    final s = n - 1 < 0 ? 0 : n - 1;
    if (pageSeams.length > s) pageSeams.removeRange(s, pageSeams.length);
    trimPageLists();
  }

  /// «A cavallo» o «Scala» su tutto il progetto, se accese: allora le pagine seguono loro (`_canvas_mode`).
  String? get canvasMode =>
      LayoutModes.crossPage.contains(layoutMode) ? layoutMode : null;

  /// Disposizione delle pagine che non ne hanno una propria (`_default_page_mode`).
  String get defaultPageMode => canvasMode == null ? layoutMode : pageMode;

  /// Il gruppo di pagine «a cavallo» della pagina k: (prima, ultima); da sola è (k, k) (`_page_group`).
  (int, int) pageGroup(int k) {
    for (final g in seamGroups()) {
      if (g.$1 <= k && k <= g.$2) return g;
    }
    return (k, k);
  }

  /// Pagina di una foto: quella in cui si trova (fuori dalla tela, la più vicina) (`_photo_page`).
  int photoPage(PhotoItem p) => pageOf(p).clamp(0, numFrames - 1).toInt();

  /// Foto ordinate di ogni pagina, {pagina: foto nell'ordine della disposizione} (`_layout_page_map`).
  Map<int, List<PhotoItem>> layoutPageMap([List<PhotoItem>? photos]) {
    final out = <int, List<PhotoItem>>{};
    for (final p in photos ?? layoutPhotos()) {
      out.putIfAbsent(photoPage(p), () => []).add(p);
    }
    return out;
  }

  /// `_trim_page_lists`: toglie i None in fondo.
  void trimPageLists() {
    for (final values in pageLists) {
      while (values.isNotEmpty && values.last == null) {
        values.removeLast();
      }
    }
  }

  /// `values.extend([None] * (n - len(values)))`.
  static void padTo(List<Object?> values, int n) {
    while (values.length < n) {
      values.add(null);
    }
  }

  // ---------- Elementi ----------
  /// Foto nell'ordine di disposizione (`get_canvas_photos`).
  List<PhotoItem> canvasPhotos() => Snapshot.sortPhotos(photos.values);

  List<TextItem> canvasTexts() =>
      texts.values.toList()..sort((a, b) => a.uid.compareTo(b.uid));

  List<ShapeItem> canvasShapes() =>
      shapes.values.toList()..sort((a, b) => a.uid.compareTo(b.uid));

  /// `get_canvas_captions`.
  List<CaptionItem> canvasCaptions() =>
      captions.values.toList()..sort((a, b) => a.uid.compareTo(b.uid));

  /// `_all_elements`: foto, testi, sottotitoli, forme.
  List<CanvasElement> allElements() => [
    ...canvasPhotos(),
    ...canvasTexts(),
    ...canvasCaptions(),
    ...canvasShapes(),
  ];

  /// Foto ordinate dalla disposizione: tutte tranne le libere e quelle delle pagine bloccate.
  List<PhotoItem> layoutPhotos() => [
    for (final p in canvasPhotos())
      if (!p.free && !p.pageLocked) p,
  ];

  PhotoItem photo(int uid) => photos[uid]!;

  void put(CanvasElement e) {
    switch (e) {
      case PhotoItem():
        photos[e.uid] = e;
      case TextItem():
        texts[e.uid] = e;
      case ShapeItem():
        shapes[e.uid] = e;
      case CaptionItem():
        captions[e.uid] = e;
    }
  }

  void remove(CanvasElement e) {
    switch (e) {
      case PhotoItem():
        photos.remove(e.uid);
      case TextItem():
        texts.remove(e.uid);
      case ShapeItem():
        shapes.remove(e.uid);
      case CaptionItem():
        captions.remove(e.uid);
    }
  }

  /// Versione attuale dell'elemento (gli elementi sono immutabili: si rilegge per uid).
  CanvasElement current(CanvasElement e) => switch (e) {
    PhotoItem() => photos[e.uid]!,
    TextItem() => texts[e.uid]!,
    ShapeItem() => shapes[e.uid]!,
    CaptionItem() => captions[e.uid]!,
  };

  void moveBy(CanvasElement e, double dx) {
    final c = current(e);
    put(c.withPosition(c.x + dx, c.y));
  }

  /// Ingombro in scena, rotazione inclusa (`_element_rect`).
  Rect elementRect(CanvasElement e) => switch (e) {
    PhotoItem() => e.cellRect,
    ShapeItem() => e.frameRect,
    TextItem() => () {
      final s = ctx.textSize(e);
      return Rect.rotated(e.x, e.y, s.w, s.h, e.rotation);
    }(),
    CaptionItem() => () {
      final s = ctx.captionSize(e);
      return Rect.rotated(e.x, e.y, s.w, s.h, e.rotation);
    }(),
  };

  /// Pagina di un elemento: `floor(x_centro / frame_w)` (`_page_of`).
  int pageOf(CanvasElement e) => (elementRect(e).centerX / frameW).floor();

  double maxZ() =>
      allElements().fold<double?>(
        null,
        (m, e) => m == null ? e.z : math.max(m, e.z),
      ) ??
      0.0;

  int newGroupId() =>
      allElements().fold<int>(0, (m, e) => math.max(m, e.group)) + 1;

  double sourceRatio(PhotoItem p) => p.sourceRatio(ctx.imageSize(p));

  /// `_spawn_photo_item`: livello e ordine di disposizione dopo tutte le foto già sulla tela.
  PhotoItem spawnPhoto(
    String path, {
    String? rel,
    MediaAsset? asset,
    bool? isVideo,
  }) {
    final existing = photos.values;
    final z =
        existing.fold<double?>(
          null,
          (m, p) => m == null ? p.z : math.max(m, p.z),
        ) ??
        0.0;
    final li =
        existing.fold<int?>(
          null,
          (m, p) => m == null ? p.layoutIndex : math.max(m, p.layoutIndex),
        ) ??
        0;
    final p = PhotoItem(
      uid: ctx.newPhotoUid(),
      path: path,
      rel: rel,
      asset: asset,
      z: z + 1.0,
      layoutIndex: li + 1,
      isVideo: isVideo ?? isVideoPath(path),
    );
    photos[p.uid] = p;
    return p;
  }

  static bool isVideoPath(String path) {
    final l = path.toLowerCase();
    return estensioniVideo.any(l.endsWith);
  }
}
