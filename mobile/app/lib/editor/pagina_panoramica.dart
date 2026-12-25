/// «Riordina pagine» (piano §4.6, `⊞`, prima «Panoramica»): tutte le pagine in griglia, disegnate dallo stesso modulo
/// della tela. Tocco = apre la pagina; tenere premuto e trascinare = la sposta, in ogni direzione, mentre le altre si
/// fanno da parte (un gruppo «a cavallo» si sposta insieme, come `_move_page`); «⋯» sotto ogni pagina (o tenere premuto
/// senza muovere il dito) = le azioni della pagina; la tessera «+» in fondo aggiunge una pagina vuota. Sostituisce
/// «Pagine a scacchiera» e «Riordina le pagine…» del desktop.
library;

import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/foundation.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';
import 'package:scrl_engine/scrl_engine.dart' hide Rect;

import '../export/foglio_esporta.dart';
import '../l10n/app_localizations.dart';
import '../render/risorse_pagina.dart';
import '../theme/tokens.dart';
import 'pannello_pagine.dart';
import 'sessione.dart';
import 'stato.dart';
import 'vista_pagina.dart';
import 'widget_comuni.dart';

/// Apre la Panoramica a schermo intero. Sta fuori dal `ProviderScope` dell'editor: gli si passa lo stesso contenitore.
Future<void> apriPanoramica(BuildContext context) {
  final contenitore = ProviderScope.containerOf(context);
  return Navigator.of(context).push<void>(
    MaterialPageRoute(
      fullscreenDialog: true,
      builder: (_) => UncontrolledProviderScope(
        container: contenitore,
        child: const PaginaPanoramica(),
      ),
    ),
  );
}

/// Colonne della griglia.
const int _colonne = 3;
const double _spazio = 12;

/// Riga sotto la miniatura: numero e «⋯».
const double _rigaSotto = MisureScrl.tocco;

/// Quanto si tiene premuto prima di prendere la pagina: meno del solito, il gesto principale qui è spostare.
const Duration _attesaPresa = Duration(milliseconds: 300);

/// Una pagina presa con il dito. [gruppi] è l'ordine provvisorio dei gruppi (pagine di prima, estremi compresi).
class _Presa {
  _Presa({
    required this.pagina,
    required this.gruppo,
    required this.gruppi,
    required this.dentro,
    required this.dito,
  }) : partenza = dito;

  final int pagina;
  final (int, int) gruppo;
  List<(int, int)> gruppi;

  /// Punto della tessera sotto il dito.
  final Offset dentro;

  /// Posizione del dito sullo schermo.
  Offset dito;
  final Offset partenza;
  bool mossa = false;

  List<int> get ordine => [
    for (final (a, b) in gruppi)
      for (var p = a; p <= b; p++) p,
  ];
}

/// Dove mettere [gruppo] tra gli altri [gruppi] perché la sua prima pagina cada più vicino possibile alla casella
/// [casella]. A parità resta dov'è, così la griglia non trema con il dito fermo.
@visibleForTesting
List<(int, int)> gruppiConSposta(
  List<(int, int)> gruppi,
  (int, int) gruppo,
  int casella,
) {
  final attuale = gruppi.indexOf(gruppo);
  final altri = [...gruppi]..removeAt(attuale);
  var inizio = 0;
  final distanze = <int>[];
  for (var i = 0; i <= altri.length; i++) {
    distanze.add((inizio - casella).abs());
    if (i < altri.length) inizio += altri[i].$2 - altri[i].$1 + 1;
  }
  final minima = distanze.reduce(math.min);
  final posto = distanze[attuale] == minima
      ? attuale
      : distanze.indexOf(minima);
  return altri..insert(posto, gruppo);
}

class PaginaPanoramica extends ConsumerStatefulWidget {
  const PaginaPanoramica({super.key});

  @override
  ConsumerState<PaginaPanoramica> createState() => _PaginaPanoramicaState();
}

class _PaginaPanoramicaState extends ConsumerState<PaginaPanoramica> {
  _Presa? _presa;
  final _griglia = GlobalKey();
  final _vista = GlobalKey();
  final _scorrimento = ScrollController();
  Timer? _scorri;

