/// Esportazione delle immagini (piano §11), portata da `export_split_frames` e `export_full_collage` del desktop.
///
/// Ogni pagina si disegna **con lo stesso modulo dello schermo** (`disegnaPagina`, in modalità esportazione) alla scala
/// scelta; le foto si leggono dagli originali grandi quanto serve, una pagina alla volta, e si liberano subito dopo.
/// Il collage intero si disegna a pezzi (una pagina per volta, più pezzi se una pagina supera il lato massimo di una
/// texture) e si unisce nell'isolate di codifica. Le pagine con un video diventano **MP4** (`_export_video_page`,
/// in [esportaPaginaVideo]); nel collage intero i video compaiono con la copertina. I file nascono in una cartella
/// temporanea e poi vanno alla destinazione scelta: Galleria (in ordine), foglio Condividi o Salva in File.
library;

import 'dart:io';
import 'dart:math' as math;
import 'dart:ui' as ui;

import 'package:flutter/foundation.dart';
import 'package:scrl_engine/scrl_engine.dart';
import 'package:scrl_video/scrl_video.dart';
import 'package:wakelock_plus/wakelock_plus.dart';

import '../media/cache_media.dart';
import '../render/disegno.dart';
import '../render/risorse_pagina.dart';
import 'avanzamento_pesato.dart';
import 'codifica.dart';
import 'consegna.dart';
import 'preferenze.dart';
import 'video_pagina.dart';

/// Che cosa fa il telefono con i file pronti.
enum Destinazione {
  /// Album «ScrolleR Studio» della galleria.
  galleria,

  /// Foglio Condividi di sistema.
  condividi,

  /// Salva in File (selettore di sistema).
  file,
}

/// Che cosa esportare e come.
class RichiestaEsportazione {
  const RichiestaEsportazione({
    required this.snapshot,
    required this.pagine,
    required this.collage,
    required this.opzioni,
    required this.nome,
    required this.destinazione,
  });

  /// Documento da esportare (quello committato, senza bozza).
  final Snapshot snapshot;

  /// Pagine da esportare, in ordine (vuoto per il collage).
  final List<int> pagine;
  final bool collage;
  final OpzioniEsportazione opzioni;

  /// Nome scelto per i file (`export_name`); vuoto = predefinito.
  final String nome;
  final Destinazione destinazione;
}

enum FaseEsportazione {
  /// Lettura degli originali di una pagina.
  foto,

  /// Disegno e codifica della pagina.
  pagina,

  /// Pagina con video: fotogrammi dell'MP4.
  video,

  /// Codifica del collage intero.
  composizione,

  /// Consegna dei file alla destinazione.
  consegna,
}

/// Dove si è arrivati: la fase, la pagina in corso (1 … [totale]) e la frazione del lavoro fatto (0 … 1).
class Avanzamento {
  const Avanzamento(
    this.fase, {
    this.indice = 0,
    this.totale = 0,
    this.pagina = 0,
    this.frazione = 0,
    this.fotogramma = 0,
    this.fotogrammi = 0,
  });
  final FaseEsportazione fase;
  final int indice;
  final int totale;

  /// Numero della pagina del documento (da 1) mentre si legge o si disegna.
  final int pagina;
  final double frazione;

  /// Pagina con video: fotogramma scritto e totale dei fotogrammi dell'MP4.
  final int fotogramma;
  final int fotogrammi;
}

enum StatoEsito {
  /// Tutto salvato.
  fatto,

  /// Qualche file salvato, qualcuno no (errore o annullata a metà).
  parziale,

  /// Annullata dall'utente prima di salvare qualcosa.
  annullato,

  /// Non si è salvato niente per un errore.
  errore,
}

class EsitoEsportazione {
  const EsitoEsportazione(
    this.stato,
    this.destinazione, {
    this.salvati = const [],
    this.falliti = const [],
    this.larghezza = 0,
    this.altezza = 0,
    this.errore,
    this.collage = false,
    this.mp4 = 0,
    this.videoLarghezza = 0,
    this.videoAltezza = 0,
  });
  final StatoEsito stato;
  final Destinazione destinazione;

