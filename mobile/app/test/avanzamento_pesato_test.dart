import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:scrollr_studio/export/avanzamento_pesato.dart';

void main() {
  group('AvanzamentoPesato', () {
    test('la frazione segue i secondi stimati e non torna indietro', () {
      final viste = <double>[];
      final b = AvanzamentoPesato(10, viste.add);
      b.aggiungi(2);
      b.raggiungi(1); // già oltre: non cambia niente
      b.raggiungi(5);
      b.aggiungi(20); // oltre il totale: si ferma a 1
      expect(viste, [0.2, 0.2, 0.5, 1.0]);
    });

    test('curva: al passo del tempo, poi sempre più piano, mai oltre 0,98', () {
      expect(AvanzamentoPesato.curva(0.5), 0.5);
      expect(AvanzamentoPesato.curva(0.85), closeTo(0.85, 1e-9));
      expect(AvanzamentoPesato.curva(1.5), lessThan(0.98));
      expect(AvanzamentoPesato.curva(100), lessThanOrEqualTo(0.98));
      for (var x = 0.0; x < 3; x += 0.05) {
        expect(
          AvanzamentoPesato.curva(x + 0.05),
          greaterThan(AvanzamentoPesato.curva(x)),
        );
      }
    });

    test(
      'attendi: la barra scorre mentre si aspetta, poi conta tutto',
      () async {
        final viste = <double>[];
        final b = AvanzamentoPesato(1, viste.add);
        final fatto = Completer<int>();
        final attesa = b.attendi(fatto.future, 0.5, 'prova');
        await Future<void>.delayed(const Duration(milliseconds: 300));
        // A metà del tempo previsto la barra si è mossa, ma non è arrivata alla fine del lavoro
        expect(b.frazione, greaterThan(0.1));
        expect(b.frazione, lessThan(0.5));
        fatto.complete(7);
        expect(await attesa, 7);
        expect(b.frazione, 0.5);
        for (var i = 1; i < viste.length; i++) {
          expect(viste[i], greaterThanOrEqualTo(viste[i - 1]));
        }
      },
    );

    test('tara: un telefono lento allunga le attese dello stesso tipo', () {
      final b = AvanzamentoPesato(10, (_) {});
      expect(b.ritmo('png'), 1.0);
      b.tara('png', 1, const Duration(seconds: 3));
      expect(b.ritmo('png'), 3.0);
      // Gli altri tipi, non ancora misurati, prendono il ritmo generale
      expect(b.ritmo('jpg'), 3.0);
      b.tara('jpg', 1, const Duration(milliseconds: 500));
      expect(b.ritmo('jpg'), 0.5);
      expect(b.ritmo('png'), 3.0);
    });
  });
}
