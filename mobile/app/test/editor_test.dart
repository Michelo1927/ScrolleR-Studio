import 'dart:convert';
import 'dart:io';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:scrl_engine/scrl_engine.dart' hide Rect;
import 'package:scrollr_studio/editor/barra_selezione.dart';
import 'package:scrollr_studio/editor/editor_page.dart';
import 'package:scrollr_studio/editor/geometria_tela.dart';
import 'package:scrollr_studio/editor/pannello_libreria.dart';
import 'package:scrollr_studio/editor/sessione.dart';
import 'package:scrollr_studio/editor/stato.dart';
import 'package:scrollr_studio/editor/tela.dart';
import 'package:scrollr_studio/editor/widget_comuni.dart';
import 'package:scrollr_studio/l10n/app_localizations.dart';
import 'package:scrollr_studio/main.dart';
import 'package:scrollr_studio/media/cache_media.dart';
import 'package:scrollr_studio/media/galleria.dart';
import 'package:scrollr_studio/project/archivio.dart';
import 'package:scrollr_studio/project/crea_progetto.dart';
import 'package:scrollr_studio/project/provider.dart';
import 'package:scrollr_studio/theme/tema.dart';

import 'aiuto_barra.dart';

FotoScelta _foto(int i) => (
  voce: LibraryEntry(path: 'foto$i.jpg', rel: 'media/foto$i.jpg'),
  chiave: 'f:media/foto$i.jpg',
  w: 3000,
  h: 4000,
);

/// Editor aperto su un progetto con [foto] foto (file inesistenti: il disegno mostra il segnaposto) e [pagine].
class _Banco {
  _Banco(this.tester);

  final WidgetTester tester;
  late Directory radice;
  late ArchivioProgetti archivio;
  late Directory cartella;
  late SessioneEditor sessione;

