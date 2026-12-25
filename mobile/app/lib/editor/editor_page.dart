/// Schermata dell'editor (ridisegno «Camera oscura guidata»): barra superiore con le schede dei quattro passi, tela a
/// pagina singola, striscia delle pagine e pannello del passo. Gli strumenti si aprono al posto del pannello del
/// passo e la pagina si rimpicciolisce per restare sempre visibile (§3.4).
library;

import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../export/foglio_esporta.dart';
import '../export/passo_esporta.dart';
import '../l10n/app_localizations.dart';
import '../theme/tokens.dart';
import 'barra_selezione.dart';
import 'indietro.dart';
import 'mancanti_ui.dart';
import 'pagina_anteprima.dart';
import 'pagina_panoramica.dart';
import 'pannelli_forma.dart';
import 'pannelli_foto.dart';
import 'pannelli_sottotitoli.dart';
import 'pannelli_testo.dart';
import 'pannelli_video.dart';
import 'pannello_cronologia.dart';
import 'pannello_disponi.dart';
import 'pannello_disposizione.dart';
import 'pannello_pagine.dart';
import 'pannello_stile.dart';
import 'passi.dart';
import 'sessione.dart';
import 'stato.dart';
import 'striscia_pagine.dart';
import 'suggerimenti.dart';
import 'tela.dart';
import 'testi_avvisi.dart';
import 'widget_comuni.dart';

/// L'editor di un progetto aperto. Porta con sé la sessione (immagini, contesto del motore, salvataggio).
class EditorPage extends StatefulWidget {
  const EditorPage({super.key, required this.sessione});

  final SessioneEditor sessione;

  @override
  State<EditorPage> createState() => _EditorPageState();
}

class _EditorPageState extends State<EditorPage> {
  @override
  void dispose() {
    unawaited(widget.sessione.chiudi());
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ProviderScope(
    overrides: [sessioneProvider.overrideWithValue(widget.sessione)],
    child: const _Editor(),
  );
}

class _Editor extends ConsumerStatefulWidget {
  const _Editor();

  @override
  ConsumerState<_Editor> createState() => _EditorState();
}

class _EditorState extends ConsumerState<_Editor> with WidgetsBindingObserver {
  ControlloEditor get _ctrl => ref.read(editorProvider.notifier);

  /// L'avviso «foto non trovate» si dà una volta sola per apertura del progetto.
  bool _avvisatoMancanti = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState stato) {
    // Tornati da un'altra app (la galleria, i file…) una foto può essere sparita o tornata
    if (stato == AppLifecycleState.resumed) ref.invalidate(mancantiProvider);
    // L'app va in secondo piano: si salva subito, senza aspettare il ritardo di 1 s
    if (stato == AppLifecycleState.paused ||
        stato == AppLifecycleState.inactive ||
        stato == AppLifecycleState.hidden) {
      _ctrl.fermaTuttiVideo();
      unawaited(_ctrl.salvaOra());
    }
  }

  @override
  void didHaveMemoryPressure() => ref.read(sessioneProvider).memoriaScarsa();

  /// Uscita in corso: si sta salvando prima di tornare alla Home.
  bool _uscendo = false;

  /// Salva e torna alla Home. Una volta sola: altri «indietro» mentre si salva (freccia, gesto di sistema) non
  /// fanno niente; prima ognuno chiudeva una schermata, e quello in più chiudeva la Home lasciando lo schermo nero.
  Future<void> _esci() async {
    if (_uscendo) return;
    _uscendo = true;
    await _ctrl.salvaOra(attendiMiniatura: true);
    if (!mounted) return;
    final rotta = ModalRoute.of(context);
    // Si chiude solo la schermata dell'editor, se c'è ancora (e quello che le si è aperto sopra nel frattempo)
    if (rotta == null || !rotta.isActive) return;
    Navigator.of(context)
      ..popUntil((r) => r == rotta)
      ..pop();
  }