  /// Nomi dei file consegnati, nell'ordine.
  final List<String> salvati;

  /// Nomi dei file non riusciti.
  final List<String> falliti;

  /// Misure in pixel di ogni immagine.
  final int larghezza;
  final int altezza;
  final Object? errore;
  final bool collage;

  /// Quante delle pagine salvate sono MP4, e le loro misure (`output_size`).
  final int mp4;
  final int videoLarghezza;
  final int videoAltezza;
}

class _Annullata implements Exception {
  const _Annullata();
}

class _Uscita {
  _Uscita(this.nome, this.file);
  final String nome;
  final File file;
  bool get video => nome.endsWith(estensioneVideo);
}

/// Estensione e tipo dei file delle pagine con video.
const String estensioneVideo = '.mp4';
const String mimeVideo = 'video/mp4';

/// Un'esportazione in corso. Si avvia con [esegui]; [avanzamento] si osserva dall'interfaccia e [annulla] si può
/// chiamare in ogni momento (si ferma alla prossima pausa: tra una foto, un pezzo o una pagina e l'altra).
class LavoroEsportazione {
  LavoroEsportazione({
    required this.richiesta,
    required this.cache,
    required this.cartellaProgetto,
    required this.testi,
    required this.cartellaTemporanea,
    required this.consegna,
    this.schermoAcceso = _schermoAccesoDiSistema,
    this.esportaVideo = esportaPaginaVideo,
    this.videoDisponibile = ScrlVideo.disponibile,
    DateTime Function()? adesso,
  }) : _adesso = adesso ?? DateTime.now;

  /// Scrive l'MP4 di una pagina con video (si può sostituire nelle prove).
  final EsportaPaginaVideo esportaVideo;

  /// Il telefono sa scrivere MP4; se no le pagine con video escono come immagine con la copertina.
  final Future<bool> Function() videoDisponibile;

  final RichiestaEsportazione richiesta;
  final CacheMedia cache;
  final String cartellaProgetto;
  final TestiDisegno testi;

  /// Cartella dove nascono i file prima della consegna (si svuota a fine lavoro).
  final Directory cartellaTemporanea;
  final Consegna consegna;

  /// Tiene lo schermo acceso durante l'esportazione (si può sostituire nelle prove).
  final Future<void> Function(bool acceso) schermoAcceso;
  final DateTime Function() _adesso;

  /// Lato massimo di un pezzo disegnato: sotto il lato massimo delle texture dei telefoni.
  static const int latoPezzo = 4096;

  final ValueNotifier<Avanzamento> avanzamento = ValueNotifier(
    const Avanzamento(FaseEsportazione.foto),
  );

  bool _annullato = false;
  CodificatoreStriscia? _striscia;

  bool get annullato => _annullato;

  void annulla() {
    _annullato = true;
    _striscia?.chiudi();
  }

  static Future<void> _schermoAccesoDiSistema(bool acceso) async {
    try {
      await WakelockPlus.toggle(enable: acceso);
    } on Object {
      // Senza il servizio (prove, piattaforme senza) l'esportazione va avanti comunque
    }
  }

  void _controlla() {
    if (_annullato) throw const _Annullata();
  }

  /// Frazione della barra: segue il lavoro in secondi stimati (vedi [AvanzamentoPesato]).
  late AvanzamentoPesato _barra = AvanzamentoPesato(0, _pubblica);

  /// Fase in corso e testo che la accompagna (la frazione la dà [_barra]).
  Avanzamento _fase = const Avanzamento(FaseEsportazione.foto);

  /// Cambia la fase mostrata: [indice] di [totale] sono le pagine (o i file, nella consegna).
  void _segna(
    FaseEsportazione fase, {
    int indice = 0,
    int totale = 0,
    int pagina = 0,
    int fotogramma = 0,
    int fotogrammi = 0,
  }) {
    _fase = Avanzamento(
      fase,
      indice: indice,
      totale: totale,
      pagina: pagina,
      fotogramma: fotogramma,
      fotogrammi: fotogrammi,
    );
    _barra.ripeti();
  }

