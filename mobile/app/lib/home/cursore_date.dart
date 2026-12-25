/// Cursore laterale della griglia delle foto: si trascina per correre da un capo all'altro della galleria, e accanto
/// compare il mese delle foto a cui si è arrivati (anche scorrendo la griglia con il dito).
library;

import 'dart:async';

import 'package:flutter/gestures.dart';
import 'package:material_ui/material_ui.dart';

import '../l10n/app_localizations.dart';
import '../theme/tokens.dart';

class CursoreDate extends StatefulWidget {
  const CursoreDate({
    super.key,
    required this.scorri,
    required this.massimo,
    required this.dataA,
  });

  final ScrollController scorri;

  /// Scorrimento massimo della griglia, in dp.
  final double massimo;

  /// Data della foto a una certa [frazione] (0–1) dell'elenco; null se non è ancora stata letta.
  final DateTime? Function(double frazione) dataA;

  /// Striscia a destra della griglia riservata al cursore: così non copre i numeri delle foto scelte.
  static const double larghezza = 24;

  @override
  State<CursoreDate> createState() => _CursoreDateState();
}

class _CursoreDateState extends State<CursoreDate> {
  static const double _altezza = 56;
  static const double _altezzaEtichetta = 36;

  bool _trascino = false;
  bool _etichetta = false;
  double _presa = _altezza / 2; // Punto del cursore sotto il dito
  double? _ultimo;
  DateTime? _data;
  Timer? _spegni;

  @override
  void initState() {
    super.initState();
    widget.scorri.addListener(_scorso);
  }

  @override
  void didUpdateWidget(CursoreDate vecchio) {
    super.didUpdateWidget(vecchio);
    if (vecchio.scorri != widget.scorri) {
      vecchio.scorri.removeListener(_scorso);
      widget.scorri.addListener(_scorso);
    }
  }

  @override
  void dispose() {
    _spegni?.cancel();
    widget.scorri.removeListener(_scorso);
    super.dispose();
  }

  double get _frazione {
    if (!widget.scorri.hasClients || widget.massimo <= 0) return 0;
    return (widget.scorri.offset / widget.massimo).clamp(0.0, 1.0);
  }

  void _scorso() {
    if (!mounted) return;
    // Il primo avviso può arrivare solo perché la griglia si è sistemata: l'etichetta esce quando ci si muove
    final o = widget.scorri.offset;
    final mosso = _ultimo != null && (o - _ultimo!).abs() > 0.5;
    _ultimo = o;
    setState(() {
      if (mosso) _etichetta = true;
    });
    if (mosso) _fraPocoSpegni();
  }

  void _fraPocoSpegni() {
    _spegni?.cancel();
    if (_trascino) return;
    _spegni = Timer(const Duration(milliseconds: 900), () {
      if (mounted) setState(() => _etichetta = false);
    });
  }

  void _vai(double y, double corsa) {
    if (!widget.scorri.hasClients || corsa <= 0) return;
    final f = ((y - _presa) / corsa).clamp(0.0, 1.0);
    widget.scorri.jumpTo(f * widget.massimo);
  }

  void _inizia(double y, double corsa) {
    final cima = _frazione * corsa;
    // Preso il cursore resta sotto il dito dov'è; toccando la striscia altrove ci arriva
    _presa = y >= cima && y <= cima + _altezza ? y - cima : _altezza / 2;
    setState(() {
      _trascino = true;
      _etichetta = true;
    });
    _vai(y, corsa);
  }

  void _finisci() {
    if (!_trascino) return;
    setState(() => _trascino = false);
    _fraPocoSpegni();
  }

  /// Una schermata più su o più giù, per i lettori di schermo.
  void _schermata(int verso) {
    if (!widget.scorri.hasClients) return;
    final p = widget.scorri.position;
    widget.scorri.jumpTo(
      (p.pixels + verso * p.viewportDimension).clamp(0.0, widget.massimo),
    );
  }

