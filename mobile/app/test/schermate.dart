// Schermate dell'app da guardare, per l'agente `ux-telefono` (non è una prova: la suite normale non la esegue).
//
//   python mobile/tools/schermate.py [home] [editor] [strumenti] [menu] [pagine]      (dalla root della repo)
//
// Ogni immagine mostra la stessa schermata due volte: a sinistra con il testo normale, a destra con il testo del sistema
// ingrandito a 1,3×. Schermo di 360 × 740 dp. `misure-<gruppo>.txt` elenca ciò che si misura senza guardare: testo
// tagliato o spezzato, aree toccabili sotto i 48 dp, comandi senza etichetta, contenuti che escono. Il contrasto non c'è:
// lo controlla `fase10_test.dart` sulle coppie di colori dei token.
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show Override;
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:scrl_engine/scrl_engine.dart' hide Rect;
import 'package:scrollr_studio/editor/editor_page.dart';
import 'package:scrollr_studio/editor/menu_pressione_lunga.dart';
import 'package:scrollr_studio/editor/pagina_anteprima.dart';
import 'package:scrollr_studio/editor/pagina_panoramica.dart';
import 'package:scrollr_studio/editor/pagina_ritaglio.dart';
import 'package:scrollr_studio/editor/pannello_cronologia.dart';
import 'package:scrollr_studio/editor/sessione.dart';
import 'package:scrollr_studio/editor/stato.dart';
import 'package:scrollr_studio/editor/tela.dart';
import 'package:scrollr_studio/export/preferenze.dart';
import 'package:scrollr_studio/home/home.dart';
import 'package:scrollr_studio/home/nuovo_progetto.dart';
import 'package:scrollr_studio/l10n/app_localizations.dart';
import 'package:scrollr_studio/media/cache_media.dart';
import 'package:scrollr_studio/media/galleria.dart';
import 'package:scrollr_studio/project/archivio.dart';
import 'package:scrollr_studio/project/crea_progetto.dart';
import 'package:scrollr_studio/project/provider.dart';
import 'package:scrollr_studio/settings/gesti_page.dart';
import 'package:scrollr_studio/settings/impostazioni_page.dart';
import 'package:scrollr_studio/theme/tema.dart';

const _schermo = Size(360, 740);
const _scale = [1.0, 1.3];
const _nitidezza = 1.5;
final _bordo = GlobalKey();

final String? _uscita = Platform.environment['SCRL_SCHERMATE'];
final Set<String> _solo = {
  ...?Platform.environment['SCRL_SOLO']?.split(',').map((s) => s.trim()),
};

/// Righe di `misure-<gruppo>.txt`, senza doppioni: la stessa cosa vista in dieci schermate conta una volta.
final Map<String, Set<String>> _misure = {};

// ---------- Preparazione ----------

/// I caratteri veri dell'app e le icone: nelle prove di Flutter ogni lettera sarebbe un quadrato.
Future<void> _caratteri() async {
  final elenco = jsonDecode(await rootBundle.loadString('FontManifest.json'));
  for (final f in (elenco as List).cast<Map<String, dynamic>>()) {
    final c = FontLoader(f['family'] as String);
    for (final v in (f['fonts'] as List).cast<Map<String, dynamic>>()) {
      c.addFont(rootBundle.load(v['asset'] as String));
    }
    await c.load();
  }
}

final Map<int, Uint8List> _foto = {};

/// Foto finta ma credibile (cielo, sole, colline): chiare e scure, verticali e orizzontali.
Future<void> _creaFoto(File f, int i) async {
  f.parent.createSync(recursive: true);
  f.writeAsBytesSync(_foto[i] ??= await _disegnaFoto(i));
}

