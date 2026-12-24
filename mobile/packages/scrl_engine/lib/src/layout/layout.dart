/// Disposizioni automatiche, portate 1:1 da `scrollr/window/layouts.py` (`LayoutMixin`).
///
/// Le funzioni lavorano su una [Scene] (copia di lavoro) e seguono passo per passo il Python:
/// stesso ordine delle operazioni in virgola mobile, `pyRound` dove il desktop usa `round()`,
/// `pySum` dove usa `sum()`, e lo stesso generatore casuale per Polaroid.
library;

import 'dart:math' as math;

import '../model/canvas_state.dart';
import '../model/context.dart';
import '../model/elements.dart';
import '../model/scene.dart';
import '../util/py.dart';
import '../util/py_random.dart';

/// «A cavallo»: parte minima di pagina che una foto occupa da ogni lato della giunzione.
const double seamKeep = 0.15;

/// Area minima di disposizione (`_safe_rect`).
const double minLayoutArea = 100.0;

/// Albero aureo: parte dello spazio rimasto presa da ogni foto (`GOLDEN`).
const double goldenShare = 0.618;

/// Albero: foto massime in una ricerca; oltre, l'area si divide prima a metà (`TREE_MAX`).
const int treeMax = 20;

/// `apply_auto_layout(mode, pages)`: ridispone le foto; ognuna resta nella pagina in cui si trova, e ogni pagina
/// usa le sue impostazioni. [mode]: disposizione comune a tutte le pagine (null = quella di adesso). [pages]: solo
/// queste pagine, con il loro gruppo «a cavallo» (null = tutte).
void applyAutoLayoutIn(Scene sc, [String? mode, Iterable<int>? pages]) {
  if (mode != null) {
    sc.layoutMode = mode;
    if (!LayoutModes.crossPage.contains(mode)) sc.pageMode = mode;
  }
  final photos = sc.layoutPhotos();
  if (photos.isEmpty) return;
  final cross = sc.canvasMode;
  // «A cavallo» e «Scala» attraversano tutte le pagine
  if (cross != null) pages = null;
  var byPage = cross != null
      ? <int, List<PhotoItem>>{}
      : sc.layoutPageMap(photos);
  final wanted = pages?.toSet();
  var groups = [
    for (final g in sc.seamGroups())
      if (!sc.pageLocked(g.$1) &&
          (wanted == null || wanted.any((f) => g.$1 <= f && f <= g.$2)))
        g,
  ];
  final todo = cross != null
      ? photos
      : [
          for (final (a, b) in groups)
            for (var f = a; f <= b; f++) ...?byPage[f],
        ];

  // Il bordo bianco "Polaroid" aggiunto in automatico (progetti vecchi) e le cornici Polaroid e Pellicola
  // si tolgono: le rimettono quelle disposizioni dove servono
  for (final p in todo) {
    final cur = sc.photo(p.uid);
    if (cur.autoBorder) {
      sc.put(cur.copyWith(borderWidth: 0.0, autoBorder: false));
    }
    final dopo = sc.photo(p.uid);
    if (dopo.frame.isNotEmpty) sc.put(dopo.copyWith(frame: ''));
  }

  final ctx = sc.ctx;
  if (cross == LayoutModes.seam) {
    if (sc.numFrames < 2 && !sc.isReel) {
      // "A cavallo" richiede almeno 2 pagine: le aggiunge e ricorda quante ce n'erano prima
      // (non in un reel, che ha una pagina sola)
      final frames = math.max(2, pyCeilDiv(photos.length, 4));
      ctx.seamAddedFrames = (sc.numFrames, frames);
      sc.setFramesSilently(frames);
      sc.notice(NoticeKind.seamAddedPages, [frames]);
    }
  } else if (ctx.seamAddedFrames != null) {
    // Si lascia "A cavallo": ripristina il numero di pagine originale, se non è stato cambiato a mano
    // (e se non toglie pagine bloccate)
    final (before, added) = ctx.seamAddedFrames!;
    ctx.seamAddedFrames = null;
    var lockedAfter = false;
    for (var k = before; k < added; k++) {
      if (sc.pageLocked(k)) lockedAfter = true;
    }
    if (sc.numFrames == added && !lockedAfter) {
      sc.setFramesSilently(before);
      byPage = sc.layoutPageMap(
        photos,
      ); // Le foto delle pagine tolte vanno nell'ultima
      groups = [
        for (final g in sc.seamGroups())
          if (!sc.pageLocked(g.$1)) g,
      ];
      sc.notice(NoticeKind.seamRestoredPages, [before]);
    }
  }
  final fw = sc.frameW.toDouble();
  if (cross != null) {
    // Tutta la tela continua, saltando le pagine bloccate
    final gap = sc.gap.toDouble();
    final margin = sc.margin.toDouble();
    for (final (run, chunk) in _freeStretches(sc, photos)) {
      final (a, b) = run;
      final area = _safeRect(
        _pagesRect(sc, a, b).adjusted(margin, margin, -margin, -margin),
      );
      final seams = [for (var k = a + 1; k <= b; k++) k * fw];
      if (cross == LayoutModes.stair) {
        _layoutStair(sc, chunk, area, seams);
      } else {
        _layoutSeam(sc, chunk, area, gap, seams);
      }
    }
    return;
  }
  for (final (a, b) in groups) {
    if (b > a) {
      // Pagine unite «a cavallo»: ognuna tiene la sua disposizione, si sposta solo il confine
      _layoutJoined(sc, byPage, a, b);
    } else if (byPage[a]?.isNotEmpty ?? false) {
      _layoutPage(sc, byPage[a]!, a);
    }
  }
  // L'ordine delle foto segue le pagine: la prima foto di ogni pagina è la sua prima
  final ordered = [for (final p in photos) sc.photo(p.uid)]
    ..sort((p, q) {
      final c = sc.photoPage(p).compareTo(sc.photoPage(q));
      if (c != 0) return c;
      final d = p.layoutIndex.compareTo(q.layoutIndex);
      return d != 0 ? d : p.uid.compareTo(q.uid);
    });
  for (var i = 0; i < ordered.length; i++) {
    if (ordered[i].layoutIndex != i) {
      sc.put(ordered[i].copyWith(layoutIndex: i));
    }
  }
}

/// `_relayout_keep`: ridispone tutte le pagine (ognuna con le sue impostazioni), se ci sono foto.
void relayoutKeep(Scene sc) {
  if (sc.photos.isNotEmpty) applyAutoLayoutIn(sc);
}

/// `_relayout_pages`: ridispone solo queste pagine (con il loro gruppo «a cavallo»), se ci sono foto.
void relayoutPages(Scene sc, Iterable<int> pages) {
  if (sc.photos.isNotEmpty) applyAutoLayoutIn(sc, null, pages);
}

