/// Passo «01 Foto» (ridisegno, piano R3): la libreria del progetto direttamente nel pannello del passo. Una fila di
/// miniature (segno sulle foto già sulla tela), scelta multipla **in ordine** (il numero dice l'ordine con cui entrano
/// nella pagina) e le azioni: senza scelta «Aggiungi dal telefono», «Metti tutto», «Ridistribuisci», «Svuota tela»;
/// con una scelta «Aggiungi alla tela», «Fuori dalla disposizione», «Solo la selezione», «Rimuovi dalla libreria».
/// Il riordino si fa con la pressione lunga e il trascinamento. Ogni azione agisce subito e vale un passo di cronologia.
library;

import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';
import 'package:scrl_engine/scrl_engine.dart' hide Rect;

import '../l10n/app_localizations.dart';
import '../media/cache_media.dart';
import '../theme/tokens.dart';
import 'pannello_aggiungi.dart';
import 'sessione.dart';
import 'stato.dart';
import 'testi_avvisi.dart';
import 'widget_comuni.dart';

class PassoFoto extends ConsumerStatefulWidget {
  const PassoFoto({super.key});

  @override
  ConsumerState<PassoFoto> createState() => _PassoFotoState();
}

class _PassoFotoState extends ConsumerState<PassoFoto> {
  /// Chiavi delle voci scelte, nell'ordine in cui sono state toccate.
  final List<String> _scelte = [];

  SessioneEditor get _s => ref.read(sessioneProvider);
  ControlloEditor get _ctrl => ref.read(editorProvider.notifier);

  /// Le voci scelte nell'ordine della scelta (quelle non più in libreria si saltano).
  List<LibraryEntry> _vociScelte(List<LibraryEntry> l) {
    final perChiave = {for (final e in l) _s.chiaveVoce(e): e};
    return [
      for (final k in _scelte)
        if (perChiave[k] != null) perChiave[k]!,
    ];
  }

  Future<void> _aggiungiDalTelefono() async {
    final nuove = await aggiungiFotoDalTelefono(context, ref, sullaTela: false);
    if (!mounted || nuove.isEmpty) return;
    // Le foto appena aggiunte restano scelte: «Aggiungi alla tela» è a un tocco
    setState(() {
      for (final k in nuove) {
        if (!_scelte.contains(k)) _scelte.add(k);
      }
    });
  }

  void _dopo(VoidCallback azione) {
    azione();
    setState(_scelte.clear);
  }

  static bool _eVideo(LibraryEntry v) => Scene.isVideoPath(v.path);

  @override
  Widget build(BuildContext context) {
    final t = Testi.of(context);
    final stato = ref.watch(editorProvider);
    final libreria = stato.libreria;
    final snap = stato.snapshot;
    final sulla = {for (final p in snap.items) chiaveMedia(p)};
    final scelte = _vociScelte(libreria);
    final haScelte = scelte.isNotEmpty;
    final video = libreria.where(_eVideo).length;
    final videoScelti = scelte.where(_eVideo).length;
    final reel = snap.canvas.projectType == 'reel';
    final ridistribuisci =
        !reel &&
        snap.canvas.numFrames > 1 &&
        Scene(snap, _s.ctx).canvasMode == null;
    return Column(
      children: [
        SizedBox(
          height: MisureScrl.tocco,
          child: Row(
            children: [
              const SizedBox(width: MisureScrl.spazio),
              Expanded(
                child: EtichettaSezione(
                  haScelte
                      ? testoScelte(t, scelte.length - videoScelti, videoScelti)
                      : t.libreriaTitolo(
                          conteggioMedia(t, libreria.length - video, video),
                        ),
                  colore: haScelte ? ColoriScrl.accentoTesto : null,
                ),
              ),
              if (haScelte)
                PulsanteIcona(
                  key: const ValueKey('libreria-annulla-scelta'),
                  icona: Icons.close_rounded,
                  etichetta: t.deseleziona,
                  onTap: () => setState(_scelte.clear),
                ),
            ],
          ),
        ),
        SizedBox(
          height: _MiniaturaVoce.lato,
          child: libreria.isEmpty
              ? Center(
                  child: Text(
                    t.libreriaVuota,
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                )
              : ReorderableListView.builder(
                  key: const ValueKey('libreria-fila'),
                  scrollDirection: Axis.horizontal,
                  buildDefaultDragHandles: false,
                  padding: const EdgeInsets.symmetric(
                    horizontal: MisureScrl.spazio,
                  ),
                  itemCount: libreria.length,
                  onReorderItem: _ctrl.riordinaLibreria,
                  itemBuilder: (context, i) {
                    final v = libreria[i];
                    final k = _s.chiaveVoce(v);
                    final ordine = _scelte.indexOf(k) + 1;
                    return ReorderableDelayedDragStartListener(
                      key: ValueKey(k),
                      index: i,
                      child: Padding(
                        padding: const EdgeInsets.only(right: 6),
                        child: _MiniaturaVoce(
                          sessione: _s,
                          voce: v,
                          ordine: ordine,
                          sullaTela: sulla.contains(k),
                          etichetta: _eVideo(v)
                              ? t.videoNumero(i + 1)
                              : t.fotoNumero(i + 1),
                          valore: ordine > 0 ? t.ordineScelta(ordine) : null,
                          onTap: () => setState(() {
                            if (!_scelte.remove(k)) _scelte.add(k);
                          }),
                        ),
                      ),
                    );
                  },
                ),
        ),
        const SizedBox(height: MisureScrl.spazioPiccolo),
        SizedBox(
          height: MisureScrl.tocco,
          child: ListView(
            key: const ValueKey('libreria-azioni'),
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(
              horizontal: MisureScrl.spazio,
              vertical: 4,
            ),
            children: [
              if (haScelte) ...[
                _azione(
                  'lib-aggiungi',
                  t.aggiungiAllaTela,
                  () => _dopo(
                    () => _ctrl.aggiungiATela(scelte, seleziona: false),
                  ),
                  evidente: true,
                ),
                _azione(
                  'lib-libere',
                  t.comeFotoLibera,
                  () => _dopo(
                    () => _ctrl.aggiungiATela(
                      scelte,
                      libere: true,
                      seleziona: false,
                    ),
                  ),
                ),
                _azione(
                  'lib-solo-queste',
                  t.soloQueste,
                  () => _dopo(() => _ctrl.mettiSullaTela(scelte)),
                ),
                _azione(
                  'lib-rimuovi',
                  t.rimuoviDallaLibreria,
                  () => _dopo(() => _ctrl.rimuoviDallaLibreria(scelte)),
                ),
              ] else ...[
                _azione(
                  'aggiungi-foto',
                  t.aggiungiDalTelefono,
                  () => unawaited(_aggiungiDalTelefono()),
                  evidente: true,
                ),
                if (libreria.isNotEmpty) ...[
                  _azione(
                    'lib-metti-tutte',
                    t.mettiTutte,
                    () => _ctrl.mettiSullaTela(libreria),
                  ),
                  if (ridistribuisci)
                    _azione(
                      'lib-ridistribuisci',
                      t.ridistribuisci,
                      () => _ctrl.applica(
                        redistributePhotos(
                          ref.read(editorProvider).snapshot,
                          _s.ctx,
                        ),
                      ),
                    ),
                  _azione('lib-svuota', t.svuotaTela, _ctrl.svuotaLaTela),
                ],
              ],
            ],
          ),
        ),
      ],
    );
  }

  Widget _azione(
    String chiave,
    String testo,
    VoidCallback onTap, {
    bool evidente = false,
  }) => Padding(
    padding: const EdgeInsets.only(right: 8),
    child: ChipParametro(
      key: ValueKey(chiave),
      etichetta: testo,
      attivo: evidente,
      onTap: onTap,
    ),
  );
}

/// Miniatura di una voce: numero d'ordine sulle scelte e segno sulle foto già sulla tela.
class _MiniaturaVoce extends StatelessWidget {
  const _MiniaturaVoce({
    required this.sessione,
    required this.voce,
    required this.ordine,
    required this.sullaTela,
    required this.etichetta,
    required this.valore,
    required this.onTap,
  });

