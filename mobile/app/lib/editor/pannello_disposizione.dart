/// Pannello «Impagina» (piano §4.3 e §4.4), come il pannello Pagina del desktop 1.15 (`_build_page_panel`,
/// `_sync_page_panel`): le disposizioni, lo stile, la spaziatura e il margine valgono per la **pagina in vista**
/// («A tutte le pagine» le copia sulle altre); «Tutto il progetto» tiene le disposizioni che attraversano le pagine
/// (A cavallo, Scala). L'effetto si vede subito sulla pagina (bozza); ✓ lo conferma come un solo passo di cronologia,
/// ✕ torna com'era.
library;

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';
import 'package:scrl_engine/scrl_engine.dart' hide Rect;

import '../l10n/app_localizations.dart';
import '../theme/tokens.dart';
import 'icone_disposizione.dart';
import 'intelaiatura.dart';
import 'sessione.dart';
import 'stato.dart';
import 'widget_comuni.dart';

/// Valori di partenza dei cursori (doppio tocco = valore iniziale), quelli del desktop.
const int _spaziaturaIniziale = 16;
const int _margineIniziale = 24;

/// Nome del modo di disposizione, dai file `.arb`.
String nomeDisposizione(Testi t, String modo) => switch (modo) {
  LayoutModes.grid => t.dispGriglia,
  LayoutModes.mosaic => t.dispMosaico,
  LayoutModes.justified => t.dispGiustificate,
  LayoutModes.tree => t.dispAlbero,
  LayoutModes.bento => t.dispBento,
  LayoutModes.stripsH => t.dispRighe,
  LayoutModes.stripsV => t.dispColonne,
  LayoutModes.scatter => t.dispPolaroid,
  LayoutModes.film => t.dispPellicola,
  LayoutModes.cover => t.copertina,
  LayoutModes.stair => t.dispScala,
  _ => t.dispACavallo,
};

String _nomeAlbero(Testi t, String stile) =>
    stile == TreeStyles.golden ? t.alberoAureo : t.alberoEquilibrato;

String _nomeStrisce(Testi t, String verso) => switch (verso) {
  'horizontal' => t.strisceOrizzontali,
  'vertical' => t.strisceVerticali,
  _ => t.strisceAutomatico,
};

String _nomeStile(Testi t, String stile) => switch (stile) {
  'top' => t.stileInAlto,
  'bottom' => t.stileInBasso,
  'left' => t.stileASinistra,
  'right' => t.stileADestra,
  'center' => t.stileAlCentro,
  'two' => t.stileDueGrandi,
  'masonry' => t.stileMuratura,
  _ => t.stileAutomatico,
};

class PannelloDisposizione extends ConsumerStatefulWidget {
  const PannelloDisposizione({super.key});

  @override
  ConsumerState<PannelloDisposizione> createState() =>
      _PannelloDisposizioneState();
}

class _PannelloDisposizioneState extends ConsumerState<PannelloDisposizione> {
  /// Avvisi del motore nati durante l'anteprima, mostrati alla conferma.
  final List<Notice> _notice = [];

  SessioneEditor get _s => ref.read(sessioneProvider);
  ControlloEditor get _ctrl => ref.read(editorProvider.notifier);

  /// Applica [op] alla bozza attuale e la mostra; se il motore la rifiuta, ne dice il motivo.
  void _modifica(EngineResult Function(Snapshot s, EngineContext ctx) op) {
    final r = op(ref.read(editorProvider).snapshot, _s.ctx);
    if (r.applied) {
      _notice.addAll(r.notices);
      _ctrl.anteprima(r.snapshot);
    } else {
      _ctrl.avvisaNotice(r.notices);
    }
  }

  /// ✓: con l'ambito «Tutte le pagine» del passo Impagina la pagina in vista si copia prima sulle altre.
  void _conferma() {
    final stato = ref.read(editorProvider);
    if (_ctrl.ambitoTutteAttivo(stato.snapshot)) {
      final r = applyPageToAll(stato.snapshot, stato.pagina, _s.ctx);
      if (r.applied) {
        _notice.addAll(r.notices);
        _ctrl.anteprima(r.snapshot);
      }
    }
    _ctrl.confermaEChiudi([..._notice]);
  }