/// Parte della pagina [k] occupata dalle foto: tutta tranne il margine, che la copertina non ha (`_page_area`).
Rect _pageArea(Scene sc, int k) {
  final s = pageSettings(sc, k);
  final rect = _pagesRect(sc, k, k);
  if (s.mode == LayoutModes.cover) return rect;
  return _safeRect(rect.adjusted(s.margin, s.margin, -s.margin, -s.margin));
}

/// Dispone le foto della pagina [k] con le sue impostazioni (`_layout_page`).
void _layoutPage(Scene sc, List<PhotoItem> photos, int k) {
  final s = pageSettings(sc, k);
  final area = _pageArea(sc, k);
  if (s.mode == LayoutModes.cover) {
    if (photos.length == 1) {
      _placeCover(sc, photos[0], k);
    } else {
      // Più foto: a tutta pagina, senza spazi
      _layoutGrid(sc, photos, area, 0.0);
    }
    return;
  }
  // Ogni pagina ha il suo caso: rifarne una non cambia le altre
  final pageRng = PyRandom.fromString('${s.seed ?? sc.layoutSeed}-$k');
  _layoutInRect(sc, s.mode, photos, area, s.gap, pageRng, s.style);
}

/// La foto di copertina: tutta la pagina [page], senza margini (`_place_cover`).
void _placeCover(Scene sc, PhotoItem p, int page) => _place(
  sc,
  p,
  (page * sc.frameW).toDouble(),
  0.0,
  sc.frameW.toDouble(),
  sc.frameH.toDouble(),
);

/// Impostazioni in uso nella pagina [k] (`_page_settings`): le sue, oppure quelle comuni a tutte le pagine.
/// [style] è null quando la pagina usa lo stile comune della sua disposizione.
({
  String mode,
  String? style,
  double gap,
  double margin,
  int shadow,
  int depth,
  int? seed,
})
pageSettings(Scene sc, int k) {
  final own = 0 <= k && k < sc.pageLayouts.length ? sc.pageLayouts[k] : null;
  final style = own?.style;
  return (
    mode: own?.mode ?? sc.defaultPageMode,
    // Uno stile vuoto vale come assente: la disposizione usa quello comune
    style: style != null && style.isNotEmpty ? style : null,
    gap: own?.gap ?? sc.gap.toDouble(),
    margin: own?.margin ?? sc.margin.toDouble(),
    shadow: own?.shadow ?? sc.polaroidShadow,
    depth: own?.depth ?? sc.polaroidDepth,
    seed: own?.seed,
  );
}

/// Stile in uso nella pagina [k] per la sua disposizione: il suo oppure quello comune (`_page_settings`).
String? pageStyle(Scene sc, int k) {
  final s = pageSettings(sc, k);
  return s.style ??
      switch (s.mode) {
        LayoutModes.mosaic => sc.mosaicStyle,
        LayoutModes.film => sc.filmStyle,
        LayoutModes.tree => sc.treeStyle,
        _ => null,
      };
}

Rect _pagesRect(Scene sc, int first, int last) {
  final fw = sc.frameW.toDouble();
  return Rect(first * fw, 0, (last - first + 1) * fw, sc.frameH.toDouble());
}

/// Tela continua con pagine bloccate: tratti di pagine libere consecutive, ognuno con la sua parte
/// di foto in proporzione alle pagine (`_free_stretches`).
List<((int, int), List<PhotoItem>)> _freeStretches(
  Scene sc,
  List<PhotoItem> photos,
) {
  final n = sc.numFrames;
  var runs = <(int, int)>[];
  int? start;
  for (var k = 0; k <= n; k++) {
    final free = k < n && !sc.pageLocked(k);
    if (free && start == null) {
      start = k;
    } else if (!free && start != null) {
      runs.add((start, k - 1));
      start = null;
    }
  }
  if (runs.isEmpty) {
    sc.setFramesSilently(n + 1);
    sc.notice(NoticeKind.addedPageForPhotos);
    runs = [(n, n)];
  }
  final total = runs.fold<int>(0, (s, r) => s + r.$2 - r.$1 + 1);
  final out = <((int, int), List<PhotoItem>)>[];
  var first = 0;
  var pages = 0;
  for (final r in runs) {
    pages += r.$2 - r.$1 + 1;
    final end = pyRound(photos.length * pages / total);
    if (end > first) out.add((r, photos.sublist(first, end)));
    first = end;
  }
  return out;
}

/// Quante foto vanno in ogni pagina per dividerne [n] (Ridistribuisci, `_page_photo_counts`): [perPage] per
/// pagina oppure, con 0, in parti uguali tra le pagine che ci sono. Le pagine bloccate non ne ricevono, una
/// copertina ne ha una.
List<int> pagePhotoCounts(Scene sc, int n, [int perPage = 0]) {
  int? fixedAt(int i) {
    if (sc.pageLocked(i)) return 0; // Pagina bloccata: non riceve altre foto
    if (pageSettings(sc, i).mode == LayoutModes.cover) return 1;
    return null;
  }

  void putExtra(List<int> counts, int extra) {
    // Le foto in più vanno nell'ultima pagina non bloccata, altrimenti in una pagina nuova
    final free = [
      for (var i = 0; i < counts.length; i++)
        if (!sc.pageLocked(i)) i,
    ];
    if (free.isNotEmpty) {
      counts[free.last] += extra;
    } else {
      counts.add(extra);
    }
  }

  if (perPage > 0) {
    final counts = <int>[];
    var left = n;
    while (left > 0 && counts.length < sc.maxPages) {
      final f = fixedAt(counts.length);
      final c = math.min(f ?? perPage, left);
      counts.add(c);
      left -= c;
    }
    if (left != 0 && counts.isNotEmpty) {
      putExtra(counts, left); // Raggiunto il massimo di pagine
    }
    return counts;
  }

  final frames = sc.numFrames;
  final counts = List<int?>.filled(frames, null);
  var left = n;
  for (var i = 0; i < frames; i++) {
    final f = fixedAt(i);
    if (f != null) {
      counts[i] = math.min(f, left);
      left -= counts[i]!;
    }
  }
  final free = [
    for (var i = 0; i < frames; i++)
      if (counts[i] == null) i,
  ];
  final out = <int>[];
  if (free.isNotEmpty) {
    // Le prime pagine libere prendono l'eccedenza (divmod di Python)
    final base = (left / free.length).floor();
    final extra = left - base * free.length;
    for (var j = 0; j < free.length; j++) {
      counts[free[j]] = base + (j < extra ? 1 : 0);
    }
    out.addAll(counts.map((c) => c!));
  } else {
    out.addAll(counts.map((c) => c!));
    if (left != 0) putExtra(out, left); // Tutte le pagine sono fissate
  }
  return out;
}

Rect _safeRect(Rect r) =>
    Rect(r.x, r.y, math.max(minLayoutArea, r.w), math.max(minLayoutArea, r.h));