  /// Gesto «indietro» di sistema: torna su da un sottomenu, poi chiude lo strumento (scartando; dentro un menu si torna
  /// al menu), poi toglie la selezione, poi esce.
  void _indietro() {
    if (_uscendo) return;
    final s = ref.read(editorProvider);
    // Un sottomenu aperto (dettaglio di un parametro, selettore completo, categoria della barra) torna su di un livello
    if (ref.read(pilaIndietroProvider).indietro()) return;
    if (s.strumento != Strumento.nessuno) {
      _ctrl.chiudiStrumentoDaGesto();
    } else if (s.scambio != null) {
      _ctrl.annullaScambio();
    } else if (s.selezione.isNotEmpty || s.selezionePiu) {
      _ctrl.deseleziona();
    } else {
      unawaited(_esci());
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = Testi.of(context);
    ref.listen(editorProvider.select((s) => s.avviso), (_, a) {
      if (a == null) return;
      final m = ScaffoldMessenger.of(context)..hideCurrentSnackBar();
      m.showSnackBar(
        SnackBar(
          content: Text(testoAvviso(t, a)),
          duration: const Duration(seconds: 4),
          // Con un'azione Flutter lo terrebbe fermo finché non si tocca, sopra la pagina
          persist: false,
          action: a.annullabile
              ? SnackBarAction(label: t.annulla, onPressed: _ctrl.annulla)
              : a.ripristinabile
              ? SnackBarAction(
                  label: t.ripristina,
                  onPressed: _ctrl.ripristinaScartata,
                )
              : null,
        ),
      );
    });
    // Controllo all'apertura (piano §9): le foto che non si trovano più si dicono subito, con la ricerca a un tocco
    ref.listen(mancantiProvider, (_, m) {
      final l = m.value;
      if (_avvisatoMancanti || l == null) return;
      _avvisatoMancanti = true;
      if (l.isEmpty) return;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) unawaited(avvisaMancantiAllApertura(context, l.length));
      });
    });
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (esce, _) {
        if (!esce) _indietro();
      },
      child: Stack(
        children: [
          Scaffold(
            backgroundColor: ColoriScrl.fondo,
            // La tastiera (strumento Testo → Modifica) non copre il pannello: la zona inferiore ci sale sopra e la pagina
            // si ridimensiona, come per ogni altro pannello
            resizeToAvoidBottomInset: false,
            appBar: PreferredSize(
              preferredSize: const Size.fromHeight(
                MisureScrl.barraSuperiore + 4 + MisureScrl.schedePassi,
              ),
              child: SafeArea(
                bottom: false,
                child: Column(
                  children: [
                    _BarraSuperiore(onIndietro: _esci),
                    const SchedePassi(),
                  ],
                ),
              ),
            ),
            body: const Stack(
              children: [
                Positioned.fill(child: TelaEditor()),
                // Segno «N foto mancanti», in alto a sinistra
                Positioned(
                  top: MisureScrl.spazioPiccolo,
                  left: MisureScrl.spazio,
                  child: BadgeMancanti(),
                ),
              ],
            ),
            // Il padding porta la zona inferiore sopra la tastiera; restando un bottomNavigationBar, gli avvisi
            // continuano a comparire sopra la barra
            bottomNavigationBar: Padding(
              padding: EdgeInsets.only(
                bottom: MediaQuery.viewInsetsOf(context).bottom,
              ),
              child: const _ZonaInferiore(),
            ),
          ),
          // Primo avvio: al massimo tre suggerimenti, una volta sola. Sopra la striscia delle pagine (compaiono solo
          // senza strumenti aperti, quando sotto la striscia c'è il pannello del passo): la pagina resta libera
          Positioned(
            left: 0,
            right: 0,
            bottom:
                MisureScrl.pannelloPasso +
                MediaQuery.paddingOf(context).bottom +
                MediaQuery.viewInsetsOf(context).bottom,
            child: const SuggerimentiEditor(),
          ),
        ],
      ),
    );
  }
}

/// ‹ Progetti · nome del progetto e «Pagina N di M» · Annulla (pressione lunga: Cronologia) · Ripeti · Anteprima.
/// Esporta è il passo 04.
class _BarraSuperiore extends ConsumerWidget {
  const _BarraSuperiore({required this.onIndietro});

