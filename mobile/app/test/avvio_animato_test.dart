import 'dart:io';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:scrollr_studio/home/avvio_animato.dart';
import 'package:scrollr_studio/main.dart';
import 'package:scrollr_studio/project/archivio.dart';
import 'package:scrollr_studio/project/provider.dart';

/// App vera con l'animazione d'avvio e un archivio vuoto.
Widget _app() {
  final radice = Directory.systemTemp.createTempSync('scrl_avvio_test');
  addTearDown(() => radice.deleteSync(recursive: true));
  return ProviderScope(
    overrides: [archivioProvider.overrideWithValue(ArchivioProgetti(radice))],
    child: const ScrollerStudioApp(lingua: Locale('it'), animazioneAvvio: true),
  );
}

/// Il velo dell'animazione è ancora sopra la Home?
bool _veloPresente(WidgetTester tester) =>
    find.byKey(chiaveVeloAvvio).evaluate().isNotEmpty;

void main() {
  testWidgets('L\'animazione compare sopra la Home e poi sparisce', (
    tester,
  ) async {
    await tester.pumpWidget(_app());
    await tester.pump(const Duration(milliseconds: 900));
    expect(_veloPresente(tester), isTrue);
    expect(find.text('ScrolleR Studio'), findsWidgets);
    await tester.pump(durataAvvio);
    await tester.pumpAndSettle();
    expect(_veloPresente(tester), isFalse);
    expect(find.text('Crea nuovo'), findsOneWidget);
  });

  testWidgets('Un tocco la salta', (tester) async {
    await tester.pumpWidget(_app());
    await tester.pump(const Duration(milliseconds: 200));
    await tester.tapAt(const Offset(200, 300));
    // Resta solo l'uscita, circa un terzo di secondo
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 400));
    await tester.pump();
    expect(_veloPresente(tester), isFalse);
  });

  testWidgets('Con «Riduci animazioni» non compare', (tester) async {
    tester.platformDispatcher.accessibilityFeaturesTestValue =
        const FakeAccessibilityFeatures(disableAnimations: true);
    addTearDown(tester.platformDispatcher.clearAccessibilityFeaturesTestValue);
    await tester.pumpWidget(_app());
    await tester.pump();
    expect(_veloPresente(tester), isFalse);
    await tester.pumpAndSettle();
    expect(find.text('Crea nuovo'), findsOneWidget);
  });
}