/// `_place`: rotazione, cella (minimo 40), posizione; il riquadro ricordato si dimentica.
void _place(
  Scene sc,
  PhotoItem p,
  double x,
  double y,
  double w,
  double h, [
  double rotation = 0.0,
]) {
  sc.put(
    sc
        .photo(p.uid)
        .copyWith(
          rotation: rotation,
          w: w,
          h: h,
          x: x,
          y: y,
          savedCell: () => null,
        ),
  );
}

void _layoutInRect(
  Scene sc,
  String mode,
  List<PhotoItem> photos,
  Rect area,
  double gap,
  PyRandom rng, [
  String? style,
]) {
  // [style]: stile della disposizione propria di una pagina (mosaico, verso della pellicola, albero)
  if (photos.isEmpty) return;
  final proprio = style != null && style.isNotEmpty ? style : null;
  switch (mode) {
    case LayoutModes.mosaic:
      _layoutMosaic(sc, photos, area, gap, proprio ?? sc.mosaicStyle);
    case LayoutModes.justified:
      // Le righe di «A cavallo», senza giunzioni da attraversare
      _layoutSeam(sc, photos, area, gap, const []);
    case LayoutModes.tree:
      _layoutTree(sc, photos, area, gap, proprio ?? sc.treeStyle);
    case LayoutModes.bento:
      _layoutBento(sc, photos, area, gap, rng);
    case LayoutModes.stair:
      _layoutStair(sc, photos, area, const []);
    case LayoutModes.stripsH:
      _layoutStrips(sc, photos, area, gap, horizontal: true);
    case LayoutModes.stripsV:
      _layoutStrips(sc, photos, area, gap, horizontal: false);
    case LayoutModes.scatter:
      _layoutScatter(sc, photos, area, rng);
    case LayoutModes.film:
      _layoutFilm(sc, photos, area, gap, proprio ?? sc.filmStyle);
    default:
      _layoutGrid(sc, photos, area, gap);
  }
}

void _layoutGrid(Scene sc, List<PhotoItem> photos, Rect area, double gap) {
  // Numero ottimale di righe e colonne in base al rapporto dell'area
  final n = photos.length;
  if (n == 0) return;
  final cols = math.min(
    n,
    math.max(1, pyRound(math.sqrt(n * area.w / area.h))),
  );
  final rows = pyCeilDiv(n, cols);
  final rowH = (area.h - gap * (rows - 1)) / rows;
  var idx = 0;
  for (var r = 0; r < rows; r++) {
    final remaining = n - idx;
    final colsInRow = math.min(cols, pyCeilDiv(remaining, rows - r));
    final colW = (area.w - gap * (colsInRow - 1)) / colsInRow;
    for (var c = 0; c < colsInRow; c++) {
      _place(
        sc,
        photos[idx],
        area.x + c * (colW + gap),
        area.y + r * (rowH + gap),
        colW,
        rowH,
      );
      idx++;
    }
  }
}

void _layoutMosaic(
  Scene sc,
  List<PhotoItem> photos,
  Rect area,
  double gap,
  String style,
) {
  // Foto "Hero" in evidenza + griglia per le altre; la posizione dipende dallo stile scelto
  final portrait = area.h >= area.w;
  if (style == 'masonry') {
    _layoutMasonry(sc, photos, area, gap);
    return;
  }
  final hero = photos[0];
  final others = photos.sublist(1);
  if (others.isEmpty) {
    _place(sc, hero, area.x, area.y, area.w, area.h);
    return;
  }
  final x = area.x, y = area.y, w = area.w, h = area.h;

  if (style == 'two' && others.length >= 2) {
    final heroes = photos.sublist(0, 2);
    final restPhotos = photos.sublist(2);
    Rect rest;
    if (portrait) {
      final band = (h - gap) * 0.55;
      final half = (w - gap) / 2.0;
      _place(sc, heroes[0], x, y, half, band);
      _place(sc, heroes[1], x + half + gap, y, half, band);
      rest = Rect(x, y + band + gap, w, h - band - gap);
    } else {
      final band = (w - gap) * 0.55;
      final half = (h - gap) / 2.0;
      _place(sc, heroes[0], x, y, band, half);
      _place(sc, heroes[1], x, y + half + gap, band, half);
      rest = Rect(x + band + gap, y, w - band - gap, h);
    }
    _layoutGrid(sc, restPhotos, rest, gap);
    return;
  }

  if (style == 'center' && others.length >= 2) {
    final k = pyCeilDiv(others.length, 2);
    final first = others.sublist(0, k);
    final second = others.sublist(k);
    if (portrait) {
      final mid = (h - 2 * gap) * 0.56;
      final side = (h - 2 * gap - mid) / 2.0;
      _layoutGrid(sc, first, Rect(x, y, w, side), gap);
      _place(sc, hero, x, y + side + gap, w, mid);
      _layoutGrid(sc, second, Rect(x, y + side + mid + 2 * gap, w, side), gap);
    } else {
      final mid = (w - 2 * gap) * 0.56;
      final side = (w - 2 * gap - mid) / 2.0;
      _layoutGrid(sc, first, Rect(x, y, side, h), gap);
      _place(sc, hero, x + side + gap, y, mid, h);
      _layoutGrid(sc, second, Rect(x + side + mid + 2 * gap, y, side, h), gap);
    }
    return;
  }

  final where = const ['top', 'bottom', 'left', 'right'].contains(style)
      ? style
      : (portrait ? 'top' : 'left');
  Rect rest;
  if (where == 'top' || where == 'bottom') {
    final heroH = (h - gap) * 0.55;
    final restH = h - heroH - gap;
    if (where == 'top') {
      _place(sc, hero, x, y, w, heroH);
      rest = Rect(x, y + heroH + gap, w, restH);
    } else {
      _place(sc, hero, x, y + restH + gap, w, heroH);
      rest = Rect(x, y, w, restH);
    }
  } else {
    final heroW = (w - gap) * 0.55;
    final restW = w - heroW - gap;
    if (where == 'left') {
      _place(sc, hero, x, y, heroW, h);
      rest = Rect(x + heroW + gap, y, restW, h);
    } else {
      _place(sc, hero, x + restW + gap, y, heroW, h);
      rest = Rect(x, y, restW, h);
    }
  }
  _layoutGrid(sc, others, rest, gap);
}

