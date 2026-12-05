/// Nome breve di una modifica tra due stati, portato da `HistoryMixin._describe_change`
/// (`scrollr/window/history.py`). Il motore restituisce un nome strutturato: il testo
/// («Foto spostata», «3 forme eliminate»…) lo compone l'app dai file `.arb`.
library;

import '../model/json_read.dart';
import '../model/sfondo.dart';
import '../model/snapshot.dart';
import '../util/py.dart';

/// Tipo di elemento della tela (per l'accordo: spostata/spostato).
enum ElementKind { photo, text, shape, caption }

enum ChangeKind {
  /// Primo passaggio: nome scelto da chi apre la cronologia (`HistoryStart`).
  start,
  pageDuplicated,
  pageAdded,
  pageDeleted,
  photosReplaced,
  elementsChanged,

  /// [ChangeLabel.count] elementi aggiunti, tutti di tipo [ChangeLabel.element] (null = tipi diversi).
  added,
  removed,

  /// Pagine: [ChangeLabel.from] → [ChangeLabel.to].
  pagesCount,
  pageFormat,

  /// Disposizione: [ChangeLabel.layoutMode].
  layout,
  mosaicStyle,
  filmStyle,

  /// Stile dell'«Albero» (`Stile albero`).
  treeStyle,

  polaroidShadow,
  polaroidDepth,
  photosShuffled,
  pageLocks,
  pageSeams,

  /// Disposizione propria della pagina [ChangeLabel.to] (da 1): [ChangeLabel.layoutMode] (`Pagina N: Griglia`).
  pageLayout,

  /// La pagina [ChangeLabel.to] torna alle impostazioni comuni.
  pageCommonSettings,

  /// Stile della disposizione della pagina [ChangeLabel.to].
  pageStyle,

  /// Spaziatura della pagina [ChangeLabel.to].
  pageSpacing,

  /// Margine della pagina [ChangeLabel.to].
  pageMargin,

  /// Ombra e rilievo delle Polaroid della pagina [ChangeLabel.to].
  pagePolaroid,

  /// Altre impostazioni della pagina [ChangeLabel.to].
  pageSettings,

  /// Impostazioni di più pagine insieme (`Impostazioni delle pagine`).
  pagesSettings,

  /// Disposizione comune alle pagine (`page_mode`).
  commonLayout,
  spacing,
  margin,
  background,

  /// Sfondo proprio di una o più pagine (`page_bgs`).
  pageBackground,
  pageNumbers,
  swipeHint,
  exportName,
  convertedToReel,
  convertedToCarousel,
  modified,
  grouped,
  ungrouped,
  photoOrder,
  levelChanged,
  positionLock,

  /// [ChangeLabel.count] elementi spostati.
  movedMany,
  layoutUpdated,

  /// [ChangeLabel.count] elementi modificati.
  modifiedMany,

  /// Un elemento ([ChangeLabel.element]) spostato, ridimensionato o ruotato.
  moved,
  resized,
  rotated,
  textEdited,

  /// Frasi dei sottotitoli cambiate (`Sottotitoli modificati`).
  captionsEdited,
  photoColors,
  videoTrim,
  videoPoster,
  videoAudio,
  photoFraming,
  photoFree,
  photoInLayout,

  /// Stile di un elemento ([ChangeLabel.element]).
  style,
}

/// Nome strutturato di un passaggio della cronologia.
class ChangeLabel {
  final ChangeKind kind;
  final ElementKind? element;
  final int count;
  final int from;
  final int to;
  final String? layoutMode;

  /// Testo libero per [ChangeKind.start] (es. «Progetto aperto», già tradotto dall'app).
  final String? text;

  const ChangeLabel(
    this.kind, {
    this.element,
    this.count = 0,
    this.from = 0,
    this.to = 0,
    this.layoutMode,
    this.text,
  });

  @override
  bool operator ==(Object other) =>
      other is ChangeLabel &&
      other.kind == kind &&
      other.element == element &&
      other.count == count &&
      other.from == from &&
      other.to == to &&
      other.layoutMode == layoutMode &&
      other.text == text;

  @override
  int get hashCode =>
      Object.hash(kind, element, count, from, to, layoutMode, text);

  @override
  String toString() =>
      'ChangeLabel($kind, element: $element, count: $count, from: $from, to: $to, '
      'layoutMode: $layoutMode, text: $text)';
}

const _kinds = {
  'items': ElementKind.photo,
  'texts': ElementKind.text,
  'shapes': ElementKind.shape,
  'captions': ElementKind.caption,
};

Object? _get(Map<String, Object?> m, String k) => m[k];

Set<String> _diff(Map<String, Object?> a, Map<String, Object?> b) => {
  for (final k in {...a.keys, ...b.keys})
    if (!jsonEquals(_get(a, k), _get(b, k))) k,
};

