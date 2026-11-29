import 'dart:math' as math;

import 'package:scrl_engine/scrl_engine.dart';
import 'package:test/test.dart';

/// Proprietà delle disposizioni Giustificate, Albero, Bento, Scala e della «Copertina a tutta pagina»
/// (i rettangoli esatti del desktop sono in `disposizioni_test.dart`, casi da `genera_riferimenti.py`).

/// Proporzioni varie, come le foto di prova del desktop.
const _misure = [
  (600, 800),
  (800, 600),
  (600, 600),
  (960, 540),
  (540, 960),
  (600, 900),
  (900, 600),
  (1200, 400),
  (400, 1200),
  (750, 600),
];

EngineContext _ctx() => EngineContext(
  imageSize: (p) {
    final (w, h) = _misure[(p.uid - 1) % _misure.length];
    return (w: w, h: h);
  },
);

Snapshot _tela(
  int n, {
  int pagine = 1,
  int gap = 16,
  int margin = 24,
  bool perFrame = true,
  bool copertina = false,
  String stileAlbero = 'balanced',
  String tipo = 'carousel',
  List<bool?> bloccate = const [],
  List<bool?> unite = const [],
}) => Snapshot(
  canvas: CanvasState(
    numFrames: pagine,
    gap: gap,
    margin: margin,
    perFrame: perFrame,
    coverPage: copertina,
    treeStyle: stileAlbero,
    projectType: tipo,
    pageLocks: bloccate,
    pageSeams: unite,
    layoutSeed: 4242,
  ),
  items: [
    for (var i = 1; i <= n; i++)
      PhotoItem(uid: i, path: 'f$i.jpg', layoutIndex: i, z: i.toDouble()),
  ],
);

Snapshot _disponi(Snapshot s, String modo) =>
    applyAutoLayout(s, modo, _ctx()).snapshot;

/// Intersezione (area) di due foto; quasi zero = nessuna sovrapposizione.
double _sovrapposta(PhotoItem a, PhotoItem b) {
  final w = math.min(a.x + a.w, b.x + b.w) - math.max(a.x, b.x);
  final h = math.min(a.y + a.h, b.y + b.h) - math.max(a.y, b.y);
  return w > 0 && h > 0 ? w * h : 0.0;
}

void _dentroLaTela(Snapshot s, String id) {
  final c = s.canvas;
  for (final p in s.items) {
    expect(p.x, greaterThanOrEqualTo(-1e-6), reason: '$id uid ${p.uid} x');
    expect(p.y, greaterThanOrEqualTo(-1e-6), reason: '$id uid ${p.uid} y');
    expect(
      p.x + p.w,
      lessThanOrEqualTo(c.frameW * c.numFrames + 1e-6),
      reason: '$id uid ${p.uid} destra',
    );
    expect(
      p.y + p.h,
      lessThanOrEqualTo(c.frameH + 1e-6),
      reason: '$id uid ${p.uid} basso',
    );
  }
}

void _senzaSovrapposizioni(Snapshot s, String id) {
  final f = s.items;
  for (var i = 0; i < f.length; i++) {
    for (var j = i + 1; j < f.length; j++) {
      expect(
        _sovrapposta(f[i], f[j]),
        lessThan(1e-6),
        reason: '$id: uid ${f[i].uid} e ${f[j].uid} si sovrappongono',
      );
    }
  }
}