void _layoutMasonry(Scene sc, List<PhotoItem> photos, Rect area, double gap) {
  // Colonne riempite a tutta altezza con foto di altezze diverse e giunzioni sfalsate
  final n = photos.length;
  var cols = math.min(n, math.max(1, pyRound(math.sqrt(n * area.w / area.h))));
  if (n >= 4) cols = math.max(2, cols);
  final colW = (area.w - gap * (cols - 1)) / cols;
  final columns = [for (var i = 0; i < cols; i++) <(PhotoItem, double)>[]];
  final heights = List<double>.filled(cols, 0.0);
  for (final p in photos) {
    final ratio = math.min(1.8, math.max(0.55, 1.0 / sc.sourceRatio(p)));
    final minH = heights.reduce(math.min);
    final c = heights.indexOf(minH);
    columns[c].add((p, ratio));
    heights[c] += ratio;
  }
  for (var c = 0; c < columns.length; c++) {
    final items = columns[c];
    if (items.isEmpty) continue;
    // Alterna foto alte e basse, sfasate tra colonne vicine, così le giunzioni non si allineano mai
    final weights = [
      for (var j = 0; j < items.length; j++)
        items[j].$2 * ((c + j) % 2 == 0 ? 1.3 : 0.77),
    ];
    final avail = area.h - gap * (items.length - 1);
    final total = pySum(weights);
    var cy = area.y;
    final cx = area.x + c * (colW + gap);
    for (var j = 0; j < items.length; j++) {
      final ph = avail * weights[j] / total;
      _place(sc, items[j].$1, cx, cy, colW, ph);
      cy += ph + gap;
    }
  }
}

void _layoutStrips(
  Scene sc,
  List<PhotoItem> photos,
  Rect area,
  double gap, {
  required bool horizontal,
}) {
  final n = photos.length;
  if (horizontal) {
    final rowH = (area.h - gap * (n - 1)) / n;
    for (var i = 0; i < n; i++) {
      _place(sc, photos[i], area.x, area.y + i * (rowH + gap), area.w, rowH);
    }
  } else {
    final colW = (area.w - gap * (n - 1)) / n;
    for (var i = 0; i < n; i++) {
      _place(sc, photos[i], area.x + i * (colW + gap), area.y, colW, area.h);
    }
  }
}

void _layoutScatter(Scene sc, List<PhotoItem> photos, Rect area, PyRandom rng) {
  // Polaroid: cartoncini bianchi con la striscia larga in basso, sparsi e leggermente inclinati
  // (inclinazione e spostamenti riproducibili tramite seed)
  final n = photos.length;
  final cols = math.max(1, math.sqrt(n * area.w / area.h).ceil());
  final rows = pyCeilDiv(n, cols);
  final cellW = area.w / cols;
  final cellH = area.h / rows;
  for (var i = 0; i < n; i++) {
    final r = i ~/ cols, c = i % cols;
    // Il cartoncino ha le proporzioni di una Polaroid (finestra quadrata) e sta nell'88% della cella
    final w = math.min(cellW * 0.88, cellH * 0.88 * polaroidRatio);
    final h = w / polaroidRatio;
    final jitterX = rng.uniform(-cellW * 0.08, cellW * 0.08);
    final jitterY = rng.uniform(-cellH * 0.08, cellH * 0.08);
    final x = area.x + c * cellW + (cellW - w) / 2.0 + jitterX;
    final y = area.y + r * cellH + (cellH - h) / 2.0 + jitterY;
    _place(sc, photos[i], x, y, w, h, rng.uniform(-7.5, 7.5));
    sc.put(sc.photo(photos[i].uid).copyWith(frame: 'polaroid'));
  }
}

/// «Pellicola» (`_layout_film`): strisce di fotogrammi attaccati, con le perforazioni, orizzontali o
/// verticali. Sceglie verso e numero di strisce che danno alle finestre le proporzioni più vicine a quelle
/// medie delle foto riempiendo il più possibile l'area; lo spazio tra le foto separa le strisce.
void _layoutFilm(
  Scene sc,
  List<PhotoItem> photos,
  Rect area,
  double gap,
  String style,
) {
  final n = photos.length;
  final target = math.exp(
    pySum([
          for (final p in photos)
            math.log(math.min(2.2, math.max(0.5, sc.sourceRatio(p)))),
        ]) /
        n,
  );
  (double, bool, int, double)? best;
  // [style]: 'horizontal', 'vertical' o 'auto' (sceglie il verso)
  final versi = switch (style) {
    'horizontal' => const [false],
    'vertical' => const [true],
    _ => const [false, true],
  };
  for (final vertical in versi) {
    final length = vertical ? area.h : area.w;
    final across = vertical ? area.w : area.h;
    // Proporzioni volute della finestra misurate lungo la striscia (lunghezza / spessore)
    final want = vertical ? 1.0 / target : target;
    for (var rows = 1; rows <= n; rows++) {
      final cols = pyCeilDiv(n, rows);
      final frameLen = length / cols;
      final avail = (across - gap * (rows - 1)) / rows;
      if (avail <= 0) continue;
      // Spessore della striscia: quello che dà la finestra voluta, se ci sta
      final thick = math.min(
        avail,
        frameLen / (want * (1.0 - 2.0 * filmBand) + 2.0 * filmSide),
      );
      final ratio =
          (frameLen - 2.0 * filmSide * thick) /
          ((1.0 - 2.0 * filmBand) * thick);
      final fill = (rows * thick + gap * (rows - 1)) / across;
      // Fotogrammi che mancano per completare le strisce (le più corte restano centrate)
      final empty = rows * cols - n;
      final score =
          (math.log(ratio / want)).abs() +
          (1.0 - fill) +
          0.5 * empty / (rows * cols);
      if (best == null || score < best.$1) {
        best = (score, vertical, rows, thick);
      }
    }
  }
  if (best == null) {
    _layoutGrid(sc, photos, area, gap);
    return;
  }
  final (_, vertical, rows, thick) = best;
  final length = vertical ? area.h : area.w;
  final across = vertical ? area.w : area.h;
  final cols = pyCeilDiv(n, rows);
  final frameLen = length / cols;
  final start = (across - rows * thick - gap * (rows - 1)) / 2.0;
  var idx = 0;
  for (var r = 0; r < rows; r++) {
    final count = pyCeilDiv(n - idx, rows - r);
    final off = start + r * (thick + gap);
    // Striscia più corta: un pezzo di pellicola centrato
    final lead = (cols - count) * frameLen / 2.0;
    for (var k = 0; k < count; k++) {
      final p = photos[idx];
      idx++;
      final pos = lead + k * frameLen;
      if (vertical) {
        _place(sc, p, area.x + off, area.y + pos, thick, frameLen);
      } else {
        _place(sc, p, area.x + pos, area.y + off, frameLen, thick);
      }
      sc.put(sc.photo(p.uid).copyWith(frame: vertical ? 'film_v' : 'film'));
    }
  }
}

