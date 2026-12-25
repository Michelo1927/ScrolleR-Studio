/// Contenuto di una cartella della galleria letto a pezzi, per la griglia di scelta: si sa subito quante foto ci sono,
/// così la barra laterale arriva fino in fondo, e si leggono solo le pagine che servono a quello che si guarda.
library;

import 'dart:async';
import 'dart:collection';

import 'package:flutter/foundation.dart';

import 'galleria.dart';

class ElencoGalleria extends ChangeNotifier {
  ElencoGalleria(this._galleria);

  final Galleria _galleria;

  /// Foto lette in una volta (multiplo delle tre colonne della griglia).
  static const int perPagina = 90;

  /// Letture in corso insieme, e pagine in attesa: trascinando in fretta il cursore quelle superate si lasciano
  /// perdere. Se servono ancora le richiede la griglia, che si ridisegna a ogni pagina arrivata.
  static const int _insieme = 2;
  static const int _inAttesaMassime = 3;

  /// Pagine lette in anticipo, quando non c'è altro da fare (circa 5700 foto).
  static const int _anticipoMassimo = 64;

  CartellaGalleria _cartella = CartellaGalleria.tutte;
  bool _recentiPrima = true;
  int? _quante;
  final Map<int, ElementoGalleria> _elementi = {};
  final Set<int> _lette = {};
  final Set<int> _inCorso = {};
  final LinkedHashSet<int> _attesa = LinkedHashSet();
  final Queue<int> _anticipo = Queue();

  /// Cresce a ogni cambio di cartella o di ordine: le risposte alle domande di prima si scartano.
  int _giro = 0;
  bool _chiuso = false;

  CartellaGalleria get cartella => _cartella;
  bool get recentiPrima => _recentiPrima;

  /// Numero di foto e video, o null finché non si sa.
  int? get quante => _quante;

  /// Elemento [i], o null se non è ancora stato letto (vedi [serve]).
  ElementoGalleria? operator [](int i) => _elementi[i];

  /// Data all'elemento [i] o, se non è ancora stato letto, a quello letto più vicino: correndo con il cursore laterale
  /// il mese si vede subito.
  DateTime? dataVicina(int i) {
    final esatta = _elementi[i]?.data;
    final n = _quante ?? 0;
    if (esatta != null || n == 0) return esatta;
    final p = i ~/ perPagina;
    for (var d = 0; d <= (n - 1) ~/ perPagina; d++) {
      // Della pagina prima conta l'ultima foto, di quella dopo la prima
      final data =
          _elementi[(p - d + 1) * perPagina - 1]?.data ??
          _elementi[(p + d) * perPagina]?.data;
      if (data != null) return data;
    }
    return null;
  }

  /// Pagine da leggere in anticipo: prima poche e distanti, poi quelle in mezzo, così si ha presto un'idea delle date
  /// di tutta la galleria anche se è enorme.
  static List<int> pagineInAnticipo(int pagine) {
    final l = <int>{};
    for (var passo = pagine; passo >= 1; passo ~/= 2) {
      for (var p = 0; p < pagine; p += passo) {
        if (l.length < _anticipoMassimo) l.add(p);
      }
    }
    return l.toList();
  }

  /// Mostra [cartella] in un certo ordine, da capo.
  Future<void> apri(CartellaGalleria cartella, {required bool recentiPrima}) {
    _cartella = cartella;
    _recentiPrima = recentiPrima;
    _quante = null;
    _elementi.clear();
    return ricarica();
  }

  /// Rilegge la cartella (tornando all'app può essere cambiata). Quello che si vede resta finché non arriva il nuovo.
  Future<void> ricarica() async {
    final giro = ++_giro;
    _lette.clear();
    _inCorso.clear();
    _attesa.clear();
    _anticipo.clear();
    int n;
    try {
      n = await _galleria.quante(_cartella);
    } on Exception catch (e) {
      debugPrint('Galleria non leggibile: $e');
      n = _quante ?? 0;
    }
    if (_chiuso || giro != _giro) return;
    _quante = n;
    _elementi.removeWhere((i, _) => i >= n);
    _anticipo.addAll(pagineInAnticipo((n / perPagina).ceil()));
    notifyListeners();
  }

