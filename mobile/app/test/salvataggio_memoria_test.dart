/// Salvataggio che riparte dopo un errore e memoria delle foto pronte (solo le pagine vicine a piena misura).
library;

import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter_test/flutter_test.dart';
import 'package:scrl_engine/scrl_engine.dart' hide Rect;
import 'package:scrollr_studio/editor/sessione.dart';
import 'package:scrollr_studio/media/cache_media.dart';
import 'package:scrollr_studio/media/galleria.dart';
import 'package:scrollr_studio/project/archivio.dart';
import 'package:scrollr_studio/render/risorse_pagina.dart';

/// Archivio col primo salvataggio che fallisce (disco pieno).
class _ArchivioRotto extends ArchivioProgetti {
  _ArchivioRotto(super.radice);
  int chiamate = 0;

  @override
  Future<void> salva(Directory c, ProjectFile f, DatiAccessori d) async {
    chiamate++;
    if (chiamate == 1) throw const FileSystemException('disco pieno (prova)');
    return super.salva(c, f, d);
  }
}

Future<void> _scriviFoto(File f, int w, int h, int colore) async {
  final rec = ui.PictureRecorder();
  ui.Canvas(rec).drawColor(ui.Color(0xFF000000 | colore), ui.BlendMode.src);
  final img = await rec.endRecording().toImage(w, h);
  final png = await img.toByteData(format: ui.ImageByteFormat.png);
  img.dispose();
  await f.parent.create(recursive: true);
  await f.writeAsBytes(png!.buffer.asUint8List());
}

int _latoLungo(ui.Image i) => i.width > i.height ? i.width : i.height;

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  late Directory radice;
  setUp(() async => radice = await Directory.systemTemp.createTemp('scrl_mem'));
  tearDown(() async => radice.delete(recursive: true));

  test(
    'dopo un salvataggio fallito il successivo scrive e chiudi non lancia',
    () async {
      final archivio = _ArchivioRotto(radice);
      final cartella = await archivio.nuovaCartella();
      final s = SessioneEditor(
        archivio: archivio,
        cartella: cartella,
        cache: CacheMedia(cartella: Directory('${cartella.path}/cache')),
        galleria: const Galleria(),
        dati: const DatiAccessori(nome: 'x'),
        inizio: Snapshot.fromJson(const {}),
      );
      final primo = s.salva(s.inizio, const []);
      final secondo = s.salva(
        s.inizio,
        const [],
      ); // In coda mentre il primo fallisce
      await expectLater(primo, throwsA(isA<FileSystemException>()));
      await secondo;
      expect(archivio.chiamate, 2);
      expect(archivio.fileProgetto(cartella).existsSync(), isTrue);
      await s.chiudi();
    },
  );

  group('memoria delle foto', () {
    const pagine = 12;
    late Snapshot s;
    late RisorsePagina r;

    setUp(() async {
      final voci = <Map<String, Object?>>[];
      for (var i = 0; i < pagine; i++) {
        await _scriviFoto(
          File('${radice.path}/media/f$i.png'),
          1600,
          1200,
          i * 20,
        );
        voci.add(
          PhotoItem(
              uid: i + 1,
              path: 'media/f$i.png',
              rel: 'media/f$i.png',
            ).toJson()
            ..addAll({'x': i * 1080.0, 'y': 0.0, 'w': 1080.0, 'h': 810.0}),
        );
      }
      s = Snapshot.fromJson({
        'canvas': {'num_frames': pagine, 'frame_w': 1080, 'frame_h': 1440},
        'items': voci,
      });
      r = RisorsePagina(
        cache: CacheMedia(cartella: Directory('${radice.path}/cache')),
        cartellaProgetto: radice.path,
      );
    });
    tearDown(() => r.dispose());

    PhotoItem foto(int pagina) => s.items[pagina];
    int lato(int pagina) => _latoLungo(r.foto(foto(pagina))!.immagine);

    test('le miniature di tutte le pagine restano piccole', () async {
      await Future.wait([
        for (var k = 0; k < pagine; k++)
          r.prepara(s, k, pixelPerUnita: 0.2, miniatura: true),
      ]);
      for (var k = 0; k < pagine; k++) {
        expect(lato(k), lessThanOrEqualTo(RisorsePagina.latiPiccoli.last));
      }
      // Serve più grande (Panoramica): si rifà, e dopo non torna piccola
      await r.prepara(s, 3, pixelPerUnita: 0.35, miniatura: true);
      expect(lato(3), 480);
      await r.prepara(s, 3, pixelPerUnita: 0.2, miniatura: true);
      expect(lato(3), 480);
    });

    test(
      'scorrendo restano grandi le ultime pagine, le altre tornano piccole',
      () async {
        for (var k = 0; k < pagine; k++) {
          await r.prepara(s, k, pixelPerUnita: 0.2, miniatura: true);
          await r.prepara(s, k);
        }
        final grandi = [
          for (var k = 0; k < pagine; k++)
            if (lato(k) == 1600) k,
        ];
        expect(
          grandi,
          containsAll([8, 9, 10, 11]),
        ); // Mai liberate le ultime quattro
        r.alleggerisci();
        expect(
          [
            for (var k = 0; k < pagine; k++)
              if (lato(k) == 1600) k,
          ],
          [8, 9, 10, 11],
        );
        expect(lato(0), 320); // La pagina lontana si vede ancora, in piccolo
        await r.prepara(s, 0);
        expect(lato(0), 1600);
      },
    );

    test(
      'originale sparito e miniatura mai fatta: resta l\'anteprima salvata',
      () async {
        await r.cache.carica(
          sorgenteDi(foto(2), radice.path),
          Dettaglio.anteprima,
        );
        await File('${radice.path}/media/f2.png').delete();
        r.cache.svuota();
        await r.prepara(s, 2, pixelPerUnita: 0.2, miniatura: true);
        expect(r.mancante(foto(2)), isFalse);
        expect(r.foto(foto(2))!.originaleMancante, isTrue);
      },
    );

    test('colori cambiati: né una pagina lontana né una tenuta mostrano quelli vecchi', () async {
      for (final k in [0, 5, 6, 7, 8]) {
        await r.prepara(s, k);
      }
      Snapshot schiarita(int k) => s.copyWith(
        items: [
          for (final p in s.items)
            p.uid == k + 1
                ? p.copyWith(adjust: {...p.adjust, 'brightness': 40})
                : p,
        ],
      );
      expect(lato(0), 1600);
      final a = schiarita(0);
      await r.prepara(a, 0, pixelPerUnita: 0.2, miniatura: true);
      expect(_latoLungo(r.foto(a.items[0])!.immagine), 320);

      // Pagina 6: una delle ultime, si rifà grande coi colori nuovi
      final prima = r.foto(foto(6))!.immagine;
      final b = schiarita(6);
      await r.prepara(
        b,
        6,
        pixelPerUnita: 0.2,
        miniatura: true,
        aggiornaGrandi: false,
      );
      expect(r.foto(b.items[6])!.immagine, same(prima));
      await r.prepara(b, 6, pixelPerUnita: 0.2, miniatura: true);
      final dopo = r.foto(b.items[6])!.immagine;
      expect(dopo, isNot(same(prima)));
      expect(_latoLungo(dopo), 1600);
    });
  });
}
