import 'package:scrl_engine/scrl_engine.dart';
import 'package:test/test.dart';

/// Contesto con tutte le foto 600 × 800 e testi larghi 200 × 100.
EngineContext _ctx() => EngineContext(
  imageSize: (_) => (w: 600, h: 800),
  textSize: (_) => (w: 200.0, h: 100.0),
);

/// Tela di [pagine] pagine con [n] foto divise in parti uguali tra le pagine e disposte in griglia.
Snapshot _tela(
  int pagine,
  int n,
  EngineContext ctx, {
  List<TextItem> testi = const [],
}) {
  final foto = [
    for (var i = 1; i <= n; i++)
      PhotoItem(uid: i, path: 'f$i.jpg', layoutIndex: i, z: i.toDouble()),
  ];
  final s = Snapshot(
    canvas: CanvasState(numFrames: pagine, layoutSeed: 7),
    items: foto,
    texts: testi,
  );
  return applyAutoLayout(
    redistributePhotos(s, ctx).snapshot,
    'grid',
    ctx,
  ).snapshot;
}

List<int> _pagine(Snapshot s, EngineContext ctx) => [
  for (final p in s.items) pageOf(s, p, ctx),
];

void main() {
  test('foto divise in parti uguali tra le pagine', () {
    final ctx = _ctx();
    final s = _tela(3, 7, ctx);
    expect(_pagine(s, ctx), [0, 0, 0, 1, 1, 2, 2]);
  });

  test('inserisci una pagina: gli elementi dopo scorrono e la pagina nuova resta vuota', () {
    final ctx = _ctx();
    final testo = TextItem(uid: 1, x: 1080 + 100, y: 50);
    final s = _tela(2, 4, ctx, testi: [testo]);
    final r = insertPageAt(s, 1, ctx);
    expect(r.applied, isTrue);
    expect(r.snapshot.canvas.numFrames, 3);
    expect(r.snapshot.canvas.pageCounts, [2, 0, 2]);
    expect(_pagine(r.snapshot, ctx), [0, 0, 2, 2]);
    expect(r.snapshot.texts.single.x, 2160 + 100);
    // Ridisponendo, la pagina nuova resta vuota
    final d = relayout(r.snapshot, ctx).snapshot;
    expect(_pagine(d, ctx), [0, 0, 2, 2]);
  });

  test(
    'inserisci dentro un gruppo «a cavallo»: la pagina nuova ne fa parte',
    () {
      final ctx = _ctx();
      final s = setPageJoined(_tela(2, 4, ctx), 0, true, ctx).snapshot;
      final r = insertPageAt(s, 1, ctx).snapshot;
      expect(r.canvas.numFrames, 3);
      expect(r.canvas.seamGroups(), [(0, 2)]);
    },
  );

  test('massimo 30 pagine', () {
    final ctx = _ctx();
    final s = Snapshot(canvas: CanvasState(numFrames: 30, layoutSeed: 1));
    final r = insertPageAt(s, 0, ctx);
    expect(r.applied, isFalse);
    expect(r.notices, [
      const Notice(NoticeKind.maxPages, [30]),
    ]);
  });

  test('elimina una pagina: i suoi elementi spariscono, quelli dopo tornano indietro', () {
    final ctx = _ctx();
    final s = _tela(3, 6, ctx);
    final r = deletePage(s, 1, ctx).snapshot;
    expect(r.canvas.numFrames, 2);
    expect(r.items.map((p) => p.uid), [1, 2, 5, 6]);
    expect(_pagine(r, ctx), [0, 0, 1, 1]);
  });

  test('una pagina bloccata non si elimina; una sola pagina nemmeno', () {
    final ctx = _ctx();
    final s = setPageLock(_tela(2, 4, ctx), 1, true, ctx).snapshot;
    expect(deletePage(s, 1, ctx).notices, [
      const Notice(NoticeKind.pageLocked, [2]),
    ]);
    expect(deletePage(_tela(1, 2, ctx), 0, ctx).notices, [
      const Notice(NoticeKind.singlePage),
    ]);
  });

  test('blocca: elementi bloccati e esclusi dalla disposizione; sblocca: le foto restano nella pagina', () {
    final ctx = _ctx();
    final s = _tela(2, 4, ctx);
    final b = setPageLock(s, 1, true, ctx).snapshot;
    expect(b.canvas.pageLocks, [null, true]);
    expect(b.items.where((p) => p.pageLocked).map((p) => p.uid), [3, 4]);
    // Con la pagina 2 bloccata, cambiare spaziatura non tocca le sue foto
    final g = setPageSpacing(b, 1, ctx, gap: 60);
    expect(g.notices, [
      const Notice(NoticeKind.pageLocked, [2]),
    ]);
    final h = applyPageToAll(
      setPageSpacing(b, 0, ctx, gap: 60).snapshot,
      0,
      ctx,
    ).snapshot;
    expect(h.canvas.gap, 60);
    expect(
      h.items.firstWhere((p) => p.uid == 3).x,
      b.items.firstWhere((p) => p.uid == 3).x,
    );
    expect(setNumFrames(b, 1, ctx).applied, isFalse);
    expect(setAspectRatio(b, 3, ctx).notices, [
      const Notice(NoticeKind.lockedPagesNoResize),
    ]);
    final u = setPageLock(b, 1, false, ctx).snapshot;
    expect(u.canvas.pageLocks, isEmpty);
    expect(u.canvas.pageCounts, [2, 2]);
    expect(u.items.every((p) => !p.pageLocked), isTrue);
  });

  test('bloccare una pagina «a cavallo» blocca tutto il gruppo', () {
    final ctx = _ctx();
    final s = setPageJoined(_tela(3, 6, ctx), 1, true, ctx).snapshot;
    final b = setPageLock(s, 2, true, ctx).snapshot;
    expect(b.canvas.pageLocks, [null, true, true]);
  });

  test('duplica una pagina: copie nella pagina nuova, nella disposizione', () {
    final ctx = _ctx();
    final s = _tela(2, 4, ctx);
    final r = duplicatePage(s, 0, ctx).snapshot;
    expect(r.canvas.numFrames, 3);
    expect(r.items.length, 6);
    expect(r.canvas.pageCounts, [2, 2, 2]);
    final copie = r.items.where((p) => p.uid > 4).toList();
    expect(copie.map((p) => p.path), ['f1.jpg', 'f2.jpg']);
    expect(copie.every((p) => !p.free), isTrue);
    expect([for (final p in copie) pageOf(r, p, ctx)], [1, 1]);
    // Le copie in fondo all'ordine delle foto (come il desktop)
    expect(_pagine(r, ctx), [0, 0, 2, 2, 1, 1]);
  });

  test('duplica con «A cavallo» su tutto il progetto: le copie diventano foto libere', () {
    final ctx = _ctx();
    final s = toggleCanvasMode(_tela(2, 4, ctx), 'scrl_seam', ctx).snapshot;
    final r = duplicatePage(s, 1, ctx).snapshot;
    final copie = r.items.where((p) => p.uid > 4).toList();
    expect(copie, isNotEmpty);
    expect(copie.every((p) => p.free), isTrue);
  });

  test(
    'sposta e riordina: le pagine si portano dietro foto e impostazioni',
    () {
      final ctx = _ctx();
      var s = _tela(3, 6, ctx);
      s = setPageLayout(s, 2, 'strips_h', ctx).snapshot;
      final m = movePage(s, 2, -1, ctx).snapshot;
      expect(m.canvas.pageLayouts.map((l) => l?.mode), [null, 'strips_h']);
      final perUid = {for (final p in m.items) p.uid: pageOf(m, p, ctx)};
      expect(perUid, {1: 0, 2: 0, 5: 1, 6: 1, 3: 2, 4: 2});
      // L'ordine della disposizione segue le pagine
      expect(m.items.map((p) => p.uid), [1, 2, 5, 6, 3, 4]);
      expect(movePage(m, 0, -1, ctx).notices, [
        const Notice(NoticeKind.pageAtEdge),
      ]);
      // Ordine non valido o uguale: nessun cambiamento
      expect(reorderPages(m, [0, 1, 2], ctx).applied, isFalse);
      expect(reorderPages(m, [0, 0, 2], ctx).applied, isFalse);
    },
  );

  test('un gruppo «a cavallo» si sposta insieme; bloccato non si separa', () {
    final ctx = _ctx();
    final s = setPageJoined(_tela(3, 6, ctx), 0, true, ctx).snapshot;
    final m = movePage(s, 2, -1, ctx).snapshot;
    expect(m.canvas.seamGroups(), [(0, 0), (1, 2)]);
    final b = setPageLock(s, 0, true, ctx).snapshot;
    expect(reorderPages(b, [2, 0, 1], ctx).applied, isTrue);
    final r = reorderPages(b, [1, 0, 2], ctx);
    expect(r.applied, isFalse);
    expect(r.notices.single.kind, NoticeKind.lockedSeamMustStayTogether);
  });

  test('disposizione propria della pagina: si ridispone solo lei', () {
    final ctx = _ctx();
    final s = _tela(2, 6, ctx);
    final c = setPageLayout(s, 1, 'strips_h', ctx, null, 9).snapshot;
    expect(c.canvas.pageLayouts[0], isNull);
    expect(c.canvas.pageLayouts[1]!.mode, 'strips_h');
    expect(c.canvas.pageLayouts[1]!.seed, 9);
    // La pagina 1 non cambia
    for (final p in s.items.where((p) => pageOf(s, p, ctx) == 0)) {
      expect(c.items.firstWhere((q) => q.uid == p.uid), p);
    }
    expect(_pagine(c, ctx), _pagine(s, ctx));
    expect(togglePageJoined(c, 1, ctx).notices, [
      const Notice(NoticeKind.lastPage),
    ]);
  });

  test('foto spostata in un\'altra pagina ci resta', () {
    final ctx = _ctx();
    final s = _tela(2, 4, ctx);
    final r = movePhotosToPage(s, [1], 1, ctx).snapshot;
    expect(r.canvas.pageCounts, [1, 3]);
    // Ridisponendo resta dov'è
    expect(_pagine(relayout(r, ctx).snapshot, ctx), _pagine(r, ctx));
    expect(
      {for (final p in r.items) p.uid: pageOf(r, p, ctx)},
      {2: 0, 3: 1, 4: 1, 1: 1},
    );
  });

  group('pagine unite «a cavallo»', () {
    List<(double, double, double, double)> posti(Snapshot s) => [
      for (final p in s.items) (p.x, p.y, p.w, p.h),
    ];
    List<int> ordine(Snapshot s, int k, EngineContext ctx) => [
      for (final p in Scene(s, ctx).layoutPageMap()[k] ?? const <PhotoItem>[])
        p.uid,
    ];

    test('ogni pagina tiene le sue foto, anche ridisponendo e separando', () {
      final ctx = _ctx();
      final s = _tela(3, 14, ctx);
      final u = setPageJoined(
        setPageJoined(s, 0, true, ctx).snapshot,
        1,
        true,
        ctx,
      ).snapshot;
      expect(posti(u), isNot(posti(s)));
      final ancora = relayout(u, ctx).snapshot;
      expect(posti(ancora), posti(u));
      final separate = setPageJoined(
        setPageJoined(ancora, 0, false, ctx).snapshot,
        1,
        false,
        ctx,
      ).snapshot;
      expect(posti(separate), posti(s));
      for (var k = 0; k < 3; k++) {
        expect(ordine(u, k, ctx), ordine(s, k, ctx));
      }
      // Ogni giunzione è attraversata da almeno una foto
      final fw = u.canvas.frameW;
      for (final x in [fw, 2 * fw]) {
        expect(u.items.any((p) => p.x < x && x < p.x + p.w), isTrue);
      }
    });

    test('rimescola: ogni foto resta nella sua pagina', () {
      final ctx = _ctx();
      final u = setPageJoined(_tela(2, 10, ctx), 0, true, ctx).snapshot;
      for (var seme = 0; seme < 20; seme++) {
        final r = shufflePhotos(u, ctx, rng: PyRandom(seme)).snapshot;
        for (var k = 0; k < 2; k++) {
          expect(ordine(r, k, ctx), isNot(ordine(u, k, ctx)));
          expect(ordine(r, k, ctx).toSet(), ordine(u, k, ctx).toSet());
        }
      }
    });

    test(
      'ogni pagina tiene la sua disposizione: si sposta solo il confine',
      () {
        final ctx = _ctx();
        var s = _tela(3, 15, ctx);
        s = choosePageLayout(s, 0, LayoutModes.mosaic, ctx, seed: 1).snapshot;
        s = choosePageLayout(s, 1, LayoutModes.tree, ctx, seed: 2).snapshot;
        s = choosePageLayout(s, 2, LayoutModes.bento, ctx, seed: 3).snapshot;
        final u = setPageJoined(
          setPageJoined(s, 0, true, ctx).snapshot,
          1,
          true,
          ctx,
        ).snapshot;
        expect(
          [for (final p in u.items) (p.y, p.h)],
          [for (final p in s.items) (p.y, p.h)],
        );
        // La pagina in mezzo si sposta soltanto
        for (final uid in ordine(s, 1, ctx)) {
          final p = s.items.firstWhere((x) => x.uid == uid);
          final q = u.items.firstWhere((x) => x.uid == uid);
          expect(q.w, closeTo(p.w, 12));
          expect(q.x - p.x, inInclusiveRange(100, 190));
        }
      },
    );

    test(
      'la disposizione vale per una pagina, gli spazi per tutto il gruppo',
      () {
        final ctx = _ctx();
        final u = setPageJoined(_tela(3, 9, ctx), 0, true, ctx).snapshot;
        var r = choosePageLayout(
          u,
          1,
          LayoutModes.bento,
          ctx,
          seed: 5,
        ).snapshot;
        r = setPageSpacing(r, 1, ctx, gap: 40, margin: 10).snapshot;
        final sc = Scene(r, ctx);
        expect(pageSettings(sc, 0).mode, 'grid');
        expect(pageSettings(sc, 1).mode, 'bento');
        expect(
          [for (var k = 0; k < 3; k++) pageSettings(sc, k).gap],
          [40, 40, 16],
        );
        final c = choosePageLayout(r, 0, LayoutModes.cover, ctx, seed: 6);
        expect(ordine(c.snapshot, 0, ctx).length, 1);
        expect(ordine(c.snapshot, 1, ctx).length, 5);
      },
    );

    test('un video non attraversa mai la giunzione', () {
      final ctx = _ctx();
      final s = _tela(2, 8, ctx);
      final fw = s.canvas.frameW;
      for (final video in [
        <int>{2},
        <int>{5},
        <int>{2, 5},
      ]) {
        final v = s.copyWith(
          items: [
            for (final p in s.items)
              PhotoItem(
                uid: p.uid,
                path: p.path,
                isVideo: video.contains(p.uid),
                layoutIndex: p.layoutIndex,
                x: p.x,
                y: p.y,
                w: p.w,
                h: p.h,
              ),
          ],
        );
        final u = setPageJoined(v, 0, true, ctx).snapshot;
        final passano = [
          for (final p in u.items)
            if (p.x < fw - 1 && p.x + p.w > fw + 1) p.uid,
        ];
        expect(passano.toSet().intersection(video), isEmpty);
        expect(passano.isEmpty, video.length == 2);
      }
    });

    test('Giustificate con tante foto e spazi larghi resta nella pagina', () {
      final ctx = _ctx();
      final s = setPageSpacing(_tela(1, 20, ctx), 0, ctx, gap: 80).snapshot;
      final g = choosePageLayout(s, 0, LayoutModes.justified, ctx).snapshot;
      for (final p in g.items) {
        expect(p.x >= 0 && p.x + p.w <= g.canvas.frameW + 0.01, isTrue);
        expect(p.y >= 0 && p.y + p.h <= g.canvas.frameH + 0.01, isTrue);
      }
    });

    test('una foto si sposta da una pagina all\'altra del gruppo', () {
      final ctx = _ctx();
      final u = setPageJoined(_tela(2, 6, ctx), 0, true, ctx).snapshot;
      final uid = ordine(u, 0, ctx).first;
      final r = movePhotosToPage(u, [uid], 1, ctx);
      expect(r.applied, isTrue);
      expect(ordine(r.snapshot, 0, ctx).length, 2);
      expect(ordine(r.snapshot, 1, ctx).last, uid);
      expect(movePhotosToPage(r.snapshot, [uid], 1, ctx).applied, isFalse);
    });
  });

  test(
    'meno pagine: le foto delle pagine tolte passano nell\'ultima che resta',
    () {
      final ctx = _ctx();
      final s = _tela(3, 6, ctx);
      final r = setNumFrames(s, 2, ctx);
      expect(r.snapshot.canvas.numFrames, 2);
      expect(_pagine(r.snapshot, ctx), [0, 0, 1, 1, 1, 1]);
      expect(r.notices, [
        const Notice(NoticeKind.removedPagesPhotosMoved, [2, 2]),
      ]);
      // Più pagine: quelle nuove restano vuote
      final p = setNumFrames(s, 4, ctx).snapshot;
      expect(_pagine(p, ctx), _pagine(s, ctx));
    },
  );

  test(
    '«A cavallo» aggiunge pagine e le toglie tornando a un\'altra disposizione',
    () {
      final ctx = _ctx();
      final s = _tela(1, 8, ctx);
      final a = toggleCanvasMode(s, 'scrl_seam', ctx, seed: 3);
      expect(a.snapshot.canvas.numFrames, 2);
      expect(a.notices, [
        const Notice(NoticeKind.seamAddedPages, [2]),
      ]);
      final b = toggleCanvasMode(a.snapshot, 'scrl_seam', ctx);
      expect(b.snapshot.canvas.numFrames, 1);
      expect(b.snapshot.canvas.layoutMode, 'grid');
    },
  );

  test('formato: ratio_index coerente con le misure', () {
    final ctx = _ctx();
    final s = _tela(1, 3, ctx);
    final q = setAspectRatio(s, 3, ctx).snapshot;
    expect(
      (q.canvas.ratioIndex, q.canvas.frameW, q.canvas.frameH),
      (3, 1080, 1080),
    );
    final p = setAspectRatio(
      setCustomSize(q, 1000, 2000, ctx).snapshot,
      ratioPersonalizzato,
      ctx,
    ).snapshot;
    expect(
      (p.canvas.ratioIndex, p.canvas.frameW, p.canvas.frameH),
      (8, 1000, 2000),
    );
    final c = setCustomSize(p, 900, 100, ctx).snapshot;
    expect((c.canvas.frameW, c.canvas.frameH), (900, 200));
  });

  test('rimescola tiene i posti; scambia due foto', () {
    final ctx = _ctx();
    final s = _tela(1, 4, ctx);
    final r = shufflePhotos(s, ctx, rng: PyRandom(1)).snapshot;
    expect(shufflePhotos(_tela(2, 3, ctx), ctx, page: 1).notices, [
      const Notice(NoticeKind.notEnoughPhotosToShuffle),
    ]);
    final posti = {for (final p in s.items) (p.x, p.y, p.w, p.h)};
    expect({for (final p in r.items) (p.x, p.y, p.w, p.h)}, posti);
    expect(r, isNot(s));
    final w = swapPhotos(s, 1, 4, ctx).snapshot;
    final a = s.items.firstWhere((p) => p.uid == 1),
        d = s.items.firstWhere((p) => p.uid == 4);
    expect(w.items.firstWhere((p) => p.uid == 1).x, d.x);
    expect(w.items.firstWhere((p) => p.uid == 4).x, a.x);
  });

  test('foto libera: fuori dalla disposizione, davanti alle altre', () {
    final ctx = _ctx();
    final s = _tela(1, 3, ctx);
    final r = toggleFree(s, [2], ctx).snapshot;
    final libera = r.items.firstWhere((p) => p.uid == 2);
    expect(libera.free, isTrue);
    expect(libera.z, 4.0);
    expect(
      toggleFree(r, [2], ctx).snapshot.items.firstWhere((p) => p.uid == 2).free,
      isFalse,
    );
  });

  test('un video non resta a cavallo di due pagine', () {
    final ctx = _ctx();
    final v = PhotoItem(
      uid: 1,
      path: 'v.mp4',
      isVideo: true,
      x: 900,
      y: 100,
      w: 400,
      h: 300,
    );
    final s = Snapshot(
      canvas: CanvasState(numFrames: 2, layoutSeed: 1),
      items: [v],
    );
    final r = keepVideosInPages(s, ctx);
    expect(r.notices, [const Notice(NoticeKind.videoKeptInPage)]);
    final dopo = r.snapshot.items.single;
    // Nella pagina 2 ne stanno 220 px, nella 1 ne stanno 180: si riduce alla parte nella pagina 2
    expect((dopo.x, dopo.w), (1080.0, 220.0));
    final libero = keepVideosInPages(
      s.copyWith(items: [v.copyWith(free: true)]),
      ctx,
    ).snapshot.items.single;
    expect((libero.x, libero.w), (1080.0, 400.0));
  });

  group('Pagine indipendenti (desktop 1.15)', () {
    test(
      'Copertina: la pagina tiene la prima foto, le altre passano alla dopo',
      () {
        final ctx = _ctx();
        final s = _tela(2, 6, ctx);
        final r = choosePageLayout(s, 0, 'cover', ctx, seed: 5);
        expect(_pagine(r.snapshot, ctx), [0, 1, 1, 1, 1, 1]);
        expect(r.notices, [
          const Notice(NoticeKind.coverMovedPhotos, [2, 2]),
        ]);
        final c = r.snapshot.items.firstWhere((p) => p.uid == 1);
        expect((c.x, c.y, c.w, c.h), (0.0, 0.0, 1080.0, 1440.0));
        // Applica a tutte: la copertina vale per una pagina sola, tornano alla griglia
        final t = applyPageToAll(r.snapshot, 0, ctx);
        expect(t.notices, [const Notice(NoticeKind.coverOnlyOnePage)]);
        expect(t.snapshot.canvas.layoutMode, 'grid');
        expect(t.snapshot.canvas.pageLayouts, isEmpty);
      },
    );

    test('progetto di prima con la copertina accesa: diventa la Copertina della pagina 1', () {
      final ctx = _ctx();
      final s = _tela(2, 4, ctx);
      final vecchio = s.copyWith(canvas: s.canvas.copyWith(coverPage: true));
      final r = relayout(vecchio, ctx).snapshot;
      expect(r.canvas.coverPage, isFalse);
      expect(r.canvas.pageLayouts[0]!.mode, 'cover');
      expect(r.canvas.perFrame, isTrue);
      expect(r.canvas.perPage, 0);
    });

    test('Ridistribuisci divide di nuovo in parti uguali', () {
      final ctx = _ctx();
      final s = movePhotosToPage(_tela(2, 4, ctx), [1, 2], 1, ctx).snapshot;
      expect(_pagine(s, ctx), [1, 1, 1, 1]);
      final r = redistributePhotos(s, ctx).snapshot;
      expect(_pagine(r, ctx).where((k) => k == 0).length, 2);
      expect(
        redistributePhotos(
          toggleCanvasMode(s, 'stair', ctx).snapshot,
          ctx,
        ).notices,
        [const Notice(NoticeKind.photosAlreadyAcrossPages)],
      );
    });

    test('Svuota pagina toglie solo gli elementi di quella pagina', () {
      final ctx = _ctx();
      final s = _tela(2, 4, ctx);
      final r = clearPage(s, 0, ctx).snapshot;
      expect(r.items.map((p) => p.uid), [3, 4]);
      expect(clearPage(r, 0, ctx).notices, [
        const Notice(NoticeKind.pageAlreadyEmpty, [1]),
      ]);
    });

    test('spaziatura e Polaroid della pagina, poi Applica a tutte', () {
      final ctx = _ctx();
      var s = _tela(2, 4, ctx);
      s = choosePageLayout(s, 1, 'scatter', ctx, seed: 1).snapshot;
      s = setPagePolaroidLook(s, 1, ctx, shadow: 40, depth: 30).snapshot;
      expect(s.canvas.pageLayouts[1]!.shadow, 40);
      s = setPageSpacing(s, 1, ctx, gap: 30).snapshot;
      expect(s.canvas.pageLayouts[1]!.gap, 30);
      expect(s.canvas.pageLayouts[1]!.margin, 24);
      final t = applyPageToAll(s, 1, ctx).snapshot;
      expect(
        (t.canvas.layoutMode, t.canvas.gap, t.canvas.polaroidShadow),
        ('scatter', 30, 40),
      );
    });

    test('sfondo della pagina e Applica a tutte', () {
      final ctx = _ctx();
      final s = _tela(3, 3, ctx);
      Sfondo rosso(Sfondo b) => Sfondo(
        mode: 'solid',
        color: 0xFFFF0000,
        color2: b.color2,
        direction: b.direction,
        blurPath: b.blurPath,
        blurRel: b.blurRel,
        blurAsset: b.blurAsset,
        blurAmount: b.blurAmount,
        dim: b.dim,
      );
      final r = applicaSfondo(s, 1, rosso).snapshot;
      expect(r.canvas.haSfondoProprio(1), isTrue);
      expect(r.canvas.sfondoPagina(1).color, 0xFFFF0000);
      expect(r.canvas.sfondoPagina(0), s.canvas.sfondoComune);
      expect(describeChange(s, r).kind, ChangeKind.pageBackground);
      // Uguale a quello comune: niente sfondo proprio
      final u = applicaSfondo(r, 1, (_) => r.canvas.sfondoComune).snapshot;
      expect(u.canvas.pageBgs, isEmpty);
      final t = applicaSfondoATutte(r, 1).snapshot;
      expect(t.canvas.bgColor, 0xFFFF0000);
      expect(t.canvas.pageBgs, isEmpty);
      // Una pagina sola: cambia quello comune
      final una = applicaSfondo(_tela(1, 2, ctx), 0, rosso).snapshot;
      expect(una.canvas.bgColor, 0xFFFF0000);
      expect(una.canvas.pageBgs, isEmpty);
    });
  });
}