  /// Una fila di tessere che scorre di lato.
  Widget _fila(List<Widget> tessere) => ListView(
    scrollDirection: Axis.horizontal,
    padding: const EdgeInsets.symmetric(horizontal: MisureScrl.spazio),
    children: [
      for (final w in tessere)
        Padding(padding: const EdgeInsets.only(right: 8), child: w),
    ],
  );

  /// Un cursore grande in mezzo alla scheda.
  Widget _cursore({
    required String etichetta,
    required int valore,
    required int massimo,
    required int iniziale,
    required ValueChanged<int> onCambia,
  }) => Padding(
    padding: const EdgeInsets.symmetric(horizontal: MisureScrl.spazio),
    child: Center(
      child: CursoreGrande(
        etichetta: etichetta,
        valore: valore.toDouble(),
        minimo: 0,
        massimo: massimo.toDouble(),
        iniziale: iniziale.toDouble(),
        onCambia: onCambia,
        onFine: () {},
      ),
    ),
  );

  @override
  Widget build(BuildContext context) {
    final t = Testi.of(context);
    final stato = ref.watch(editorProvider);
    final snap = stato.snapshot;
    final c = snap.canvas;
    final n = c.numFrames;
    final k = stato.pagina.clamp(0, n - 1);
    final sc = Scene(snap, _s.ctx);
    final ps = pageSettings(sc, k);
    final cross = sc.canvasMode;
    final (a, b) = sc.pageGroup(k);
    final unite = a != b && cross == null;
    final bloccata = c.pageLocked(k);
    final modo = ps.mode;
    // Stile, Pellicola, Albero e Polaroid si vedono solo quando la pagina ha la sua disposizione
    final mostra = cross == null && !unite;
    final stile = pageStyle(sc, k);
    final reel = c.projectType == 'reel';
    // Con «A cavallo» o «Scala» spaziatura e margine sono di tutta la tela
    final gap = cross != null ? c.gap : ps.gap.round();
    final margine = cross != null ? c.margin : ps.margin.round();
    final tutte = _ctrl.ambitoTutteAttivo(snap);
    final nota = bloccata
        ? t.notaPaginaBloccata
        : tutte && !unite
        ? t.notaAmbitoTutte
        : cross != null
        ? t.notaTuttoIlProgetto(nomeDisposizione(t, cross))
        : unite
        ? t.notaPagineUnite(a + 1, b + 1)
        : null;
    final schede = _schede(
      t,
      k: k,
      n: n,
      ombra: ps.shadow,
      rilievo: ps.depth,
      cross: cross,
      mostra: mostra,
      modo: modo,
      stile: stile,
      reel: reel,
      gap: gap,
      margine: margine,
      nota: nota,
    );
    final iniziale = indiceScheda(schede, stato.schedaRichiesta);
    return Intelaiatura(
      nome: t.strumentoDisposizione,
      onConferma: _conferma,
      schede: schede,
      schedaIniziale: iniziale ?? 0,
      apriDettaglio: iniziale != null,
      azioni: [
        AzioneStrumento(
          chiave: const ValueKey('disp-rimescola'),
          icona: Icons.shuffle_rounded,
          etichetta: t.rimescola,
          spenta: bloccata,
          onTap: () => _modifica((s, ctx) => shufflePhotos(s, ctx, page: k)),
        ),
        AzioneStrumento(
          chiave: const ValueKey('disp-svuota-pagina'),
          icona: Icons.delete_sweep_outlined,
          etichetta: t.svuotaPagina,
          spenta: bloccata,
          onTap: () => _modifica((s, ctx) => clearPage(s, k, ctx)),
        ),
        if (n > 1)
          AzioneStrumento(
            chiave: const ValueKey('disp-a-tutte'),
            icona: Icons.library_add_check_outlined,
            etichetta: t.azTutteLePagine,
            spenta: bloccata || unite,
            onTap: () => _modifica((s, ctx) => applyPageToAll(s, k, ctx)),
          ),
        if (!reel)
          AzioneStrumento(
            chiave: const ValueKey('disp-ridistribuisci'),
            icona: Icons.view_week_outlined,
            etichetta: t.ridistribuisci,
            spenta: cross != null,
            onTap: () => _modifica(redistributePhotos),
          ),
      ],
    );
  }

