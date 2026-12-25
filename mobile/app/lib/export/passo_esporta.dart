/// Passo 04 Esporta (ridisegno R5): in cima «Tutte le pagine / Questa pagina / Collage intero», sotto la riga del
/// peso (formato, scala, misure; dopo un'esportazione com'è andata) con «Opzioni», in fondo il pulsante grande
/// «Salva N immagini in Galleria» con Condividi e Salva in File accanto. L'avanzamento sta nel pulsante, con
/// «Annulla» al posto degli altri due (anche il gesto «indietro» annulla).
/// «Opzioni» apre il foglio completo di sempre (pagine da scegliere con le miniature, formato, qualità, scala, nome dei
/// file, note sui video): da lì si esporta come prima. Le pagine si vedono già nella striscia sopra il pannello.
library;

import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';
import 'package:scrl_engine/scrl_engine.dart' hide Rect;
import 'package:scrl_video/scrl_video.dart' show RegoleVideo;

import '../editor/stato.dart';
import '../editor/vista_pagina.dart';
import '../editor/widget_comuni.dart';
import '../l10n/app_localizations.dart';
import '../theme/tokens.dart';
import 'consegna.dart';
import 'esporta_immagini.dart';
import 'foglio_esporta.dart';
import 'pagina_esportazione.dart';
import 'preferenze.dart';

/// L'esportazione partita dal passo Esporta: il lavoro in corso o l'esito dell'ultimo.
class StatoEsportazionePasso {
  const StatoEsportazionePasso({
    this.lavoro,
    this.annullando = false,
    this.esito,
  });

  final LavoroEsportazione? lavoro;
  final bool annullando;
  final EsitoEsportazione? esito;

  bool get inCorso => lavoro != null;
}

/// Tiene il lavoro fuori dal pannello: se il pannello sparisce (si apre uno strumento) l'esportazione continua e,
/// tornando, se ne vede l'avanzamento. Vive con l'editor; chiudendolo a metà il lavoro si annulla.
class EsportazionePasso extends Notifier<StatoEsportazionePasso> {
  LavoroEsportazione? _lavoro;

  @override
  StatoEsportazionePasso build() {
    ref.onDispose(() => _lavoro?.annulla());
    return const StatoEsportazionePasso();
  }

  Future<void> avvia(LavoroEsportazione lavoro) async {
    if (state.inCorso) return;
    _lavoro = lavoro;
    state = StatoEsportazionePasso(lavoro: lavoro);
    final esito = await lavoro.esegui();
    _lavoro = null;
    if (!ref.mounted) return;
    state = StatoEsportazionePasso(esito: esito);
  }

  void annulla() {
    final l = state.lavoro;
    if (l == null || state.annullando) return;
    state = StatoEsportazionePasso(lavoro: l, annullando: true);
    l.annulla();
  }

  /// Toglie l'esito mostrato (cambiando ciò che si esporta non vale più).
  void dimentica() {
    if (!state.inCorso && state.esito != null) {
      state = const StatoEsportazionePasso();
    }
  }
}

final esportazionePassoProvider =
    NotifierProvider<EsportazionePasso, StatoEsportazionePasso>(
      EsportazionePasso.new,
      dependencies: [sessioneProvider],
    );

class PassoEsporta extends ConsumerStatefulWidget {
  const PassoEsporta({super.key});

  @override
  ConsumerState<PassoEsporta> createState() => _PassoEsportaState();
}

class _PassoEsportaState extends ConsumerState<PassoEsporta> {
  ModoEsportazione _modo = ModoEsportazione.pagine;
  OpzioniEsportazione _opz = const OpzioniEsportazione();

  /// Avvisi e preparativi prima che il lavoro parta.
  bool _preparando = false;

  @override
  void initState() {
    super.initState();
    unawaited(_leggiPreferenze());
  }

  Future<void> _leggiPreferenze() async {
    final o = await ref.read(preferenzeProvider).esportazione();
    if (mounted) setState(() => _opz = o);
  }

  List<int> _pagine(Snapshot s) => switch (_modo) {
    ModoEsportazione.pagine => [for (var i = 0; i < s.canvas.numFrames; i++) i],
    ModoEsportazione.questa => [
      ref.read(editorProvider).pagina.clamp(0, s.canvas.numFrames - 1),
    ],
    ModoEsportazione.collage => const [],
  };

  void _scegliModo(ModoEsportazione m) {
    ref.read(esportazionePassoProvider.notifier).dimentica();
    setState(() => _modo = m);
  }

  /// «Opzioni»: il foglio completo, dal modo scelto qui; le opzioni cambiate lì valgono anche qui.
  Future<void> _opzioni() async {
    ref.read(esportazionePassoProvider.notifier).dimentica();
    await apriEsportazione(
      context,
      modo: _modo,
      pagina: _modo == ModoEsportazione.questa
          ? ref.read(editorProvider).pagina
          : null,
    );
    await _leggiPreferenze();
  }