Future<Uint8List> _disegnaFoto(int i) async {
  final (w, h) = i.isEven ? (900.0, 1200.0) : (1200.0, 900.0);
  const cieli = [
    [Color(0xFF8EC5FC), Color(0xFFFDE2C8)],
    [Color(0xFF1B2A49), Color(0xFFE07A5F)],
    [Color(0xFFF7F3EC), Color(0xFFBFD8D2)],
    [Color(0xFF101418), Color(0xFF3E5C76)],
  ];
  final rec = ui.PictureRecorder();
  final c = Canvas(rec);
  c.drawRect(
    Rect.fromLTWH(0, 0, w, h),
    Paint()
      ..shader = ui.Gradient.linear(
        Offset.zero,
        Offset(0, h),
        cieli[i % cieli.length],
      ),
  );
  c.drawCircle(
    Offset(w * (0.25 + 0.15 * (i % 4)), h * 0.3),
    w * 0.09,
    Paint()..color = const Color(0xFFFFF3D6),
  );
  for (var k = 0; k < 3; k++) {
    final y = h * (0.6 + 0.13 * k);
    c.drawPath(
      Path()
        ..moveTo(0, h)
        ..lineTo(0, y)
        ..quadraticBezierTo(w * 0.3, y - h * 0.16, w * 0.6, y)
        ..quadraticBezierTo(w * 0.85, y + h * 0.1, w, y - h * 0.06)
        ..lineTo(w, h)
        ..close(),
      Paint()
        ..color = HSVColor.fromAHSV(
          1,
          95.0 + i * 25,
          0.4,
          0.62 - k * 0.17,
        ).toColor(),
    );
  }
  final img = await rec.endRecording().toImage(w.toInt(), h.toInt());
  final png = await img.toByteData(format: ui.ImageByteFormat.png);
  img.dispose();
  return png!.buffer.asUint8List();
}

Widget _casa(
  Widget child,
  double scala, [
  List<Override> overrides = const [],
]) => RepaintBoundary(
  key: _bordo,
  child: ProviderScope(
    overrides: [
      preferenzeProvider.overrideWithValue(PreferenzeApp.inMemoria()),
      ...overrides,
    ],
    child: MaterialApp(
      debugShowCheckedModeBanner: false,
      theme: temaScrl(),
      locale: const Locale('it'),
      supportedLocales: Testi.supportedLocales,
      localizationsDelegates: const [
        Testi.delegate,
        ...GlobalMaterialLocalizations.delegates,
      ],
      builder: (context, c) => MediaQuery(
        data: MediaQuery.of(context)
            .copyWith(textScaler: TextScaler.linear(scala)),
        child: c!,
      ),
      home: child,
    ),
  ),
);

/// Lascia finire animazioni e lavoro vero (foto lette dal disco). Niente `pumpAndSettle`: qualche animazione non finisce.
Future<void> _assesta(WidgetTester tester, {int giri = 6}) async {
  for (var i = 0; i < giri; i++) {
    await tester.runAsync(
      () => Future<void>.delayed(const Duration(milliseconds: 25)),
    );
    await tester.pump(const Duration(milliseconds: 120));
  }
}

// ---------- Fotografie e misure ----------

class _Fotografo {
  _Fotografo(this.tester, this.gruppo);

  final WidgetTester tester;
  final String gruppo;
  double scala = 1;
  final Map<String, List<ui.Image>> _scatti = {};
  final List<String> _saltate = [];

  Future<void> scatta(String nome) async {
    await _assesta(tester);
    if (find.byType(SnackBar).evaluate().isNotEmpty) {
      ScaffoldMessenger.of(tester.element(find.byType(SnackBar).first))
          .clearSnackBars();
      await _assesta(tester, giri: 3);
    }
    for (
      Object? e = tester.takeException();
      e != null;
      e = tester.takeException()
    ) {
      _nota('contenuto che esce o errore: ${'$e'.split('\n').first}', nome);
    }
    final r =
        _bordo.currentContext!.findRenderObject()! as RenderRepaintBoundary;
    final img = await tester.runAsync(() => r.toImage(pixelRatio: _nitidezza));
    (_scatti[nome] ??= []).add(img!);
    _testi(nome);
    await _linee(nome);
  }