  List<SchedaStrumento> _schede(
    Testi t, {
    required int k,
    required int n,
    required int ombra,
    required int rilievo,
    required String? cross,
    required bool mostra,
    required String modo,
    required String? stile,
    required bool reel,
    required int gap,
    required int margine,
    required String? nota,
  }) => [
    SchedaStrumento(
      etichetta: t.parDisposizione,
      chiave: const ValueKey('disp-scheda-disposizione'),
      valore: cross != null
          ? nomeDisposizione(t, cross)
          : nomeDisposizione(t, modo),
      altezza: 88,
      intestazione: nota == null
          ? null
          : Text(
              nota,
              key: const ValueKey('disp-nota'),
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(
                fontSize: TestoScrl.piccolo,
                color: ColoriScrl.testoSecondario,
              ),
            ),
      contenuto: _fila([
        for (final m in LayoutModes.page)
          // Un reel ha una pagina sola: niente copertina
          if (!reel || m != LayoutModes.cover)
            TesseraScelta(
              key: ValueKey('disp-modo-$m'),
              disegno: IconaDisposizione(m, colore: ColoriScrl.testo),
              etichetta: nomeDisposizione(t, m),
              scelta: mostra && modo == m,
              onTap: () =>
                  _modifica((s, ctx) => choosePageLayout(s, k, m, ctx)),
            ),
      ]),
    ),
    if (mostra && modo == LayoutModes.mosaic)
      SchedaStrumento(
        etichetta: t.parMosaico,
        chiave: const ValueKey('disp-scheda-mosaico'),
        valore: _nomeStile(t, stile ?? 'auto'),
        altezza: 88,
        contenuto: _fila([
          for (final m in MosaicStyles.all)
            TesseraScelta(
              disegno: IconaDisposizione(m, colore: ColoriScrl.testo),
              etichetta: _nomeStile(t, m),
              scelta: (stile ?? 'auto') == m,
              onTap: () => _stile(LayoutModes.mosaic, m),
              larghezza: 96,
            ),
        ]),
      ),
    if (mostra && modo == LayoutModes.film)
      SchedaStrumento(
        etichetta: t.parStrisce,
        chiave: const ValueKey('disp-scheda-strisce'),
        valore: _nomeStrisce(t, stile ?? 'auto'),
        modificata: (stile ?? 'auto') != 'auto',
        altezza: 88,
        contenuto: _fila([
          for (final v in FilmStyles.all)
            TesseraScelta(
              disegno: IconaDisposizione(
                v == 'vertical' ? 'film_v' : 'film',
                colore: ColoriScrl.testo,
              ),
              etichetta: _nomeStrisce(t, v),
              scelta: (stile ?? 'auto') == v,
              onTap: () => _stile(LayoutModes.film, v),
              larghezza: 96,
            ),
        ]),
      ),
    if (mostra && modo == LayoutModes.tree)
      SchedaStrumento(
        etichetta: t.parAlbero,
        chiave: const ValueKey('disp-scheda-albero'),
        valore: _nomeAlbero(t, TreeStyles.normalize(stile)),
        modificata: TreeStyles.normalize(stile) != TreeStyles.balanced,
        altezza: 88,
        contenuto: _fila([
          for (final v in TreeStyles.all)
            TesseraScelta(
              disegno: IconaDisposizione('tree_$v', colore: ColoriScrl.testo),
              etichetta: _nomeAlbero(t, v),
              scelta: TreeStyles.normalize(stile) == v,
              onTap: () => _stile(LayoutModes.tree, v),
              larghezza: 96,
            ),
        ]),
      ),
    if (mostra && modo == LayoutModes.scatter) ...[
      SchedaStrumento(
        etichetta: t.parOmbraPolaroid,
        chiave: const ValueKey('disp-scheda-ombra-polaroid'),
        valore: '$ombra',
        modificata: ombra != 0,
        contenuto: _cursore(
          etichetta: t.parOmbraPolaroid,
          valore: ombra,
          massimo: 100,
          iniziale: 0,
          onCambia: (v) =>
              _modifica((s, ctx) => setPagePolaroidLook(s, k, ctx, shadow: v)),
        ),
      ),
      SchedaStrumento(
        etichetta: t.parRilievo,
        chiave: const ValueKey('disp-scheda-rilievo'),
        valore: '$rilievo',
        modificata: rilievo != 0,
        contenuto: _cursore(
          etichetta: t.parRilievo,
          valore: rilievo,
          massimo: 100,
          iniziale: 0,
          onCambia: (v) =>
              _modifica((s, ctx) => setPagePolaroidLook(s, k, ctx, depth: v)),
        ),
      ),
    ],
    SchedaStrumento(
      etichetta: t.parSpaziatura,
      chiave: const ValueKey('disp-scheda-spaziatura'),
      valore: '$gap',
      modificata: gap != _spaziaturaIniziale,
      contenuto: _cursore(
        etichetta: t.parSpaziatura,
        valore: gap,
        massimo: 80,
        iniziale: _spaziaturaIniziale,
        onCambia: (v) =>
            _modifica((s, ctx) => setPageSpacing(s, k, ctx, gap: v)),
      ),
    ),
    SchedaStrumento(
      etichetta: t.parMargine,
      chiave: const ValueKey('disp-scheda-margine'),
      valore: '$margine',
      modificata: margine != _margineIniziale,
      contenuto: _cursore(
        etichetta: t.parMargine,
        valore: margine,
        massimo: 120,
        iniziale: _margineIniziale,
        onCambia: (v) =>
            _modifica((s, ctx) => setPageSpacing(s, k, ctx, margin: v)),
      ),
    ),
    SchedaStrumento(
      etichetta: t.parProgetto,
      chiave: const ValueKey('disp-scheda-progetto'),
      valore: cross == null ? t.pagineSeparate : nomeDisposizione(t, cross),
      modificata: cross != null,
      altezza: 88,
      contenuto: _fila([
        for (final m in LayoutModes.crossPage)
          // Un reel ha una pagina sola: «A cavallo» non ha giunzioni da attraversare
          if (!reel || m == LayoutModes.stair)
            TesseraScelta(
              key: ValueKey('disp-modo-$m'),
              disegno: IconaDisposizione(m, colore: ColoriScrl.testo),
              etichetta: nomeDisposizione(t, m),
              scelta: cross == m,
              onTap: () => _modifica((s, ctx) => toggleCanvasMode(s, m, ctx)),
            ),
      ]),
    ),
    SchedaStrumento(
      etichetta: t.parPagine,
      chiave: const ValueKey('disp-scheda-pagine'),
      valore: '$n',
      contenuto: Center(
        child: Contatore(
          testo: t.numeroPagine(n),
          etichettaMeno: t.menoPagine,
          etichettaPiu: t.piuPagine,
          onMeno: n > 1
              ? () => _modifica(
                  (s, ctx) => setNumFrames(s, s.canvas.numFrames - 1, ctx),
                )
              : null,
          onPiu: n < (reel ? 1 : pagineMassime)
              ? () => _modifica(
                  (s, ctx) => setNumFrames(s, s.canvas.numFrames + 1, ctx),
                )
              : null,
        ),
      ),
    ),
  ];

  /// Stile della disposizione [modo] della pagina in vista (mosaico, verso delle strisce, albero).
  void _stile(String modo, String stile) {
    final k = ref.read(editorProvider).pagina;
    _modifica((s, ctx) => setPageStyle(s, k, modo, stile, ctx));
  }
}
