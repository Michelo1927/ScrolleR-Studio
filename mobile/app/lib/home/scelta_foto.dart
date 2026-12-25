/// Scelta delle foto dalla galleria (piano §4.1 e §9): griglia con selezione multipla numerata. Si usa per
/// «Nuovo progetto» e per «Aggiungi dal telefono» della libreria.
///
/// In alto si sceglie la cartella del telefono e l'ordine per data (ricordati per la volta dopo); a destra un cursore
/// porta subito a un certo mese. Le foto scelte restano scelte cambiando cartella o ordine.
///
/// Su Android si apre per prima Google Foto (il selettore di sistema), che non chiede permessi e le cui scelte si
/// copiano in `media/` del progetto. Chiudendola si resta qui, sulle cartelle, con un pulsante per riaprirla.
///
/// Il permesso si chiede solo qui, e con una riga che spiega perché. Con l'accesso parziale si lavora con le foto
/// concesse e si offre «Scegli altre foto»; con il permesso negato resta il selettore di sistema.
library;

import 'dart:async';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter/services.dart' show PlatformException;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';
import 'package:scrl_engine/scrl_engine.dart' hide Rect;

import '../editor/widget_comuni.dart';
import '../export/preferenze.dart';
import '../l10n/app_localizations.dart';
import '../media/elenco_galleria.dart';
import '../media/galleria.dart';
import '../media/importa.dart';
import '../project/crea_progetto.dart';
import '../project/provider.dart';
import '../theme/tokens.dart';
import 'cursore_date.dart';
import 'foglio_cartelle.dart';

class SceltaFoto extends ConsumerStatefulWidget {
  const SceltaFoto({
    super.key,
    required this.cartellaPerCopie,
    required this.onFatto,
    required this.etichettaFatto,
    this.onSalta,
    this.etichettaSalta,
    this.singola = false,
  });

  /// Si sceglie una foto sola (per ricollegare una foto mancante): un tocco su un'altra sposta la scelta. Google Foto
  /// qui non si apre da sola: la foto da ritrovare sta di solito sul telefono, e così resta collegata.
  final bool singola;

  /// Cartella del progetto dove copiare i file del selettore di sistema (la crea chi chiama, se serve).
  final Future<Directory> Function() cartellaPerCopie;
  final ValueChanged<List<FotoScelta>> onFatto;

  /// Testo del pulsante principale, dato il numero di foto scelte.
  final String Function(Testi t, int n) etichettaFatto;
  final VoidCallback? onSalta;
  final String Function(Testi t)? etichettaSalta;

  @override
  ConsumerState<SceltaFoto> createState() => _SceltaFotoState();
}