  void _pubblica(double frazione) {
    final a = _fase;
    avanzamento.value = Avanzamento(
      a.fase,
      indice: a.indice,
      totale: a.totale,
      pagina: a.pagina,
      frazione: frazione,
      fotogramma: a.fotogramma,
      fotogrammi: a.fotogrammi,
    );
  }

  /// Secondi stimati per leggere gli originali della pagina [k].
  double _stimaLetture(int k) =>
      RisorsePagina.fotoDellaPagina(richiesta.snapshot, k).length *
      StimeEsportazione.foto;

  /// Esegue l'esportazione fino in fondo (o fino all'annullamento) e dice com'è andata. Non lancia errori.
  Future<EsitoEsportazione> esegui() async {
    final r = richiesta;
    final c = r.snapshot.canvas;
    final m = MisureUscita(c, r.opzioni.scala);
    final jpg = r.opzioni.formato.isJpg;
    final ext = estensioneImmagine(jpg);
    final larghezza = r.collage ? m.collageW : m.paginaW;
    final altezza = r.collage ? m.collageH : m.paginaH;
    final cartella = Directory(
      '${cartellaTemporanea.path}/esportazione_${_adesso().microsecondsSinceEpoch}',
    );
    final prodotti = <_Uscita>[];
    final falliti = <String>[];
    final salvati = <String>[];
    final mp4 = RegoleVideo.misuraUscita(
      c.frameW.toDouble(),
      c.frameH.toDouble(),
    );
    EsitoEsportazione esito(
      int w,
      int h, {
      bool annullata = false,
      Object? errore,
    }) => _esito(
      salvati,
      falliti,
      w,
      h,
      annullata: annullata,
      errore: errore,
      mp4: salvati.where((n) => n.endsWith(estensioneVideo)).length,
      misuraVideo: mp4,
    );
    try {
      await schermoAcceso(true);
      await cartella.create(recursive: true);
      final pagine = r.collage
          ? List.generate(c.numFrames, (i) => i)
          : r.pagine.where((k) => k >= 0 && k < c.numFrames).toList();
      // Le pagine con un video (trovato) diventano MP4, se il telefono li sa scrivere
      final conVideo = <int, int>{}; // pagina → fotogrammi stimati
      if (!r.collage &&
          pagine.any((k) => videoDellaPagina(r.snapshot, k).isNotEmpty) &&
          await videoDisponibile()) {
        for (final k in pagine) {
          final v = await videoTrovati(r.snapshot, k, cache, cartellaProgetto);
          if (v.isNotEmpty) {
            conVideo[k] = await fotogrammiStimati(
              r.snapshot,
              k,
              cache,
              cartellaProgetto,
            );
          }
        }
      }
      // Peso di ogni parte del lavoro, in secondi stimati: letture, disegno, codifica e scrittura, consegna
      final mpPagina = m.paginaW * m.paginaH / 1e6;
      final mpFile = larghezza * altezza / 1e6;
      final disegno = mpPagina * StimeEsportazione.disegnoPerMp;
      final codifica = mpFile * StimeEsportazione.codificaPerMp(jpg);
      final scrittura = mpFile * StimeEsportazione.scritturaPerMp;
      var stima = 0.0;
      for (final k in pagine) {
        final f = conVideo[k];
        stima +=
            _stimaLetture(k) +
            (f != null
                ? f * StimeEsportazione.fotogramma
                : disegno + (r.collage ? 0 : codifica + scrittura));
      }
      if (r.collage) stima += codifica + scrittura;
      final consegne = r.collage ? 1 : pagine.length;
      stima += consegne * StimeEsportazione.consegna;
      _barra = AvanzamentoPesato(stima, _pubblica);

      if (r.collage) {
        final nome = nomeFileCollage(r.nome, c, r.opzioni.scala, ext);
        final striscia = _striscia = await CodificatoreStriscia.avvia(
          larghezza: larghezza,
          altezza: altezza,
          formato: r.opzioni.formato,
          qualita: r.opzioni.qualita,
        );
        for (var i = 0; i < pagine.length; i++) {
          _controlla();
          final k = pagine[i];
          final rgba = await _rendiPagina(k, m, i, pagine.length, disegno);
          striscia.aggiungi(k * m.paginaW, m.paginaW, rgba);
        }
        _controlla();
        _segna(FaseEsportazione.composizione);
        final dati = await _barra.attendi(
          striscia.finisci(),
          codifica,
          _tipoCodifica(jpg),
        );
        _striscia = null;
        _controlla();
        final f = File('${cartella.path}/$nome');
        await _barra.attendi(
          f.writeAsBytes(dati, flush: true),
          scrittura,
          'scrittura',
        );
        prodotti.add(_Uscita(nome, f));
      } else {
        for (var i = 0; i < pagine.length; i++) {
          _controlla();
          final k = pagine[i];
          final fotogrammi = conVideo[k];
          if (fotogrammi != null) {
            await _paginaVideo(
              k,
              i,
              pagine.length,
              fotogrammi,
              cartella,
              prodotti,
              falliti,
            );
            continue;
          }
          final nome = nomeFilePagina(r.nome, k, ext);
          // Dove deve arrivare la barra a pagina finita, anche se non riesce
          final fine =
              _barra.fatto + _stimaLetture(k) + disegno + codifica + scrittura;
          try {
            final rgba = await _rendiPagina(k, m, i, pagine.length, disegno);
            _controlla();
            final striscia = _striscia = await CodificatoreStriscia.avvia(
              larghezza: larghezza,
              altezza: altezza,
              formato: r.opzioni.formato,
              qualita: r.opzioni.qualita,
            );
            striscia.aggiungi(0, larghezza, rgba);
            final dati = await _barra.attendi(
              striscia.finisci(),
              codifica,
              _tipoCodifica(jpg),
            );
            _striscia = null;
            _controlla();
            final f = File('${cartella.path}/$nome');
            await _barra.attendi(
              f.writeAsBytes(dati, flush: true),
              scrittura,
              'scrittura',
            );
            prodotti.add(_Uscita(nome, f));
            _barra.raggiungi(fine);
          } on _Annullata {
            rethrow;
          } on Object catch (e) {
            if (_annullato) rethrow;
            debugPrint('Esportazione della pagina ${k + 1}: $e');
            falliti.add(nome);
            _barra.raggiungi(fine);
          }
        }
      }

      await _consegna(prodotti, salvati, jpg);
      return esito(larghezza, altezza, annullata: _annullato);
    } on _Annullata {
      return esito(larghezza, altezza, annullata: true);
    } on Object catch (e) {
      if (_annullato) return esito(larghezza, altezza, annullata: true);
      return esito(larghezza, altezza, errore: e);
    } finally {
      _striscia?.chiudi();
      _striscia = null;
      await schermoAcceso(false);
      try {
        if (cartella.existsSync()) await cartella.delete(recursive: true);
      } on FileSystemException {
        // Resta nella cartella temporanea del sistema, che la ripulisce da sé
      }
    }
  }