/// «A cavallo»: righe giustificate su tutta l'area, con le proporzioni vere delle foto. Nessuno spazio
/// tra due foto cade vicino a una giunzione (`_layout_seam`). [seams] = x delle giunzioni da attraversare.
void _layoutSeam(
  Scene sc,
  List<PhotoItem> photos,
  Rect area,
  double gap, [
  List<double>? seams,
]) {
  final aspects = [
    for (final p in photos) math.min(2.2, math.max(0.5, sc.sourceRatio(p))),
  ];
  final wAvail = area.w, hAvail = area.h;

  // Numero di righe: quello che, a proporzioni intatte, riempie meglio l'altezza della tela
  (double, List<List<int>>, List<double>)? best;
  for (var r = 1; r <= math.min(photos.length, 8); r++) {
    final rows = splitRows(aspects, r);
    final heights = [
      for (final row in rows)
        (wAvail - gap * (row.length - 1)) /
            pySum([for (final i in row) aspects[i]]),
    ];
    // Troppe foto in una riga: solo gli spazi sono più larghi della pagina
    if (heights.any((h) => h <= 0)) continue;
    final score = math.log((pySum(heights) + gap * (r - 1)) / hAvail).abs();
    if (best == null || score < best.$1) best = (score, rows, heights);
  }
  if (best == null) {
    _layoutGrid(sc, photos, area, gap);
    return;
  }
  final (_, rows, heights) = best;
  final scale = (hAvail - gap * (rows.length - 1)) / pySum(heights);

  final fw = sc.frameW.toDouble();
  seams ??= [for (var k = 1; k < sc.numFrames; k++) k * fw];
  final keep = fw * seamKeep;
  var y = area.y;
  for (var ri = 0; ri < rows.length; ri++) {
    final row = rows[ri];
    final rowH = heights[ri] * scale;
    final totalA = pySum([for (final i in row) aspects[i]]);
    final inner = wAvail - gap * (row.length - 1);
    // Centri degli spazi tra le foto della riga
    final cuts = <double>[];
    var x = area.x;
    for (final i in row.sublist(0, row.length - 1)) {
      x += inner * aspects[i] / totalA;
      cuts.add(x + gap / 2.0);
      x += gap;
    }
    // Sposta gli spazi troppo vicini a una giunzione, senza rendere una foto troppo stretta
    final minW = rowH * 0.45;
    for (var j = 0; j < cuts.length; j++) {
      final c = cuts[j];
      final near = [
        for (final sx in seams)
          if ((c - sx).abs() < keep) sx,
      ];
      if (near.isEmpty) continue;
      final lo = (j > 0 ? cuts[j - 1] : area.x - gap / 2.0) + minW + gap;
      final hi =
          (j + 1 < cuts.length ? cuts[j + 1] : area.right + gap / 2.0) -
          minW -
          gap;
      final options = [
        for (final t in [near[0] - keep, near[0] + keep])
          if (lo <= t &&
              t <= hi &&
              !seams.any((sx) => (t - sx).abs() < keep - 0.5))
            t,
      ];
      if (options.isNotEmpty) {
        // `min(options, key=...)`: a parità vince il primo
        var scelta = options[0];
        for (final t in options.skip(1)) {
          if ((t - c).abs() < (scelta - c).abs()) scelta = t;
        }
        cuts[j] = scelta;
      }
    }
    final edges = [area.x - gap / 2.0, ...cuts, area.right + gap / 2.0];
    for (var k = 0; k < row.length; k++) {
      final left = edges[k] + gap / 2.0, right = edges[k + 1] - gap / 2.0;
      _place(sc, photos[row[k]], left, y, right - left, rowH);
    }
    y += rowH + gap;
  }
}

// ---------- Pagine unite «a cavallo» ----------
/// Posto di una foto in una pagina unita.
typedef _Posto = ({double x, double y, double w, double h});

/// Pagine [a]–[b] unite (`_layout_joined`): ognuna tiene le sue foto e la sua disposizione, e si sposta solo il
/// confine tra le due, così le foto sul bordo passano nella pagina accanto. Restano per la parte più grande nella
/// loro: la pagina di ogni foto non cambia quando si ridispone. Un video non passa mai. Accanto a una pagina
/// vuota il confine resta dov'è; se però le foto sono tutte in una pagina sola si stendono su tutto il gruppo.
void _layoutJoined(Scene sc, Map<int, List<PhotoItem>> byPage, int a, int b) {
  var pagine = {
    for (var f = a; f <= b; f++)
      if (byPage[f]?.isNotEmpty ?? false) f: byPage[f]!,
  };
  if (pagine.isEmpty) return;
  if (pagine.length == 1) {
    final page = pagine.keys.first;
    final photos = pagine.values.first;
    if (photos.length == 1) {
      final margin = _pageArea(sc, page).y;
      final area = _safeRect(
        _pagesRect(sc, a, b).adjusted(margin, margin, -margin, -margin),
      );
      _place(sc, photos[0], area.x, area.y, area.w, area.h);
      return;
    }
    final base = photos.length ~/ (b - a + 1);
    final extra = photos.length % (b - a + 1);
    pagine = {};
    var start = 0;
    for (var f = a; f <= b; f++) {
      final count = base + (f - a < extra ? 1 : 0);
      if (count > 0) pagine[f] = photos.sublist(start, start + count);
      start += count;
    }
  }
  final fw = sc.frameW.toDouble();
  final cells = <int, List<PhotoItem>>{};
  for (final MapEntry(key: f, value: photos) in pagine.entries) {
    _layoutPage(sc, photos, f);
    cells[f] = [for (final p in photos) sc.photo(p.uid)];
  }

  // Spostamento di ogni confine, {pagina prima: quanto}: verso destra passano le foto di quella pagina, verso
  // sinistra quelle della pagina dopo
  var shifts = <int, double>{};
  for (var f = a; f < b; f++) {
    if (!pagine.containsKey(f) || !pagine.containsKey(f + 1)) continue;
    final seam = (f + 1) * fw;
    final half = _seamGap(sc, f) / 2.0;
    shifts[f] = 0.0;
    for (final (side, page) in [(1.0, f), (-1.0, f + 1)]) {
      // Quanto si può spostare senza che una foto finisca con il centro nell'altra pagina
      var near = double.infinity;
      for (final s in _joinedSpots(sc, cells[page]!, shifts, page)) {
        near = math.min(near, side * (seam - s.x - s.w / 2.0));
      }
      final shift = math.min(fw * seamKeep, 0.8 * near);
      if (shift <= half + 1.0) continue; // Foto troppo strette
      final prova = {...shifts, f: side * shift};
      final posti = _joinedSpots(sc, cells[page]!, prova, page);
      if (_joinedFits(sc, cells[page]!, posti, page)) {
        shifts = prova;
        break;
      }
    }
  }

  // I confini di una pagina si influenzano: dove qualcosa non torna si riavvicinano alla giunzione
  var spots = <int, List<_Posto>>{};
  for (var turn = 0; ; turn++) {
    spots = {
      for (final f in pagine.keys) f: _joinedSpots(sc, cells[f]!, shifts, f),
    };
    final nearWrong = {
      for (final f in pagine.keys)
        if (!_joinedFits(sc, cells[f]!, spots[f]!, f))
          for (final k in [f - 1, f])
            if ((shifts[k] ?? 0.0) != 0.0) k,
    };
    if (nearWrong.isEmpty) break;
    for (final k in nearWrong) {
      shifts[k] = turn < 3 ? shifts[k]! / 2.0 : 0.0;
    }
  }
  for (final f in pagine.keys) {
    for (final (i, p) in cells[f]!.indexed) {
      final s = spots[f]![i];
      _place(sc, p, s.x, s.y, s.w, s.h, p.rotation);
    }
  }
}

