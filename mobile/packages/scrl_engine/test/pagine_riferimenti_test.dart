import 'package:scrl_engine/scrl_engine.dart';
import 'package:test/test.dart';

import 'riferimenti_util.dart';

/// Azioni vere del desktop 1.15 su pagine e tela (`pagine.jsonl`), rifatte col motore e confrontate.
void main() {
  for (final caso in leggiJsonl('pagine.jsonl')) {
    final id = caso['id']! as String;
    test('pagine $id', () {
      final prima = StatoDesktop.fromJson(
        caso['prima']! as Map<String, Object?>,
      );
      final ctx = prima.contesto();
      var s = prima.snapshot;
      for (final azione in (caso['azioni']! as List).cast<List<Object?>>()) {
        s = esegui(
          s,
          azione[0]! as String,
          (azione[1]! as List).cast<Object?>(),
          ctx,
        ).snapshot;
      }
      final errori = confrontaStati(
        s,
        caso['dopo']! as Map<String, Object?>,
        prima.snapshot,
      );
      expect(errori, isEmpty, reason: '$id\n${errori.take(15).join('\n')}');
    });
  }
}

/// L'operazione del motore che corrisponde all'azione del desktop registrata dallo script.
EngineResult esegui(Snapshot s, String op, List<Object?> a, EngineContext ctx) {
  int i(int k) => a[k]! as int;
  List<int> l(int k) => (a[k]! as List).cast<int>();
  int? n(int k) => a.length > k ? a[k] as int? : null;
  return switch (op) {
    'insert' => insertPageAt(s, i(0), ctx),
    'duplicate' => duplicatePage(s, i(0), ctx),
    'delete' => deletePage(s, i(0), ctx),
    'move' => movePage(s, i(0), i(1), ctx),
    'reorder' => reorderPages(s, l(0), ctx),
    'lock' => setPageLock(s, i(0), a[1]! as bool, ctx),
    'join' => setPageJoined(s, i(0), a[1]! as bool, ctx),
    'page_layout' => setPageLayout(
      s,
      i(0),
      a[1] as String?,
      ctx,
      a.length > 2 ? a[2] as String? : null,
      n(3),
    ),
    'frames' => setNumFrames(s, i(0), ctx),
    'ratio' => setAspectRatio(s, i(0), ctx),
    'custom' => setCustomSize(s, i(0), i(1), ctx),
    'gap' => setPageSpacing(s, i(0), ctx, gap: i(1)),
    'margin' => setPageSpacing(s, i(0), ctx, margin: i(1)),
    'layout' => choosePageLayout(s, i(0), a[1]! as String, ctx, seed: n(2)),
    'canvas_mode' => toggleCanvasMode(s, a[0]! as String, ctx, seed: i(1)),
    'mosaic_style' => setPageStyle(
      s,
      i(0),
      LayoutModes.mosaic,
      a[1]! as String,
      ctx,
    ),
    'polaroid' => setPagePolaroidLook(s, i(0), ctx, shadow: i(1), depth: i(2)),
    'apply_all' => applyPageToAll(s, i(0), ctx),
    'redistribute' => redistributePhotos(s, ctx),
    'clear_page' => clearPage(s, i(0), ctx),
    'page_bg' => applicaSfondo(
      s,
      i(0),
      (_) => Sfondo(
        mode: a[1]! as String,
        color: parseArgb(a[2], 0),
        color2: parseArgb(a[3], 0),
        direction: a[4]! as String,
        blurPath: '',
        blurRel: null,
        blurAsset: null,
        blurAmount: i(5),
        dim: i(6),
      ),
    ),
    'bg_all' => applicaSfondoATutte(s, i(0)),
    'drop' => () {
      // Foto trascinata di dx e rilasciata: il motore riceve lo stato già spostato e quello di partenza
      final mosso = s.copyWith(
        items: [
          for (final p in s.items)
            p.uid == i(0) ? p.copyWith(x: p.x + i(1)) : p,
        ],
      );
      return photosDropped(mosso, [i(0)], ctx, prima: s);
    }(),
    'move_photos' => movePhotosToPage(s, l(0), i(1), ctx),
    'free' => toggleFree(s, l(0), ctx),
    'swap' => swapPhotos(s, i(0), i(1), ctx),
    _ => throw ArgumentError(op),
  };
}