  final SessioneEditor sessione;
  final LibraryEntry voce;

  /// Posizione nella scelta (da 1), 0 se non è scelta.
  final int ordine;
  final bool sullaTela;
  final String etichetta;
  final String? valore;
  final VoidCallback onTap;

  static const double lato = 72;

  @override
  Widget build(BuildContext context) {
    final scelta = ordine > 0;
    return Semantics(
      button: true,
      selected: scelta,
      label: etichetta,
      value: valore,
      excludeSemantics: true,
      onTap: onTap,
      child: GestureDetector(
        onTap: onTap,
        child: SizedBox(
          width: lato,
          height: lato,
          child: ClipRRect(
            borderRadius: BorderRadius.circular(6),
            child: Stack(
              fit: StackFit.expand,
              children: [
                ImmagineVoce(sessione: sessione, voce: voce),
                if (scelta)
                  DecoratedBox(
                    decoration: BoxDecoration(
                      border: Border.all(color: ColoriScrl.accento, width: 3),
                      borderRadius: BorderRadius.circular(6),
                    ),
                  ),
                if (scelta)
                  Positioned(
                    top: 4,
                    right: 4,
                    child: Container(
                      width: 20,
                      height: 20,
                      alignment: Alignment.center,
                      decoration: const BoxDecoration(
                        color: ColoriScrl.accentoPieno,
                        shape: BoxShape.circle,
                      ),
                      child: Text(
                        '$ordine',
                        style: const TextStyle(
                          fontSize: TestoScrl.etichetta,
                          fontWeight: FontWeight.w700,
                          color: ColoriScrl.suAccento,
                        ),
                      ),
                    ),
                  ),
                if (sullaTela)
                  Positioned(
                    left: 4,
                    bottom: 4,
                    child: Container(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 4,
                        vertical: 2,
                      ),
                      decoration: BoxDecoration(
                        color: ColoriScrl.accentoPieno,
                        borderRadius: BorderRadius.circular(8),
                      ),
                      child: const Icon(
                        Icons.photo_rounded,
                        size: 12,
                        color: ColoriScrl.suAccento,
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// Miniatura di una voce della libreria (carica la sua miniatura dalla cache).
class ImmagineVoce extends StatefulWidget {
  const ImmagineVoce({super.key, required this.sessione, required this.voce});

  final SessioneEditor sessione;
  final LibraryEntry voce;

  @override
  State<ImmagineVoce> createState() => _ImmagineVoceState();
}

class _ImmagineVoceState extends State<ImmagineVoce> {
  late final Future<ImmagineMedia?> _immagine = widget.sessione.cache.carica(
    widget.sessione.sorgenteVoce(widget.voce),
    Dettaglio.miniatura,
  );

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<ImmagineMedia?>(
      future: _immagine,
      builder: (context, s) {
        final img = s.data?.immagine;
        if (img == null) {
          return const ColoredBox(
            color: ColoriScrl.rilievo,
            child: Icon(
              Icons.image_not_supported_outlined,
              color: ColoriScrl.testoSpento,
            ),
          );
        }
        return RawImage(image: img, fit: BoxFit.cover);
      },
    );
  }
}