/// Spazio tra le foto delle pagine unite [k] e [k]+1: una copertina non ha spazi (`_seam_gap`).
double _seamGap(Scene sc, int k) {
  double spazio(int f) {
    final s = pageSettings(sc, f);
    return s.mode == LayoutModes.cover ? 0.0 : s.gap;
  }

  return math.max(spazio(k), spazio(k + 1));
}

/// Posti delle foto della pagina [k] con i confini spostati di [shifts] (`_joined_spots`): quelli della sua
/// disposizione ([cells]) allargati o stretti in orizzontale, con gli stessi spazi.
List<_Posto> _joinedSpots(
  Scene sc,
  List<PhotoItem> cells,
  Map<int, double> shifts,
  int k,
) {
  final fw = sc.frameW.toDouble();
  final s = pageSettings(sc, k);
  final area = _pageArea(sc, k);
  final x0 = area.x, x1 = area.right;
  final prima = shifts[k - 1], dopo = shifts[k];
  final left = prima == null ? x0 : k * fw + prima + _seamGap(sc, k - 1) / 2.0;
  final right = dopo == null ? x1 : (k + 1) * fw + dopo - _seamGap(sc, k) / 2.0;
  if (s.mode == LayoutModes.scatter) {
    // Polaroid: si spostano senza deformarsi (se la pagina si stringe rimpiccioliscono)
    final q = math.max(1.0, right - left) / (x1 - x0);
    final size = math.min(1.0, q);
    return [
      for (final p in cells)
        (
          x: left + (p.x + p.w / 2.0 - x0) * q - p.w * size / 2.0,
          y: p.y + (p.h - p.h * size) / 2.0,
          w: p.w * size,
          h: p.h * size,
        ),
    ];
  }
  // Spazio tra una foto e l'altra della riga: nessuno nella copertina e lungo una striscia di pellicola
  final strip = cells.any((p) => p.frame == 'film');
  final gap = s.mode == LayoutModes.cover || strip ? 0.0 : s.gap;
  final q = math.max(1.0, right - left + gap) / (x1 - x0 + gap);
  return [
    for (final p in cells)
      (
        x: left + (p.x - x0) * q,
        y: p.y,
        w: math.max(PhotoItem.minCell, (p.w + gap) * q - gap),
        h: p.h,
      ),
  ];
}

/// I posti vanno bene per la pagina [k]: ogni foto ha il centro nella pagina e nessun video ne esce
/// (`_joined_fits`).
bool _joinedFits(Scene sc, List<PhotoItem> photos, List<_Posto> spots, int k) {
  final fw = sc.frameW.toDouble();
  final lo = k * fw, hi = (k + 1) * fw;
  for (final (i, p) in photos.indexed) {
    final s = spots[i];
    final center = s.x + s.w / 2.0;
    if (!(lo + 1.0 <= center && center <= hi - 1.0)) return false;
    if (p.isVideo) {
      final r = Rect.rotated(s.x, s.y, s.w, s.h, p.rotation);
      if (r.left < lo - 0.5 || r.right > hi + 0.5) return false;
    }
  }
  return true;
}

/// Divide le foto (in ordine) in righe con somme di proporzioni il più possibile uguali (`_split_rows`).
List<List<int>> splitRows(List<double> aspects, int rows) {
  final n = aspects.length;
  final pre = <double>[0.0];
  for (final a in aspects) {
    pre.add(pre.last + a);
  }
  final target = pre.last / rows;
  final cost = [
    for (var k = 0; k <= rows; k++) List<double>.filled(n + 1, double.infinity),
  ];
  final back = [for (var k = 0; k <= rows; k++) List<int>.filled(n + 1, 0)];
  cost[0][0] = 0.0;
  for (var k = 1; k <= rows; k++) {
    for (var i = k; i <= n; i++) {
      for (var j = k - 1; j < i; j++) {
        final d = pre[i] - pre[j] - target;
        final c = cost[k - 1][j] + d * d;
        if (c < cost[k][i]) {
          cost[k][i] = c;
          back[k][i] = j;
        }
      }
    }
  }
  final bounds = <List<int>>[];
  var i = n;
  for (var k = rows; k > 0; k--) {
    final j = back[k][i];
    bounds.add([for (var t = j; t < i; t++) t]);
    i = j;
  }
  return bounds.reversed.toList();
}

// ---------- Albero ----------

/// Albero di divisioni di `_best_tree`: una foglia è l'indice di una foto, un nodo divide il riquadro in due.
sealed class _Albero {
  const _Albero();
}

class _Foglia extends _Albero {
  final int i;
  const _Foglia(this.i);
}

/// [affiancate] = verso "h" (una accanto all'altra), altrimenti "v" (una sopra l'altra); [al] e [ar] sono le
/// proporzioni (larghezza/altezza) delle due parti.
class _Nodo extends _Albero {
  final bool affiancate;
  final _Albero sinistra, destra;
  final double al, ar;
  const _Nodo(this.affiancate, this.sinistra, this.destra, this.al, this.ar);
}

/// Candidato di un tratto di foto: costo, proporzioni del riquadro, albero.
typedef _Candidato = (double, double, _Albero);

/// Risultati già calcolati (come `lru_cache(maxsize=64)` del desktop): la chiave è proporzioni + forma.
final Map<String, _Albero?> _cacheAlberi = {};
const int _cacheAlberiMassimo = 64;

/// `_best_tree`: albero di divisioni per le foto (in ordine) con proporzioni [aspects], per un'area di
/// proporzioni [target]. Per ogni tratto di foto tiene, per ogni gruppo di proporzioni, l'albero coi riquadri
/// più simili (misure in proporzione al numero di foto); alla fine sceglie il più vicino alla forma dell'area.
_Albero? _bestTree(List<double> aspects, double target) {
  final chiave = '${aspects.join(',')}|$target';
  if (_cacheAlberi.containsKey(chiave)) {
    // Usato di recente: torna in fondo, così esce per ultimo
    final t = _cacheAlberi.remove(chiave);
    _cacheAlberi[chiave] = t;
    return t;
  }
  final t = _calcolaAlbero(aspects, target);
  if (_cacheAlberi.length >= _cacheAlberiMassimo) {
    _cacheAlberi.remove(_cacheAlberi.keys.first);
  }
  _cacheAlberi[chiave] = t;
  return t;
}

