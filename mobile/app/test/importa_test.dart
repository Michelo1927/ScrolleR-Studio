import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:scrollr_studio/media/importa.dart';

void main() {
  test('nome libero come `_unique_name` del desktop', () {
    final usati = <String>{};
    expect(nomeLibero('foto.jpg', usati), 'foto.jpg');
    // Maiuscole e minuscole: stesso nome
    expect(nomeLibero('Foto.JPG', usati), 'Foto_2.JPG');
    expect(nomeLibero('foto.jpg', usati), 'foto_3.jpg');
    expect(nomeLibero('senza', usati), 'senza');
    expect(nomeLibero('senza', usati), 'senza_2');
    expect(nomeLibero('.nascosto', usati), '.nascosto');
    expect(nomeLibero('.nascosto', usati), '.nascosto_2');
  });

  test('le copie del selettore spariscono con la loro cartella', () async {
    final tmp = await Directory.systemTemp.createTemp('importa_');
    try {
      const uuid = '2d74bf7f-1622-4cc9-bdc0-7e7f6bdd4699';
      final sua = File('${tmp.path}/$uuid/a.jpg');
      final altrove = File('${tmp.path}/media/b.jpg');
      for (final f in [sua, altrove]) {
        f.createSync(recursive: true);
      }
      await eliminaTemporanei([
        (percorso: sua.path, nome: 'a.jpg'),
        (percorso: altrove.path, nome: 'b.jpg'),
      ]);
      expect(sua.parent.existsSync(), isFalse);
      expect(altrove.existsSync(), isFalse);
      // Le altre cartelle non si toccano
      expect(altrove.parent.existsSync(), isTrue);
    } finally {
      tmp.deleteSync(recursive: true);
    }
  });

  test('video riconosciuti dall\'estensione', () {
    expect(eVideo('clip.MOV'), isTrue);
    expect(eVideo('clip.webm'), isTrue);
    expect(eVideo('foto.heic'), isFalse);
  });

  test(
    'copia in media/: nomi liberi, percorsi relativi, originali intatti',
    () async {
      final tmp = await Directory.systemTemp.createTemp('importa_');
      try {
        final progetto = Directory('${tmp.path}/progetto');
        Directory('${progetto.path}/media').createSync(recursive: true);
        File('${progetto.path}/media/foto.jpg').writeAsStringSync('vecchia');
        final a = File('${tmp.path}/a.jpg')..writeAsStringSync('A');
        final b = File('${tmp.path}/b.mp4')..writeAsStringSync('B');

        final copiati = await copiaInMedia([
          (percorso: a.path, nome: 'foto.jpg'),
          (percorso: b.path, nome: 'cartella/vi:deo.mp4'),
        ], progetto);

        expect(copiati.map((f) => f.rel), [
          'media/foto_2.jpg',
          'media/vi_deo.mp4',
        ]);
        expect(copiati.map((f) => f.video), [false, true]);
        expect(
          File('${progetto.path}/media/foto.jpg').readAsStringSync(),
          'vecchia',
        );
        expect(
          File('${progetto.path}/media/foto_2.jpg').readAsStringSync(),
          'A',
        );
        expect(
          File('${progetto.path}/media/vi_deo.mp4').readAsStringSync(),
          'B',
        );
        // Le sorgenti non si toccano…
        expect(a.existsSync(), isTrue);
        // …a meno che si chieda di spostarle (copie temporanee del selettore)
        final spostati = await copiaInMedia(
          [(percorso: a.path, nome: 'foto.jpg')],
          progetto,
          sposta: true,
        );
        expect(spostati.single.rel, 'media/foto_3.jpg');
        expect(a.existsSync(), isFalse);

        // Un file che non si copia: non resta neanche quello arrivato prima
        await expectLater(
          copiaInMedia([
            (percorso: b.path, nome: 'nuovo.mp4'),
            (percorso: '${tmp.path}/manca.jpg', nome: 'manca.jpg'),
          ], progetto),
          throwsA(isA<FileSystemException>()),
        );
        expect(File('${progetto.path}/media/nuovo.mp4').existsSync(), isFalse);
      } finally {
        tmp.deleteSync(recursive: true);
      }
    },
  );
}