  /// Una schermata che non si apre non ferma le altre, ma resta scritta nel rapporto.
  Future<void> prova(String nome, FutureOr<void> Function() apri) async {
    try {
      await apri();
      await scatta(nome);
    } on Object catch (e) {
      _saltate.add('$nome (testo $scala×): ${'$e'.split('\n').first}');
    }
  }

  void _nota(String cosa, String dove) =>
      (_misure[gruppo] ??= {}).add('[$dove · testo $scala×] $cosa');

  void _testi(String nome) {
    void visita(RenderObject o) {
      if (o is RenderParagraph && o.attached && o.hasSize) {
        final testo = o.text.toPlainText().trim();
        final r = MatrixUtils.transformRect(
          o.getTransformTo(null),
          Offset.zero & o.size,
        );
        if (testo.length > 1 &&
            r.overlaps(Offset.zero & _schermo) &&
            !r.isEmpty) {
          if (o.didExceedMaxLines) {
            _nota('testo tagliato: «$testo»', nome);
          } else if (o.getMinIntrinsicWidth(double.infinity) >
              o.size.width + 1) {
            _nota('parola spezzata: «$testo»', nome);
          }
        }
      }
      o.visitChildrenForSemantics(visita);
    }

    visita(tester.binding.rootElement!.renderObject!);
  }

  Future<void> _linee(String nome) async {
    for (final (g, cosa) in [
      (androidTapTargetGuideline, 'area toccabile piccola'),
      (labeledTapTargetGuideline, 'comando senza etichetta'),
    ]) {
      final e = await g.evaluate(tester);
      for (final r in (e.reason ?? '').split('SemanticsNode#').skip(1)) {
        final piatto = r.replaceAll('\n', ' ');
        final etichetta =
            RegExp(r'label: "([^"]*)"').firstMatch(piatto)?.group(1) ??
            RegExp(r'tooltip: "([^"]*)"').firstMatch(piatto)?.group(1) ??
            '?';
        final misura =
            RegExp(r'found (Size\([^)]*\)|[\d.]+)')
                .firstMatch(piatto)
                ?.group(1) ??
            RegExp(r'Rect\.fromLTRB\([^)]*\)').firstMatch(piatto)?.group(0) ??
            '';
        _nota('$cosa: «$etichetta» $misura', nome);
      }
    }
  }

  /// Unisce le due misure di testo in un'immagine sola e scrive tutto.
  Future<void> salva() async {
    await tester.runAsync(() async {
      for (final MapEntry(key: nome, value: immagini) in _scatti.entries) {
        const stacco = 24.0;
        final w = immagini.fold(0.0, (s, i) => s + i.width + stacco) - stacco;
        final rec = ui.PictureRecorder();
        final c = Canvas(rec)
          ..drawColor(const Color(0xFF7A7A7A), BlendMode.src);
        var x = 0.0;
        for (final i in immagini) {
          c.drawImage(i, Offset(x, 0), Paint());
          x += i.width + stacco;
        }
        final img = await rec.endRecording().toImage(
          w.toInt(),
          immagini.first.height,
        );
        final png = await img.toByteData(format: ui.ImageByteFormat.png);
        File('$_uscita/$gruppo-$nome.png')
            .writeAsBytesSync(png!.buffer.asUint8List());
        img.dispose();
      }
    });
    File('$_uscita/misure-$gruppo.txt').writeAsStringSync(
      [
        for (final s in _saltate) 'NON APERTA · $s',
        ...?_misure[gruppo],
        '',
      ].join('\n'),
    );
  }
}

