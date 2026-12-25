/// Scelta delle foto: cartelle del telefono, ordine per data, cursore laterale, e lettura a pezzi della galleria.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter/services.dart' show PlatformException;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:photo_manager/photo_manager.dart' show AssetEntity;
import 'package:scrollr_studio/export/preferenze.dart';
import 'package:scrollr_studio/home/cursore_date.dart';
import 'package:scrollr_studio/home/scelta_foto.dart';
import 'package:scrollr_studio/l10n/app_localizations.dart';
import 'package:scrollr_studio/media/elenco_galleria.dart';
import 'package:scrollr_studio/media/galleria.dart';
import 'package:scrollr_studio/media/importa.dart';
import 'package:scrollr_studio/project/crea_progetto.dart';
import 'package:scrollr_studio/project/provider.dart';
import 'package:scrollr_studio/theme/tema.dart';

/// Un pixel: basta per copiare e misurare.
const _png =
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==';

const _camera = CartellaGalleria(id: 'cam', nome: 'Camera');
const _chat = CartellaGalleria(id: 'chat', nome: 'WhatsApp Images');

/// Galleria finta: in Camera 600 foto, una al giorno andando indietro dal 15 dicembre 2026; 4 in WhatsApp Images.
class _GalleriaFinta extends Galleria {
  List<CartellaGalleria> elencoCartelle = [_camera, _chat];
  AccessoGalleria accesso = AccessoGalleria.completo;
  bool cartelleRotte = false;
  int chat = 4;
  final List<int> pagineLette = [];

  final List<String> miniatureChieste = [];

  /// Se c'è, le miniature arrivano quando lo decide la prova (altrimenti il telefono non riesce a farle).
  Map<String, Completer<Uint8List?>>? miniature;

  /// Se c'è, le letture aspettano che si completi.
  Completer<void>? freno;

  static final DateTime _oggi = DateTime(2026, 12, 15, 12);

  List<ElementoGalleria> _foto(CartellaGalleria c) {
    ElementoGalleria f(String id, int giorni) => ElementoGalleria(
      AssetEntity(
        id: id,
        typeInt: 1,
        width: 30,
        height: 40,
        title: '$id.jpg',
        createDateSecond:
            _oggi.subtract(Duration(days: giorni)).millisecondsSinceEpoch ~/
            1000,
      ),
    );
    final cam = [for (var i = 0; i < 600; i++) f('cam$i', i)];
    final ch = [for (var i = 0; i < chat; i++) f('chat$i', i)];
    if (c == _camera) return cam;
    if (c == _chat) return ch;
    return [...ch, ...cam];
  }

  @override
  Future<AccessoGalleria> stato() async => accesso;

  /// Che cosa risponde l'utente alla richiesta del permesso.
  AccessoGalleria risposta = AccessoGalleria.completo;
  int impostazioni = 0;

  @override
  Future<AccessoGalleria> chiedi() async => accesso = risposta;

  @override
  Future<void> apriImpostazioni() async => impostazioni++;

  @override
  Future<List<CartellaGalleria>> cartelle() async =>
      cartelleRotte ? throw const FormatException('rotte') : elencoCartelle;

  @override
  Future<int> quante(CartellaGalleria cartella) async => _foto(cartella).length;

  @override
  Future<String?> posizione(CartellaGalleria cartella) async =>
      'Pictures/${cartella.id}/';

  @override
  Future<List<ElementoGalleria>> elenco({
    int pagina = 0,
    int perPagina = 60,
    CartellaGalleria cartella = CartellaGalleria.tutte,
    bool recentiPrima = true,
  }) async {
    if (perPagina > 1) pagineLette.add(pagina);
    await freno?.future;
    final l = _foto(cartella);
    return (recentiPrima ? l : l.reversed)
        .skip(pagina * perPagina)
        .take(perPagina)
        .toList();
  }

  @override
  Future<Uint8List?> miniatura(AssetEntity e) {
    miniatureChieste.add(e.id);
    return miniature?.putIfAbsent(e.id, Completer.new).future ?? Future.value();
  }
}