  final VoidCallback onIndietro;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final t = Testi.of(context);
    final stato = ref.watch(editorProvider);
    final ctrl = ref.read(editorProvider.notifier);
    final nome = ref.watch(sessioneProvider).nome;
    final c = stato.snapshot.canvas;
    return Container(
      height: MisureScrl.barraSuperiore + 4,
      color: ColoriScrl.barra,
      child: Row(
        children: [
          PulsanteIcona(
            icona: Icons.arrow_back_rounded,
            etichetta: t.indietro,
            onTap: onIndietro,
          ),
          Expanded(
            child: Column(
              mainAxisAlignment: MainAxisAlignment.center,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  nome,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontSize: TestoScrl.normale + 1,
                    fontWeight: TestoScrl.marcato,
                    color: ColoriScrl.testo,
                  ),
                ),
                Text(
                  t.paginaDiTotale(stato.pagina + 1, c.numFrames).toUpperCase(),
                  maxLines: 1,
                  style: const TextStyle(
                    fontSize: TestoScrl.etichetta - 1,
                    fontWeight: TestoScrl.marcato,
                    letterSpacing: TestoScrl.spaziaturaEtichetta,
                    color: ColoriScrl.testoSecondario,
                  ),
                ),
              ],
            ),
          ),
          PulsanteIcona(
            icona: Icons.undo_rounded,
            etichetta: t.annulla,
            onTap: stato.puoAnnullare ? ctrl.annulla : null,
            // Pressione lunga su Annulla = Cronologia
            onLongPress: () => unawaited(mostraCronologia(context)),
          ),
          PulsanteIcona(
            icona: Icons.redo_rounded,
            etichetta: t.ripeti,
            onTap: stato.puoRipetere ? ctrl.ripeti : null,
          ),
          PulsanteIcona(
            icona: Icons.play_arrow_rounded,
            etichetta: t.anteprima,
            onTap: () => unawaited(apriAnteprima(context)),
          ),
          const SizedBox(width: 4),
        ],
      ),
    );
  }
}

/// Striscia pagine e, sotto, il pannello del passo o quello dello strumento aperto. Il passaggio si anima e la
/// pagina nella tela si ridimensiona insieme.
class _ZonaInferiore extends ConsumerStatefulWidget {
  const _ZonaInferiore();

  @override
  ConsumerState<_ZonaInferiore> createState() => _ZonaInferioreState();
}

class _ZonaInferioreState extends ConsumerState<_ZonaInferiore> {
  /// Categoria aperta della barra di selezione: resta mentre uno strumento è aperto, così ✓ e ✕ ci riportano.
  String? _categoria;