class _SceltaFotoState extends ConsumerState<SceltaFoto>
    with WidgetsBindingObserver {
  /// Preferenze ricordate: identificativo della cartella e ordine per data.
  static const String _chiaveCartella = 'galleria_cartella';
  static const String _chiaveRecenti = 'galleria_recenti_prima';

  static const int _colonne = 3;
  static const double _distanza = 2;

  AccessoGalleria? _accesso;

  /// Il permesso è stato chiesto da qui e negato: chiederlo ancora non mostra più niente, servono le impostazioni.
  bool _rifiutato = false;

  /// Foto scelte per identificativo, nell'ordine di scelta: valgono anche se si passa a un'altra cartella.
  final Map<String, ElementoGalleria> _scelti = {};
  final ScrollController _scorri = ScrollController();
  // Presi in `initState`: in `dispose` non si può più usare `ref`
  late final Galleria _galleria;
  late final SelettoreTelefono _selettore;
  late final ElencoGalleria _elenco;
  late final MiniatureGalleria _miniature;
  List<CartellaGalleria> _cartelle = const [];
  bool _aperto = false;

  /// Il selettore di sistema è aperto, o si stanno portando nel progetto le foto scelte lì.
  bool _occupato = false;

  /// L'ultima scelta dal selettore di sistema non è riuscita.
  bool _nonPrese = false;

  PreferenzeApp get _preferenze => ref.read(preferenzeProvider);

  @override
  void initState() {
    super.initState();
    _galleria = ref.read(galleriaProvider);
    _selettore = ref.read(selettoreProvider);
    _elenco = ElencoGalleria(_galleria);
    _miniature = MiniatureGalleria(_galleria);
    WidgetsBinding.instance.addObserver(this);
    unawaited(_aggiorna());
    if (_selettore.predefinito && !widget.singola) unawaited(_dalTelefono());
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _elenco.dispose();
    _scorri.dispose();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState stato) {
    // Tornando dalle impostazioni o dalla scelta di sistema l'accesso può essere cambiato
    if (stato == AppLifecycleState.resumed) unawaited(_aggiorna());
  }

  Future<void> _aggiorna() async {
    final a = await _galleria.stato();
    if (!mounted) return;
    setState(() => _accesso = a);
    if (a != AccessoGalleria.completo && a != AccessoGalleria.parziale) return;
    try {
      _cartelle = await _galleria.cartelle();
    } on Exception catch (e) {
      // Senza l'elenco delle cartelle resta «Tutte le foto»
      debugPrint('Cartelle non leggibili: $e');
      _cartelle = const [];
    }
    if (!mounted) return;
    if (_aperto) {
      // Si resta dove si era, a meno che la cartella non ci sia più
      final c = _elenco.cartella;
      if (c.eTutte || _cartelle.contains(c)) return _elenco.ricarica();
      return _mostra(CartellaGalleria.tutte, _elenco.recentiPrima);
    }
    final id = await _preferenze.leggi(_chiaveCartella);
    final recenti = await _preferenze.leggiBool(
      _chiaveRecenti,
      predefinito: true,
    );
    if (!mounted) return;
    _aperto = true;
    await _elenco.apri(
      _cartelle.where((c) => c.id == id).firstOrNull ?? CartellaGalleria.tutte,
      recentiPrima: recenti,
    );
  }

  Future<void> _mostra(CartellaGalleria c, bool recentiPrima) {
    if (_scorri.hasClients) _scorri.jumpTo(0);
    return _elenco.apri(c, recentiPrima: recentiPrima);
  }

  Future<void> _cambiaCartella() async {
    final c = await mostraCartelle(
      context,
      galleria: _galleria,
      cartelle: _cartelle,
      attuale: _elenco.cartella,
    );
    if (c == null || !mounted || c == _elenco.cartella) return;
    unawaited(_preferenze.scrivi(_chiaveCartella, c.eTutte ? null : c.id));
    await _mostra(c, _elenco.recentiPrima);
  }

  void _cambiaOrdine() {
    final recenti = !_elenco.recentiPrima;
    unawaited(_preferenze.scrivi(_chiaveRecenti, recenti));
    unawaited(_mostra(_elenco.cartella, recenti));
  }

  Future<void> _chiedi() async {
    final a = await _galleria.chiedi();
    if (!mounted) return;
    setState(() {
      _accesso = a;
      _rifiutato = a == AccessoGalleria.negato;
    });
    await _aggiorna();
  }

  void _tocca(ElementoGalleria e) {
    final id = e.entita.id;
    setState(() {
      if (_scelti.remove(id) != null) return;
      if (widget.singola) _scelti.clear();
      _scelti[id] = e;
    });
  }

  FotoScelta _daElemento(ElementoGalleria e) {
    final s = e.entita.orientatedSize;
    final voce = LibraryEntry(
      path: e.riferimento.name,
      rel: null,
      asset: e.riferimento,
    );
    return (
      voce: voce,
      chiave: 'a:${e.riferimento.platform}:${e.riferimento.id}',
      w: s.width.round(),
      h: s.height.round(),
    );
  }

  List<FotoScelta> get _dallaGriglia => [
    for (final e in _scelti.values) _daElemento(e),
  ];

  void _conferma() => widget.onFatto(_dallaGriglia);

  /// Selettore di sistema (Google Foto su Android) e copia in `media/`. Le foto già scelte nella griglia restano, in
  /// testa. Se intanto si torna indietro non resta niente nel progetto.
  Future<void> _dalTelefono() async {
    if (_occupato) return;
    setState(() {
      _occupato = true;
      _nonPrese = false;
    });
    var presi = const <FileDaImportare>[];
    var copiati = const <FileImportato>[];
    Directory? cartella;
    var consegnate = false;
    try {
      presi = await _selettore.scegli(singola: widget.singola);
      if (presi.isEmpty || !mounted) return;
      cartella = await widget.cartellaPerCopie();
      copiati = await copiaInMedia(presi, cartella, sposta: true);
      if (!mounted) return;
      final scelte = await scelteDaCopie(cartella, copiati);
      if (!mounted) return;
      if (scelte.isEmpty) {
        _nonPrese = true;
        return;
      }
      consegnate = true;
      widget.onFatto([if (!widget.singola) ..._dallaGriglia, ...scelte]);
    } on PlatformException catch (e) {
      debugPrint('Selettore di sistema: $e');
      _nonPrese = true;
    } on FileSystemException catch (e) {
      debugPrint('Copia non riuscita: $e');
      _nonPrese = true;
    } finally {
      await eliminaTemporanei([
        ...presi,
        if (!consegnate && cartella != null)
          for (final f in copiati)
            (percorso: '${cartella.path}/${f.rel}', nome: f.rel),
      ]);
      if (mounted) setState(() => _occupato = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = Testi.of(context);
    final stili = Theme.of(context).textTheme;
    final a = _accesso;
    final conAccesso =
        a == AccessoGalleria.completo || a == AccessoGalleria.parziale;
    if (_occupato) return _attesa(t, stili);
    return Column(
      children: [
        if (_nonPrese)
          Padding(
            padding: const EdgeInsets.fromLTRB(
              MisureScrl.spazio,
              MisureScrl.spazioPiccolo,
              MisureScrl.spazio,
              0,
            ),
            child: Semantics(
              liveRegion: true,
              child: Text(
                t.fotoNonPrese,
                style: stili.bodyMedium?.copyWith(
                  color: ColoriScrl.pericoloTesto,
                ),
              ),
            ),
          ),
        if (_selettore.predefinito)
          Padding(
            padding: const EdgeInsets.fromLTRB(
              MisureScrl.spazio,
              MisureScrl.spazioPiccolo,
              MisureScrl.spazio,
              0,
            ),
            child: SizedBox(
              width: double.infinity,
              child: OutlinedButton.icon(
                key: const ValueKey('scelta-google-foto'),
                style: OutlinedButton.styleFrom(
                  minimumSize: const Size(0, MisureScrl.tocco),
                ),
                onPressed: _dalTelefono,
                icon: const Icon(Icons.photo_library_outlined, size: 20),
                label: Text(t.apriGoogleFoto),
              ),
            ),
          ),
        Expanded(
          child: a == null
              ? const SizedBox.shrink()
              : conAccesso
              ? ListenableBuilder(
                  listenable: _elenco,
                  builder: (context, _) => Column(
                    children: [
                      _barra(t),
                      Expanded(
                        // Lo scorrimento non arriva alla barra del titolo, che altrimenti si colora e si stacca da
                        // quella della cartella
                        child: NotificationListener<Notification>(
                          onNotification: (n) =>
                              n is ScrollNotification ||
                              n is ScrollMetricsNotification,
                          child: _griglia(t),
                        ),
                      ),
                    ],
                  ),
                )
              : _senzaAccesso(t, stili, a),
        ),
        if (a == AccessoGalleria.parziale)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: MisureScrl.spazio),
            child: TextButton(
              onPressed: () async {
                await _galleria.scegliAltre();
                await _aggiorna();
              },
              child: Text(t.scegliAltreFoto),
            ),
          ),
        _piede(t, conAccesso),
      ],
    );
  }

  /// Mentre il selettore è aperto e poi finché le foto (magari dal cloud) non sono nel progetto.
  Widget _attesa(Testi t, TextTheme stili) => Center(
    child: Semantics(
      liveRegion: true,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          const CircularProgressIndicator(),
          const SizedBox(height: MisureScrl.spazio),
          Text(t.preparoFoto, style: stili.bodyMedium),
        ],
      ),
    ),
  );

  Widget _senzaAccesso(Testi t, TextTheme stili, AccessoGalleria a) {
    // Android dice «negato» anche se il permesso non è mai stato chiesto: ci si crede solo dopo averlo chiesto
    final android = _selettore.predefinito;
    final daChiedere =
        a == AccessoGalleria.daChiedere || (android && !_rifiutato);
    return Padding(
      padding: const EdgeInsets.all(MisureScrl.spazio * 2),
      child: Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(
              Icons.photo_library_outlined,
              size: MisureScrl.tocco,
              color: ColoriScrl.testoSecondario,
            ),
            const SizedBox(height: MisureScrl.spazio),
            Text(
              daChiedere ? t.accessoDaChiedere : t.accessoNegato,
              textAlign: TextAlign.center,
              style: stili.bodyMedium,
            ),
            const SizedBox(height: MisureScrl.spazio),
            if (daChiedere)
              FilledButton(onPressed: _chiedi, child: Text(t.consentiAccesso))
            else if (android)
              FilledButton(
                onPressed: _galleria.apriImpostazioni,
                child: Text(t.apriImpostazioni),
              )
            else
              FilledButton(
                onPressed: _dalTelefono,
                child: Text(t.scegliDalTelefono),
              ),
          ],
        ),
      ),
    );
  }

  /// Cartella a sinistra (apre l'elenco), ordine per data a destra (un tocco lo inverte).
  Widget _barra(Testi t) {
    final nome = nomeCartella(t, _elenco.cartella);
    final recenti = _elenco.recentiPrima;
    final ordine = recenti ? t.ordinePiuRecenti : t.ordineMenoRecenti;
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: MisureScrl.spazioPiccolo),
      child: Row(
        children: [
          Expanded(
            child: Align(
              alignment: Alignment.centerLeft,
              child: Semantics(
                button: true,
                label: t.cartellaGalleria(nome),
                excludeSemantics: true,
                onTap: _cambiaCartella,
                child: TextButton(
                  key: const ValueKey('scelta-cartella'),
                  style: TextButton.styleFrom(
                    foregroundColor: ColoriScrl.testo,
                  ),
                  onPressed: _cambiaCartella,
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      const Icon(Icons.folder_outlined, size: 20),
                      const SizedBox(width: MisureScrl.spazioPiccolo),
                      Flexible(
                        child: Text(
                          nome,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                      const Icon(Icons.arrow_drop_down_rounded),
                    ],
                  ),
                ),
              ),
            ),
          ),
          Semantics(
            button: true,
            label: t.ordineGalleria(ordine),
            excludeSemantics: true,
            onTap: _cambiaOrdine,
            child: TextButton.icon(
              key: const ValueKey('scelta-ordine'),
              onPressed: _cambiaOrdine,
              icon: Icon(
                recenti
                    ? Icons.arrow_downward_rounded
                    : Icons.arrow_upward_rounded,
                size: 18,
              ),
              label: Text(ordine),
            ),
          ),
        ],
      ),
    );
  }

  Widget _griglia(Testi t) {
    final n = _elenco.quante;
    if (n == null) return const SizedBox.shrink();
    if (n == 0) {
      return Center(
        child: Text(
          t.cartellaVuota,
          style: Theme.of(context).textTheme.bodySmall,
        ),
      );
    }
    final numeri = {for (final (i, id) in _scelti.keys.indexed) id: i + 1};
    return LayoutBuilder(
      builder: (context, misure) {
        // Altezza di tutta la griglia: il cursore laterale serve solo se c'è parecchio da scorrere
        double lunghezza(double larghezza) {
          final lato = (larghezza - _distanza * (_colonne + 1)) / _colonne;
          final righe = (n / _colonne).ceil();
          return righe * (lato + _distanza) + _distanza;
        }

        final alta = misure.maxHeight;
        final conCursore = lunghezza(misure.maxWidth) > alta * 2;
        final margine = conCursore ? CursoreDate.larghezza : 0.0;
        final griglia = GridView.builder(
          controller: _scorri,
          padding: EdgeInsets.fromLTRB(
            _distanza,
            _distanza,
            _distanza + margine,
            _distanza,
          ),
          gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
            crossAxisCount: _colonne,
            mainAxisSpacing: _distanza,
            crossAxisSpacing: _distanza,
          ),
          itemCount: n,
          itemBuilder: (context, i) {
            _elenco.serve(i);
            final e = _elenco[i];
            if (e == null) return const ColoredBox(color: ColoriScrl.rilievo);
            final id = e.entita.id;
            return _TesseraGalleria(
              key: ValueKey(id),
              elemento: e,
              miniature: _miniature,
              numero: numeri[id],
              onTap: () => _tocca(e),
              etichetta: t.fotoNumero(i + 1),
              data: e.data,
            );
          },
        );
        if (!conCursore) return griglia;
        return Stack(
          children: [
            griglia,
            Positioned.fill(
              child: CursoreDate(
                scorri: _scorri,
                massimo: lunghezza(misure.maxWidth - margine) - alta,
                dataA: (f) {
                  final i = (f * (n - 1)).round();
                  _elenco.serve(i);
                  return _elenco.dataVicina(i);
                },
              ),
            ),
          ],
        );
      },
    );
  }

  Widget _piede(Testi t, bool conAccesso) {
    final n = _scelti.length;
    return SafeArea(
      top: false,
      child: Padding(
        padding: const EdgeInsets.all(MisureScrl.spazio),
        child: Row(
          children: [
            if (widget.onSalta != null)
              TextButton(
                onPressed: widget.onSalta,
                child: Text(widget.etichettaSalta?.call(t) ?? t.salta),
              ),
            const Spacer(),
            FilledButton(
              style: FilledButton.styleFrom(
                minimumSize: const Size(120, MisureScrl.pulsanteGrande - 4),
                textStyle: const TextStyle(
                  fontFamily: TestoScrl.famiglia,
                  fontSize: TestoScrl.grande - 1,
                  fontWeight: FontWeight.w700,
                ),
              ),
              onPressed: conAccesso && n > 0 ? _conferma : null,
              child: Text(widget.etichettaFatto(t, n)),
            ),
          ],
        ),
      ),
    );
  }
}