void main() {
  group('chiavi nuove del progetto', () {
    test('predefiniti per i progetti vecchi', () {
      final c = CanvasState.fromJson({'layout_mode': 'grid'});
      expect(c.treeStyle, 'balanced');
      expect(c.coverPage, isFalse);
      expect(c.extra.containsKey('tree_style'), isFalse);
    });

    test('lette e riscritte con gli stessi nomi del desktop', () {
      final c = CanvasState.fromJson({
        'layout_mode': 'tree',
        'tree_style': 'golden',
        'cover_page': true,
      });
      expect(
        (c.layoutMode, c.treeStyle, c.coverPage),
        ('tree', 'golden', true),
      );
      final j = c.toJson();
      expect(j['tree_style'], 'golden');
      expect(j['cover_page'], true);
      // Nell'ordine di `_snapshot()["canvas"]`: dopo il verso della pellicola, prima dell'ombra
      final chiavi = j.keys.toList();
      expect(chiavi.indexOf('tree_style'), chiavi.indexOf('film_style') + 1);
      expect(chiavi.indexOf('cover_page'), chiavi.indexOf('tree_style') + 1);
      expect(
        chiavi.indexOf('polaroid_shadow'),
        chiavi.indexOf('cover_page') + 1,
      );
    });

    test(
      'stile dell\'albero sconosciuto → equilibrato; copertina alla Python',
      () {
        expect(
          CanvasState.fromJson({'tree_style': 'spirale'}).treeStyle,
          'balanced',
        );
        expect(CanvasState.fromJson({'tree_style': 3}).treeStyle, 'balanced');
        expect(CanvasState.fromJson({'cover_page': null}).coverPage, isFalse);
        expect(CanvasState.fromJson({'cover_page': 1}).coverPage, isTrue);
      },
    );

    test('il file .scrlproj porta le chiavi nuove avanti e indietro', () {
      final s = _disponi(_tela(5, pagine: 2, copertina: true), 'tree');
      final f = ProjectFile(
        snapshot: setTreeStyle(s, 'golden', _ctx()).snapshot,
        library: const [],
      );
      final riletto = ProjectFile.parse(f.encode()).snapshot.canvas;
      expect(riletto.treeStyle, 'golden');
      expect(riletto.coverPage, isTrue);
    });

    test('disposizione propria di una pagina: Albero con lo stile', () {
      final c = CanvasState.fromJson({
        'num_frames': 2,
        'page_layouts': [
          {'mode': 'tree', 'style': 'golden'},
        ],
      });
      expect(c.pageLayouts.single!.mode, 'tree');
      expect(c.pageLayouts.single!.style, 'golden');
      expect(c.toJson()['page_layouts'], [
        {'mode': 'tree', 'style': 'golden'},
      ]);
    });
  });

  group('disposizioni nuove', () {
    test('ordine e nomi come LAYOUTS del desktop', () {
      expect(LayoutModes.all, [
        'grid',
        'mosaic',
        'justified',
        'tree',
        'bento',
        'strips_h',
        'strips_v',
        'scatter',
        'film',
        'scrl_seam',
        'stair',
      ]);
      expect(LayoutModes.crossPage, ['scrl_seam', 'stair']);
      expect(TreeStyles.all, ['balanced', 'golden']);
    });

    for (final modo in ['justified', 'tree', 'tree_golden', 'bento']) {
      for (final n in [1, 2, 3, 5, 8, 13, 20]) {
        for (final pagine in [1, 3]) {
          final id = '$modo n$n p$pagine';
          final aureo = modo == 'tree_golden';
          final m = aureo ? 'tree' : modo;
          test('$id: dentro la tela, senza sovrapposizioni', () {
            final s = _disponi(
              _tela(
                n,
                pagine: pagine,
                stileAlbero: aureo ? 'golden' : 'balanced',
              ),
              m,
            );
            _dentroLaTela(s, id);
            _senzaSovrapposizioni(s, id);
          });
          test('$id: senza spazi e margini riempie tutta l\'area', () {
            final s = _disponi(
              _tela(
                n,
                pagine: pagine,
                gap: 0,
                margin: 0,
                stileAlbero: aureo ? 'golden' : 'balanced',
              ),
              m,
            );
            final c = s.canvas;
            final area = s.items.fold<double>(0, (a, p) => a + p.w * p.h);
            // Su più pagine le foto si dividono tra le pagine: ogni pagina con foto è piena
            final pagineConFoto = {
              for (final p in s.items) (p.x + p.w / 2) ~/ c.frameW,
            }.length;
            expect(
              area,
              closeTo(pagineConFoto * c.frameW * c.frameH.toDouble(), 1e-3),
              reason: id,
            );
          });
        }
      }
    }

    test('Albero aureo: la prima foto prende il 61,8% della pagina', () {
      final s = _disponi(
        _tela(4, gap: 0, margin: 0, stileAlbero: 'golden'),
        'tree',
      );
      final prima = s.items.firstWhere((p) => p.uid == 1);
      expect((prima.x, prima.y, prima.w), (0.0, 0.0, 1080.0));
      expect(prima.h, closeTo(1440 * goldenShareTest, 1e-9));
    });

    test(
      'Bento: la prima foto è la più grande, stesso seme = stesso risultato',
      () {
        final a = _disponi(_tela(7), 'bento');
        final b = _disponi(_tela(7), 'bento');
        expect(
          [for (final p in a.items) (p.x, p.y, p.w, p.h)],
          [for (final p in b.items) (p.x, p.y, p.w, p.h)],
        );
        final aree = [for (final p in a.items) p.w * p.h];
        expect(aree.first, aree.reduce(math.max));
      },
    );

    for (final pagine in [1, 3]) {
      test('Scala su $pagine pagine: dentro la tela, piani in ordine', () {
        // Piani di partenza mescolati: dopo, la foto dopo sta sopra quella prima
        final base = _tela(9, pagine: pagine);
        final mescolati = base.copyWith(
          items: [
            for (final p in base.items) p.copyWith(z: (10 - p.uid).toDouble()),
          ],
        );
        final s = _disponi(mescolati, 'stair');
        _dentroLaTela(s, 'scala p$pagine');
        final ordinate = [...s.items]
          ..sort((a, b) => a.layoutIndex.compareTo(b.layoutIndex));
        for (var i = 1; i < ordinate.length; i++) {
          expect(ordinate[i].z, greaterThan(ordinate[i - 1].z));
          // Accavallate in diagonale: ognuna più a destra della precedente
          expect(ordinate[i].x, greaterThan(ordinate[i - 1].x));
        }
        expect(s.canvas.numFrames, pagine);
      });
    }

    test('Scala usa sempre la tela continua: niente scelte per pagina', () {
      final s = _disponi(_tela(6, pagine: 2), 'stair');
      final r = setPageLayout(s, 0, 'grid', _ctx());
      expect(
        r.notices.map((n) => n.kind),
        contains(NoticeKind.stairIgnoresPageSettings),
      );
      // Le foto non si spostano da una pagina all'altra a mano
      final mossa = movePhotosToPage(s, [1], 1, _ctx());
      expect(mossa.applied, isFalse);
    });

    test('stile dell\'albero: ridispone solo con la disposizione Albero', () {
      final ctx = _ctx();
      final griglia = _disponi(_tela(5), 'grid');
      final r = setTreeStyle(griglia, 'golden', ctx).snapshot;
      expect(r.canvas.treeStyle, 'golden');
      expect(
        [for (final p in r.items) (p.x, p.y)],
        [for (final p in griglia.items) (p.x, p.y)],
      );
      final albero = _disponi(_tela(5), 'tree');
      final aureo = setTreeStyle(albero, 'golden', ctx).snapshot;
      expect([
        for (final p in aureo.items) (p.x, p.y, p.w, p.h),
      ], isNot([for (final p in albero.items) (p.x, p.y, p.w, p.h)]));
      expect(
        setTreeStyle(albero, 'boh', ctx).snapshot.canvas.treeStyle,
        'balanced',
      );
    });
  });

  group('copertina a tutta pagina', () {
    final tutti = [...LayoutModes.all];
    for (final modo in tutti) {
      for (final perFrame in [true, false]) {
        final id = '$modo ${perFrame ? 'per pagina' : 'continua'}';
        test('$id: prima foto a tutta pagina, le altre dalla pagina 2', () {
          final s = _disponi(
            _tela(9, pagine: 3, copertina: true, perFrame: perFrame),
            modo,
          );
          final c = s.canvas;
          final prima = s.items.firstWhere((p) => p.uid == 1);
          expect(
            (prima.x, prima.y, prima.w, prima.h, prima.rotation),
            (0.0, 0.0, c.frameW.toDouble(), c.frameH.toDouble(), 0.0),
            reason: id,
          );
          for (final p in s.items.where((p) => p.uid != 1)) {
            // Il centro e (salvo le Polaroid inclinate) tutta la foto stanno dopo la pagina 1
            expect(
              p.x + p.w / 2,
              greaterThan(c.frameW),
              reason: '$id uid ${p.uid}',
            );
            if (modo != 'scatter') {
              expect(
                p.x,
                greaterThanOrEqualTo(c.frameW),
                reason: '$id uid ${p.uid}',
              );
            }
          }
        });
      }
    }

    test('accesa con una pagina sola: ne aggiunge una', () {
      final ctx = _ctx();
      final s = _disponi(_tela(4), 'grid');
      final r = setCoverPage(s, true, ctx);
      expect(r.snapshot.canvas.coverPage, isTrue);
      expect(r.snapshot.canvas.numFrames, 2);
      expect(r.notices.map((n) => n.kind), [NoticeKind.coverAddedPage]);
      final prima = r.snapshot.items.firstWhere((p) => p.uid == 1);
      expect((prima.x, prima.y, prima.w, prima.h), (0.0, 0.0, 1080.0, 1440.0));
      // Spenta: la pagina 1 torna alla disposizione
      final spenta = setCoverPage(r.snapshot, false, ctx).snapshot;
      expect(spenta.canvas.coverPage, isFalse);
      expect(spenta.items.firstWhere((p) => p.uid == 1).x, 24.0);
    });

    test('pagina 1 bloccata o «a cavallo»: la copertina aspetta', () {
      final ctx = _ctx();
      final bloccata = setCoverPage(
        _tela(6, pagine: 3, bloccate: [true]),
        true,
        ctx,
      );
      expect(bloccata.notices.map((n) => n.kind), [NoticeKind.coverPageLocked]);
      final unita = setCoverPage(_tela(6, pagine: 3, unite: [true]), true, ctx);
      expect(unita.notices.map((n) => n.kind), [NoticeKind.coverPageJoined]);
      final prima = unita.snapshot.items.firstWhere((p) => p.uid == 1);
      expect(prima.w, isNot(1080.0));
    });

    test('in un reel non vale e non aggiunge pagine', () {
      final ctx = _ctx();
      final r = setCoverPage(_tela(4, tipo: 'reel'), true, ctx);
      expect(r.snapshot.canvas.numFrames, 1);
      expect(r.notices, isEmpty);
      expect(r.snapshot.items.firstWhere((p) => p.uid == 1).x, 24.0);
    });

    test('«A cavallo» con la copertina chiede una pagina in più', () {
      final s = _disponi(_tela(8, copertina: true), 'scrl_seam');
      expect(s.canvas.numFrames, 3);
      final prima = s.items.firstWhere((p) => p.uid == 1);
      expect((prima.x, prima.w), (0.0, 1080.0));
    });

    test('la pagina 1 riceve una foto sola nel conteggio', () {
      final sc = Scene(_tela(7, pagine: 3, copertina: true), _ctx());
      expect(pagePhotoCounts(sc, 7), [1, 3, 3]);
    });
  });

  group('cronologia', () {
    test('nomi dei passaggi: stile albero, copertina accesa e spenta', () {
      final ctx = _ctx();
      final a = _disponi(_tela(5, pagine: 2), 'tree');
      final b = setTreeStyle(a, 'golden', ctx).snapshot;
      expect(describeChange(a, b).kind, ChangeKind.treeStyle);
      final c = setCoverPage(b, true, ctx).snapshot;
      expect(describeChange(b, c).kind, ChangeKind.coverOn);
      final d = setCoverPage(c, false, ctx).snapshot;
      expect(describeChange(c, d).kind, ChangeKind.coverOff);
      final e = chooseLayout(d, 'bento', ctx, seed: 1).snapshot;
      expect(describeChange(d, e).kind, ChangeKind.layout);
      expect(describeChange(d, e).layoutMode, 'bento');
    });
  });

  group('PyRandom.sample', () {
    test(
      'come il ramo «pool» di Python: due _randbelow e il posto liberato',
      () {
        // Riproduce a mano `random.Random(5).sample([a, b], 2)`
        final r = PyRandom(5);
        final atteso = () {
          final q = PyRandom(5);
          final j0 = q.randrange(2);
          final pool = ['a', 'b'];
          final out = [pool[j0]];
          pool[j0] = pool[1];
          out.add(pool[q.randrange(1)]);
          return out;
        }();
        expect(r.sample(const ['a', 'b'], 2), atteso);
        expect(r.sample(const [1, 2, 3], 3)..sort(), [1, 2, 3]);
      },
    );
  });
}

/// `GOLDEN` del desktop.
const double goldenShareTest = 0.618;