  /// La griglia sta mostrando l'elemento [i]: se manca si legge la sua pagina. Si può chiamare mentre si disegna.
  void serve(int i) {
    final n = _quante;
    if (n == null || i < 0 || i >= n) return;
    final p = i ~/ perPagina;
    if (_lette.contains(p) || _inCorso.contains(p)) return;
    // L'ultima chiesta è quella che si sta guardando: passa davanti
    _attesa
      ..remove(p)
      ..add(p);
    while (_attesa.length > _inAttesaMassime) {
      _attesa.remove(_attesa.first);
    }
    _avanza();
  }

  void _avanza() {
    while (_inCorso.length < _insieme && _attesa.isNotEmpty) {
      final p = _attesa.last;
      _attesa.remove(p);
      _inCorso.add(p);
      unawaited(_leggi(p, _giro));
    }
    // Niente da mostrare in arrivo: si va avanti con le letture in anticipo, una alla volta
    while (_inCorso.isEmpty && _anticipo.isNotEmpty) {
      final p = _anticipo.removeFirst();
      if (_lette.contains(p)) continue;
      _inCorso.add(p);
      unawaited(_leggi(p, _giro));
    }
  }

  Future<void> _leggi(int p, int giro) async {
    List<ElementoGalleria>? l;
    try {
      l = await _galleria.elenco(
        pagina: p,
        perPagina: perPagina,
        cartella: _cartella,
        recentiPrima: _recentiPrima,
      );
    } on Exception catch (e) {
      debugPrint('Pagina $p della galleria non leggibile: $e');
    }
    if (_chiuso || giro != _giro) return;
    _inCorso.remove(p);
    // Anche se non è riuscita: riprovare a ogni disegno non finirebbe mai (ci pensa [ricarica])
    _lette.add(p);
    if (l != null) {
      for (var k = 0; k < perPagina; k++) {
        final i = p * perPagina + k;
        if (k < l.length) {
          _elementi[i] = l[k];
        } else {
          _elementi.remove(i);
        }
      }
    }
    _avanza();
    notifyListeners();
  }

  @override
  void dispose() {
    _chiuso = true;
    super.dispose();
  }
}

/// Miniature della griglia: ne chiede poche alla volta al telefono e ricorda quelle già viste. Correndo con il cursore
/// laterale passano centinaia di foto: chi esce dallo schermo lascia la coda, così quelle che si vedono non aspettano.
class MiniatureGalleria {
  MiniatureGalleria(this._galleria, {this.massimo = 600});

  final Galleria _galleria;

  /// Quante ricordarne: circa 15 kB l'una, al massimo una decina di MB.
  final int massimo;

  static const int _insieme = 6;

  final LinkedHashMap<String, Uint8List> _viste = LinkedHashMap();
  final LinkedHashMap<String, ElementoGalleria> _coda = LinkedHashMap();
  final Set<String> _inCorso = {};
  final Map<String, ValueChanged<Uint8List>> _avvisi = {};

  /// Miniatura di [id] se è già stata letta.
  Uint8List? operator [](String id) {
    final d = _viste.remove(id);
    if (d != null) _viste[id] = d; // Usata ora: è l'ultima a uscire
    return d;
  }

  /// Chiede la miniatura di [e]: [pronta] la riceve quando arriva (mai, se il telefono non riesce a farla).
  void chiedi(ElementoGalleria e, ValueChanged<Uint8List> pronta) {
    final id = e.entita.id;
    _avvisi[id] = pronta;
    if (_inCorso.contains(id)) return;
    _coda[id] = e;
    _avanza();
  }

  /// La tessera che aveva chiesto [id] con [pronta] non si vede più.
  void lascia(String id, ValueChanged<Uint8List> pronta) {
    if (_avvisi[id] != pronta) return; // Nel frattempo l'ha chiesta un'altra
    _avvisi.remove(id);
    _coda.remove(id);
  }

  void _avanza() {
    while (_inCorso.length < _insieme && _coda.isNotEmpty) {
      final id = _coda.keys.first;
      final e = _coda.remove(id)!;
      _inCorso.add(id);
      unawaited(_leggi(id, e));
    }
  }

  Future<void> _leggi(String id, ElementoGalleria e) async {
    final d = await _galleria.miniatura(e.entita);
    _inCorso.remove(id);
    final avviso = _avvisi.remove(id);
    if (d != null) {
      _viste[id] = d;
      while (_viste.length > massimo) {
        _viste.remove(_viste.keys.first);
      }
      avviso?.call(d);
    }
    _avanza();
  }
}
