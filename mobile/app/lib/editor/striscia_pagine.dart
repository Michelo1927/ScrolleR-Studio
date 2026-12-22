/// Striscia delle pagine sotto la tela (ridisegno): le miniature vere delle pagine (tocco = vai alla pagina), il «+»
/// che aggiunge una pagina dopo quella in vista e, fissa a destra, la Panoramica. Lucchetto sulle pagine bloccate,
/// anello sulle pagine unite «a cavallo». Le miniature si disegnano con lo stesso modulo della tela, a bassa
/// risoluzione; la pagina in vista la prepara la tela, le altre la striscia (a ogni passo di cronologia).
library;

import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';
import 'package:scrl_engine/scrl_engine.dart' hide Rect;

import '../l10n/app_localizations.dart';
import '../render/risorse_pagina.dart';
import '../theme/tokens.dart';
import 'pagina_panoramica.dart';
import 'stato.dart';
import 'vista_pagina.dart';
import 'widget_comuni.dart';

class StrisciaPagine extends ConsumerStatefulWidget {
  const StrisciaPagine({super.key});

  @override
  ConsumerState<StrisciaPagine> createState() => _StrisciaPagineState();
}

class _StrisciaPagineState extends ConsumerState<StrisciaPagine> {
  final _scorrimento = ScrollController();

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _prepara());
  }

  @override
  void dispose() {
    _scorrimento.dispose();
    super.dispose();
  }

  /// Prepara le foto di tutte le pagine, in piccolo. Quelle grandi della pagina in vista le tiene la tela, che può
  /// mostrare una modifica non ancora confermata: da qui non si toccano.
  void _prepara() {
    if (!mounted) return;
    final stato = ref.read(editorProvider);
    final s = stato.cronologia.current;
    final risorse = ref.read(sessioneProvider).risorse;
    for (var i = 0; i < s.canvas.numFrames; i++) {
      unawaited(
        risorse.prepara(
          s,
          i,
          pixelPerUnita: 0.2,
          miniatura: true,
          aggiornaGrandi: i != stato.pagina,
        ),
      );
    }
  }

  /// Porta la miniatura della pagina [k] dentro la striscia.
  void _mostra(int k, double passo) {
    if (!_scorrimento.hasClients) return;
    final pos = _scorrimento.position;
    final inizio = k * passo;
    final fine = inizio + passo;
    if (inizio < pos.pixels) {
      unawaited(
        _scorrimento.animateTo(
          inizio,
          duration: MotoScrl.durata(context, MotoScrl.breve),
          curve: MotoScrl.curva,
        ),
      );
    } else if (fine > pos.pixels + pos.viewportDimension) {
      unawaited(
        _scorrimento.animateTo(
          (fine - pos.viewportDimension).clamp(0, pos.maxScrollExtent),
          duration: MotoScrl.durata(context, MotoScrl.breve),
          curve: MotoScrl.curva,
        ),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = Testi.of(context);
    final s = ref.watch(editorProvider.select((x) => x.cronologia.current));
    final k = ref.watch(editorProvider.select((x) => x.pagina));
    final ctrl = ref.read(editorProvider.notifier);
    final risorse = ref.watch(sessioneProvider).risorse;
    ref.listen(editorProvider.select((x) => x.cronologia.current), (_, _) {
      _prepara();
    });
    final c = s.canvas;
    const altezza = MisureScrl.miniaturaPagina;
    final larghezza = (altezza * c.frameW / c.frameH).clamp(24.0, 72.0);
    final passo = larghezza + MisureScrl.spazioPiccolo;
    ref.listen(editorProvider.select((x) => x.pagina), (_, p) {
      WidgetsBinding.instance.addPostFrameCallback((_) => _mostra(p, passo));
    });
    return SizedBox(
      height: MisureScrl.strisciaPagine,
      child: Row(
        children: [
          Expanded(
            child: ListView.builder(
              controller: _scorrimento,
              scrollDirection: Axis.horizontal,
              padding: const EdgeInsets.only(left: MisureScrl.spazio),
              itemCount: c.numFrames + 1,
              itemBuilder: (context, i) {
                if (i == c.numFrames) {
                  return _Aggiungi(
                    etichetta: t.paginaNuova,
                    larghezza: larghezza,
                    onTap: ctrl.aggiungiPagina,
                  );
                }
                return Padding(
                  padding: const EdgeInsets.only(
                    right: MisureScrl.spazioPiccolo,
                  ),
                  child: _Miniatura(
                    key: ValueKey('striscia-pagina-$i'),
                    snapshot: s,
                    pagina: i,
                    risorse: risorse,
                    larghezza: larghezza,
                    corrente: i == k,
                    bloccata: c.pageLocked(i),
                    unita: i < c.numFrames - 1 && c.joined(i),
                    etichetta: t.vaiAllaPagina(i + 1),
                    onTap: () => ctrl.vaiAPagina(i),
                  ),
                );
              },
            ),
          ),
          PulsanteIcona(
            key: const ValueKey('striscia-panoramica'),
            icona: Icons.grid_view_rounded,
            etichetta: t.panoramica,
            onTap: () => unawaited(apriPanoramica(context)),
          ),
          const SizedBox(width: 4),
        ],
      ),
    );
  }
}

class _Miniatura extends StatelessWidget {
  const _Miniatura({
    super.key,
    required this.snapshot,
    required this.pagina,
    required this.risorse,
    required this.larghezza,
    required this.corrente,
    required this.bloccata,
    required this.unita,
    required this.etichetta,
    required this.onTap,
  });

  final Snapshot snapshot;
  final int pagina;
  final RisorsePagina risorse;
  final double larghezza;
  final bool corrente;
  final bool bloccata;

  /// Unita «a cavallo» alla pagina successiva.
  final bool unita;
  final String etichetta;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    const altezza = MisureScrl.miniaturaPagina;
    return Semantics(
      button: true,
      selected: corrente,
      label: etichetta,
      excludeSemantics: true,
      onTap: onTap,
      child: GestureDetector(
        behavior: HitTestBehavior.opaque,
        onTap: onTap,
        child: Center(
          child: Stack(
            clipBehavior: Clip.none,
            children: [
              Container(
                width: larghezza,
                height: altezza,
                foregroundDecoration: BoxDecoration(
                  border: Border.all(
                    color: corrente ? ColoriScrl.accento : ColoriScrl.bordo,
                    width: corrente ? 2 : 1,
                  ),
                  borderRadius: BorderRadius.circular(3),
                ),
                child: ClipRRect(
                  borderRadius: BorderRadius.circular(3),
                  child: AnimatedBuilder(
                    animation: risorse,
                    builder: (context, _) => RepaintBoundary(
                      child: CustomPaint(
                        size: Size(larghezza, altezza),
                        painter: PitturaMiniatura(
                          snapshot,
                          pagina,
                          risorse,
                          testiDisegno(context),
                          risorse.versione,
                        ),
                      ),
                    ),
                  ),
                ),
              ),
              if (bloccata)
                const Positioned(
                  top: 2,
                  right: 2,
                  child: Icon(
                    Icons.lock_rounded,
                    size: 12,
                    color: ColoriScrl.accento,
                  ),
                ),
              if (unita)
                const Positioned(
                  right: -11,
                  top: 0,
                  bottom: 0,
                  child: Icon(
                    Icons.link_rounded,
                    size: 14,
                    color: ColoriScrl.testoSecondario,
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

/// «+» in fondo alla striscia: una pagina vuota dopo quella in vista.
class _Aggiungi extends StatelessWidget {
  const _Aggiungi({
    required this.etichetta,
    required this.larghezza,
    required this.onTap,
  });

  final String etichetta;
  final double larghezza;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    label: etichetta,
    excludeSemantics: true,
    child: InkWell(
      key: const ValueKey('striscia-aggiungi'),
      onTap: onTap,
      borderRadius: BorderRadius.circular(6),
      child: SizedBox(
        width: larghezza < MisureScrl.tocco ? MisureScrl.tocco : larghezza,
        child: Center(
          child: Container(
            width: larghezza,
            height: MisureScrl.miniaturaPagina,
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(3),
              border: Border.all(color: ColoriScrl.bordo),
            ),
            // Non `add_rounded`: quello è il «+» dei contatori nei pannelli
            child: const Icon(
              Icons.add,
              size: 18,
              color: ColoriScrl.testoSecondario,
            ),
          ),
        ),
      ),
    ),
  );
}