  EsitoEsportazione _esito(
    List<String> salvati,
    List<String> falliti,
    int w,
    int h, {
    bool annullata = false,
    Object? errore,
    int mp4 = 0,
    ({int w, int h}) misuraVideo = (w: 0, h: 0),
  }) {
    final StatoEsito stato;
    if (salvati.isNotEmpty) {
      stato = falliti.isEmpty && !annullata && errore == null
          ? StatoEsito.fatto
          : StatoEsito.parziale;
    } else if (annullata) {
      stato = StatoEsito.annullato;
    } else {
      stato = StatoEsito.errore;
    }
    return EsitoEsportazione(
      stato,
      richiesta.destinazione,
      salvati: salvati,
      falliti: falliti,
      larghezza: w,
      altezza: h,
      errore: errore,
      collage: richiesta.collage,
      mp4: mp4,
      videoLarghezza: misuraVideo.w,
      videoAltezza: misuraVideo.h,
    );
  }

  /// Pagina [k] con video come MP4 (`_export_video_page`): avanzamento per fotogramma; se fallisce va tra le non
  /// salvate, se si annulla si ferma tutto. In entrambi i casi il file a metà non resta.
  Future<void> _paginaVideo(
    int k,
    int i,
    int totale,
    int fotogrammiStimati,
    Directory cartella,
    List<_Uscita> prodotti,
    List<String> falliti,
  ) async {
    final nome = nomeFilePagina(richiesta.nome, k, estensioneVideo);
    final f = File('${cartella.path}/$nome');
    _segna(FaseEsportazione.foto, indice: i + 1, totale: totale, pagina: k + 1);
    // Prima le foto (senza segnali), poi i fotogrammi uno a uno: la barra scorre sulle prime e segue i secondi
    final base = _barra.fatto;
    final letture = _stimaLetture(k);
    final scrittura = fotogrammiStimati * StimeEsportazione.fotogramma;
    final e = await _barra.attendi(
      esportaVideo(
        s: richiesta.snapshot,
        k: k,
        percorso: f.path,
        cache: cache,
        cartellaProgetto: cartellaProgetto,
        testi: testi,
        annullato: () => _annullato,
        avanzamento: (fatti, n) {
          _segna(
            FaseEsportazione.video,
            indice: i + 1,
            totale: totale,
            pagina: k + 1,
            fotogramma: fatti,
            fotogrammi: n,
          );
          if (n > 0) _barra.raggiungi(base + letture + scrittura * fatti / n);
        },
      ),
      letture + scrittura,
      'video',
    );
    if (e.fatto == null || _annullato) {
      if (f.existsSync()) f.deleteSync(); // Niente MP4 a metà
      throw const _Annullata();
    }
    if (e.fatto == true && f.existsSync()) {
      prodotti.add(_Uscita(nome, f));
      return;
    }
    debugPrint('Esportazione MP4 della pagina ${k + 1}: ${e.errore}');
    if (f.existsSync()) f.deleteSync();
    falliti.add(nome);
  }