_Albero? _calcolaAlbero(List<double> aspects, double target) {
  final n = aspects.length;
  // Finezza dei gruppi di proporzioni
  final step = n <= 16 ? 3.0 : (n <= 24 ? 2.0 : 1.5);
  // cand[i][j]: candidati del tratto di foto [i, j)
  final cand = [
    for (var i = 0; i <= n; i++) List<List<_Candidato>?>.filled(n + 1, null),
  ];
  for (var i = 0; i < n; i++) {
    cand[i][i + 1] = [(0.0, aspects[i], _Foglia(i))];
  }
  for (var length = 2; length <= n; length++) {
    for (var i = 0; i <= n - length; i++) {
      final j = i + length;
      // Mappa ordinata per inserimento, come il dict di Python (a parità vince il primo)
      final best = <int, _Candidato>{};
      for (var k = i + 1; k < j; k++) {
        final want = math.log((k - i) / (j - k));
        for (final (cl, al, tl) in cand[i][k]!) {
          for (final (cr, ar, tr) in cand[k][j]!) {
            for (final affiancate in const [true, false]) {
              final double a, share;
              if (affiancate) {
                a = al + ar;
                share = math.log(al / ar);
              } else {
                a = al * ar / (al + ar);
                share = math.log(ar / al);
              }
              if (!(0.125 < a && a < 8.0)) continue;
              final cost = cl + cr + (share - want).abs();
              final key = pyRound(math.log(a) * step);
              final prima = best[key];
              if (prima == null || cost < prima.$1) {
                best[key] = (cost, a, _Nodo(affiancate, tl, tr, al, ar));
              }
            }
          }
        }
      }
      cand[i][j] = best.values.toList();
    }
  }
  final finali = cand[0][n]!;
  if (finali.isEmpty) return null;
  double punteggio(_Candidato c) =>
      2.0 * (math.log(c.$2 / target)).abs() + 0.35 * c.$1;
  // `min(..., key=...)`: a parità vince il primo
  var root = finali.first;
  var migliore = punteggio(root);
  for (final c in finali.skip(1)) {
    final v = punteggio(c);
    if (v < migliore) {
      root = c;
      migliore = v;
    }
  }
  return root.$3;
}

/// «Albero» (`_layout_tree`): la pagina si divide in due (affiancate o una sopra l'altra), ogni parte ancora in
/// due, fino a una foto per riquadro. Tra le divisioni che tengono l'ordine delle foto sceglie quella con la forma
/// più vicina all'area e i riquadri di misure più simili. [style] 'golden' = spirale aurea.
void _layoutTree(
  Scene sc,
  List<PhotoItem> photos,
  Rect area,
  double gap,
  String style,
) {
  if (style == TreeStyles.golden) {
    _layoutGolden(sc, photos, area, gap);
    return;
  }
  final n = photos.length;
  if (n > treeMax) {
    // Troppe foto per cercare tra tutte le divisioni: l'area si taglia a metà sul lato lungo,
    // in proporzione al numero di foto, finché ogni parte ne ha al massimo [treeMax]
    final k = n ~/ 2;
    final x = area.x, y = area.y, w = area.w, h = area.h;
    if (w >= h) {
      final lw = (w - gap) * k / n;
      _layoutTree(
        sc,
        photos.sublist(0, k),
        Rect(x, y, lw, h),
        gap,
        TreeStyles.balanced,
      );
      _layoutTree(
        sc,
        photos.sublist(k),
        Rect(x + lw + gap, y, w - lw - gap, h),
        gap,
        TreeStyles.balanced,
      );
    } else {
      final lh = (h - gap) * k / n;
      _layoutTree(
        sc,
        photos.sublist(0, k),
        Rect(x, y, w, lh),
        gap,
        TreeStyles.balanced,
      );
      _layoutTree(
        sc,
        photos.sublist(k),
        Rect(x, y + lh + gap, w, h - lh - gap),
        gap,
        TreeStyles.balanced,
      );
    }
    return;
  }
  final aspects = [
    for (final p in photos)
      pyRoundTo(math.min(2.2, math.max(0.5, sc.sourceRatio(p))), 3),
  ];
  final tree = _bestTree(aspects, pyRoundTo(area.w / area.h, 3));
  if (tree == null) {
    _layoutGrid(sc, photos, area, gap);
    return;
  }
  _placeTree(sc, photos, tree, area.x, area.y, area.w, area.h, gap);
}

void _placeTree(
  Scene sc,
  List<PhotoItem> photos,
  _Albero t,
  double x,
  double y,
  double w,
  double h,
  double gap,
) {
  switch (t) {
    case _Foglia(:final i):
      _place(sc, photos[i], x, y, w, h);
    case _Nodo(
      :final affiancate,
      :final sinistra,
      :final destra,
      :final al,
      :final ar,
    ):
      if (affiancate) {
        final lw = (w - gap) * al / (al + ar);
        _placeTree(sc, photos, sinistra, x, y, lw, h, gap);
        _placeTree(sc, photos, destra, x + lw + gap, y, w - lw - gap, h, gap);
      } else {
        final lh = (h - gap) * ar / (al + ar); // Altezze in proporzione a 1/a
        _placeTree(sc, photos, sinistra, x, y, w, lh, gap);
        _placeTree(sc, photos, destra, x, y + lh + gap, w, h - lh - gap, gap);
      }
  }
}

/// Albero aureo (`_layout_golden`): ogni foto prende il 61,8% dello spazio rimasto, girando a spirale (in alto,
/// a destra, in basso, a sinistra; sulle pagine orizzontali si parte da sinistra). Con molte foto la spirale si
/// ferma prima e le ultime si dividono lo spazio rimasto con l'albero equilibrato.
void _layoutGolden(Scene sc, List<PhotoItem> photos, Rect area, double gap) {
  final n = photos.length;
  var x = area.x, y = area.y, w = area.w, h = area.h;
  final steps = n <= 5 ? n - 1 : (n <= 7 ? 2 : 1);
  final sides = h >= w
      ? const ['top', 'right', 'bottom', 'left']
      : const ['left', 'top', 'right', 'bottom'];
  for (var i = 0; i < steps; i++) {
    final side = sides[i % 4];
    if (side == 'top' || side == 'bottom') {
      final ph = (h - gap) * goldenShare;
      _place(sc, photos[i], x, side == 'top' ? y : y + h - ph, w, ph);
      if (side == 'top') y += ph + gap;
      h -= ph + gap;
    } else {
      final pw = (w - gap) * goldenShare;
      _place(sc, photos[i], side == 'left' ? x : x + w - pw, y, pw, h);
      if (side == 'left') x += pw + gap;
      w -= pw + gap;
    }
  }
  final rest = photos.sublist(steps);
  if (rest.length == 1) {
    _place(sc, rest[0], x, y, w, h);
  } else {
    _layoutTree(
      sc,
      rest,
      Rect(x, y, math.max(1.0, w), math.max(1.0, h)),
      gap,
      TreeStyles.balanced,
    );
  }
}

// ---------- Bento ----------