/// `_describe_change(a, b)`.
ChangeLabel describeChange(Snapshot sa, Snapshot sb) {
  final a = sa.toJson(), b = sb.toJson();
  final ca = a['canvas']! as Map<String, Object?>,
      cb = b['canvas']! as Map<String, Object?>;
  final added = <ElementKind>[], removed = <ElementKind>[];
  final changed = <(ElementKind, Set<String>, Map<String, Object?>)>[];
  for (final e in _kinds.entries) {
    final before = {
      for (final s
          in ((a[e.key] ?? const []) as List).cast<Map<String, Object?>>())
        s['uid']: s,
    };
    final after = {
      for (final s
          in ((b[e.key] ?? const []) as List).cast<Map<String, Object?>>())
        s['uid']: s,
    };
    added.addAll([
      for (final u in after.keys)
        if (!before.containsKey(u)) e.value,
    ]);
    removed.addAll([
      for (final u in before.keys)
        if (!after.containsKey(u)) e.value,
    ]);
    for (final u in before.keys) {
      if (!after.containsKey(u)) continue;
      final d = _diff(before[u]!, after[u]!);
      if (d.isNotEmpty) changed.add((e.value, d, after[u]!));
    }
  }

  final fa = ca['num_frames']! as int, fb = cb['num_frames']! as int;
  if (fb == fa + 1) {
    return ChangeLabel(
      added.isNotEmpty ? ChangeKind.pageDuplicated : ChangeKind.pageAdded,
    );
  }
  if (fb == fa - 1) return const ChangeLabel(ChangeKind.pageDeleted);

  ChangeLabel countLabel(List<ElementKind> kinds, ChangeKind kind) =>
      ChangeLabel(
        kind,
        count: kinds.length,
        element: kinds.toSet().length > 1 ? null : kinds.first,
      );

  if (added.isNotEmpty && removed.isNotEmpty) {
    final sameKinds =
        added.toSet().length == 1 &&
        removed.toSet().length == 1 &&
        added.first == ElementKind.photo &&
        removed.first == ElementKind.photo;
    return ChangeLabel(
      sameKinds ? ChangeKind.photosReplaced : ChangeKind.elementsChanged,
    );
  }
  if (added.isNotEmpty) return countLabel(added, ChangeKind.added);
  if (removed.isNotEmpty) return countLabel(removed, ChangeKind.removed);

  if (fb != fa) return ChangeLabel(ChangeKind.pagesCount, from: fa, to: fb);
  // Disposizione comune e sfondi delle pagine con i valori in uso: il desktop li scrive sempre, un progetto di
  // prima non li ha finché il motore non lo riscrive
  final canvasDiff = _diff(
    {...ca, 'page_mode': sa.canvas.pageMode, 'page_bgs': sa.canvas.pageBgs},
    {...cb, 'page_mode': sb.canvas.pageMode, 'page_bgs': sb.canvas.pageBgs},
  );
  final canvasNames = <(Set<String>, ChangeKind)>[
    (
      {'project_type'},
      cb['project_type'] == 'reel'
          ? ChangeKind.convertedToReel
          : ChangeKind.convertedToCarousel,
    ),
    (
      {'ratio_index', 'frame_w', 'frame_h', 'custom_w', 'custom_h'},
      ChangeKind.pageFormat,
    ),
    ({'layout_mode'}, ChangeKind.layout),
    ({'mosaic_style'}, ChangeKind.mosaicStyle),
    ({'film_style'}, ChangeKind.filmStyle),
    ({'tree_style'}, ChangeKind.treeStyle),
    ({'polaroid_shadow'}, ChangeKind.polaroidShadow),
    ({'polaroid_depth'}, ChangeKind.polaroidDepth),
    ({'layout_seed'}, ChangeKind.photosShuffled),
    ({'page_locks'}, ChangeKind.pageLocks),
    ({'page_seams'}, ChangeKind.pageSeams),
    ({'page_layouts'}, ChangeKind.pageLayout),
    ({'page_mode'}, ChangeKind.commonLayout),
    ({'gap'}, ChangeKind.spacing),
    ({'margin'}, ChangeKind.margin),
    (
      {
        'bg_color',
        'bg_mode',
        'bg_color2',
        'bg_direction',
        'bg_blur_path',
        'bg_blur_asset',
        'bg_blur_amount',
        'bg_dim',
      },
      ChangeKind.background,
    ),
    ({'page_bgs'}, ChangeKind.pageBackground),
    (
      {
        'page_numbers',
        'page_number_format',
        'page_number_pos',
        'overlay_style',
      },
      ChangeKind.pageNumbers,
    ),
    ({'swipe_hint', 'swipe_text', 'swipe_pos'}, ChangeKind.swipeHint),
    ({'export_name'}, ChangeKind.exportName),
  ];
  for (final (keys, kind) in canvasNames) {
    if (canvasDiff.intersection(keys).isNotEmpty) {
      return switch (kind) {
        ChangeKind.layout => ChangeLabel(
          kind,
          layoutMode: cb['layout_mode'] as String?,
        ),
        ChangeKind.pageLayout => _describePageSettings(
          ca['page_layouts'],
          cb['page_layouts'],
        ),
        _ => ChangeLabel(kind),
      };
    }
  }

  if (changed.isEmpty) return const ChangeLabel(ChangeKind.modified);
  final allKeys = {for (final c in changed) ...c.$2};
  bool sub(Set<String> keys, Set<String> of) => keys.difference(of).isEmpty;
  if (allKeys.length == 1 && allKeys.first == 'group') {
    return ChangeLabel(
      changed.every((c) => truthyGroup(c.$3['group']))
          ? ChangeKind.grouped
          : ChangeKind.ungrouped,
    );
  }
  if (sub(allKeys, {'layout_index'})) {
    return const ChangeLabel(ChangeKind.photoOrder);
  }
  if (sub(allKeys, {'z'})) return const ChangeLabel(ChangeKind.levelChanged);
  if (sub(allKeys, {'locked'})) {
    return const ChangeLabel(ChangeKind.positionLock);
  }
  final moved = sub(allKeys, {'x', 'y'});
  if (changed.length > 1) {
    if (moved) return ChangeLabel(ChangeKind.movedMany, count: changed.length);
    if (allKeys.intersection({'w', 'h'}).isNotEmpty &&
        sub(allKeys, {'x', 'y', 'w', 'h', 'rotation', 'layout_index'})) {
      return const ChangeLabel(ChangeKind.layoutUpdated);
    }
    return ChangeLabel(ChangeKind.modifiedMany, count: changed.length);
  }
  final (kind, diff, _) = changed.first;
  if (moved) return ChangeLabel(ChangeKind.moved, element: kind);
  if (sub(diff, {'x', 'y', 'w', 'h'})) {
    return ChangeLabel(ChangeKind.resized, element: kind);
  }
  if (sub(diff, {'x', 'y', 'rotation'})) {
    return ChangeLabel(ChangeKind.rotated, element: kind);
  }
  if (diff.contains('phrases')) {
    return const ChangeLabel(ChangeKind.captionsEdited);
  }
  if (diff.contains('text')) return const ChangeLabel(ChangeKind.textEdited);
  if (diff.contains('adjust')) return const ChangeLabel(ChangeKind.photoColors);
  if (diff.contains('trim_start') || diff.contains('trim_end')) {
    return const ChangeLabel(ChangeKind.videoTrim);
  }
  if (diff.contains('poster')) return const ChangeLabel(ChangeKind.videoPoster);
  if (diff.contains('muted')) return const ChangeLabel(ChangeKind.videoAudio);
  if (sub(diff, {'inner_zoom', 'pan_x', 'pan_y', 'inner_rotation'})) {
    return const ChangeLabel(ChangeKind.photoFraming);
  }
  if (diff.contains('free')) {
    // Come il desktop: «Foto libera» se nello stato nuovo c'è almeno una foto libera
    final anyFree = (b['items']! as List).cast<Map<String, Object?>>().any(
      (s) => s['free'] == true,
    );
    return ChangeLabel(
      anyFree ? ChangeKind.photoFree : ChangeKind.photoInLayout,
    );
  }
  return ChangeLabel(ChangeKind.style, element: kind);
}