/// Miniatura della galleria con il numero d'ordine se scelta, e il segno dei video.
class _TesseraGalleria extends StatefulWidget {
  const _TesseraGalleria({
    super.key,
    required this.elemento,
    required this.miniature,
    required this.numero,
    required this.onTap,
    required this.etichetta,
    required this.data,
  });

  final ElementoGalleria elemento;
  final MiniatureGalleria miniature;
  final int? numero;
  final VoidCallback onTap;
  final String etichetta;

  /// Data della foto, letta dai lettori di schermo.
  final DateTime? data;

  @override
  State<_TesseraGalleria> createState() => _TesseraGalleriaState();
}

class _TesseraGalleriaState extends State<_TesseraGalleria> {
  /// Chi passa e basta, mentre si corre con il cursore laterale, non chiede neanche la miniatura.
  static const Duration _attesa = Duration(milliseconds: 60);

  Uint8List? _dati;
  Timer? _fraPoco;

  String get _id => widget.elemento.entita.id;

  @override
  void initState() {
    super.initState();
    _dati = widget.miniature[_id];
    if (_dati == null) {
      _fraPoco = Timer(
        _attesa,
        () => widget.miniature.chiedi(widget.elemento, _pronta),
      );
    }
  }

  @override
  void dispose() {
    _fraPoco?.cancel();
    widget.miniature.lascia(_id, _pronta);
    super.dispose();
  }