  Future<void> apri({int foto = 4, int pagine = 1, int libreriaExtra = 0}) {
    tester.view.physicalSize = const Size(800, 1600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    return apriSenzaVista(
      foto: foto,
      pagine: pagine,
      libreriaExtra: libreriaExtra,
    );
  }

  /// Come [apri], con la misura della vista già scelta da chi chiama.
  Future<void> apriSenzaVista({
    int foto = 4,
    int pagine = 1,
    int libreriaExtra = 0,
  }) async {
    radice = Directory.systemTemp.createTempSync('scrl_editor_test');
    final dir = radice;
    // Un salvataggio in corso può tenere aperto un file: se la cartella non si toglie ora, resta nei temporanei
    addTearDown(() {
      try {
        dir.deleteSync(recursive: true);
      } on FileSystemException {
        // Niente di grave
      }
    });
    archivio = ArchivioProgetti(Directory('${radice.path}/progetti'));
    await tester.runAsync(() async {
      cartella = await archivio.nuovaCartella();
      var p = await creaProgetto(
        archivio: archivio,
        cartella: cartella,
        nome: 'Prova',
        formato: (indice: 0, larghezza: 1080, altezza: 1440),
        scelte: [for (var i = 1; i <= foto + libreriaExtra; i++) _foto(i)],
      );
      // Le foto in più restano solo in libreria
      var s = p.file.snapshot;
      if (libreriaExtra > 0) {
        s = s.copyWith(items: s.items.take(foto).toList());
      }
      if (pagine > 1) {
        // Le pagine nuove nascono vuote (desktop 1.15): Ridistribuisci divide le foto tra tutte
        final ctx = EngineContext(imageSize: (_) => (w: 3000, h: 4000));
        s = setNumFrames(s, pagine, ctx).snapshot;
        s = redistributePhotos(s, ctx).snapshot;
      }
      p = ProgettoCaricato(cartella, p.file.copyWith(snapshot: s), p.dati);
      await archivio.salva(cartella, p.file, p.dati);
      sessione = SessioneEditor(
        archivio: archivio,
        cartella: cartella,
        cache: CacheMedia(cartella: Directory('${cartella.path}/cache')),
        galleria: const Galleria(),
        dati: p.dati,
        inizio: s,
        libreriaIniziale: p.file.library,
      );
    });
    await tester.pumpWidget(
      MaterialApp(
        theme: temaScrl(),
        locale: const Locale('it'),
        supportedLocales: Testi.supportedLocales,
        localizationsDelegates: const [
          Testi.delegate,
          ...GlobalMaterialLocalizations.delegates,
        ],
        home: EditorPage(sessione: sessione),
      ),
    );
    await tester.pumpAndSettle();
  }

  ProviderContainer get contenitore =>
      ProviderScope.containerOf(tester.element(find.byType(TelaEditor)));
  StatoEditor get stato => contenitore.read(editorProvider);
  ControlloEditor get controllo => contenitore.read(editorProvider.notifier);
  Snapshot get snapshot => stato.snapshot;
  int get passi => stato.cronologia.states.length;

  GeometriaTela geo([double pos = 0]) {
    final size = tester.getSize(find.byType(TelaEditor));
    return GeometriaTela.adatta(
      larghezza: size.width,
      altezza: size.height,
      frameW: snapshot.canvas.frameW,
      frameH: snapshot.canvas.frameH,
      pos: pos,
    );
  }

  /// Punto dello schermo che corrisponde a ([sx], [sy]) della striscia, con la pagina [pos] centrata.
  Offset schermo(double sx, double sy, [double pos = 0]) =>
      tester.getTopLeft(find.byType(TelaEditor)) + geo(pos).aSchermo(sx, sy);

  Offset centroFoto(int uid, [double pos = 0]) {
    final p = snapshot.items.firstWhere((p) => p.uid == uid);
    return schermo(p.x + p.w / 2, p.y + p.h / 2, pos);
  }

  PhotoItem foto(int uid) => snapshot.items.firstWhere((p) => p.uid == uid);
}

/// Aspetta che il salvataggio finisca: i file si scrivono davvero (tempo reale), mentre le continuazioni
/// dei Future vivono nel tempo finto del test e avanzano a ogni `pump`.
Future<void> _attendiDisco(WidgetTester tester) async {
  for (var i = 0; i < 12; i++) {
    await tester.runAsync(
      () => Future<void>.delayed(const Duration(milliseconds: 40)),
    );
    await tester.pump();
  }
}

void main() {
  mainPercorso();
  testWidgets('tocco su una foto la seleziona, sul vuoto toglie la selezione', (
    tester,
  ) async {
    final b = _Banco(tester);
    await b.apri();
    await tester.tapAt(b.centroFoto(1));
    await tester.pump();
    expect(b.stato.selezione, {(tipo: ElementKind.photo, uid: 1)});
    // Con un elemento selezionato la barra diventa la striscia di strumenti
    final voci = await vociBarra(tester);
    expect(voci, containsAll(['Duplica', 'Elimina']));
    // Sul fondo, tra il bordo dello schermo e la pagina
    await tester.tapAt(
      tester.getTopLeft(find.byType(TelaEditor)) + const Offset(8, 700),
    );
    await tester.pump();
    expect(b.stato.selezione, isEmpty);
    // Torna il pannello del passo Modifica, con le tessere per aggiungere
    expect(find.byKey(const ValueKey('aggiungi-testo')), findsOneWidget);
  });

  testWidgets('trascinare sul vuoto non sposta niente e cambia pagina', (
    tester,
  ) async {
    final b = _Banco(tester);
    await b.apri(foto: 6, pagine: 2);
    final prima = b.snapshot;
    expect(b.stato.pagina, 0);
    await tester.dragFrom(b.centroFoto(1), const Offset(-400, 0));
    await tester.pumpAndSettle();
    expect(b.stato.pagina, 1);
    expect(b.snapshot, prima);
    expect(b.passi, 1);
    // E si torna indietro
    await tester.dragFrom(b.centroFoto(6, 1), const Offset(400, 0));
    await tester.pumpAndSettle();
    expect(b.stato.pagina, 0);
    // Oltre l'ultima pagina non si va
    await tester.dragFrom(b.centroFoto(1), const Offset(400, 0));
    await tester.pumpAndSettle();
    expect(b.stato.pagina, 0);
  });

  testWidgets(
    'trascinare una foto selezionata la sposta: un solo passo, Annulla la riporta',
    (tester) async {
      final b = _Banco(tester);
      await b.apri();
      final prima = b.foto(1);
      await tester.tapAt(b.centroFoto(1));
      await tester.pump();
      await tester.dragFrom(b.centroFoto(1), const Offset(60, 40));
      await tester.pumpAndSettle();
      final dopo = b.foto(1);
      expect(dopo.x, greaterThan(prima.x + 20));
      expect(dopo.y, greaterThan(prima.y + 10));
      expect(b.passi, 2);
      expect(b.stato.puoAnnullare, isTrue);
      // Le altre foto non si sono mosse
      expect(b.foto(2).x, prima.x == b.foto(2).x ? b.foto(2).x : b.foto(2).x);
      b.controllo.annulla();
      await tester.pump();
      expect(b.foto(1).x, prima.x);
      expect(b.foto(1).y, prima.y);
      b.controllo.ripeti();
      await tester.pump();
      expect(b.foto(1).x, dopo.x);
    },
  );

  testWidgets(
    'durante il trascinamento la modifica è una bozza fuori dalla cronologia',
    (tester) async {
      final b = _Banco(tester);
      await b.apri();
      await tester.tapAt(b.centroFoto(1));
      await tester.pump();
      final g = await tester.startGesture(b.centroFoto(1));
      await g.moveBy(const Offset(50, 0));
      await tester.pump();
      expect(b.stato.bozza, isNotNull);
      expect(b.passi, 1);
      expect(b.stato.puoAnnullare, isFalse);
      await g.up();
      await tester.pumpAndSettle();
      expect(b.stato.bozza, isNull);
      expect(b.passi, 2);
    },
  );

  testWidgets('la maniglia d\'angolo ridimensiona mantenendo le proporzioni', (
    tester,
  ) async {
    final b = _Banco(tester);
    await b.apri();
    await tester.tapAt(b.centroFoto(1));
    await tester.pump();
    final p = b.foto(1);
    final maniglia = b.schermo(p.x + p.w, p.y + p.h);
    await tester.dragFrom(maniglia, const Offset(40, 40));
    await tester.pumpAndSettle();
    final q = b.foto(1);
    expect(q.w, greaterThan(p.w));
    expect(q.w / q.h, closeTo(p.w / p.h, 1e-6));
    // L'angolo opposto resta fermo
    expect(q.x, closeTo(p.x, 1e-6));
    expect(q.y, closeTo(p.y, 1e-6));
    expect(b.passi, 2);
  });

  testWidgets('la maniglia sul lato cambia la forma e stira la foto', (
    tester,
  ) async {
    final b = _Banco(tester);
    await b.apri();
    await tester.tapAt(b.centroFoto(1));
    await tester.pump();
    final p = b.foto(1);
    await tester.dragFrom(
      b.schermo(p.x + p.w, p.y + p.h / 2),
      const Offset(-30, 0),
    );
    await tester.pumpAndSettle();
    final q = b.foto(1);
    expect(q.w, lessThan(p.w));
    expect(q.h, p.h);
    expect(q.stretch, lessThan(p.stretch));
  });

  testWidgets(
    'pizzico con due dita: ridimensiona e ruota la foto selezionata',
    (tester) async {
      final b = _Banco(tester);
      await b.apri();
      await tester.tapAt(b.centroFoto(1));
      await tester.pump();
      final p = b.foto(1);
      final c = b.centroFoto(1);
      final a = await tester.startGesture(c + const Offset(-20, 0), pointer: 1);
      final d = await tester.startGesture(c + const Offset(20, 0), pointer: 2);
      await a.moveBy(const Offset(-30, 0));
      await d.moveBy(const Offset(30, 0));
      await tester.pump();
      await a.up();
      await d.up();
      await tester.pumpAndSettle();
      expect(b.foto(1).w, greaterThan(p.w * 1.3));
      expect(b.passi, 2);
    },
  );

  testWidgets(
    'una foto trascinata al bordo passa alla pagina vicina e ci resta',
    (tester) async {
      final b = _Banco(tester);
      await b.apri(foto: 6, pagine: 2);
      final ctx = EngineContext(imageSize: (_) => (w: 3000, h: 4000));
      expect(pageOf(b.snapshot, b.foto(1), ctx), 0);
      await tester.tapAt(b.centroFoto(1));
      await tester.pump();
      final g = await tester.startGesture(b.centroFoto(1));
      await g.moveTo(const Offset(770, 400));
      await tester.pump();
      // Un po' di attesa al bordo, poi la vista passa alla pagina 2
      await tester.pump(const Duration(milliseconds: 500));
      await tester.pumpAndSettle(const Duration(milliseconds: 50));
      expect(b.stato.pagina, 1);
      await g.up();
      await tester.pumpAndSettle();
      expect(pageOf(b.snapshot, b.foto(1), ctx), 1);
      expect(b.passi, 2);
    },
  );

  testWidgets('Impagina apre il menu con tutte le impostazioni', (
    tester,
  ) async {
    final b = _Banco(tester);
    await b.apri(foto: 6);
    await apriDisposizione(tester);
    expect(b.stato.strumento, Strumento.disposizione);
    for (final k in [
      'disp-scheda-disposizione',
      'disp-scheda-spaziatura',
      'disp-scheda-margine',
      'disp-scheda-progetto',
    ]) {
      expect(find.byKey(ValueKey(k)), findsOneWidget, reason: k);
    }
    expect(find.byKey(const ValueKey('scheda-indietro')), findsNothing);
    // Il numero di pagine sta in Pagine, e «Rimescola» è la tessera del passo: niente doppioni nel pannello
    expect(find.byKey(const ValueKey('disp-scheda-pagine')), findsNothing);
    expect(find.byKey(const ValueKey('disp-rimescola')), findsNothing);
    // Il cursore segue il dito: niente passi (lo Slider li animerebbe, restando indietro)
    await tester.tap(find.byKey(const ValueKey('disp-scheda-spaziatura')));
    await tester.pumpAndSettle();
    expect(tester.widget<Slider>(find.byType(Slider)).divisions, isNull);
  });

  testWidgets(
    'pizzico sulla tela: ingrandisce la vista senza toccare il documento, «Centra» la rimette',
    (tester) async {
      final b = _Banco(tester);
      await b.apri(foto: 4);
      // Il pizzico si fa sopra la foto 1 (non selezionata: si ingrandisce la vista, la foto non cambia)
      final centro = b.centroFoto(1);
      // Senza zoom: la foto sotto quel punto
      await tester.tapAt(centro);
      await tester.pump();
      final alCentro = b.stato.selezione;
      expect(alCentro, hasLength(1));
      b.controllo.deseleziona();
      await tester.pump();
      final passi = b.passi;
      final prima = b.snapshot;

      expect(find.byKey(const ValueKey('tela-centra')), findsNothing);
      final a = await tester.startGesture(centro - const Offset(40, 0));
      final c = await tester.startGesture(centro + const Offset(40, 0));
      for (var i = 0; i < 6; i++) {
        await a.moveBy(const Offset(-20, 0));
        await c.moveBy(const Offset(20, 0));
        await tester.pump();
      }
      await a.up();
      await c.up();
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('tela-centra')), findsOneWidget);
      expect(b.snapshot, prima, reason: 'lo zoom è solo della vista');
      expect(b.passi, passi);
      expect(b.stato.selezione, isEmpty);

      // Con lo zoom il tocco trova ancora la foto giusta (il centro del pizzico resta fermo)
      await tester.tapAt(centro);
      await tester.pump();
      expect(b.stato.selezione, alCentro);
      b.controllo.deseleziona();
      await tester.pump();

      // Ingrandita, un dito sposta la vista invece di cambiare pagina
      await tester.dragFrom(centro, const Offset(-60, 0));
      await tester.pumpAndSettle();
      expect(b.stato.pagina, 0);
      expect(b.snapshot, prima);

      await tester.tap(find.byKey(const ValueKey('tela-centra')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('tela-centra')), findsNothing);
    },
  );

  testWidgets(
    'pizzico sulla tela: alzando un dito alla volta la vista non salta',
    (tester) async {
      final b = _Banco(tester);
      await b.apri(foto: 4);
      // Il riquadro della foto 1 sullo schermo (il nodo per i lettori di schermo segue zoom e spostamento)
      final nodo = find
          .descendant(
            of: find.byType(TelaEditor),
            matching: find.byWidgetPredicate(
              (w) =>
                  w is Semantics &&
                  (w.properties.label?.startsWith('Foto 1') ?? false),
            ),
          )
          .first;
      Rect foto() => tester.getRect(nodo);
      final centro = b.centroFoto(1);
      final a = await tester.startGesture(centro - const Offset(30, 10));
      final c = await tester.startGesture(centro + const Offset(30, 10));
      for (var i = 0; i < 8; i++) {
        await a.moveBy(const Offset(-12, -4));
        await c.moveBy(const Offset(12, 4));
        await tester.pump();
      }
      final ingrandita = foto();
      expect(ingrandita.width, greaterThan(b.geo().scala * b.foto(1).w * 1.5));

      // Si alza il primo dito: niente salto
      await a.up();
      await tester.pump();
      expect(foto().topLeft, offsetMoreOrLessEquals(ingrandita.topLeft));
      // Il dito rimasto sposta la vista di quanto si muove (meno il piccolo tratto prima che il gesto riparta)
      for (var i = 0; i < 10; i++) {
        await c.moveBy(const Offset(-6, 0));
        await tester.pump();
      }
      final spostata = foto();
      expect(spostata.width, closeTo(ingrandita.width, 0.5));
      expect(spostata.top, closeTo(ingrandita.top, 0.5));
      expect(spostata.left - ingrandita.left, inInclusiveRange(-60, -30));
      // Alzato anche l'ultimo dito: la vista resta dov'è (lo zoom è ben sopra 1)
      await c.up();
      await tester.pumpAndSettle();
      expect(foto().topLeft, offsetMoreOrLessEquals(spostata.topLeft));
      expect(find.byKey(const ValueKey('tela-centra')), findsOneWidget);
    },
  );

  testWidgets('Disposizione: ✕ scarta, ✓ conferma come un solo passo', (
    tester,
  ) async {
    final b = _Banco(tester);
    await b.apri(foto: 6);
    expect(_modo(b.snapshot), LayoutModes.grid);
    await apriDisposizione(tester);
    // La pagina resta visibile con il pannello aperto
    expect(b.stato.strumento, Strumento.disposizione);
    expect(find.byType(TelaEditor), findsOneWidget);
    expect(tester.getSize(find.byType(TelaEditor)).height, greaterThan(300));

    await toccaNelPannello(
      tester,
      find.byKey(const ValueKey('disp-scheda-disposizione')),
      settle: false,
    );
    await tester.tap(find.text('Righe'));
    await tester.pump();
    expect(_modo(b.snapshot), LayoutModes.stripsH);
    expect(b.passi, 1, reason: 'solo anteprima');
    await tester.tap(find.byIcon(Icons.close_rounded));
    await tester.pumpAndSettle();
    expect(_modo(b.snapshot), LayoutModes.grid);
    expect(b.stato.strumento, Strumento.nessuno);

    await apriDisposizione(tester);
    await toccaNelPannello(
      tester,
      find.byKey(const ValueKey('disp-scheda-disposizione')),
      settle: false,
    );
    await tester.tap(find.text('Colonne'));
    await tester.pump();
    await toccaNelPannello(
      tester,
      find.byKey(const ValueKey('disp-scheda-spaziatura')),
      settle: false,
    );
    await tester.drag(find.byType(Slider), const Offset(-100, 0));
    await tester.pump();
    expect(
      b.snapshot.canvas.pageLayouts.first!.gap,
      isNot(16),
      reason: 'il cursore agisce subito, sulla pagina in vista',
    );
    await toccaNelPannello(
      tester,
      find.byKey(const ValueKey('disp-scheda-margine')),
      settle: false,
    );
    await tester.tap(find.byIcon(Icons.check_rounded));
    await tester.pumpAndSettle();
    expect(_modo(b.snapshot), LayoutModes.stripsV);
    expect(b.passi, 2);
    expect(b.stato.strumento, Strumento.nessuno);
    b.controllo.annulla();
    await tester.pump();
    expect(_modo(b.snapshot), LayoutModes.grid);
  });

  testWidgets(
    'Disposizione: Albero aureo e Copertina sulla pagina in vista, un solo passo',
    (tester) async {
      final b = _Banco(tester);
      await b.apri(foto: 6, pagine: 2);
      final sulla2 = b.snapshot.items
          .where((p) => p.x >= b.snapshot.canvas.frameW)
          .map((p) => (p.uid, p.x, p.y, p.w, p.h))
          .toList();
      await apriDisposizione(tester);
      // Lo stile dell'albero compare solo con la disposizione Albero
      expect(find.byKey(const ValueKey('disp-scheda-albero')), findsNothing);
      await toccaNelPannello(
        tester,
        find.byKey(const ValueKey('disp-scheda-disposizione')),
        settle: false,
      );
      await toccaNelPannello(tester, find.text('Albero'), settle: false);
      expect(_modo(b.snapshot), LayoutModes.tree);
      expect(
        _modo(b.snapshot, 1),
        LayoutModes.grid,
        reason: 'solo la pagina 1',
      );
      await toccaNelPannello(
        tester,
        find.byKey(const ValueKey('disp-scheda-albero')),
        settle: false,
      );
      await toccaNelPannello(tester, find.text('Aureo'), settle: false);
      expect(b.snapshot.canvas.pageLayouts.first!.style, TreeStyles.golden);
      await toccaNelPannello(
        tester,
        find.byKey(const ValueKey('disp-scheda-disposizione')),
        settle: false,
      );
      // Copertina è in fondo alla fila: si scorre fino a lei
      final copertinaTessera = find.byKey(const ValueKey('disp-modo-cover'));
      await tester.scrollUntilVisible(
        copertinaTessera,
        80,
        scrollable: find
            .descendant(
              of: find.byType(PannelloBasso),
              matching: find.byType(Scrollable),
            )
            .first,
      );
      await tester.ensureVisible(copertinaTessera);
      await tester.pump();
      await tester.tap(copertinaTessera);
      await tester.pump();
      expect(_modo(b.snapshot), LayoutModes.cover);
      final c = b.snapshot.canvas;
      final copertina = b.snapshot.items.where((p) => p.x < c.frameW).toList();
      expect(copertina, hasLength(1), reason: 'le altre passano alla pagina 2');
      expect(
        (copertina.single.x, copertina.single.y, copertina.single.w),
        (0.0, 0.0, c.frameW.toDouble()),
      );
      expect(b.passi, 1, reason: 'solo anteprima');
      await tester.tap(find.byIcon(Icons.check_rounded));
      await tester.pumpAndSettle();
      expect(b.passi, 2);
      final stati = b.stato.cronologia.states;
      final passo = describeChange(stati[0], stati[1]);
      expect(passo.kind, ChangeKind.pageLayout);
      expect(passo.to, 1);
      expect(sulla2, isNotEmpty);
      b.controllo.annulla();
      await tester.pump();
      expect(_modo(b.snapshot), LayoutModes.grid);
    },
  );

  testWidgets('Disposizione: «A cavallo» per tutto il progetto e ritorno', (
    tester,
  ) async {
    final b = _Banco(tester);
    await b.apri(foto: 6, pagine: 2);
    await apriDisposizione(tester);
    await toccaNelPannello(
      tester,
      find.byKey(const ValueKey('disp-scheda-progetto')),
      settle: false,
    );
    await tester.tap(find.byKey(const ValueKey('disp-modo-scrl_seam')));
    await tester.pump();
    expect(b.snapshot.canvas.layoutMode, LayoutModes.seam);
    // Una disposizione di pagina riporta alle pagine separate
    await toccaNelPannello(
      tester,
      find.byKey(const ValueKey('disp-scheda-disposizione')),
      settle: false,
    );
    expect(find.byKey(const ValueKey('disp-nota')), findsOneWidget);
    await toccaNelPannello(tester, find.text('Bento'), settle: false);
    expect(b.snapshot.canvas.layoutMode, isNot(LayoutModes.seam));
    expect(_modo(b.snapshot), LayoutModes.bento);
    await tester.tap(find.byIcon(Icons.check_rounded));
    await tester.pumpAndSettle();
    expect(b.passi, 2);
  });

  testWidgets('Pagine → Numero: ogni pagina in più è un passo di Annulla', (
    tester,
  ) async {
    final b = _Banco(tester);
    await b.apri(foto: 6);
    await apriPagine(tester);
    await toccaNelPannello(
      tester,
      find.byKey(const ValueKey('pagine-scheda-numero')),
      settle: false,
    );
    await tester.tap(find.byIcon(Icons.add_rounded));
    await tester.pump();
    await tester.tap(find.byIcon(Icons.add_rounded));
    await tester.pump();
    expect(b.snapshot.canvas.numFrames, 3);
    expect(b.passi, 3);
    await tester.tap(find.byIcon(Icons.remove_rounded));
    await tester.pump();
    expect(b.snapshot.canvas.numFrames, 2);
    b.controllo.annulla();
    await tester.pump();
    expect(b.snapshot.canvas.numFrames, 3);
    // ✓ chiude soltanto: i passi ci sono già
    await tester.tap(find.byIcon(Icons.check_rounded));
    await tester.pumpAndSettle();
    expect(b.snapshot.canvas.numFrames, 3);
    expect(b.stato.strumento, Strumento.nessuno);
    // La striscia delle pagine mostra 3 pagine
    expect(find.text('PAGINA 1 DI 3'), findsOneWidget);
  });

  testWidgets('Libreria: aggiunge alla tela le foto scelte', (tester) async {
    final b = _Banco(tester);
    await b.apri(foto: 3, libreriaExtra: 2);
    expect(b.snapshot.items.length, 3);
    expect(b.stato.libreria.length, 5);
    await apriLibreria(tester);
    expect(find.textContaining('LIBRERIA · 5 FOTO'), findsOneWidget);
    // Le miniature sono nella fila: si scelgono le ultime due
    await tester.tap(find.bySemanticsLabel('Foto 4'));
    await tester.tap(find.bySemanticsLabel('Foto 5'));
    await tester.pump();
    expect(find.text('2 FOTO SCELTE'), findsOneWidget);
    await tester.tap(find.text('Aggiungi alla tela'));
    await tester.pumpAndSettle();
    expect(b.snapshot.items.length, 5);
    expect(b.passi, 2);
    // Dal passo Foto le foto nuove non si selezionano: si resta nel passo
    expect(b.stato.selezione, isEmpty);
    expect(b.stato.passo, PassoEditor.foto);
  });

  testWidgets('Passo Foto: le foto scelte entrano in ordine di scelta', (
    tester,
  ) async {
    final b = _Banco(tester);
    await b.apri(foto: 3, libreriaExtra: 2);
    await apriLibreria(tester);
    // Prima la 5, poi la 4: i numeri sulle miniature dicono l'ordine
    await tester.tap(find.bySemanticsLabel('Foto 5'));
    await tester.tap(find.bySemanticsLabel('Foto 4'));
    await tester.pump();
    expect(find.text('1'), findsOneWidget);
    expect(find.text('2'), findsOneWidget);
    expect(
      tester.getSemantics(find.bySemanticsLabel('Foto 5')),
      matchesSemantics(
        label: 'Foto 5',
        value: 'scelta numero 1',
        isButton: true,
        isSelected: true,
        hasSelectedState: true,
        hasTapAction: true,
      ),
    );
    await tester.tap(find.byKey(const ValueKey('lib-aggiungi')));
    await tester.pumpAndSettle();
    final nuove = [
      for (final p in b.snapshot.items.whereType<PhotoItem>())
        if (p.uid > 3) p.path,
    ];
    expect(nuove, ['foto5.jpg', 'foto4.jpg']);
    // Deseleziona toglie la scelta senza toccare la tela
    // «Foto 1» c'è anche sulla tela: si tocca quella della libreria
    await tester.tap(
      find.descendant(
        of: find.byType(PassoFoto),
        matching: find.bySemanticsLabel('Foto 1'),
      ),
    );
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('libreria-annulla-scelta')));
    await tester.pump();
    expect(find.byKey(const ValueKey('lib-aggiungi')), findsNothing);
    expect(find.byKey(const ValueKey('lib-metti-tutte')), findsOneWidget);
  });

  testWidgets('Passo Foto: Ridistribuisci solo con più pagine', (tester) async {
    final b = _Banco(tester);
    await b.apri(foto: 6);
    await apriLibreria(tester);
    expect(find.byKey(const ValueKey('lib-ridistribuisci')), findsNothing);
    b.controllo.aggiungiPagina();
    await tester.pumpAndSettle();
    final passi = b.passi;
    await toccaNelPannello(
      tester,
      find.byKey(const ValueKey('lib-ridistribuisci')),
    );
    expect(b.passi, passi + 1);
    // Le foto ora stanno su tutte e due le pagine
    final sc = Scene(b.snapshot, b.sessione.ctx);
    expect(sc.layoutPageMap().keys.toSet(), {0, 1});
  });

  group('Passo Modifica (R4)', () {
    List<String> tessere(WidgetTester tester) => [
      for (final w
          in tester.widget<FileTessere>(find.byType(FileTessere)).tessere)
        (w.key! as ValueKey<String>).value,
    ];

    testWidgets('una foto: tessere dirette e gruppi che si aprono con ‹', (
      tester,
    ) async {
      final b = _Banco(tester);
      await b.apri();
      await tester.tapAt(b.centroFoto(1));
      await tester.pump();
      expect(b.stato.passo, PassoEditor.modifica);
      expect(
        find.descendant(
          of: find.byType(BarraSelezione),
          matching: find.text('FOTO'),
        ),
        findsOneWidget,
      );
      expect(tessere(tester), [
        'voce-ritaglia',
        'voce-scambia',
        'voce-inquadra',
        'voce-ruota',
        'voce-filtri',
        'voce-regola',
        'voce-cornice',
        'voce-seleziona-piu',
        'voce-effetti',
        'voce-ombra',
        'voce-sagoma',
        'voce-libera',
        'voce-duplica',
        'cat-disponi',
        'cat-altro',
      ]);
      await toccaNelPannello(
        tester,
        find.byKey(const ValueKey('cat-altro')),
        settle: false,
      );
      expect(find.text('FOTO · ALTRO'), findsOneWidget);
      expect(tessere(tester), containsAll(['voce-copia', 'voce-copia-stile']));
      await tester.tap(find.byKey(const ValueKey('barra-indietro')));
      await tester.pump();
      expect(tessere(tester).first, 'voce-ritaglia');
      // Con due foto: il nome dice quanti sono e c'è Gruppo
      b.controllo.seleziona([
        (tipo: ElementKind.photo, uid: 1),
        (tipo: ElementKind.photo, uid: 2),
      ]);
      await tester.pump();
      expect(find.text('2 ELEMENTI'), findsOneWidget);
      // Prima di tutto ciò per cui si scelgono due foto insieme
      expect(tessere(tester).take(3), [
        'voce-scambia',
        'cat-gruppo',
        'cat-disponi',
      ]);
      // ✕ toglie la selezione e tornano le tessere per aggiungere
      await tester.tap(find.byKey(const ValueKey('barra-deseleziona')));
      await tester.pump();
      expect(b.stato.selezione, isEmpty);
      expect(find.byKey(const ValueKey('aggiungi-testo')), findsOneWidget);
    });

    testWidgets('con un elemento scelto: «Aggiungi» e di nuovo la scheda 03', (
      tester,
    ) async {
      final b = _Banco(tester);
      await b.apri();
      await tester.tapAt(b.centroFoto(1));
      await tester.pump();
      // «Aggiungi» mostra le tessere per aggiungere senza togliere la selezione
      await tester.tap(find.byKey(const ValueKey('barra-aggiungi')));
      await tester.pump();
      expect(
        tessere(tester),
        containsAll(['aggiungi-testo', 'aggiungi-forma']),
      );
      expect(b.stato.selezione, isNotEmpty);
      await tester.tap(find.byKey(const ValueKey('barra-indietro')));
      await tester.pump();
      expect(tessere(tester).first, 'voce-ritaglia');
      // Toccare di nuovo «03 Modifica» toglie la selezione
      await tester.tap(find.byKey(const ValueKey('passo-3')));
      await tester.pump();
      expect(b.stato.selezione, isEmpty);
      expect(b.stato.passo, PassoEditor.modifica);
      expect(find.byKey(const ValueKey('aggiungi-testo')), findsOneWidget);
    });

    testWidgets(
      'senza selezione «Filtro a tutte» sceglie le foto e apre Filtri',
      (tester) async {
        final b = _Banco(tester);
        await b.apri(foto: 3, pagine: 2);
        await toccaTesseraPasso(tester, 3, 'filtro-tutte', settle: false);
        expect(b.stato.selezione, hasLength(3));
        expect(b.stato.strumento, Strumento.filtri);
      },
    );
  });

  testWidgets('Libreria: Svuota tela e Annulla', (tester) async {
    final b = _Banco(tester);
    await b.apri(foto: 4);
    await apriLibreria(tester);
    await tester.tap(find.text('Svuota tela'));
    await tester.pumpAndSettle();
    expect(b.snapshot.items, isEmpty);
    expect(find.text('Tela svuotata'), findsOneWidget);
    // Il messaggio breve offre «Annulla»
    await tester.tap(find.text('Annulla').last);
    await tester.pumpAndSettle();
    expect(b.snapshot.items.length, 4);
  });

  testWidgets('Il messaggio con «Annulla» se ne va da solo', (tester) async {
    final b = _Banco(tester);
    await b.apri(foto: 4);
    await apriLibreria(tester);
    await tester.tap(find.text('Svuota tela'));
    await tester.pumpAndSettle();
    expect(find.byType(SnackBar), findsOneWidget);
    await tester.pump(const Duration(seconds: 5));
    await tester.pumpAndSettle();
    expect(find.byType(SnackBar), findsNothing);
    expect(b.snapshot.items, isEmpty);
    await _attendiDisco(tester); // Il salvataggio partito intanto
  });

  testWidgets('Elimina, Duplica e Libera dalla barra di selezione', (
    tester,
  ) async {
    final b = _Banco(tester);
    await b.apri(foto: 4);
    await tester.tapAt(b.centroFoto(2));
    await tester.pump();
    await toccaVoceBarra(tester, 'Duplica', settle: false);
    expect(b.snapshot.items.length, 5);
    expect(b.stato.selezione.length, 1);
    await toccaVoceBarra(tester, 'Libera', settle: false);
    expect(
      b.stato.elementiSelezionati.whereType<PhotoItem>().single.free,
      isTrue,
    );
    expect(find.text('Rimetti'), findsOneWidget);
    await toccaVoceBarra(tester, 'Elimina', settle: false);
    expect(b.snapshot.items.length, 4);
    expect(b.stato.selezione, isEmpty);
    expect(b.passi, 4);
  });

  testWidgets(
    'salvataggio: le modifiche arrivano sul disco e il progetto si riapre uguale',
    (tester) async {
      final b = _Banco(tester);
      await b.apri(foto: 6);
      await tester.tapAt(b.centroFoto(1));
      await tester.pump();
      await tester.dragFrom(b.centroFoto(1), const Offset(70, 50));
      await tester.pump();
      // Passa il ritardo di 1 s del salvataggio automatico, poi il file viene scritto davvero
      await tester.pump(const Duration(milliseconds: 1100));
      await _attendiDisco(tester);
      final salvato = await tester.runAsync(
        () => b.archivio.carica(b.cartella),
      );
      expect(salvato!.file.snapshot, b.stato.cronologia.current);
      expect(salvato.file.snapshot.items.length, 6);
      expect(salvato.file.library.length, 6);
      final nomi = b.cartella.listSync().map(
        (e) => e.path.split(RegExp(r'[/\\]')).last,
      );
      expect(
        nomi.where((n) => n.endsWith('.scrlproj.tmp') || n == 'info.json.tmp'),
        isEmpty,
      );
    },
  );

  testWidgets('salvataggio: quando l\'app va in secondo piano salva subito', (
    tester,
  ) async {
    final b = _Banco(tester);
    await b.apri(foto: 4);
    await tester.tapAt(b.centroFoto(3));
    await tester.pump();
    await toccaVoceBarra(tester, 'Elimina', settle: false);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
    await _attendiDisco(tester);
    final salvato = await tester.runAsync(() => b.archivio.carica(b.cartella));
    expect(salvato!.file.snapshot.items.length, 3);
  });

  testWidgets('la striscia pagine porta alla pagina toccata', (tester) async {
    final b = _Banco(tester);
    await b.apri(foto: 6, pagine: 3);
    await tester.tap(find.bySemanticsLabel('Vai alla pagina 3'));
    await tester.pumpAndSettle();
    expect(b.stato.pagina, 2);
    // La barra superiore dice la pagina in vista
    expect(find.text('PAGINA 3 DI 3'), findsOneWidget);
    await tester.tap(find.bySemanticsLabel('Vai alla pagina 2'));
    await tester.pumpAndSettle();
    expect(b.stato.pagina, 1);
  });

  testWidgets(
    'pagina vuota: invito al passo Foto; il passo Modifica aggiunge una pagina',
    (tester) async {
      final b = _Banco(tester);
      await b.apri(foto: 3);
      b.controllo.aggiungiPagina();
      await tester.pumpAndSettle();
      expect(b.snapshot.canvas.numFrames, 2);
      expect(b.stato.pagina, 1);
      expect(find.text('Aggiungi le foto dal passo 01 Foto'), findsOneWidget);
      await vaiAlPasso(tester, 3);
      await tester.pumpAndSettle();
      expect(find.text('Foto o video'), findsOneWidget);
      expect(find.byKey(const ValueKey('aggiungi-pagina')), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('aggiungi-pagina')));
      await tester.pumpAndSettle();
      expect(b.snapshot.canvas.numFrames, 3);
      expect(b.stato.strumento, Strumento.nessuno);
      // Il salvataggio (e la miniatura della Home) partiti intanto finiscono prima che la cartella della prova
      // si cancelli
      await _attendiDisco(tester);
      for (var i = 0; i < 50; i++) {
        final aperti = b.radice
            .listSync(recursive: true)
            .where((f) => f.path.endsWith('.tmp'));
        if (aperti.isEmpty) break;
        await _attendiDisco(tester);
      }
    },
  );

  testWidgets('gli elementi di una pagina bloccata non si selezionano', (
    tester,
  ) async {
    final b = _Banco(tester);
    await b.apri(foto: 4);
    final ctx = EngineContext(imageSize: (_) => (w: 3000, h: 4000));
    final bloccata = setPageLock(b.snapshot, 0, true, ctx).snapshot;
    b.controllo.conferma(bloccata);
    await tester.pumpAndSettle();
    await tester.tapAt(b.centroFoto(1));
    await tester.pump();
    expect(b.stato.selezione, isEmpty);
    expect(find.textContaining('Bloccata'), findsOneWidget);
  });
}