  SessioneEditor get _s => ref.read(sessioneProvider);
  ControlloEditor get _ctrl => ref.read(editorProvider.notifier);

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      _prepara();
      if (mounted) _mostra(ref.read(editorProvider).pagina, subito: true);
    });
  }

  @override
  void dispose() {
    _scorri?.cancel();
    _scorrimento.dispose();
    super.dispose();
  }

  /// Lato di una tessera. Un filo in meno, così quelle di una riga ci stanno sempre (errori di arrotondamento).
  double get _latoTessera {
    final larghezza = MediaQuery.sizeOf(context).width - 2 * MisureScrl.spazio;
    return (larghezza - (_colonne - 1) * _spazio) / _colonne - 0.5;
  }

  /// Prepara le foto di tutte le pagine, in piccolo quanto le tessere.
  void _prepara() {
    if (!mounted) return;
    final s = ref.read(editorProvider).snapshot;
    final scala =
        _latoTessera * MediaQuery.devicePixelRatioOf(context) / s.canvas.frameW;
    for (var i = 0; i < s.canvas.numFrames; i++) {
      unawaited(
        _s.risorse.prepara(s, i, pixelPerUnita: scala, miniatura: true),
      );
    }
  }

  double get _altezzaTessera {
    final c = ref.read(editorProvider).snapshot.canvas;
    return _latoTessera * c.frameH / c.frameW;
  }

  double get _passoX => _latoTessera + _spazio;
  double get _passoY => _altezzaTessera + _rigaSotto + 4;

  Offset _posto(int casella) =>
      Offset(casella % _colonne * _passoX, casella ~/ _colonne * _passoY);

  /// Scorre la griglia quanto basta per vedere la casella [casella].
  void _mostra(int casella, {bool subito = false}) {
    if (!_scorrimento.hasClients) return;
    final pos = _scorrimento.position;
    final su = _posto(casella).dy;
    final giu = su + _passoY + 2 * MisureScrl.spazio;
    final a = su < pos.pixels
        ? su
        : giu > pos.pixels + pos.viewportDimension
        ? giu - pos.viewportDimension
        : pos.pixels;
    final meta = a.clamp(0.0, pos.maxScrollExtent);
    if (meta == pos.pixels) return;
    final durata = MotoScrl.durata(context, MotoScrl.pannello);
    if (subito || durata == Duration.zero) {
      _scorrimento.jumpTo(meta);
    } else {
      unawaited(
        _scorrimento.animateTo(meta, duration: durata, curve: MotoScrl.curva),
      );
    }
  }

  // ---------- Spostare una pagina ----------
  void _prendi(int k, LongPressStartDetails d) {
    if (_presa != null) return; // Un dito solo alla volta
    final gruppi = ref.read(editorProvider).snapshot.canvas.seamGroups();
    unawaited(HapticFeedback.mediumImpact());
    setState(() {
      _presa = _Presa(
        pagina: k,
        gruppo: gruppi.firstWhere((g) => g.$1 <= k && k <= g.$2),
        gruppi: gruppi,
        dentro: d.localPosition,
        dito: d.globalPosition,
      );
    });
  }

  void _muovi(int k, LongPressMoveUpdateDetails d) {
    final p = _presa;
    if (p == null || p.pagina != k) return;
    p.dito = d.globalPosition;
    if ((p.dito - p.partenza).distance > 12) p.mossa = true;
    _aggiornaPosto();
    _scorriAlBordo();
  }

  /// Angolo in alto a sinistra della pagina presa, nelle coordinate della griglia.
  Offset _angolo(_Presa p) {
    final box = _griglia.currentContext?.findRenderObject() as RenderBox?;
    if (box == null || !box.hasSize) return _posto(p.pagina);
    return box.globalToLocal(p.dito) - p.dentro;
  }

  /// Le altre pagine si spostano per fare posto a quella sotto il dito.
  void _aggiornaPosto() {
    final p = _presa;
    if (p == null) return;
    if (p.mossa) {
      final a = _angolo(p);
      final n = ref.read(editorProvider).snapshot.canvas.numFrames;
      final x = (a.dx / _passoX).round().clamp(0, _colonne - 1);
      final y = math.max(0, (a.dy / _passoY).round());
      final casella = math.min(y * _colonne + x, n - 1);
      final nuovi = gruppiConSposta(
        p.gruppi,
        p.gruppo,
        casella - (p.pagina - p.gruppo.$1),
      );
      if (!listEquals(nuovi, p.gruppi)) {
        unawaited(HapticFeedback.selectionClick());
        p.gruppi = nuovi;
      }
    }
    setState(() {});
  }

  /// Con la pagina vicino al bordo in alto o in basso la griglia scorre da sola.
  void _scorriAlBordo() {
    if (_velocita() == 0) {
      _scorri?.cancel();
      _scorri = null;
      return;
    }
    _scorri ??= Timer.periodic(const Duration(milliseconds: 16), (_) {
      final v = _velocita();
      if (!mounted || v == 0) {
        _scorri?.cancel();
        _scorri = null;
        return;
      }
      final pos = _scorrimento.position;
      final a = (pos.pixels + v).clamp(0.0, pos.maxScrollExtent);
      if (a == pos.pixels) return;
      _scorrimento.jumpTo(a);
      _aggiornaPosto();
    });
  }

  double _velocita() {
    final p = _presa;
    final box = _vista.currentContext?.findRenderObject() as RenderBox?;
    if (p == null || !p.mossa || box == null || !_scorrimento.hasClients) {
      return 0;
    }
    const bordo = 72.0;
    final y = box.globalToLocal(p.dito).dy;
    if (y < bordo) return -10 * ((bordo - y) / bordo).clamp(0.2, 1.0);
    final sotto = y - (box.size.height - bordo);
    return sotto > 0 ? 10 * (sotto / bordo).clamp(0.2, 1.0) : 0;
  }

  void _posa() {
    _scorri?.cancel();
    _scorri = null;
    if (_presa != null) setState(() => _presa = null);
  }

  void _lascia(int k) {
    final p = _presa;
    if (p == null || p.pagina != k) return;
    _posa();
    if (!p.mossa) {
      unawaited(_azioni(k)); // Tenuta ferma: le azioni, come il «⋯»
      return;
    }
    final ordine = p.ordine;
    if (!listEquals(ordine, [for (var i = 0; i < ordine.length; i++) i])) {
      _ctrl.riordinaPagine(ordine);
    }
  }

  Future<void> _azioni(int k) async {
    final t = Testi.of(context);
    final ctrl = _ctrl;
    final contenitore = ProviderScope.containerOf(context);
    await showModalBottomSheet<void>(
      context: context,
      sheetAnimationStyle: MotoScrl.foglio(context),
      backgroundColor: ColoriScrl.pannello,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(
          top: Radius.circular(MisureScrl.angoloPannello),
        ),
      ),
      builder: (sheet) => UncontrolledProviderScope(
        container: contenitore,
        child: Consumer(
          builder: (context, ref, _) {
            final s = ref.watch(editorProvider.select((x) => x.snapshot));
            final azioni = azioniPagina(
              t,
              s,
              ctrl,
              k,
              onEsporta: () =>
                  unawaited(apriEsportazione(this.context, pagina: k)),
            );
            return SafeArea(
              child: Padding(
                padding: const EdgeInsets.all(MisureScrl.spazio),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      t.etichettaPagina(k + 1),
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    const SizedBox(height: MisureScrl.spazioPiccolo),
                    Wrap(
                      runSpacing: MisureScrl.spazioPiccolo,
                      children: [
                        for (final a in azioni)
                          SizedBox(
                            height: MisureScrl.barraInferiore,
                            child: TesseraVoce(
                              key: ValueKey('panoramica-azione-${a.chiave}'),
                              icona: a.icona,
                              etichetta: a.etichetta,
                              spenta: a.spenta,
                              colore: a.pericolo
                                  ? ColoriScrl.pericoloTesto
                                  : null,
                              onTap: () {
                                Navigator.of(sheet).pop();
                                a.onTap();
                              },
                            ),
                          ),
                      ],
                    ),
                  ],
                ),
              ),
            );
          },
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final t = Testi.of(context);
    final stato = ref.watch(editorProvider);
    final s = stato.snapshot;
    final c = s.canvas;
    ref.listen(editorProvider.select((x) => x.cronologia.current), (_, _) {
      _posa(); // Le pagine sono cambiate: quella presa potrebbe non esserci più
      _prepara();
    });
    final posto = c.numFrames < (c.projectType == 'reel' ? 1 : pagineMassime);
    final caselle = c.numFrames + (posto ? 1 : 0);
    return Scaffold(
      backgroundColor: ColoriScrl.fondo,
      appBar: AppBar(
        backgroundColor: ColoriScrl.barra,
        title: FittedBox(fit: BoxFit.scaleDown, child: Text(t.panoramica)),
        leading: PulsanteIcona(
          icona: Icons.close_rounded,
          etichetta: t.chiudi,
          onTap: () => Navigator.of(context).pop(),
        ),
        // Il messaggio con «Annulla» dura pochi secondi: qui resta sempre
        actions: [
          PulsanteIcona(
            key: const ValueKey('panoramica-annulla'),
            icona: Icons.undo_rounded,
            etichetta: t.annulla,
            onTap: stato.puoAnnullare ? _ctrl.annulla : null,
          ),
          PulsanteIcona(
            key: const ValueKey('panoramica-ripeti'),
            icona: Icons.redo_rounded,
            etichetta: t.ripeti,
            onTap: stato.puoRipetere ? _ctrl.ripeti : null,
          ),
          const SizedBox(width: MisureScrl.spazioPiccolo),
        ],
      ),
      body: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(
              MisureScrl.spazio,
              MisureScrl.spazioPiccolo,
              MisureScrl.spazio,
              0,
            ),
            child: Text(
              [
                c.numFrames > 1 ? t.panoramicaAiuto : t.panoramicaAiutoUna,
                if (c.seamGroups().any((g) => g.$1 != g.$2))
                  t.panoramicaAiutoUnite,
              ].join(' '),
              style: Theme.of(context).textTheme.bodyMedium
                  ?.copyWith(color: ColoriScrl.testoSecondario),
            ),
          ),
          Expanded(
            child: SingleChildScrollView(
              key: _vista,
              controller: _scorrimento,
              padding: EdgeInsets.fromLTRB(
                MisureScrl.spazio,
                MisureScrl.spazio,
                MisureScrl.spazio,
                MisureScrl.spazio + MediaQuery.paddingOf(context).bottom,
              ),
              child: SizedBox(
                key: _griglia,
                height: ((caselle - 1) ~/ _colonne + 1) * _passoY,
                child: Stack(
                  clipBehavior: Clip.none,
                  children: _tessere(context, s, stato.pagina, posto: posto),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }

  /// Le tessere al loro posto: prima quelle ferme, poi i posti liberi, le catenelle e, sopra a tutto, le pagine prese.
  List<Widget> _tessere(
    BuildContext context,
    Snapshot s,
    int corrente, {
    required bool posto,
  }) {
    final t = Testi.of(context);
    final c = s.canvas;
    final lato = _latoTessera;
    final altezza = _altezzaTessera;
    // Se le pagine sono appena cambiate la presa non vale più (si toglie subito dopo)
    final p = _presa?.ordine.length == c.numFrames ? _presa : null;
    final ordine = p?.ordine ?? [for (var i = 0; i < c.numFrames; i++) i];
    final casella = {for (var i = 0; i < ordine.length; i++) ordine[i]: i};
    bool presa(int k) => p != null && p.gruppo.$1 <= k && k <= p.gruppo.$2;
    final durata = p == null
        ? Duration.zero
        : MotoScrl.durata(context, MotoScrl.breve);

    Widget tessera(int k) {
      final alzata = presa(k);
      // Le altre pagine del gruppo stanno a ventaglio dietro a quella sotto il dito
      final dove = alzata
          ? _angolo(p!) +
                Offset(10.0 * (k - p.pagina), 10.0 * (k - p.pagina).abs())
          : _posto(casella[k]!);
      return AnimatedPositioned(
        key: ValueKey('casella-$k'),
        duration: alzata ? Duration.zero : durata,
        curve: MotoScrl.curva,
        left: dove.dx,
        top: dove.dy,
        width: lato,
        height: altezza + _rigaSotto,
        child: _Tessera(
          pagina: k,
          numero: casella[k]! + 1,
          altezza: altezza,
          risorse: _s.risorse,
          snapshot: s,
          corrente: k == corrente,
          alzata: alzata,
          onTap: () {
            // Un altro dito sta spostando una pagina
            if (_presa != null) return;
            _ctrl.vaiAPagina(k);
            Navigator.of(context).pop();
          },
          onAzioni: () => unawaited(_azioni(k)),
          onPrendi: (d) => _prendi(k, d),
          onMuovi: (d) => _muovi(k, d),
          onLascia: () => _lascia(k),
          onAnnulla: () {
            if (_presa?.pagina == k) _posa();
          },
        ),
      );
    }

    Widget catena(int k, {required bool aSinistra}) {
      final o = _posto(casella[k]!);
      final colonna = casella[k]! % _colonne;
      // A metà dello spazio tra le due pagine; quando la riga finisce, sul bordo di tutte e due
      final x = aSinistra
          ? o.dx
          : o.dx + lato + (colonna == _colonne - 1 ? 0 : _spazio / 2);
      return AnimatedPositioned(
        key: ValueKey('catena-${aSinistra ? 'sx' : 'dx'}-$k'),
        duration: durata,
        curve: MotoScrl.curva,
        left: x - _Segno.lato / 2,
        top: o.dy + (altezza - _Segno.lato) / 2,
        child: const IgnorePointer(child: _Segno(Icons.link_rounded)),
      );
    }

    return [
      for (var k = 0; k < c.numFrames; k++)
        if (!presa(k)) tessera(k),
      if (posto)
        Positioned(
          key: const ValueKey('casella-nuova'),
          left: _posto(c.numFrames).dx,
          top: _posto(c.numFrames).dy,
          width: lato,
          height: altezza,
          child: _Nuova(
            etichetta: t.paginaNuova,
            onTap: () {
              _ctrl.inserisciPagina(c.numFrames);
              WidgetsBinding.instance.addPostFrameCallback((_) {
                if (mounted) _mostra(ref.read(editorProvider).pagina);
              });
            },
          ),
        ),
      if (p != null)
        for (var k = p.gruppo.$1; k <= p.gruppo.$2; k++)
          Positioned(
            key: ValueKey('posto-$k'),
            left: _posto(casella[k]!).dx,
            top: _posto(casella[k]!).dy,
            width: lato,
            height: altezza,
            child: DecoratedBox(
              decoration: BoxDecoration(
                color: ColoriScrl.accento.withAlpha(40),
                border: Border.all(color: ColoriScrl.accento, width: 2),
              ),
            ),
          ),
      for (var k = 0; k < c.numFrames - 1; k++)
        if (c.joined(k) && !presa(k)) ...[
          catena(k, aSinistra: false),
          if (casella[k]! % _colonne == _colonne - 1)
            catena(k + 1, aSinistra: true),
        ],
      if (p != null) ...[
        for (var k = p.gruppo.$1; k <= p.gruppo.$2; k++)
          if (k != p.pagina) tessera(k),
        tessera(p.pagina),
      ],
    ];
  }
}

Widget _numero(int n, {required bool acceso}) => Text(
  '$n',
  style: TextStyle(
    fontSize: TestoScrl.normale,
    fontWeight: acceso ? TestoScrl.marcato : TestoScrl.regolare,
    color: acceso ? ColoriScrl.accentoTesto : ColoriScrl.testo,
  ),
);

/// Segno tondo sopra le miniature (pagina bloccata, pagine unite): si legge su qualunque foto.
class _Segno extends StatelessWidget {
  const _Segno(this.icona, {this.colore = ColoriScrl.testo});

  static const double lato = 24;

  final IconData icona;
  final Color colore;

  @override
  Widget build(BuildContext context) => Container(
    width: lato,
    height: lato,
    decoration: BoxDecoration(
      color: ColoriScrl.premuto,
      shape: BoxShape.circle,
      border: Border.all(color: ColoriScrl.fondo, width: 1.5),
    ),
    child: Icon(icona, size: 14, color: colore),
  );
}

/// Tessera «+» in fondo: aggiunge una pagina vuota.
class _Nuova extends StatelessWidget {
  const _Nuova({required this.etichetta, required this.onTap});

  final String etichetta;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    label: etichetta,
    excludeSemantics: true,
    onTap: onTap,
    child: Material(
      color: ColoriScrl.pannello,
      shape: const RoundedRectangleBorder(
        side: BorderSide(color: ColoriScrl.bordo),
      ),
      child: InkWell(
        key: const ValueKey('panoramica-aggiungi'),
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.all(4),
          child: FittedBox(
            fit: BoxFit.scaleDown,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                const Icon(
                  Icons.add_rounded,
                  size: 28,
                  color: ColoriScrl.testo,
                ),
                Text(
                  etichetta,
                  style: const TextStyle(
                    fontSize: TestoScrl.piccolo,
                    color: ColoriScrl.testo,
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    ),
  );
}

/// Una pagina in miniatura, con sotto il numero e «⋯», il lucchetto se è bloccata e un anello se è quella in vista.
class _Tessera extends StatelessWidget {
  const _Tessera({
    required this.pagina,
    required this.numero,
    required this.altezza,
    required this.risorse,
    required this.snapshot,
    required this.corrente,
    required this.alzata,
    required this.onTap,
    required this.onAzioni,
    required this.onPrendi,
    required this.onMuovi,
    required this.onLascia,
    required this.onAnnulla,
  });

  final int pagina;

  /// Numero che la pagina avrebbe lasciandola qui: mentre si trascina segue l'ordine provvisorio.
  final int numero;
  final double altezza;
  final RisorsePagina risorse;
  final Snapshot snapshot;
  final bool corrente;

  /// Sotto il dito.
  final bool alzata;
  final VoidCallback onTap;
  final VoidCallback onAzioni;
  final ValueChanged<LongPressStartDetails> onPrendi;
  final ValueChanged<LongPressMoveUpdateDetails> onMuovi;
  final VoidCallback onLascia;
  final VoidCallback onAnnulla;

  @override
  Widget build(BuildContext context) {
    final t = Testi.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Semantics(
          button: true,
          selected: corrente,
          label: t.vaiAllaPagina(pagina + 1),
          excludeSemantics: true,
          onTap: onTap,
          child: RawGestureDetector(
            key: ValueKey('pagina-$pagina'),
            behavior: HitTestBehavior.opaque,
            gestures: {
              TapGestureRecognizer:
                  GestureRecognizerFactoryWithHandlers<TapGestureRecognizer>(
                    TapGestureRecognizer.new,
                    (g) => g.onTap = onTap,
                  ),
              LongPressGestureRecognizer:
                  GestureRecognizerFactoryWithHandlers<
                    LongPressGestureRecognizer
                  >(
                    () => LongPressGestureRecognizer(duration: _attesaPresa),
                    (g) => g
                      ..onLongPressStart = onPrendi
                      ..onLongPressMoveUpdate = onMuovi
                      ..onLongPressEnd = ((_) => onLascia())
                      ..onLongPressCancel = onAnnulla,
                  ),
            },
            child: _miniatura(context),
          ),
        ),
        SizedBox(
          height: _rigaSotto,
          // Al centro sotto la miniatura: ai due bordi il «⋯» sembrava della pagina accanto
          child: alzata
              ? null
              : Row(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    _numero(numero, acceso: corrente),
                    PulsanteIcona(
                      key: ValueKey('panoramica-azioni-$pagina'),
                      icona: Icons.more_horiz_rounded,
                      etichetta: t.panoramicaAzioni(pagina + 1),
                      colore: ColoriScrl.testoSecondario,
                      onTap: onAzioni,
                    ),
                  ],
                ),
        ),
      ],
    );
  }

  Widget _miniatura(BuildContext context) => AnimatedScale(
    scale: alzata ? 1.06 : 1,
    duration: MotoScrl.durata(context, MotoScrl.breve),
    child: Container(
      height: altezza,
      decoration: alzata
          ? const BoxDecoration(
              boxShadow: [
                BoxShadow(
                  color: ColoriScrl.veloEtichetta,
                  blurRadius: 16,
                  offset: Offset(0, 6),
                ),
              ],
            )
          : null,
      // Sopra la miniatura e non attorno: il bordo non la rimpicciolisce
      foregroundDecoration: BoxDecoration(
        border: Border.all(
          color: corrente || alzata ? ColoriScrl.accento : ColoriScrl.bordo,
          width: corrente || alzata ? 3 : 1,
        ),
      ),
      child: Stack(
        fit: StackFit.expand,
        children: [
          AnimatedBuilder(
            animation: risorse,
            builder: (context, _) => RepaintBoundary(
              child: CustomPaint(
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
          // Il numero che prenderà: quello sotto è coperto dal dito e dalla pagina
          if (alzata)
            Positioned(
              top: 8,
              left: 8,
              child: Container(
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                decoration: BoxDecoration(
                  color: ColoriScrl.accentoPieno,
                  borderRadius: BorderRadius.circular(MisureScrl.angoloTessera),
                ),
                child: Text(
                  '$numero',
                  style: const TextStyle(
                    fontSize: TestoScrl.normale,
                    fontWeight: TestoScrl.marcato,
                    color: ColoriScrl.suAccento,
                  ),
                ),
              ),
            ),
          if (snapshot.canvas.pageLocked(pagina))
            const Positioned(
              top: 6,
              right: 6,
              child: _Segno(Icons.lock_rounded, colore: ColoriScrl.accento),
            ),
        ],
      ),
    ),
  );
}