  @override
  Widget build(BuildContext context) {
    // Cambia il tipo di cosa è selezionata (o non c'è più niente): si riparte dalle categorie
    ref.listen(editorProvider.select(tipoSelezione), (prima, dopo) {
      if (prima != dopo && _categoria != null) {
        setState(() => _categoria = null);
      }
      // Toccato un elemento sulla pagina: i suoi strumenti stanno nel passo Modifica (non mentre si esporta)
      if (dopo.isNotEmpty && !ref.read(esportazionePassoProvider).inCorso) {
        ref.read(editorProvider.notifier).vaiAlPasso(PassoEditor.modifica);
      }
    });
    final strumento = ref.watch(editorProvider.select((s) => s.strumento));
    final Widget sotto = switch (strumento) {
      Strumento.disposizione => const PannelloDisposizione(
        key: ValueKey('disposizione'),
      ),
      Strumento.inquadra => const PannelloInquadra(key: ValueKey('inquadra')),
      Strumento.filtri => const PannelloFiltri(key: ValueKey('filtri')),
      Strumento.regola => const PannelloRegola(key: ValueKey('regola')),
      Strumento.effetti => const PannelloEffetti(key: ValueKey('effetti')),
      Strumento.cornice => const PannelloCornice(key: ValueKey('cornice')),
      Strumento.ombra => const PannelloOmbra(key: ValueKey('ombra')),
      Strumento.ruota => const PannelloRuota(key: ValueKey('ruota')),
      Strumento.testoModifica => const PannelloModificaTesto(
        key: ValueKey('testoModifica'),
      ),
      Strumento.testoCarattere => const PannelloCarattere(
        key: ValueKey('testoCarattere'),
      ),
      Strumento.testoDimensione => const PannelloDimensione(
        key: ValueKey('testoDimensione'),
      ),
      Strumento.testoFormato => const PannelloFormato(
        key: ValueKey('testoFormato'),
      ),
      Strumento.testoColore => const PannelloColoreTesto(
        key: ValueKey('testoColore'),
      ),
      Strumento.testoContorno => const PannelloContornoTesto(
        key: ValueKey('testoContorno'),
      ),
      Strumento.testoEtichetta => const PannelloEtichetta(
        key: ValueKey('testoEtichetta'),
      ),
      Strumento.testoSpaziatura => const PannelloSpaziatura(
        key: ValueKey('testoSpaziatura'),
      ),
      Strumento.testoOpacita => const PannelloOpacitaTesto(
        key: ValueKey('testoOpacita'),
      ),
      Strumento.testoRuota => const PannelloRuotaTesto(
        key: ValueKey('testoRuota'),
      ),
      Strumento.formaNuova => const PannelloNuovaForma(
        key: ValueKey('formaNuova'),
      ),
      Strumento.formaTipo => const PannelloTipoForma(
        key: ValueKey('formaTipo'),
      ),
      Strumento.formaRiempimento => const PannelloRiempimento(
        key: ValueKey('formaRiempimento'),
      ),
      Strumento.formaBordo => const PannelloBordo(key: ValueKey('formaBordo')),
      Strumento.formaAngoli => const PannelloAngoliForma(
        key: ValueKey('formaAngoli'),
      ),
      Strumento.formaOpacita => const PannelloOpacitaForma(
        key: ValueKey('formaOpacita'),
      ),
      Strumento.formaRuota => const PannelloRuotaForma(
        key: ValueKey('formaRuota'),
      ),
      Strumento.pagine => PannelloPagine(
        key: const ValueKey('pagine'),
        onApriPanoramica: () => unawaited(apriPanoramica(context)),
        onEsporta: () => unawaited(
          apriEsportazione(context, pagina: ref.read(editorProvider).pagina),
        ),
      ),
      Strumento.sfondo => const PannelloSfondo(key: ValueKey('sfondo')),
      Strumento.numeriPagina => const PannelloNumeriPagina(
        key: ValueKey('numeriPagina'),
      ),
      Strumento.scorri => const PannelloScorri(key: ValueKey('scorri')),
      Strumento.disponi => const PannelloDisponi(key: ValueKey('disponi')),
      Strumento.allinea => const PannelloAllinea(key: ValueKey('allinea')),
      Strumento.distribuisci => const PannelloDistribuisci(
        key: ValueKey('distribuisci'),
      ),
      Strumento.videoTaglia => const PannelloTaglioVideo(
        key: ValueKey('videoTaglia'),
      ),
      Strumento.videoCopertina => const PannelloCopertinaVideo(
        key: ValueKey('videoCopertina'),
      ),
      Strumento.sottotitoliLarghezza => const PannelloLarghezzaSottotitoli(
        key: ValueKey('sottotitoliLarghezza'),
      ),
      Strumento.sottotitoliColoreTraduzione => const PannelloColoreTraduzione(
        key: ValueKey('sottotitoliColoreTraduzione'),
      ),
      Strumento.sottotitoliDimensioneTraduzione =>
        const PannelloDimensioneTraduzione(
          key: ValueKey('sottotitoliDimensioneTraduzione'),
        ),
      Strumento.nessuno => PannelloPasso(
        key: const ValueKey('passo'),
        categoria: _categoria,
        onCategoria: (c) => setState(() => _categoria = c),
      ),
    };
    final senzaMovimento = MediaQuery.disableAnimationsOf(context);
    return ColoredBox(
      color: ColoriScrl.barra,
      child: SafeArea(
        top: false,
        // Con un pannello aperto è lui a occuparsi dell'area dei gesti di sistema
        bottom: strumento == Strumento.nessuno,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const StrisciaPagine(),
            // Con «riduci animazioni» niente AnimatedSize: a durata zero in debug solleva un'asserzione di layout
            senzaMovimento
                ? sotto
                : AnimatedSize(
                    duration: MotoScrl.pannello,
                    curve: MotoScrl.curva,
                    alignment: Alignment.topCenter,
                    child: sotto,
                  ),
          ],
        ),
      ),
    );
  }
}