bool truthyGroup(Object? g) => g is num && g != 0;

/// `_describe_page_settings`: nome del passaggio quando cambiano le impostazioni di una o più pagine.
ChangeLabel _describePageSettings(Object? before, Object? after) {
  final b = before is List ? before : const <Object?>[];
  final a = after is List ? after : const <Object?>[];
  Map<String, Object?> at(List<Object?> l, int k) {
    final v = k < l.length ? l[k] : null;
    return v is Map && v.isNotEmpty ? asMap(v) : const {};
  }

  final n = b.length > a.length ? b.length : a.length;
  final pages = [
    for (var k = 0; k < n; k++)
      if (!jsonEquals(k < b.length ? b[k] : null, k < a.length ? a[k] : null))
        k,
  ];
  if (pages.length != 1) return const ChangeLabel(ChangeKind.pagesSettings);
  final k = pages.first;
  final old = at(b, k), neu = at(a, k);
  final keys = {
    for (final key in {...old.keys, ...neu.keys})
      if (!jsonEquals(old[key], neu[key])) key,
  };
  bool solo(Set<String> of) => keys.difference(of).isEmpty;
  if (neu.isEmpty) return ChangeLabel(ChangeKind.pageCommonSettings, to: k + 1);
  if (keys.contains('mode') || keys.contains('seed')) {
    final mode = neu['mode'];
    return ChangeLabel(
      ChangeKind.pageLayout,
      to: k + 1,
      layoutMode: mode is String ? mode : '',
    );
  }
  final kind = keys.contains('style')
      ? ChangeKind.pageStyle
      : solo({'gap'})
      ? ChangeKind.pageSpacing
      : solo({'margin'})
      ? ChangeKind.pageMargin
      : solo({'shadow', 'depth'})
      ? ChangeKind.pagePolaroid
      : ChangeKind.pageSettings;
  return ChangeLabel(kind, to: k + 1);
}