  /// Disegna la pagina [k] alla scala di [m] e ne restituisce i pixel RGBA (`paginaW × paginaH × 4`).
  Future<Uint8List> _rendiPagina(
    int k,
    MisureUscita m,
    int i,
    int n,
    double disegno,
  ) async {
    final s = richiesta.snapshot;
    final scala = m.scala.toDouble();
    _segna(FaseEsportazione.foto, indice: i + 1, totale: n, pagina: k + 1);
    final risorse = RisorsePagina(
      cache: cache,
      cartellaProgetto: cartellaProgetto,
    );
    try {
      // Ogni foto letta fa un passo; tra l'una e l'altra la barra scorre per il tempo previsto
      final base = _barra.fatto;
      final letture = _stimaLetture(k);
      var lette = 0;
      await _barra.attendi(
        risorse.preparaEsportazione(
          s,
          k,
          scala,
          annullato: () => _annullato,
          fotoPronta: () => _barra.raggiungi(
            base + math.min(++lette * StimeEsportazione.foto, letture),
          ),
        ),
        letture,
        'foto',
      );
      _controlla();
      _segna(FaseEsportazione.pagina, indice: i + 1, totale: n, pagina: k + 1);
      return await _barra.attendi(_disegna(k, m, risorse), disegno, 'disegno');
    } finally {
      // Gli originali letti per questa pagina si liberano subito, prima della prossima
      risorse.termina();
    }
  }