  @override
  Widget build(BuildContext context) {
    final t = Testi.of(context);
    final frazione = _frazione;
    // Correndo in fretta la data del punto d'arrivo può non esserci ancora: resta l'ultima, si aggiorna da sola
    _data = widget.dataA(frazione) ?? _data;
    final testi = MaterialLocalizations.of(context);
    String? meseDi(DateTime? d) => d == null ? null : testi.formatMonthYear(d);
    final mese = meseDi(_data);
    return LayoutBuilder(
      builder: (context, misure) {
        final corsa = misure.maxHeight - _altezza;
        final cima = frazione * corsa;
        // Mese a una schermata di distanza: lo leggono i lettori di schermo
        String meseVicino(int verso) {
          final f = frazione + verso * misure.maxHeight / widget.massimo;
          return meseDi(widget.dataA(f.clamp(0.0, 1.0))) ?? mese ?? '';
        }

        Widget presa({required Widget child}) => GestureDetector(
          behavior: HitTestBehavior.opaque,
          dragStartBehavior: DragStartBehavior.down,
          onVerticalDragStart: (d) => _inizia(_y(context, d), corsa),
          onVerticalDragUpdate: (d) => _vai(_y(context, d), corsa),
          onVerticalDragEnd: (_) => _finisci(),
          onVerticalDragCancel: _finisci,
          excludeFromSemantics: true,
          child: child,
        );
        return Stack(
          children: [
            // Striscia: si può toccare anche lontano dal cursore
            Positioned(
              top: 0,
              bottom: 0,
              right: 0,
              width: CursoreDate.larghezza,
              child: presa(
                child: Center(
                  child: Container(
                    width: 2,
                    margin: const EdgeInsets.symmetric(vertical: 4),
                    color: ColoriScrl.bordo,
                  ),
                ),
              ),
            ),
            // Cursore: l'area toccabile è più larga del disegno
            Positioned(
              top: cima,
              right: 0,
              width: MisureScrl.tocco,
              height: _altezza,
              child: Semantics(
                slider: true,
                label: t.scorriPerData,
                value: mese ?? '',
                increasedValue: mese == null ? '' : meseVicino(1),
                decreasedValue: mese == null ? '' : meseVicino(-1),
                onIncrease: () => _schermata(1),
                onDecrease: () => _schermata(-1),
                child: presa(
                  child: Align(
                    alignment: Alignment.centerRight,
                    child: Container(
                      key: const ValueKey('cursore-date'),
                      width: CursoreDate.larghezza,
                      height: _altezza,
                      decoration: BoxDecoration(
                        color: _trascino
                            ? ColoriScrl.accentoPieno
                            : ColoriScrl.premuto,
                        borderRadius: BorderRadius.circular(
                          CursoreDate.larghezza / 2,
                        ),
                        border: Border.all(
                          color: _trascino
                              ? ColoriScrl.accento
                              : ColoriScrl.bordo,
                        ),
                      ),
                      child: Icon(
                        Icons.unfold_more_rounded,
                        size: 18,
                        color: _trascino
                            ? ColoriScrl.suAccento
                            : ColoriScrl.testo,
                      ),
                    ),
                  ),
                ),
              ),
            ),
            if (mese != null)
              Positioned(
                top: (cima + (_altezza - _altezzaEtichetta) / 2).clamp(
                  0.0,
                  double.infinity,
                ),
                right: CursoreDate.larghezza + MisureScrl.spazio,
                child: IgnorePointer(
                  child: ExcludeSemantics(
                    child: AnimatedOpacity(
                      opacity: _etichetta ? 1 : 0,
                      duration: MotoScrl.durata(context, MotoScrl.breve),
                      child: Container(
                        key: const ValueKey('etichetta-date'),
                        constraints: const BoxConstraints(
                          minHeight: _altezzaEtichetta,
                        ),
                        alignment: Alignment.center,
                        padding: const EdgeInsets.symmetric(
                          horizontal: MisureScrl.spazio,
                        ),
                        decoration: BoxDecoration(
                          color: ColoriScrl.pannello,
                          borderRadius: BorderRadius.circular(
                            _altezzaEtichetta / 2,
                          ),
                          border: Border.all(color: ColoriScrl.bordo),
                        ),
                        child: Text(
                          mese,
                          style: const TextStyle(
                            fontSize: TestoScrl.normale,
                            fontWeight: TestoScrl.marcato,
                            color: ColoriScrl.testo,
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
              ),
          ],
        );
      },
    );
  }

  /// Altezza del dito dentro la striscia: il cursore si sposta mentre lo si trascina, quindi non si può usare la
  /// posizione locale del suo riconoscitore.
  double _y(BuildContext context, PositionedGestureDetails d) =>
      (context.findRenderObject()! as RenderBox)
          .globalToLocal(d.globalPosition)
          .dy;
}
