/// Aiuti delle prove per i menu a due livelli: la barra di selezione (categorie → strumenti) e i pannelli con la
/// griglia delle schede (‹ per tornarci).
library;

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:scrollr_studio/editor/barra_selezione.dart';
import 'package:scrollr_studio/editor/passi.dart';
import 'package:scrollr_studio/editor/widget_comuni.dart';

/// Apre il passo [n] dell'editor (1 Foto, 2 Impagina, 3 Modifica, 4 Esporta) con la sua scheda in cima.
Future<void> vaiAlPasso(WidgetTester tester, int n) async {
  await tester.tap(find.byKey(ValueKey('passo-$n')));
  await tester.pump();
}

/// Tocca la tessera [chiave] del pannello del passo [n] (prima apre il passo).
Future<void> toccaTesseraPasso(
  WidgetTester tester,
  int n,
  String chiave, {
  bool settle = true,
}) async {
  await vaiAlPasso(tester, n);
  // Le tessere di Impagina scorrono di lato: l'aiuto le porta in vista
  await toccaNelPannello(tester, find.byKey(ValueKey(chiave)), settle: settle);
}

/// Passo Impagina → Disposizione.
Future<void> apriDisposizione(WidgetTester tester, {bool settle = true}) =>
    toccaTesseraPasso(tester, 2, 'passo-disposizione', settle: settle);

/// Passo Foto: la libreria sta nel pannello del passo.
Future<void> apriLibreria(WidgetTester tester) async {
  await vaiAlPasso(tester, 1);
  await tester.pumpAndSettle();
}

/// Passo Impagina → Pagine.
Future<void> apriPagine(WidgetTester tester, {bool settle = true}) =>
    toccaTesseraPasso(tester, 2, 'passo-pagine', settle: settle);

/// Elimina non è una tessera: è il cestino in cima al passo.
final Finder _cestino = find.byKey(const ValueKey('voce-elimina'));

final Finder _indietro = find.byKey(const ValueKey('barra-indietro'));

/// Le tessere del passo Modifica che si vedono ora (quelle dell'elemento o quelle del gruppo aperto), anche le
/// tessere fuori schermo della fila che scorre.
List<Widget> _tessere(WidgetTester tester) {
  final f = find.descendant(
    of: find.byType(BarraSelezione),
    matching: find.byType(FileTessere),
  );
  if (f.evaluate().isEmpty) return const [];
  return tester.widget<FileTessere>(f).tessere;
}

String _chiave(Widget w) => (w.key! as ValueKey<String>).value;

/// La tessera che si chiama [voce] (null se non c'è tra quelle che si vedono ora).
Widget? _tessera(WidgetTester tester, String voce) =>
    _tessere(tester)
        .whereType<TesseraVoce>()
        .where((w) => w.etichetta == voce)
        .firstOrNull;

/// Riporta il passo Modifica alle tessere dell'elemento (fuori dal gruppo aperto).
Future<void> categorieBarra(WidgetTester tester) async {
  if (_indietro.evaluate().isNotEmpty) {
    await tester.tap(_indietro);
    await tester.pump();
  }
}

/// Apre il gruppo [chiave] (Disponi, Gruppo, Altro, Traduzione) del passo Modifica.
Future<void> _apriGruppo(WidgetTester tester, String chiave) =>
    toccaNelPannello(tester, find.byKey(ValueKey(chiave)), settle: false);

/// Tocca la voce [voce] del passo Modifica: la cerca tra le tessere dell'elemento e poi nei gruppi.
Future<void> toccaVoceBarra(
  WidgetTester tester,
  String voce, {
  bool settle = true,
}) async {
  Future<void> tocca(Widget w) =>
      toccaNelPannello(tester, find.byKey(w.key!), settle: settle);

  var w = _tessera(tester, voce);
  if (w != null) return tocca(w);
  await categorieBarra(tester);
  if (voce == 'Elimina') {
    await tester.tap(_cestino);
    await (settle ? tester.pumpAndSettle() : tester.pump());
    return;
  }
  w = _tessera(tester, voce);
  if (w != null) return tocca(w);
  final gruppi = [
    for (final g in _tessere(tester))
      if (_chiave(g).startsWith('cat-')) _chiave(g),
  ];
  for (final g in gruppi) {
    await _apriGruppo(tester, g);
    w = _tessera(tester, voce);
    if (w != null) return tocca(w);
    await categorieBarra(tester);
  }
  throw TestFailure('Voce «$voce» non trovata nel passo Modifica');
}

/// Tutti i nomi raggiungibili dal passo Modifica (le tessere dell'elemento e quelle dei gruppi).
Future<Set<String>> vociBarra(WidgetTester tester) async {
  await categorieBarra(tester);
  final voci = <String>{if (_cestino.evaluate().isNotEmpty) 'Elimina'};
  final gruppi = <String>[];
  for (final w in _tessere(tester)) {
    if (_chiave(w).startsWith('cat-')) {
      gruppi.add(_chiave(w));
    } else if (w is TesseraVoce) {
      voci.add(w.etichetta);
    } else {
      voci.add(_chiave(w));
    }
  }
  for (final g in gruppi) {
    await _apriGruppo(tester, g);
    voci.addAll([
      for (final w in _tessere(tester).whereType<TesseraVoce>()) w.etichetta,
    ]);
    await categorieBarra(tester);
  }
  return voci;
}

/// Tocca [f] nel pannello aperto (o nel passo Impagina): se è nella griglia delle schede ci torna con ‹, se è in una
/// fila che scorre la fa scorrere fino a vederlo.
Future<void> toccaNelPannello(
  WidgetTester tester,
  Finder f, {
  bool settle = true,
}) async {
  final indietro = find.byKey(const ValueKey('scheda-indietro'));
  if (f.evaluate().isEmpty && indietro.evaluate().isNotEmpty) {
    await tester.tap(indietro);
    await tester.pump();
  }
  if (f.evaluate().isEmpty) {
    // Le file dei pannelli degli strumenti e quelle del pannello del passo (tessere di Impagina, azioni della libreria)
    final liste = [
      ...find
          .descendant(
            of: find.byType(PannelloBasso),
            matching: find.byType(Scrollable),
          )
          .evaluate(),
      ...find
          .descendant(
            of: find.byType(PannelloPasso),
            matching: find.byType(Scrollable),
          )
          .evaluate(),
    ];
    for (final l in liste) {
      final lista = find.byWidget(l.widget);
      await tester.drag(lista, const Offset(10000, 0));
      await tester.pump();
      try {
        await tester.scrollUntilVisible(f, 80, scrollable: lista);
        break;
      } on StateError {
        // Non è in questa fila
      }
    }
  }
  await tester.ensureVisible(f.first);
  await tester.pump();
  await tester.tap(f.first);
  if (settle) {
    await tester.pumpAndSettle();
  } else {
    await tester.pump();
  }
}