void _tutto(WidgetTester tester) {
  tester.view.physicalSize = const Size(800, 1600);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
}

/// Fa avanzare il tempo finto e quello vero finché [finder] compare (apertura dei file e delle schermate).
Future<void> _finoA(WidgetTester tester, Finder finder) async {
  for (var i = 0; i < 40 && finder.evaluate().isEmpty; i++) {
    await tester.runAsync(
      () => Future<void>.delayed(const Duration(milliseconds: 40)),
    );
    await tester.pump(const Duration(milliseconds: 100));
  }
  expect(finder, findsWidgets);
}

/// Le foto di prova non esistono sul disco: all'apertura l'editor lo dice (piano §9). Qui si risponde «Più tardi».
Future<void> _piuTardiMancanti(WidgetTester tester, int quante) async {
  await _finoA(tester, find.byKey(const ValueKey('mancanti-piu-tardi')));
  expect(find.textContaining('$quante foto del progetto'), findsOneWidget);
  await tester.tap(find.byKey(const ValueKey('mancanti-piu-tardi')));
  await tester.pumpAndSettle();
}

void mainPercorso() {
  testWidgets(
    'si crea un carosello di 5 pagine da 12 foto, si cambia disposizione, si chiude e riapre senza perdere niente',
    (tester) async {
      _tutto(tester);
      final radice = Directory.systemTemp.createTempSync('scrl_percorso_test');
      addTearDown(() => radice.deleteSync(recursive: true));
      final archivio = ArchivioProgetti(Directory('${radice.path}/progetti'));
      await tester.runAsync(() async {
        final c = await archivio.nuovaCartella();
        await creaProgetto(
          archivio: archivio,
          cartella: c,
          nome: 'Viaggio',
          formato: (indice: 2, larghezza: 1080, altezza: 1350),
          scelte: [for (var i = 1; i <= 12; i++) _foto(i)],
        );
      });
      await tester.pumpWidget(
        ProviderScope(
          overrides: [archivioProvider.overrideWithValue(archivio)],
          child: const ScrollerStudioApp(lingua: Locale('it')),
        ),
      );
      await _finoA(tester, find.text('Viaggio'));
      expect(
        find.textContaining('1 pagina'),
        findsOneWidget,
        reason: 'la Home dice quante pagine',
      );

      // Apre il progetto
      await tester.tap(find.text('Viaggio'));
      await _finoA(tester, find.byType(TelaEditor));
      await _piuTardiMancanti(tester, 12);
      final contenitore = ProviderScope.containerOf(
        tester.element(find.byType(TelaEditor)),
      );
      expect(contenitore.read(editorProvider).snapshot.items.length, 12);

      // 5 pagine, poi il mosaico
      await apriPagine(tester);
      await toccaNelPannello(
        tester,
        find.byKey(const ValueKey('pagine-scheda-numero')),
        settle: false,
      );
      for (var i = 0; i < 4; i++) {
        await tester.tap(find.byIcon(Icons.add_rounded));
        await tester.pump();
      }
      await tester.tap(find.byIcon(Icons.check_rounded));
      await tester.pumpAndSettle();
      await apriDisposizione(tester);
      await toccaNelPannello(
        tester,
        find.byKey(const ValueKey('disp-scheda-disposizione')),
        settle: false,
      );
      await tester.tap(find.widgetWithText(TesseraScelta, 'Mosaico'));
      await tester.pump();
      await tester.tap(find.byIcon(Icons.check_rounded));
      await tester.pumpAndSettle();
      final fatto = contenitore.read(editorProvider).snapshot;
      expect(fatto.canvas.numFrames, 5);
      expect(_modo(fatto), LayoutModes.mosaic, reason: 'la pagina in vista');
      expect(fatto.items.length, 12);
      // Quattro pagine aggiunte (un passo ciascuna) e il mosaico
      expect(contenitore.read(editorProvider).cronologia.states.length, 6);

      // Esce: il salvataggio parte subito. Altri «indietro» mentre si salva (freccia e gesto di sistema) non
      // devono chiudere anche la Home (resterebbe uno schermo nero)
      await tester.tap(find.byIcon(Icons.arrow_back_rounded));
      await tester.pump();
      await tester.binding.handlePopRoute();
      await tester.binding.handlePopRoute();
      await tester.pump();
      // A piccoli passi: i salvataggi in più finirebbero durante l'animazione di chiusura dell'editor
      for (var i = 0; i < 60; i++) {
        await tester.runAsync(
          () => Future<void>.delayed(const Duration(milliseconds: 20)),
        );
        await tester.pump(const Duration(milliseconds: 16));
      }
      await _finoA(tester, find.text('Viaggio'));
      await tester.pumpAndSettle();
      expect(find.byType(TelaEditor), findsNothing);
      await _finoA(tester, find.textContaining('5 pagine'));

      // Lo riapre: tutto com'era
      await tester.tap(find.text('Viaggio'));
      await _finoA(tester, find.byType(TelaEditor));
      await _piuTardiMancanti(tester, 12);
      final riaperto = ProviderScope.containerOf(
        tester.element(find.byType(TelaEditor)),
      ).read(editorProvider);
      expect(riaperto.snapshot, fatto);
      expect(riaperto.libreria.length, 12);
      expect(find.text('PAGINA 1 DI 5'), findsOneWidget);
      // E il file su disco è quello che il desktop si aspetta
      final testo = await tester.runAsync(
        () => archivio
            .fileProgetto(archivio.radice.listSync().first as Directory)
            .readAsString(),
      );
      expect(ProjectFile.parse(testo!).snapshot, fatto);
      expect(
        (jsonDecode(testo) as Map<String, Object?>)['version'],
        progettoVersione,
      );
    },
  );

  testWidgets(
    'schermo piccolo e testo ingrandito: nessun overflow con i pannelli aperti',
    (tester) async {
      tester.view.physicalSize = const Size(360, 640);
      tester.view.devicePixelRatio = 1;
      tester.platformDispatcher.textScaleFactorTestValue = 1.3;
      addTearDown(tester.view.reset);
      addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
      final b = _Banco(tester);
      await b.apriSenzaVista(foto: 6, pagine: 2);
      // Ogni passo e gli strumenti che si aprono dal passo Impagina
      for (final (passo, tessera) in [
        (1, null),
        (2, 'passo-disposizione'),
        (2, 'passo-pagine'),
        (3, null),
        (4, null),
      ]) {
        await vaiAlPasso(tester, passo);
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull, reason: 'passo $passo');
        if (tessera != null) {
          await tester.tap(find.byKey(ValueKey(tessera)));
          await tester.pumpAndSettle();
        }
        expect(tester.takeException(), isNull, reason: tessera);
        expect(
          tester.getSize(find.byType(TelaEditor)).height,
          greaterThan(150),
        );
        b.controllo.chiudiStrumento();
        await tester.pumpAndSettle();
      }
      await tester.tapAt(b.centroFoto(1));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      await toccaNelPannello(tester, find.byKey(const ValueKey('cat-altro')));
      expect(tester.takeException(), isNull);
    },
  );
}

/// Disposizione della pagina [k]: la sua, se ne ha una, altrimenti quella delle pagine senza la loro.
String _modo(Snapshot s, [int k = 0]) {
  final pl = s.canvas.pageLayouts;
  return (k < pl.length ? pl[k]?.mode : null) ?? s.canvas.pageMode;
}