/// Google Foto finta: a ogni apertura rende quello che c'è in [risposta] quando la prova lo decide.
class _SelettoreFinto extends SelettoreTelefono {
  _SelettoreFinto({this.predefinito = true});

  @override
  final bool predefinito;
  final List<bool> aperture = [];
  Completer<List<FileDaImportare>> risposta = Completer();

  @override
  Future<List<FileDaImportare>> scegli({bool singola = false}) {
    aperture.add(singola);
    risposta = Completer();
    return risposta.future;
  }
}

void main() {
  late _SelettoreFinto selettore;
  late Directory progetto;
  late _GalleriaFinta galleria;
  late PreferenzeApp preferenze;
  List<FotoScelta>? fatte;

  setUp(() {
    galleria = _GalleriaFinta();
    selettore = _SelettoreFinto(predefinito: false);
    progetto = Directory.systemTemp.createTempSync('scrl_scelta_');
    addTearDown(() => progetto.deleteSync(recursive: true));
    preferenze = PreferenzeApp.inMemoria();
    fatte = null;
  });

  Future<void> apri(
    WidgetTester tester, {
    bool singola = false,
    bool ferma = true,
  }) async {
    tester.view.physicalSize = const Size(400, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      ProviderScope(
        key: UniqueKey(),
        overrides: [
          galleriaProvider.overrideWithValue(galleria),
          selettoreProvider.overrideWithValue(selettore),
          preferenzeProvider.overrideWithValue(preferenze),
        ],
        child: MaterialApp(
          theme: temaScrl(),
          locale: const Locale('it'),
          localizationsDelegates: const [
            Testi.delegate,
            ...GlobalMaterialLocalizations.delegates,
          ],
          supportedLocales: Testi.supportedLocales,
          home: Scaffold(
            body: SceltaFoto(
              cartellaPerCopie: () async => progetto,
              singola: singola,
              onFatto: (l) => fatte = l,
              etichettaFatto: (t, n) => t.aggiungiNFoto(n),
            ),
          ),
        ),
      ),
    );
    // Con Google Foto aperta gira l'attesa: non ci si ferma mai
    ferma ? await tester.pumpAndSettle() : await tester.pump();
  }

  Finder foto(String id) => find.byKey(ValueKey(id));

  Future<void> scegliCartella(WidgetTester tester, String nome) async {
    await tester.tap(find.byKey(const ValueKey('scelta-cartella')));
    await tester.pumpAndSettle();
    await tester.tap(find.text(nome).last);
    await tester.pumpAndSettle();
  }

  group('Google Foto', () {
    final apriGoogle = find.byKey(const ValueKey('scelta-google-foto'));

    setUp(() => selettore = _SelettoreFinto());

    /// Una foto vera nella cartella temporanea del selettore.
    FileDaImportare presa(String nome) {
      final f = File('${progetto.path}/temp_$nome')
        ..writeAsBytesSync(base64Decode(_png));
      return (percorso: f.path, nome: nome);
    }

    List<String> media() {
      final d = Directory('${progetto.path}/media');
      return d.existsSync()
          ? [for (final f in d.listSync()) f.uri.pathSegments.last]
          : const [];
    }

    Future<void> finche(WidgetTester tester, bool Function() vero) async {
      for (var i = 0; i < 100 && !vero(); i++) {
        await tester.runAsync(
          () => Future<void>.delayed(const Duration(milliseconds: 20)),
        );
        await tester.pump();
      }
      expect(vero(), isTrue);
    }

    testWidgets('si apre per prima; chiudendola restano le cartelle', (
      tester,
    ) async {
      await apri(tester, ferma: false);
      expect(selettore.aperture, [false]);
      expect(find.text('Preparo le foto…'), findsOneWidget);
      selettore.risposta.complete([]);
      await tester.pumpAndSettle();
      expect(fatte, isNull);
      expect(foto('cam0'), findsOneWidget);
      expect(find.byKey(const ValueKey('scelta-cartella')), findsOneWidget);
      // Un tocco la riapre
      await tester.tap(apriGoogle);
      await tester.pump();
      expect(selettore.aperture.length, 2);
      selettore.risposta.complete([]);
      await tester.pumpAndSettle();
    });

    testWidgets('le foto scelte si copiano, dopo quelle della griglia', (
      tester,
    ) async {
      await apri(tester, ferma: false);
      selettore.risposta.complete([]);
      await tester.pumpAndSettle();
      await tester.tap(foto('cam1'));
      await tester.pump();
      await tester.tap(apriGoogle);
      await tester.pump();
      final f = presa('mare.png');
      selettore.risposta.complete([f]);
      await finche(tester, () => fatte != null);
      expect(fatte!.map((s) => s.voce.rel), [null, 'media/mare.png']);
      expect((fatte!.last.w, fatte!.last.h), (1, 1));
      expect(media(), ['mare.png']);
      expect(File(f.percorso).existsSync(), isFalse);
    });

    testWidgets('se una foto non arriva lo dice e si può riprovare', (
      tester,
    ) async {
      await apri(tester, ferma: false);
      selettore.risposta.completeError(
        PlatformException(code: 'no_valid_media_uri'),
      );
      await tester.pumpAndSettle();
      final avviso = find.textContaining('Non sono riuscito');
      expect(avviso, findsOneWidget);
      expect(fatte, isNull);
      await tester.tap(apriGoogle);
      await tester.pump();
      selettore.risposta.complete([]);
      await tester.pumpAndSettle();
      expect(avviso, findsNothing);
    });

    testWidgets('un file illeggibile non resta nel progetto', (tester) async {
      await apri(tester, ferma: false);
      final f = presa('rotta.png');
      File(f.percorso).writeAsStringSync('non è una foto');
      selettore.risposta.complete([f]);
      await finche(
        tester,
        () => find.textContaining('Non sono riuscito').evaluate().isNotEmpty,
      );
      expect(fatte, isNull);
      expect(media(), isEmpty);
    });

    testWidgets('tornando indietro intanto non resta niente', (tester) async {
      await apri(tester, ferma: false);
      final f = presa('mare.png');
      await tester.pumpWidget(const SizedBox());
      selettore.risposta.complete([f]);
      await finche(tester, () => !File(f.percorso).existsSync());
      expect(fatte, isNull);
      expect(media(), isEmpty);
    });

    testWidgets('per ricollegare una foto si parte dalle cartelle', (
      tester,
    ) async {
      await apri(tester, singola: true);
      expect(selettore.aperture, isEmpty);
      await tester.tap(foto('cam1'));
      await tester.tap(apriGoogle);
      await tester.pump();
      expect(selettore.aperture, [true]);
      selettore.risposta.complete([presa('mare.png')]);
      await finche(tester, () => fatte != null);
      expect(fatte!.single.voce.rel, 'media/mare.png');
    });

    testWidgets('Android dice «negato» anche prima di chiedere: si chiede', (
      tester,
    ) async {
      galleria.accesso = AccessoGalleria.negato;
      await apri(tester, ferma: false);
      selettore.risposta.complete([]);
      await tester.pumpAndSettle();
      expect(apriGoogle, findsOneWidget);
      expect(find.text('Scegli dal telefono'), findsNothing);
      await tester.tap(find.text('Consenti accesso'));
      await tester.pumpAndSettle();
      expect(foto('cam0'), findsOneWidget);
    });

    testWidgets('permesso rifiutato: restano le impostazioni', (tester) async {
      galleria
        ..accesso = AccessoGalleria.negato
        ..risposta = AccessoGalleria.negato;
      await apri(tester, ferma: false);
      selettore.risposta.complete([]);
      await tester.pumpAndSettle();
      await tester.tap(find.text('Consenti accesso'));
      await tester.pumpAndSettle();
      expect(find.text('Nessun accesso alla galleria'), findsOneWidget);
      await tester.tap(find.text('Apri impostazioni'));
      expect(galleria.impostazioni, 1);
      expect(apriGoogle, findsOneWidget);
    });
  });

  testWidgets('Le cartelle del telefono si scelgono da un foglio', (
    tester,
  ) async {
    await apri(tester);
    expect(find.text('Tutte le foto'), findsOneWidget);
    expect(foto('chat0'), findsOneWidget);
    expect(foto('cam0'), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('scelta-cartella')));
    await tester.pumpAndSettle();
    expect(find.text('Scegli la cartella'), findsOneWidget);
    expect(find.text('604 elementi'), findsOneWidget);
    expect(find.text('600 elementi'), findsOneWidget);
    expect(find.text('4 elementi'), findsOneWidget);
    await tester.tap(find.text('WhatsApp Images'));
    await tester.pumpAndSettle();
    expect(find.text('WhatsApp Images'), findsOneWidget);
    expect(foto('chat0'), findsOneWidget);
    expect(foto('cam0'), findsNothing);
    // Poche foto: niente cursore laterale
    expect(find.byType(CursoreDate), findsNothing);
  });

  testWidgets('Due cartelle con lo stesso nome mostrano dove stanno', (
    tester,
  ) async {
    galleria.elencoCartelle = const [
      _camera,
      CartellaGalleria(id: 'a', nome: 'Sent'),
      CartellaGalleria(id: 'b', nome: 'Sent'),
    ];
    await apri(tester);
    await tester.tap(find.byKey(const ValueKey('scelta-cartella')));
    await tester.pumpAndSettle();
    expect(find.textContaining('· Pictures/a'), findsOneWidget);
    expect(find.textContaining('· Pictures/b'), findsOneWidget);
    expect(find.textContaining('Pictures/cam'), findsNothing);
  });

  testWidgets(
    'Le foto scelte restano, in ordine, cambiando cartella e ordine',
    (tester) async {
      await apri(tester);
      await tester.tap(foto('cam1'));
      await scegliCartella(tester, 'WhatsApp Images');
      await tester.tap(foto('chat2'));
      await tester.tap(find.byKey(const ValueKey('scelta-ordine')));
      await tester.pumpAndSettle();
      await tester.tap(foto('chat0'));
      await tester.pump();
      expect(find.text('Aggiungi 3 foto'), findsOneWidget);
      await tester.tap(find.text('Aggiungi 3 foto'));
      expect(fatte!.map((f) => f.voce.asset!.id), ['cam1', 'chat2', 'chat0']);
    },
  );

  testWidgets('Una foto sola: la scelta si sposta anche tra cartelle', (
    tester,
  ) async {
    await apri(tester, singola: true);
    await tester.tap(foto('cam1'));
    await scegliCartella(tester, 'WhatsApp Images');
    await tester.tap(foto('chat2'));
    await tester.pump();
    await tester.tap(find.text('Aggiungi 1 foto'));
    expect(fatte!.map((f) => f.voce.asset!.id), ['chat2']);
  });

  testWidgets('L\'ordine per data si inverte, e si ricorda con la cartella', (
    tester,
  ) async {
    await apri(tester);
    await scegliCartella(tester, 'Camera');
    expect(find.text('Più recenti'), findsOneWidget);
    expect(foto('cam0'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('scelta-ordine')));
    await tester.pumpAndSettle();
    expect(find.text('Meno recenti'), findsOneWidget);
    expect(foto('cam599'), findsOneWidget);
    expect(foto('cam0'), findsNothing);

    // La volta dopo si riparte da lì
    await apri(tester);
    expect(find.text('Camera'), findsOneWidget);
    expect(find.text('Meno recenti'), findsOneWidget);
    expect(foto('cam599'), findsOneWidget);

    // Se la cartella non c'è più si torna a tutte le foto
    galleria.elencoCartelle = const [_chat];
    await apri(tester);
    expect(find.text('Tutte le foto'), findsOneWidget);
  });

  testWidgets('Il cursore laterale arriva in fondo e mostra il mese', (
    tester,
  ) async {
    await apri(tester);
    await scegliCartella(tester, 'Camera');
    double opacita() => tester
        .widget<AnimatedOpacity>(
          find.ancestor(
            of: find.byKey(const ValueKey('etichetta-date')),
            matching: find.byType(AnimatedOpacity),
          ),
        )
        .opacity;
    expect(opacita(), 0);
    final cursore = find.byKey(const ValueKey('cursore-date'));
    final dito = await tester.startGesture(tester.getCenter(cursore));
    await dito.moveBy(const Offset(0, 100));
    await tester.pump();
    await dito.moveBy(const Offset(0, 1000));
    await tester.pumpAndSettle(const Duration(milliseconds: 50));
    expect(opacita(), 1);
    // 599 giorni prima del 15 dicembre 2026
    expect(find.text('aprile 2025'), findsOneWidget);
    expect(foto('cam599'), findsOneWidget);
    // L'ultima riga si vede per intero: il cursore arriva davvero in fondo
    final griglia = tester.state<ScrollableState>(
      find.descendant(
        of: find.byType(GridView),
        matching: find.byType(Scrollable),
      ),
    );
    expect(
      griglia.position.pixels,
      closeTo(griglia.position.maxScrollExtent, 0.01),
    );
    await dito.up();
    await tester.pump(const Duration(seconds: 1));
    await tester.pumpAndSettle();
    expect(opacita(), 0);

    // Si torna in cima toccando la striscia
    await tester.dragFrom(const Offset(392, 60), const Offset(0, -60));
    await tester.pumpAndSettle();
    expect(foto('cam0'), findsOneWidget);
    await tester.pump(const Duration(seconds: 1));
  });

  testWidgets('Il cursore non copre i numeri delle foto scelte', (
    tester,
  ) async {
    await apri(tester);
    await scegliCartella(tester, 'Camera');
    final cursore = tester.getRect(find.byKey(const ValueKey('cursore-date')));
    expect(tester.getRect(foto('cam2')).right, lessThanOrEqualTo(cursore.left));
  });

  testWidgets('Tornando all\'app si resta nel punto in cui si era', (
    tester,
  ) async {
    await apri(tester);
    await tester.drag(find.byType(GridView), const Offset(0, -1500));
    await tester.pumpAndSettle();
    final griglia = tester.widget<GridView>(find.byType(GridView));
    final prima = griglia.controller!.offset;
    expect(prima, greaterThan(500));
    galleria.chat = 5;
    for (final s in [AppLifecycleState.inactive, AppLifecycleState.resumed]) {
      tester.binding.handleAppLifecycleStateChanged(s);
    }
    await tester.pumpAndSettle();
    expect(griglia.controller!.offset, prima);
    await tester.tap(find.byKey(const ValueKey('scelta-cartella')));
    await tester.pumpAndSettle();
    expect(find.text('605 elementi'), findsOneWidget);
    await tester.pump(const Duration(seconds: 1));
  });

  testWidgets('Senza l\'elenco delle cartelle restano tutte le foto', (
    tester,
  ) async {
    galleria.cartelleRotte = true;
    await apri(tester);
    expect(foto('cam0'), findsOneWidget);
  });

  testWidgets('Testo ingrandito e nomi lunghi non escono dalla barra', (
    tester,
  ) async {
    galleria.elencoCartelle = const [
      CartellaGalleria(id: 'cam', nome: 'Una cartella dal nome lunghissimo'),
    ];
    tester.platformDispatcher.textScaleFactorTestValue = 1.3;
    addTearDown(tester.platformDispatcher.clearAllTestValues);
    await apri(tester);
    await scegliCartella(tester, 'Una cartella dal nome lunghissimo');
    expect(tester.takeException(), isNull);
  });

  test(
    'ElencoGalleria: le risposte della cartella di prima si scartano',
    () async {
      final e = ElencoGalleria(galleria);
      addTearDown(e.dispose);
      await e.apri(_camera, recentiPrima: true);
      final freno = galleria.freno = Completer<void>();
      e.serve(0);
      galleria.freno = null;
      await e.apri(_chat, recentiPrima: true);
      e.serve(0);
      await pumpEventQueue();
      expect(e[0]!.entita.id, 'chat0');
      freno.complete();
      await pumpEventQueue();
      expect(e[0]!.entita.id, 'chat0');
      expect(e[50], isNull);
    },
  );

  test(
    'ElencoGalleria: correndo si leggono le ultime pagine chieste',
    () async {
      final e = ElencoGalleria(galleria);
      addTearDown(e.dispose);
      await e.apri(_camera, recentiPrima: true);
      final freno = galleria.freno = Completer<void>();
      for (var i = 0; i < 600; i++) {
        e.serve(i);
      }
      expect(galleria.pagineLette, [0, 1]);
      freno.complete();
      await pumpEventQueue();
      // Poi, con calma, quelle rimaste
      expect(galleria.pagineLette, [0, 1, 6, 5, 4, 3, 2]);
      expect(e[599]!.entita.id, 'cam599');
    },
  );

  test(
    'ElencoGalleria: la data si sa anche dove non si è ancora letto',
    () async {
      final e = ElencoGalleria(galleria);
      addTearDown(e.dispose);
      expect(e.dataVicina(0), isNull);
      await e.apri(_camera, recentiPrima: true);
      galleria.freno = Completer<void>();
      expect(e.dataVicina(300), isNull);
      galleria.freno = null;
      e.serve(0);
      galleria.freno = Completer<void>(); // Dopo la prima pagina si ferma tutto
      await pumpEventQueue();
      expect(e[300], isNull);
      expect(e.dataVicina(300), e[89]!.data);
      expect(e.dataVicina(10), e[10]!.data);
    },
  );

  test('Pagine in anticipo: sparse, senza ripetizioni e non troppe', () {
    expect(ElencoGalleria.pagineInAnticipo(0), isEmpty);
    expect(ElencoGalleria.pagineInAnticipo(1), [0]);
    expect(ElencoGalleria.pagineInAnticipo(7).toSet(), {0, 1, 2, 3, 4, 5, 6});
    final tante = ElencoGalleria.pagineInAnticipo(500);
    expect(tante.length, 64);
    expect(tante.toSet().length, 64);
    // Le prime arrivano già in fondo alla galleria
    expect(tante.take(8).any((p) => p > 350), isTrue);
  });

  group('MiniatureGalleria', () {
    late List<ElementoGalleria> foto;
    late Map<String, Completer<Uint8List?>> arrivi;
    setUp(() async {
      foto = await galleria.elenco(cartella: _camera);
      arrivi = galleria.miniature = {};
    });

    test('poche alla volta, e chi esce dallo schermo lascia la coda', () async {
      final m = MiniatureGalleria(galleria);
      final viste = <int>[];
      final avvisi = [
        for (var i = 0; i < 20; i++) (Uint8List _) => viste.add(i),
      ];
      for (var i = 0; i < 20; i++) {
        m.chiedi(foto[i], avvisi[i]);
      }
      expect(galleria.miniatureChieste, [for (var i = 0; i < 6; i++) 'cam$i']);
      // Le prime diciotto sono passate: restano da vedere la 18 e la 19
      for (var i = 0; i < 18; i++) {
        m.lascia('cam$i', avvisi[i]);
      }
      arrivi['cam0']!.complete(Uint8List(1));
      arrivi['cam1']!.complete(null);
      await pumpEventQueue();
      expect(galleria.miniatureChieste.skip(6), ['cam18', 'cam19']);
      arrivi['cam18']!.complete(Uint8List(1));
      await pumpEventQueue();
      expect(viste, [18]);
      expect(m['cam0'], isNotNull, reason: 'letta comunque: si ricorda');
      expect(m['cam1'], isNull);
    });

    test(
      'una tessera rifatta non perde la miniatura per colpa di quella vecchia',
      () async {
        final m = MiniatureGalleria(galleria);
        final viste = <String>[];
        void vecchia(Uint8List _) => viste.add('vecchia');
        void nuova(Uint8List _) => viste.add('nuova');
        m.chiedi(foto[0], vecchia);
        m.chiedi(foto[0], nuova);
        m.lascia('cam0', vecchia);
        arrivi['cam0']!.complete(Uint8List(1));
        await pumpEventQueue();
        expect(viste, ['nuova']);
        expect(galleria.miniatureChieste, ['cam0']);
      },
    );

    test('ricorda le ultime usate', () async {
      final m = MiniatureGalleria(galleria, massimo: 2);
      Future<void> leggi(int i) async {
        m.chiedi(foto[i], (_) {});
        arrivi['cam$i']!.complete(Uint8List(1));
        await pumpEventQueue();
      }

      await leggi(0);
      await leggi(1);
      expect(m['cam0'], isNotNull);
      await leggi(2);
      expect(m['cam1'], isNull);
      expect(m['cam0'], isNotNull);
    });
  });
}
