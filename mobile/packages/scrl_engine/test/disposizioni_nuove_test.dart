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

/// Le foto divise in parti uguali tra le pagine (Ridistribuisci), poi disposte con [modo].
Snapshot _disponi(Snapshot s, String modo) {
  final d = redistributePhotos(s, _ctx());
  return applyAutoLayout(d.applied ? d.snapshot : s, modo, _ctx()).snapshot;
}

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
        snapshot: setPageStyle(s, 1, 'tree', 'golden', _ctx()).snapshot,
        library: const [],
      );
      final riletto = ProjectFile.parse(f.encode()).snapshot.canvas;
      expect(riletto.pageLayouts[1]!.style, 'golden');
      // La copertina di prima è diventata la disposizione «Copertina» della pagina 1
      expect(riletto.coverPage, isFalse);
      expect(riletto.pageLayouts[0]!.mode, LayoutModes.cover);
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
        'cover',
        'scrl_seam',
        'stair',
      ]);
      expect(LayoutModes.crossPage, ['scrl_seam', 'stair']);
      expect(LayoutModes.page, [
        for (final m in LayoutModes.all)
          if (!LayoutModes.crossPage.contains(m)) m,
      ]);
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

    test('Scala su tutto il progetto: una scelta per pagina torna alle pagine separate', () {
      final s = _disponi(_tela(6, pagine: 2), 'stair');
      final r = setPageLayout(s, 0, 'grid', _ctx());
      expect(r.snapshot.canvas.layoutMode, 'grid');
      expect(r.snapshot.canvas.pageLayouts[0]!.mode, 'grid');
      // Le foto non si spostano da una pagina all'altra a mano
      final mossa = movePhotosToPage(s, [1], 1, _ctx());
      expect(mossa.applied, isFalse);
    });

    test('stile dell\'albero: ridispone solo con la disposizione Albero', () {
      final ctx = _ctx();
      final griglia = _disponi(_tela(5), 'grid');
      expect(setPageStyle(griglia, 0, 'tree', 'golden', ctx).applied, isFalse);
      final albero = _disponi(_tela(5), 'tree');
      final aureo = setPageStyle(albero, 0, 'tree', 'golden', ctx).snapshot;
      expect(aureo.canvas.pageLayouts[0]!.style, 'golden');
      expect([
        for (final p in aureo.items) (p.x, p.y, p.w, p.h),
      ], isNot([for (final p in albero.items) (p.x, p.y, p.w, p.h)]));
      expect(
        setPageStyle(
          albero,
          0,
          'tree',
          'boh',
          ctx,
        ).snapshot.canvas.pageLayouts[0]!.style,
        'balanced',
      );
    });
  });

  group('Copertina (disposizione di una pagina)', () {
    final modi = [
      for (final m in LayoutModes.page)
        if (m != LayoutModes.cover) m,
    ];
    for (final modo in modi) {
      test('$modo: prima foto a tutta pagina, le altre dalla pagina 2', () {
        // Progetto di prima con la copertina accesa: diventa la Copertina della pagina 1
        final s = _disponi(_tela(9, pagine: 3, copertina: true), modo);
        final c = s.canvas;
        final prima = s.items.firstWhere((p) => p.uid == 1);
        expect(
          (prima.x, prima.y, prima.w, prima.h, prima.rotation),
          (0.0, 0.0, c.frameW.toDouble(), c.frameH.toDouble(), 0.0),
          reason: modo,
        );
        for (final p in s.items.where((p) => p.uid != 1)) {
          // Il centro e (salvo le Polaroid inclinate) tutta la foto stanno dopo la pagina 1
          expect(
            p.x + p.w / 2,
            greaterThan(c.frameW),
            reason: '$modo ${p.uid}',
          );
          if (modo != 'scatter') {
            expect(
              p.x,
              greaterThanOrEqualTo(c.frameW),
              reason: '$modo ${p.uid}',
            );
          }
        }
      });
    }

    test('con una pagina sola: le altre foto vanno in una pagina nuova', () {
      final ctx = _ctx();
      final s = _disponi(_tela(4), 'grid');
      final r = choosePageLayout(s, 0, LayoutModes.cover, ctx, seed: 1);
      expect(r.snapshot.canvas.numFrames, 2);
      expect(r.notices, [
        const Notice(NoticeKind.coverMovedPhotos, [3, 2]),
      ]);
      final prima = r.snapshot.items.firstWhere((p) => p.uid == 1);
      expect((prima.x, prima.y, prima.w, prima.h), (0.0, 0.0, 1080.0, 1440.0));
      // Di nuovo con le impostazioni comuni: la pagina 1 torna alla disposizione
      final comune = setPageLayout(r.snapshot, 0, null, ctx).snapshot;
      expect(comune.items.firstWhere((p) => p.uid == 1).x, 24.0);
    });

    test('pagina bloccata o «a cavallo»: niente copertina', () {
      final ctx = _ctx();
      final bloccata = choosePageLayout(
        _tela(6, pagine: 3, bloccate: [true]),
        0,
        LayoutModes.cover,
        ctx,
      );
      expect(bloccata.applied, isFalse);
      expect(bloccata.notices, [
        const Notice(NoticeKind.pageLocked, [1]),
      ]);
      final unita = choosePageLayout(
        _disponi(_tela(6, pagine: 3, unite: [true]), 'grid'),
        0,
        LayoutModes.cover,
        ctx,
      );
      final prima = unita.snapshot.items.firstWhere((p) => p.uid == 1);
      expect(prima.w, isNot(1080.0));
    });

    test('in un reel non aggiunge pagine', () {
      final ctx = _ctx();
      final r = choosePageLayout(
        _disponi(_tela(4, tipo: 'reel'), 'grid'),
        0,
        LayoutModes.cover,
        ctx,
      );
      expect(r.snapshot.canvas.numFrames, 1);
      expect(r.notices, isEmpty);
    });

    test('la copertina riceve una foto sola nel conteggio', () {
      final sc = Scene(_tela(7, pagine: 3, copertina: true), _ctx());
      expect(pagePhotoCounts(sc, 7), [1, 3, 3]);
    });
  });

  group('cronologia', () {
    test('nomi dei passaggi: stile e disposizione della pagina', () {
      final ctx = _ctx();
      final a = _disponi(_tela(5, pagine: 2), 'tree');
      // La prima scelta propria della pagina prende il nome della disposizione (come il desktop)
      final a1 = setPageStyle(a, 0, 'tree', 'golden', ctx).snapshot;
      expect(describeChange(a, a1).kind, ChangeKind.pageLayout);
      final b = setPageStyle(a1, 0, 'tree', 'balanced', ctx).snapshot;
      expect(describeChange(a1, b).kind, ChangeKind.pageStyle);
      expect(describeChange(a1, b).to, 1);
      final c = choosePageLayout(b, 1, 'mosaic', ctx, seed: 2).snapshot;
      expect(describeChange(b, c).kind, ChangeKind.pageLayout);
      expect(describeChange(b, c).layoutMode, 'mosaic');
      // La copertina in fondo sposta le altre foto in una pagina nuova
      final d = choosePageLayout(b, 1, 'cover', ctx, seed: 2).snapshot;
      expect(describeChange(b, d).kind, ChangeKind.pageAdded);
      final e = applyAutoLayout(c, 'bento', ctx).snapshot;
      expect(describeChange(c, e).kind, ChangeKind.layout);
      expect(describeChange(c, e).layoutMode, 'bento');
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