  void _pronta(Uint8List dati) => setState(() => _dati = dati);

  @override
  Widget build(BuildContext context) {
    final scelta = widget.numero != null;
    final dati = _dati;
    final data = widget.data;
    return Semantics(
      button: true,
      selected: scelta,
      label: widget.etichetta,
      value: data == null
          ? null
          : MaterialLocalizations.of(context).formatMediumDate(data),
      excludeSemantics: true,
      child: GestureDetector(
        onTap: widget.onTap,
        child: Stack(
          fit: StackFit.expand,
          children: [
            if (dati == null)
              const ColoredBox(color: ColoriScrl.rilievo)
            else
              Image.memory(dati, fit: BoxFit.cover, gaplessPlayback: true),
            if (widget.elemento.video)
              const Positioned(
                left: 4,
                bottom: 4,
                child: Icon(
                  Icons.videocam_rounded,
                  size: 18,
                  color: ColoriScrl.bianco,
                ),
              ),
            if (scelta)
              DecoratedBox(
                decoration: BoxDecoration(
                  color: ColoriScrl.accento.withValues(alpha: 0.25),
                  border: Border.all(color: ColoriScrl.accento, width: 3),
                ),
              ),
            if (scelta)
              Positioned(
                top: 6,
                right: 6,
                child: CircleAvatar(
                  radius: 11,
                  backgroundColor: ColoriScrl.accentoPieno,
                  child: Text(
                    '${widget.numero}',
                    style: const TextStyle(
                      fontSize: TestoScrl.piccolo,
                      fontWeight: TestoScrl.marcato,
                      color: ColoriScrl.suAccento,
                    ),
                  ),
                ),
              ),
          ],
        ),
      ),
    );
  }
}