  Future<void> _esporta(Destinazione destinazione) async {
    final esportazione = ref.read(esportazionePassoProvider.notifier);
    if (_preparando || ref.read(esportazionePassoProvider).inCorso) return;
    esportazione.dimentica();
    setState(() => _preparando = true);
    try {
      final documento = ref.read(editorProvider).cronologia.current;
      var opz = _opz;
      final collage = _modo == ModoEsportazione.collage;
      if (collage) {
        final r = await chiediRimedioCollage(
          context,
          documento.canvas,
          opz.scala,
        );
        if (!mounted) return;
        switch (r) {
          case RimedioCollage.prosegui:
            break;
          case RimedioCollage.unoPerUno:
            opz = opz.copia(scala: 1);
            setState(() => _opz = opz);
            unawaited(ref.read(preferenzeProvider).salvaEsportazione(opz));
          case RimedioCollage.pagine:
            // Passa alle pagine separate: si conferma toccando di nuovo
            setState(() => _modo = ModoEsportazione.pagine);
            return;
          case RimedioCollage.annulla:
            return;
        }
      }
      final pagine = _pagine(documento);
      if (!await avvisiPrimaDiEsportare(context, ref, documento, pagine) ||
          !mounted) {
        return;
      }
      // Come `_begin_export`: la riproduzione sulla tela si ferma (il lettore dei video serve all'esportazione)
      ref.read(editorProvider.notifier).fermaTuttiVideo();
      final testi = testiDisegno(context);
      final cartella = await ref.read(cartellaTemporaneaProvider)();
      if (!mounted) return;
      final lavoro = creaLavoro(
        ref,
        documento: documento,
        pagine: pagine,
        collage: collage,
        opzioni: opz,
        nome: documento.canvas.exportName,
        destinazione: destinazione,
        testi: testi,
        cartellaTemporanea: cartella,
      );
      unawaited(esportazione.avvia(lavoro));
    } finally {
      if (mounted) setState(() => _preparando = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = Testi.of(context);
    final stato = ref.watch(esportazionePassoProvider);
    final documento = ref.watch(
      editorProvider.select((s) => s.cronologia.current),
    );
    ref.watch(editorProvider.select((s) => s.pagina));
    final c = documento.canvas;
    final collage = _modo == ModoEsportazione.collage;
    final pagine = _pagine(documento);
    final conVideo =
        !collage &&
        pagine.any((k) => videoDellaPagina(documento, k).isNotEmpty);
    final m = MisureUscita(c, _opz.scala);
    final jpg = _opz.formato.isJpg;
    final mp4 = RegoleVideo.misuraUscita(
      c.frameW.toDouble(),
      c.frameH.toDouble(),
    );
    final peso = [
      jpg ? 'JPG ${_opz.qualita}' : 'PNG',
      '${_opz.scala}×',
      if (collage)
        '${m.collageW}×${m.collageH} px'
      else
        '${m.paginaW}×${m.paginaH} px',
      if (conVideo) 'MP4 ${mp4.w}×${mp4.h}',
    ].join(' · ');
    final esito = stato.esito;
    final riga = esito == null ? null : testoEsito(t, esito);
    final n = collage ? 1 : pagine.length;
    final inCorso = stato.inCorso;
    final pronto = !inCorso && !_preparando;

    Widget destinazione(
      String chiave,
      IconData icona,
      String etichetta,
      Destinazione d,
    ) => SizedBox(
      width: _altezzaAzioni,
      height: _altezzaAzioni,
      child: OutlinedButton(
        key: ValueKey(chiave),
        style: OutlinedButton.styleFrom(
          padding: EdgeInsets.zero,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(MisureScrl.angoloTessera),
          ),
        ),
        onPressed: pronto ? () => unawaited(_esporta(d)) : null,
        child: Icon(icona, semanticLabel: etichetta),
      ),
    );

    final Widget azioni;
    final lavoro = stato.lavoro;
    if (lavoro != null) {
      azioni = Row(
        children: [
          Expanded(
            child: _Avanzamento(lavoro: lavoro, annullando: stato.annullando),
          ),
          const SizedBox(width: MisureScrl.spazioPiccolo),
          SizedBox(
            height: _altezzaAzioni,
            child: OutlinedButton(
              key: const ValueKey('passo-esporta-annulla'),
              onPressed: stato.annullando
                  ? null
                  : ref.read(esportazionePassoProvider.notifier).annulla,
              child: Text(t.annulla),
            ),
          ),
        ],
      );
    } else {
      azioni = Row(
        children: [
          Expanded(
            child: SizedBox(
              height: _altezzaAzioni,
              child: FilledButton.icon(
                key: const ValueKey('passo-esporta-galleria'),
                style: FilledButton.styleFrom(
                  padding: const EdgeInsets.symmetric(horizontal: 12),
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(
                      MisureScrl.angoloTessera,
                    ),
                  ),
                ),
                onPressed: pronto
                    ? () => unawaited(_esporta(Destinazione.galleria))
                    : null,
                icon: const Icon(Icons.photo_library_outlined),
                label: FittedBox(
                  fit: BoxFit.scaleDown,
                  child: Text(
                    conVideo ? t.espSalvaPagine(n) : t.espSalvaImmagini(n),
                    maxLines: 1,
                    style: const TextStyle(
                      fontSize: TestoScrl.grande,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
              ),
            ),
          ),
          const SizedBox(width: MisureScrl.spazioPiccolo),
          destinazione(
            'passo-esporta-condividi',
            Icons.ios_share_rounded,
            t.espCondividi,
            Destinazione.condividi,
          ),
          const SizedBox(width: MisureScrl.spazioPiccolo),
          destinazione(
            'passo-esporta-file',
            Icons.folder_open_rounded,
            t.espSalvaInFile,
            Destinazione.file,
          ),
        ],
      );
    }

    final corpo = Padding(
      padding: const EdgeInsets.symmetric(horizontal: MisureScrl.spazio),
      child: Column(
        children: [
          SizedBox(
            height: MisureScrl.tocco,
            child: ControlloSegmentato<ModoEsportazione>(
              voci: [
                VoceSegmento(
                  valore: ModoEsportazione.pagine,
                  etichetta: t.ambitoTutte,
                  chiave: const ValueKey('passo-esporta-modo-pagine'),
                ),
                VoceSegmento(
                  valore: ModoEsportazione.questa,
                  etichetta: t.espQuestaPagina,
                  chiave: const ValueKey('passo-esporta-modo-questa'),
                ),
                VoceSegmento(
                  valore: ModoEsportazione.collage,
                  etichetta: t.espCollage,
                  chiave: const ValueKey('passo-esporta-modo-collage'),
                ),
              ],
              scelto: _modo,
              onScelto: inCorso ? (_) {} : _scegliModo,
            ),
          ),
          const SizedBox(height: 4),
          SizedBox(
            height: MisureScrl.tocco,
            child: Row(
              children: [
                Expanded(
                  child: Semantics(
                    liveRegion: riga != null,
                    child: Text(
                      riga == null
                          ? peso
                          : [
                              riga.titolo,
                              if (riga.testo.isNotEmpty)
                                riga.testo.split('\n').first,
                            ].join(' · '),
                      key: const ValueKey('passo-esporta-peso'),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                        fontSize: TestoScrl.piccolo,
                        fontWeight: riga == null ? null : TestoScrl.marcato,
                        color: riga == null
                            ? ColoriScrl.testoSecondario
                            : (riga.riuscita
                                  ? ColoriScrl.accentoTesto
                                  : ColoriScrl.testo),
                      ),
                    ),
                  ),
                ),
                TextButton.icon(
                  key: const ValueKey('esporta-opzioni'),
                  onPressed: pronto ? () => unawaited(_opzioni()) : null,
                  icon: const Icon(Icons.tune_rounded, size: 18),
                  label: Text(t.espOpzioni),
                ),
              ],
            ),
          ),
          const SizedBox(height: 4),
          SizedBox(height: _altezzaAzioni, child: azioni),
        ],
      ),
    );
    if (!inCorso) return corpo;
    // Durante il lavoro il gesto «indietro» annulla, non esce dall'editor a metà
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (esce, _) {
        if (!esce) ref.read(esportazionePassoProvider.notifier).annulla();
      },
      child: corpo,
    );
  }

  static const double _altezzaAzioni = 56;
}

/// Il pulsante grande mentre si esporta: la fase in corso e, lungo il fondo, la barra dell'avanzamento.
class _Avanzamento extends StatelessWidget {
  const _Avanzamento({required this.lavoro, required this.annullando});