  /// Disegna la pagina [k] a pezzi di [latoPezzo] (lato massimo di una texture) e li unisce in un solo RGBA.
  Future<Uint8List> _disegna(
    int k,
    MisureUscita m,
    RisorsePagina risorse,
  ) async {
    final s = richiesta.snapshot;
    final scala = m.scala.toDouble();
    final out = Uint8List(m.paginaW * m.paginaH * 4);
    final opzioni = OpzioniDisegno(testi: testi, esportazione: true);
    for (var y0 = 0; y0 < m.paginaH; y0 += latoPezzo) {
      for (var x0 = 0; x0 < m.paginaW; x0 += latoPezzo) {
        _controlla();
        final tw = math.min(latoPezzo, m.paginaW - x0);
        final th = math.min(latoPezzo, m.paginaH - y0);
        final rec = ui.PictureRecorder();
        final canvas = ui.Canvas(rec)
          ..translate(-x0.toDouble(), -y0.toDouble());
        disegnaPagina(canvas, s, k, risorse, opzioni, scala: scala);
        final pic = rec.endRecording();
        final img = await pic.toImage(tw, th);
        pic.dispose();
        final dati = await img.toByteData(
          format: ui.ImageByteFormat.rawStraightRgba,
        );
        img.dispose();
        final px = dati!.buffer.asUint8List(
          dati.offsetInBytes,
          dati.lengthInBytes,
        );
        for (var y = 0; y < th; y++) {
          out.setRange(
            ((y0 + y) * m.paginaW + x0) * 4,
            ((y0 + y) * m.paginaW + x0 + tw) * 4,
            px,
            y * tw * 4,
          );
        }
      }
    }
    return out;
  }

  /// Tipo di lavoro per la taratura della barra: PNG e JPG si codificano a velocità diverse.
  static String _tipoCodifica(bool jpg) => jpg ? 'jpg' : 'png';

  /// Consegna i file alla destinazione, nell'ordine delle pagine.
  Future<void> _consegna(
    List<_Uscita> prodotti,
    List<String> salvati,
    bool jpg,
  ) async {
    if (prodotti.isEmpty) return;
    final n = prodotti.length;
    // La consegna occupa la coda della barra, divisa tra i file pronti (quelli non riusciti non arrivano qui)
    final base = _barra.fatto;
    final quota = (_barra.totale - base) / n;
    switch (richiesta.destinazione) {
      case Destinazione.galleria:
        // Date crescenti, l'ultima è adesso: nella galleria le pagine restano in sequenza per il carosello
        final fine = _adesso();
        for (var i = 0; i < n; i++) {
          _controlla();
          _segna(FaseEsportazione.consegna, indice: i + 1, totale: n);
          final u = prodotti[i];
          final data = fine.subtract(Duration(seconds: n - 1 - i));
          Future<void> salva() async {
            if (u.video) {
              await consegna.salvaVideoInGalleria(u.file, u.nome, data);
            } else {
              await consegna.salvaInGalleria(
                await u.file.readAsBytes(),
                u.nome,
                data,
              );
            }
          }

          await _barra.attendi(salva(), quota, 'consegna');
          salvati.add(u.nome);
        }
      case Destinazione.condividi:
        _controlla();
        _segna(FaseEsportazione.consegna, indice: 1, totale: n);
        // Il foglio Condividi resta aperto finché l'utente sceglie: la barra non scorre mentre aspetta lui
        _barra.raggiungi(_barra.totale);
        await consegna.condividi([for (final u in prodotti) u.file], jpg);
        salvati.addAll([for (final u in prodotti) u.nome]);
      case Destinazione.file:
        for (var i = 0; i < n; i++) {
          _controlla();
          _segna(FaseEsportazione.consegna, indice: i + 1, totale: n);
          final u = prodotti[i];
          final fatto = await consegna.salvaInFile(
            u.nome,
            await u.file.readAsBytes(),
            u.video ? mimeVideo : mimeImmagine(jpg),
          );
          // Il selettore di sistema è stato chiuso senza scegliere: si smette qui
          if (!fatto) throw const _Annullata();
          salvati.add(u.nome);
          // Il selettore aspetta l'utente: il file conta per intero quando è salvato, senza scorrere prima
          _barra.raggiungi(base + quota * (i + 1));
        }
    }
    _segna(FaseEsportazione.consegna, indice: n, totale: n);
    _barra.raggiungi(_barra.totale);
  }
}