/// Schermata intera con la scelta delle foto, per aggiungerne alla libreria di un progetto aperto.
/// Restituisce le foto scelte (nessuna se si torna indietro).
class SceltaFotoPage extends StatelessWidget {
  const SceltaFotoPage({
    super.key,
    required this.cartellaPerCopie,
    this.singola = false,
    this.titolo,
    this.etichettaFatto,
  });

  final Future<Directory> Function() cartellaPerCopie;
  final bool singola;

  /// Titolo della pagina (di partenza «Scegli le foto»).
  final String? titolo;
  final String Function(Testi t, int n)? etichettaFatto;

  @override
  Widget build(BuildContext context) {
    final t = Testi.of(context);
    return Scaffold(
      appBar: AppBar(
        leading: PulsanteIcona(
          icona: Icons.close_rounded,
          etichetta: t.chiudi,
          onTap: () => Navigator.of(context).pop(<FotoScelta>[]),
        ),
        title: Text(titolo ?? t.passoFoto),
      ),
      body: SafeArea(
        child: SceltaFoto(
          cartellaPerCopie: cartellaPerCopie,
          singola: singola,
          onFatto: (l) => Navigator.of(context).pop(l),
          etichettaFatto: etichettaFatto ?? (t, n) => t.aggiungiNFoto(n),
        ),
      ),
    );
  }
}