void _gruppo(
  String nome,
  Future<void> Function(WidgetTester tester, _Fotografo f, double scala) giro,
) {
  testWidgets(
    nome,
    (tester) async {
      tester.view.physicalSize = _schermo;
      tester.view.devicePixelRatio = 1;
      tester.view.padding = const FakeViewPadding(top: 28, bottom: 20);
      addTearDown(tester.view.reset);
      final ombre = debugDisableShadows;
      debugDisableShadows = false;
      final semantica = tester.ensureSemantics();
      final f = _Fotografo(tester, nome);
      try {
        for (final scala in _scale) {
          f.scala = scala;
          await giro(tester, f, scala);
          await tester.pumpWidget(const SizedBox());
          await _assesta(tester, giri: 2);
          await tester.pump(const Duration(seconds: 10));
        }
        await f.salva();
      } finally {
        semantica.dispose();
        debugDisableShadows = ombre;
      }
    },
    skip: _uscita == null || (_solo.isNotEmpty && !_solo.contains(nome)),
    timeout: const Timeout(Duration(minutes: 3)),
  );
}

// ---------- Editor di prova ----------

/// Editor con sette foto vere su tre pagine, un testo e una forma. Rende il comando dell'editor.
Future<ControlloEditor> _apriEditor(WidgetTester tester, double scala) async {
  final radice = Directory.systemTemp.createTempSync('scrl_schermate');
  addTearDown(() {
    try {
      radice.deleteSync(recursive: true);
    } on FileSystemException {
      // Su Windows un file può essere ancora aperto: è nella cartella temporanea
    }
  });
  final archivio = ArchivioProgetti(Directory('${radice.path}/progetti'));
  late SessioneEditor sessione;
  await tester.runAsync(() async {
    final cartella = await archivio.nuovaCartella();
    for (var i = 1; i <= 7; i++) {
      await _creaFoto(File('${cartella.path}/media/foto$i.png'), i);
    }
    var p = await creaProgetto(
      archivio: archivio,
      cartella: cartella,
      nome: 'Weekend al lago',
      formato: (indice: 0, larghezza: 1080, altezza: 1440),
      scelte: [
        for (var i = 1; i <= 7; i++)
          (
            voce: LibraryEntry(
              path: 'media/foto$i.png',
              rel: 'media/foto$i.png',
            ),
            chiave: 'f:media/foto$i.png',
            w: i.isEven ? 900 : 1200,
            h: i.isEven ? 1200 : 900,
          ),
      ],
    );
    final ctx = EngineContext(
      imageSize: (p) => p.uid.isEven ? (w: 900, h: 1200) : (w: 1200, h: 900),
    );
    final s = setNumFrames(p.file.snapshot, 3, ctx).snapshot;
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
  _sessione = sessione;
  await tester.pumpWidget(_casa(EditorPage(sessione: sessione), scala));
  await _assesta(tester);
  final n = ProviderScope.containerOf(tester.element(find.byType(TelaEditor)))
      .read(editorProvider.notifier);
  n.nuovaForma('star');
  await _assesta(tester, giri: 2);
  n.confermaEChiudi();
  n.deseleziona();
  _messaggioFisso = false;
  // Un secondo alla volta: con un salto solo i 10 secondi passerebbero prima che il messaggio compaia
  for (var i = 0; i < 10; i++) {
    await tester.pump(const Duration(seconds: 1));
  }
  await _assesta(tester);
  if (find.byType(SnackBar).evaluate().isNotEmpty) {
    // Coprirebbe la pagina in tutte le schermate: si segna una volta e si toglie
    _messaggioFisso = true;
    ScaffoldMessenger.of(_contesto(tester)).clearSnackBars();
    await _assesta(tester);
  }
  return n;
}

late SessioneEditor _sessione;

/// Il messaggio breve in basso era ancora lì dieci secondi dopo.
bool _messaggioFisso = false;

BuildContext _contesto(WidgetTester tester) =>
    tester.element(find.byType(TelaEditor));

RifElemento _primo(WidgetTester tester, ElementKind tipo) {
  final s = ProviderScope.containerOf(_contesto(tester))
      .read(editorProvider)
      .snapshot;
  return rifDi(switch (tipo) {
    ElementKind.photo => s.items.first,
    ElementKind.text => s.texts.first,
    _ => s.shapes.first,
  });
}

Future<void> _indietro(WidgetTester tester) async {
  tester.state<NavigatorState>(find.byType(Navigator).first).pop();
  await _assesta(tester, giri: 4);
}

void main() {
  setUpAll(() async {
    if (_uscita == null) return;
    Directory(_uscita!).createSync(recursive: true);
    await _caratteri();
  });

  _gruppo('home', (tester, f, scala) async {
    final radice = Directory.systemTemp.createTempSync('scrl_schermate_home');
    addTearDown(() => radice.deleteSync(recursive: true));
    final vuoto = ArchivioProgetti(Directory('${radice.path}/vuoto'));
    final pieno = ArchivioProgetti(Directory('${radice.path}/pieno'));
    await tester.runAsync(() async {
      for (final (i, nome) in const [
        'Weekend al lago',
        'Compleanno di Marta e Lorenzo, sabato sera',
        'Ricette',
      ].indexed) {
        final c = await pieno.nuovaCartella();
        await creaProgetto(
          archivio: pieno,
          cartella: c,
          nome: nome,
          formato: (indice: 0, larghezza: 1080, altezza: 1440),
          scelte: const [],
        );
        await _creaFoto(pieno.fileMiniatura(c), i * 2);
      }
    });
    Future<void> apri(Widget w, [ArchivioProgetti? a]) async {
      await tester.pumpWidget(const SizedBox());
      await tester.pumpWidget(
        _casa(w, scala, [archivioProvider.overrideWithValue(a ?? vuoto)]),
      );
    }

    await f.prova('vuota', () => apri(const HomePage()));
    await f.prova('progetti', () async {
      await apri(const HomePage(), pieno);
      await _assesta(
        tester,
        giri: 24,
      ); // L'elenco si legge dal disco, un progetto alla volta
    });
    await f.prova('nuovo-progetto', () => apri(const NuovoProgettoPage()));
    await f.prova('impostazioni', () => apri(const ImpostazioniPage()));
    await f.prova('gesti', () => apri(const GestiPage()));
  });

  _gruppo('editor', (tester, f, scala) async {
    final n = await _apriEditor(tester, scala);
    if (_messaggioFisso) {
      f._nota('il messaggio breve in basso resta oltre 10 secondi', 'tutte');
    }
    for (final p in PassoEditor.values) {
      await f.prova('passo${p.index + 1}-${p.name}', () {
        n.deseleziona();
        n.vaiAlPasso(p);
      });
    }
    for (final (nome, tipo) in [
      ('foto', ElementKind.photo),
      ('forma', ElementKind.shape),
    ]) {
      await f.prova('modifica-$nome', () {
        n.vaiAlPasso(PassoEditor.modifica);
        n.seleziona([_primo(tester, tipo)]);
      });
    }
    await f.prova('scambia-prima', () {
      n.deseleziona();
      n.vaiAlPasso(PassoEditor.impagina);
      n.iniziaScambio();
    });
    await f.prova('scambia-altra', () {
      n.vaiAlPasso(PassoEditor.modifica);
      final foto = _primo(tester, ElementKind.photo);
      n.seleziona([foto]);
      n.iniziaScambio(foto.uid);
    });
    await f.prova('modifica-seleziona-piu', () {
      n.annullaScambio();
      n.seleziona([_primo(tester, ElementKind.photo)]);
      n.impostaSelezionePiu(true);
    });
    n.deseleziona();
    await f.prova('modifica-testo', () async {
      n.nuovoTesto();
      await _assesta(tester);
      n.confermaEChiudi();
    });
    await f.prova('modifica-tre-foto', () {
      n.vaiAlPasso(PassoEditor.modifica);
      n.seleziona(
        ProviderScope.containerOf(_contesto(tester))
            .read(editorProvider)
            .snapshot
            .items
            .take(3)
            .map(rifDi),
      );
    });
  });

  _gruppo('strumenti', (tester, f, scala) async {
    final n = await _apriEditor(tester, scala);
    n.nuovoTesto();
    await _assesta(tester);
    n.confermaEChiudi();
    for (final s in Strumento.values) {
      // Video e sottotitoli chiedono il codice nativo: si guardano sull'emulatore
      if (s == Strumento.nessuno || s.eVideo || s.eSottotitoli) continue;
      await f.prova(s.name, () async {
        n.chiudiStrumento();
        final serve = s.eForma
            ? ElementKind.shape
            : s.eTesto
            ? ElementKind.text
            : s.suElemento
            ? ElementKind.photo
            : null;
        n.deseleziona();
        n.vaiAlPasso(
          serve == null ? PassoEditor.impagina : PassoEditor.modifica,
        );
        await _assesta(tester, giri: 2);
        if (serve != null) n.seleziona([_primo(tester, serve)]);
        n.apriStrumento(s);
      });
    }
    // I nomi più lunghi delle tessere, con i numeri accesi
    await f.prova('numeriPosizione', () async {
      n.chiudiStrumento();
      n.deseleziona();
      n.vaiAlPasso(PassoEditor.impagina);
      await _assesta(tester, giri: 2);
      n.apriStrumento(Strumento.numeriPagina);
      await _assesta(tester, giri: 2);
      await tester.tap(find.text('Posizione'));
      await _assesta(tester, giri: 2);
      await tester.tap(find.byKey(const ValueKey('tessera-bl')));
    });
  });

  _gruppo('menu', (tester, f, scala) async {
    final n = await _apriEditor(tester, scala);
    await f.prova('elemento', () {
      n.seleziona([_primo(tester, ElementKind.photo)]);
      unawaited(mostraMenuElemento(_contesto(tester)));
    });
    await _indietro(tester);
    await f.prova('cronologia', () {
      n.deseleziona();
      unawaited(mostraCronologia(_contesto(tester)));
    });
    await _indietro(tester);
  });

  _gruppo('pagine', (tester, f, scala) async {
    final n = await _apriEditor(tester, scala);
    final messaggi = ScaffoldMessenger.of(_contesto(tester));
    await f.prova(
      'panoramica',
      () => unawaited(apriPanoramica(_contesto(tester))),
    );
    await f.prova('panoramica-unite', () {
      // Sette pagine, 3-4 e 6-7 unite, la 2 bloccata
      for (var i = 0; i < 4; i++) {
        n.duplicaPagina(0);
      }
      n.unisciPagina(2);
      n.unisciPagina(5);
      n.bloccaPagina(1);
      messaggi.clearSnackBars();
    });
    late TestGesture dito;
    await f.prova('panoramica-trascina', () async {
      Offset centro(int k) =>
          tester.getCenter(find.byKey(ValueKey('pagina-$k')));
      dito = await tester.startGesture(centro(0));
      await tester.pump(const Duration(milliseconds: 350));
      await dito.moveTo(centro(4) + const Offset(12, 20));
    });
    await dito.up();
    await _assesta(tester);
    await f.prova('panoramica-azioni', () async {
      messaggi.clearSnackBars();
      await tester.tap(find.byKey(const ValueKey('panoramica-azioni-0')));
    });
    await _indietro(tester);
    await _indietro(tester);
    await f.prova(
      'anteprima',
      () => unawaited(apriAnteprima(_contesto(tester))),
    );
    await _indietro(tester);
    for (final sagoma in [false, true]) {
      await f.prova(sagoma ? 'sagoma' : 'ritaglio', () {
        final foto = ProviderScope.containerOf(_contesto(tester))
            .read(editorProvider)
            .snapshot
            .items
            .first;
        unawaited(
          Navigator.of(_contesto(tester)).push(
            MaterialPageRoute<void>(
              builder: (_) => PaginaRitaglio(
                sessione: _sessione,
                foto: foto,
                sagoma: sagoma,
              ),
            ),
          ),
        );
      });
      await _indietro(tester);
    }
  });
}
