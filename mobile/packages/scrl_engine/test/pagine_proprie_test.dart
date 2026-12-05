import 'dart:io';

import 'package:scrl_engine/scrl_engine.dart';
import 'package:scrl_engine/src/layout/layout.dart' show applyAutoLayoutIn;
import 'package:test/test.dart';

/// Progetto del desktop 1.15 con impostazioni e sfondo propri delle pagine (`progetti/pagine-proprie.scrlproj`):
/// Copertina nella pagina 1, Polaroid con spaziatura, ombra, rilievo e seme propri nella 2, Mosaico senza spazi
/// nella 3; sfondo comune nella 1, tinta unita nella 2, sfumatura nella 3, foto sfocata nella 4.
void main() {
  ProjectFile leggi() => ProjectFile.parse(
    File('test/riferimenti/progetti/pagine-proprie.scrlproj')
        .readAsStringSync(),
  );

  test('impostazioni proprie delle pagine lette dal desktop', () {
    final c = leggi().snapshot.canvas;
    expect(c.pageLayouts[0]!.mode, LayoutModes.cover);
    final polaroid = c.pageLayouts[1]!;
    expect(polaroid.mode, LayoutModes.scatter);
    expect(polaroid.gap, 30);
    expect(polaroid.margin, 50);
    expect(polaroid.shadow, 60);
    expect(polaroid.depth, 35);
    expect(polaroid.seed, 4242);
    expect(c.pageLayouts[2]!.style, 'left');
    expect(c.pageLayouts[2]!.gap, 0);
  });

  test('ridisposto sul telefono resta com\'era sul desktop', () {
    final s = leggi().snapshot;
    final sc = Scene(s, EngineContext(imageSize: _misura));
    applyAutoLayoutIn(sc, s.canvas.layoutMode);
    final dopo = {for (final p in sc.toSnapshot().items) p.uid: p};
    for (final p in s.items) {
      final q = dopo[p.uid]!;
      for (final (nome, a, b) in [
        ('x', p.x, q.x),
        ('y', p.y, q.y),
        ('w', p.w, q.w),
        ('h', p.h, q.h),
        ('rotazione', p.rotation, q.rotation),
      ]) {
        expect(b, closeTo(a, 0.001), reason: 'foto ${p.uid} $nome');
      }
      expect(q.frame, p.frame, reason: 'foto ${p.uid} cornice');
    }
    // La copertina ha una foto sola, a tutta pagina e senza margini
    final copertina = s.items.where((p) => p.x + p.w / 2 < s.canvas.frameW);
    expect(copertina, hasLength(1));
    expect(copertina.first.w, s.canvas.frameW.toDouble());
  });

  test('Polaroid: ombra e rilievo della pagina in cui si trovano', () {
    final c = leggi().snapshot.canvas;
    final polaroid = leggi().snapshot.items.firstWhere(
      (p) => p.frame == 'polaroid',
    );
    expect(polaroid.aspettoPolaroid(c), (60, 35));
    expect(polaroid.ombraEffettiva(c), 60);
    expect(polaroid.rilievo(c), closeTo(0.35, 1e-9));
    // La stessa foto spostata nella pagina 4 prende quelle comuni
    final altrove = polaroid.copyWith(x: 3 * c.frameW + 100.0);
    expect(altrove.aspettoPolaroid(c), (c.polaroidShadow, c.polaroidDepth));
  });

  test('sfondo in uso in ogni pagina', () {
    final c = leggi().snapshot.canvas;
    expect(c.haSfondoProprio(0), isFalse);
    expect(c.sfondoPagina(0), c.sfondoComune);
    final tinta = c.sfondoPagina(1);
    expect(tinta.mode, 'solid');
    expect(tinta.color, 0xFF203040);
    final sfumatura = c.sfondoPagina(2);
    expect(sfumatura.mode, 'gradient');
    expect(sfumatura.direction, 'diagonal');
    expect(sfumatura.color2, 0xFF8040C0);
    final sfocata = c.sfondoPagina(3);
    expect(sfocata.conFoto, isTrue);
    expect(sfocata.blurPath, 'foto_06.png');
    expect(sfocata.blurRel, 'foto_06.png');
    expect((sfocata.blurAmount, sfocata.dim), (30, 40));
    // Oltre le pagine con uno sfondo loro vale quello comune
    expect(c.sfondoPagina(9), c.sfondoComune);
  });

  test('la foto sfocata di una pagina è tra i file del progetto', () {
    final f = leggi();
    final r = elencaRiferimenti(f.snapshot, f.library);
    final sfondo = r.where((x) => x.comeSfondo).toList();
    expect(sfondo.map((x) => x.nome), contains('foto_06.png'));
  });

  test('ricollegata: la foto sfocata della pagina cambia ovunque', () {
    final f = leggi();
    final asset = MediaAsset(platform: 'android', id: '77', name: 'mare.jpg');
    final dopo = riscriviProgetto(
      f,
      (c) => c.path == 'foto_06.png'
          ? (path: 'mare.jpg', rel: null, asset: asset)
          : c,
    );
    final bg = dopo.snapshot.canvas.sfondoPagina(3);
    expect(bg.blurPath, 'mare.jpg');
    expect(bg.blurRel, isNull);
    expect(bg.blurAsset?.id, '77');
    // Gli altri campi dello sfondo restano
    expect((bg.mode, bg.blurAmount, bg.dim), ('blur', 30, 40));
    // Condiviso: punta alla copia in media/ e il collegamento alla galleria sparisce
    final zip = preparaPerCondivisione(dopo, {
      chiaveRiferimento('mare.jpg', null, asset): 'media/mare.jpg',
    });
    final condiviso = zip.snapshot.canvas.sfondoPagina(3);
    expect(
      (condiviso.blurPath, condiviso.blurRel),
      ('media/mare.jpg', 'media/mare.jpg'),
    );
    expect(condiviso.blurAsset, isNull);
  });
}

/// Misure delle foto di prova di `genera_riferimenti.py` (`FOTO`), per nome.
({int w, int h})? _misura(PhotoItem p) {
  const foto = [
    (600, 800), (800, 600), (600, 600), (960, 540), (540, 960), (600, 900), //
    (900, 600), (1200, 400), (400, 1200), (750, 600), (600, 750), (700, 500),
    (500, 700), (840, 600), (600, 840), (1000, 500), (500, 1000), (640, 640),
    (900, 700), (700, 900),
  ];
  final m = RegExp(r'foto_(\d+)').firstMatch(p.path);
  if (m == null) return null;
  final (w, h) = foto[int.parse(m.group(1)!) - 1];
  return (w: w, h: h);
}
