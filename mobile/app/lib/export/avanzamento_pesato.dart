/// Barra di avanzamento che segue il lavoro vero e non resta mai ferma (come `SmoothProgress` del desktop).
///
/// Il lavoro si conta in **secondi stimati** sul telefono: leggere l'originale di una foto, disegnare una pagina,
/// codificare un PNG o un JPG, salvarlo. Così la barra non corre sulle cose veloci per poi fermarsi su quelle
/// lente. Dove il lavoro dice da sé quanto manca (le foto lette una a una, i fotogrammi di un MP4) la barra segue
/// quello; dove non lo dice (codifica nell'isolate, disegno, scrittura) scorre per il tempo previsto con
/// [attendi]. Le stime si tarano da sole: dopo la prima pagina si sa quanto è veloce questo telefono.
library;

import 'dart:async';
import 'dart:math' as math;

/// Stime di partenza, in secondi (si correggono da sole con [AvanzamentoPesato.tara]).
abstract final class StimeEsportazione {
  /// Lettura dell'originale di una foto, grande quanto serve, e regolazioni colore.
  static const double foto = 0.3;

  /// Disegno di un megapixel della pagina in uscita.
  static const double disegnoPerMp = 0.05;

  /// Codifica di un megapixel: PNG (zlib del sistema) e JPG (in Dart, più lento).
  static const double pngPerMp = 0.35;
  static const double jpgPerMp = 0.6;

  /// Scrittura su disco di un megapixel già codificato.
  static const double scritturaPerMp = 0.02;

  /// Un fotogramma di una pagina con video (disegno e codifica MP4).
  static const double fotogramma = 0.05;

  /// Consegna di un file alla Galleria o a File, e apertura di Condividi.
  static const double consegna = 0.3;

  static double codificaPerMp(bool jpg) => jpg ? jpgPerMp : pngPerMp;
}

class AvanzamentoPesato {
  AvanzamentoPesato(this.totale, this._mostra);

  /// Secondi stimati di tutto il lavoro.
  final double totale;
  final void Function(double frazione) _mostra;

  double _fatto = 0;
  double _mostrata = 0;

  /// Tempo vero / tempo stimato, per tipo di lavoro (e in generale, per i tipi non ancora misurati).
  final Map<String, double> _ritmo = {};
  double? _ritmoGenerale;

  /// Ogni quanto si aggiorna la barra mentre si aspetta un lavoro che non dice quanto manca.
  static const Duration passo = Duration(milliseconds: 50);

  /// Secondi stimati del lavoro già fatto.
  double get fatto => _fatto;

  /// Frazione mostrata (0 … 1): non torna mai indietro.
  double get frazione => _mostrata;

  void _aggiorna(double secondi) {
    final f = totale <= 0 ? 0.0 : (secondi / totale).clamp(0.0, 1.0);
    if (f > _mostrata) _mostrata = f;
    _mostra(_mostrata);
  }

  /// Ripubblica la frazione attuale (per esempio quando cambia il testo della fase).
  void ripeti() => _mostra(_mostrata);

  void aggiungi(double secondi) {
    _fatto += secondi;
    _aggiorna(_fatto);
  }

  /// Porta il lavoro fatto almeno a [secondi] (dopo un passo il cui peso era solo una stima).
  void raggiungi(double secondi) {
    if (secondi > _fatto) _fatto = secondi;
    _aggiorna(_fatto);
  }

  /// Ritmo di questo telefono per [tipo]: quanto il tempo vero supera (o non raggiunge) la stima.
  double ritmo(String tipo) => _ritmo[tipo] ?? _ritmoGenerale ?? 1.0;

  /// Registra quanto è durato davvero un lavoro di [tipo] stimato [stimati] secondi.
  void tara(String tipo, double stimati, Duration vero) {
    if (stimati < 0.02) return;
    final r = (vero.inMicroseconds / 1e6 / stimati).clamp(0.05, 20.0);
    final prima = _ritmo[tipo];
    _ritmo[tipo] = prima == null ? r : (prima + r) / 2;
    final g = _ritmoGenerale;
    _ritmoGenerale = g == null ? r : (g + r) / 2;
  }

  /// Avanzamento dentro un lavoro di durata prevista 1: al passo del tempo fino all'85%, poi sempre più piano
  /// verso il 98% (se dura più del previsto la barra rallenta, ma non arriva in fondo prima della fine).
  static double curva(double x) => x < 0.85
      ? math.max(0.0, x)
      : 0.85 + 0.13 * (1 - math.exp(-(x - 0.85) / 0.3));

  /// Aspetta [lavoro], che non dice quanto manca: intanto la barra scorre lungo i suoi [secondi] stimati,
  /// alla velocità misurata per [tipo]. Alla fine il lavoro conta per intero e la stima si tara.
  Future<T> attendi<T>(Future<T> lavoro, double secondi, String tipo) async {
    final base = _fatto;
    final previsto = math.max(0.05, secondi * ritmo(tipo));
    final orologio = Stopwatch()..start();
    final timer = Timer.periodic(passo, (_) {
      _aggiorna(
        base + secondi * curva(orologio.elapsedMicroseconds / 1e6 / previsto),
      );
    });
    try {
      final r = await lavoro;
      tara(tipo, secondi, orologio.elapsed);
      return r;
    } finally {
      timer.cancel();
      raggiungi(base + secondi);
    }
  }
}