/// «Bento» (`_layout_bento`): una griglia di celle quasi quadrate, circa 1,6 celle per foto. La prima foto prende
/// 2×2 celle, le orizzontali 2×1, le verticali 1×2 e le altre 1×1 (a caso col seme, finché le celle bastano); le
/// celle rimaste vuote allargano i riquadri vicini.
void _layoutBento(
  Scene sc,
  List<PhotoItem> photos,
  Rect area,
  double gap,
  PyRandom rng,
) {
  final n = photos.length;
  if (n == 1) {
    _place(sc, photos[0], area.x, area.y, area.w, area.h);
    return;
  }
  final ratio = area.w / area.h;
  (double, int, int)? best;
  for (var cols = 2; cols < 41; cols++) {
    final rows = math.max(1, pyRound(cols / ratio));
    final cells = cols * rows;
    if (cells < n) continue;
    final score = (cells - 1.6 * n).abs();
    if (best == null || score < best.$1) best = (score, cols, rows);
  }
  if (best == null) {
    _layoutGrid(sc, photos, area, gap);
    return;
  }
  final (_, cols, rows) = best;
  final grid = [for (var r = 0; r < rows; r++) List<int?>.filled(cols, null)];
  final tiles = <List<int>>[]; // [colonna, riga, larghezza, altezza] in celle
  var extra = cols * rows - n; // Celle in più da dare ai riquadri grandi

  bool fits(int c, int r, int tw, int th) {
    if (c + tw > cols || r + th > rows) return false;
    for (var rr = r; rr < r + th; rr++) {
      for (var cc = c; cc < c + tw; cc++) {
        if (grid[rr][cc] != null) return false;
      }
    }
    return true;
  }

  void mark(int i, int c, int r, int tw, int th) {
    for (var rr = r; rr < r + th; rr++) {
      for (var cc = c; cc < c + tw; cc++) {
        grid[rr][cc] = i;
      }
    }
  }

  List<(int, int)> buchi() => [
    for (var r = 0; r < rows; r++)
      for (var c = 0; c < cols; c++)
        if (grid[r][c] == null) (c, r),
  ];

  for (var i = 0; i < n; i++) {
    final (c, r) = buchi().first; // Prima cella libera, riga per riga
    final a = sc.sourceRatio(photos[i]);
    final options = <(int, int)>[];
    if (i == 0) options.add((2, 2));
    // Le celle in più si spendono lungo tutta la pagina, non solo in cima
    if (rng.random() < math.min(1.0, 1.6 * extra / math.max(1, n - i))) {
      if (a >= 1.15) {
        options.add((2, 1));
      } else if (a <= 0.87) {
        options.add((1, 2));
      } else {
        options.addAll(rng.sample(const [(2, 1), (1, 2)], 2));
      }
    }
    options.add((1, 1));
    // Come il `for … break` di Python: la prima che entra, altrimenti l'ultima (1×1)
    var (tw, th) = options.last;
    for (final (ow, oh) in options) {
      if (ow * oh - 1 <= extra && fits(c, r, ow, oh)) {
        (tw, th) = (ow, oh);
        break;
      }
    }
    mark(i, c, r, tw, th);
    tiles.add([c, r, tw, th]);
    extra -= tw * th - 1;
  }

  // Celle rimaste vuote: allarga un riquadro vicino che ci entra senza scavalcarne altri
  var holes = buchi();
  while (holes.isNotEmpty) {
    var progress = false;
    for (final (c, r) in holes) {
      for (var i = 0; i < tiles.length; i++) {
        final [tc, tr, tw, th] = tiles[i];
        List<int>? grow;
        if (tc + tw == c && tr <= r && r < tr + th && fits(c, tr, 1, th)) {
          grow = [tc, tr, tw + 1, th, c, tr, 1, th]; // Verso destra
        } else if (tr + th == r &&
            tc <= c &&
            c < tc + tw &&
            fits(tc, r, tw, 1)) {
          grow = [tc, tr, tw, th + 1, tc, r, tw, 1]; // Verso il basso
        } else if (tc == c + 1 &&
            tr <= r &&
            r < tr + th &&
            fits(c, tr, 1, th)) {
          grow = [c, tr, tw + 1, th, c, tr, 1, th]; // Verso sinistra
        } else if (tr == r + 1 &&
            tc <= c &&
            c < tc + tw &&
            fits(tc, r, tw, 1)) {
          grow = [tc, r, tw, th + 1, tc, r, tw, 1]; // Verso l'alto
        }
        if (grow != null) {
          tiles[i] = grow.sublist(0, 4);
          mark(i, grow[4], grow[5], grow[6], grow[7]);
          progress = true;
          break;
        }
      }
      if (progress) break;
    }
    holes = buchi();
    if (!progress) {
      // Non dovrebbe capitare: meglio una griglia che dei buchi
      _layoutGrid(sc, photos, area, gap);
      return;
    }
  }

  final cw = (area.w - gap * (cols - 1)) / cols;
  final ch = (area.h - gap * (rows - 1)) / rows;
  for (var i = 0; i < n; i++) {
    final [c, r, tw, th] = tiles[i];
    _place(
      sc,
      photos[i],
      area.x + c * (cw + gap),
      area.y + r * (ch + gap),
      tw * cw + (tw - 1) * gap,
      th * ch + (th - 1) * gap,
    );
  }
}

// ---------- Scala ----------

/// «Scala» (`_layout_stair`): foto accavallate di un terzo che scendono in diagonale. Su più pagine ogni pagina
/// ha la sua discesa e l'ultima foto di ogni pagina passa nella successiva; su una pagina sola la discesa va
/// dall'angolo in alto a sinistra a quello in basso a destra. Le foto dopo stanno sopra.
void _layoutStair(
  Scene sc,
  List<PhotoItem> photos,
  Rect area,
  List<double> seams,
) {
  final n = photos.length;
  final x = area.x, y = area.y, w = area.w, h = area.h;
  if (n == 1) {
    final pw = w * 0.7, ph = h * 0.7;
    _place(sc, photos[0], x + (w - pw) / 2.0, y + (h - ph) / 2.0, pw, ph);
    return;
  }
  // Gradini di ogni discesa
  final per = math.max(2, pyCeilDiv(n, seams.length + 1));
  final dx = w / (n + 0.5);
  final pw = 1.5 * dx;
  for (var i = 0; i < n; i++) {
    final p = photos[i];
    final ph = math.min(
      h * 0.7,
      pw / math.min(1.7, math.max(0.6, sc.sourceRatio(p))),
    );
    final step = (i % per) / (per - 1);
    _place(sc, p, x + i * dx, y + (h - ph) * step, pw, ph);
  }
  // Le foto dopo coprono quelle prima: si riusano i loro piani, in ordine
  final piani = [for (final p in photos) sc.photo(p.uid).z]..sort();
  for (var i = 0; i < n; i++) {
    sc.put(sc.photo(photos[i].uid).copyWith(z: piani[i]));
  }
}