  final LavoroEsportazione lavoro;
  final bool annullando;

  @override
  Widget build(BuildContext context) {
    final t = Testi.of(context);
    return ValueListenableBuilder<Avanzamento>(
      valueListenable: lavoro.avanzamento,
      builder: (context, a, _) {
        final testo = annullando
            ? t.espAnnullando
            : testoFase(
                t,
                a,
                lavoro.richiesta.destinazione,
                lavoro.richiesta.collage,
              );
        return Semantics(
          liveRegion: true,
          label: testo,
          excludeSemantics: true,
          child: Container(
            key: const ValueKey('passo-esporta-avanzamento'),
            decoration: BoxDecoration(
              color: ColoriScrl.rilievo,
              borderRadius: BorderRadius.circular(MisureScrl.angoloTessera),
              border: Border.all(color: ColoriScrl.accento),
            ),
            clipBehavior: Clip.antiAlias,
            child: Column(
              children: [
                Expanded(
                  child: Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 12),
                    child: Center(
                      child: FittedBox(
                        fit: BoxFit.scaleDown,
                        child: Text(
                          testo,
                          maxLines: 1,
                          style: const TextStyle(
                            fontWeight: TestoScrl.marcato,
                            color: ColoriScrl.testo,
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
                LinearProgressIndicator(
                  value: a.frazione,
                  color: ColoriScrl.accento,
                  backgroundColor: ColoriScrl.pannello,
                  minHeight: 4,
                ),
              ],
            ),
          ),
        );
      },
    );
  }
}
