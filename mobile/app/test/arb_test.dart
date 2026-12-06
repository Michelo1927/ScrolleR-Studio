/// I file dei testi (`.arb`) non hanno chiavi ripetute: con una chiave doppia il JSON tiene l'ultima in silenzio e
/// un testo già in uso cambia senza che niente lo dica (è successo con `passoFoto` nel ridisegno).
library;

import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

void main() {
  for (final nome in ['app_it.arb', 'app_en.arb']) {
    test('$nome: nessuna chiave ripetuta', () {
      final righe = File('lib/l10n/$nome').readAsLinesSync();
      final chiave = RegExp(r'^  "([^"]+)":');
      final viste = <String>{};
      final doppie = <String>[];
      for (final r in righe) {
        final m = chiave.firstMatch(r);
        if (m != null && !viste.add(m.group(1)!)) doppie.add(m.group(1)!);
      }
      expect(doppie, isEmpty);
    });
  }
}
