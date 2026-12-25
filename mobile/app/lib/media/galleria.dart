/// Collegamento alla galleria del telefono (piano §9): MediaStore su Android, PHAsset su iOS, tramite
/// `photo_manager` (fluttercandies, Apache-2.0, mantenuto, Android + iOS, identificativi stabili).
///
/// Le foto restano dove sono: il progetto ne salva l'identificativo (`asset`), mai una copia. Il permesso si
/// chiede solo al primo «Aggiungi foto»; con l'accesso parziale («solo le foto selezionate» di Android 14+ e iOS)
/// l'app lavora con quelle concesse e offre «Scegli altre foto».
library;

import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:photo_manager/photo_manager.dart';
import 'package:scrl_engine/scrl_engine.dart';

/// Accesso alla galleria concesso dall'utente.
enum AccessoGalleria {
  /// Tutte le foto e i video.
  completo,

  /// Solo quelle scelte dall'utente (si possono aggiungere con «Scegli altre foto»).
  parziale,

  /// Nessun accesso: si ripiega sul selettore di sistema con copia in `media/`.
  negato,

  /// Non ancora chiesto.
  daChiedere,
}

/// L'utente non ha dato accesso alla galleria: non si può salvare lì.
class AccessoGalleriaNegato implements Exception {
  const AccessoGalleriaNegato();
  @override
  String toString() => 'Accesso alla galleria negato';
}

/// Elemento della galleria, con l'identificativo stabile da salvare nel progetto.
class ElementoGalleria {
  final AssetEntity entita;
  const ElementoGalleria(this.entita);

  bool get video => entita.type == AssetType.video;

  /// Data della foto, null se il sistema non ne dà nessuna. `photo_manager` dà quella di scatto o, se manca, quella
  /// di arrivo sul telefono: una data di modifica più vecchia è più vicina al vero (vedi l'ordine in [Galleria]).
  DateTime? get data {
    final creata = entita.createDateSecond ?? 0;
    final modificata = entita.modifiedDateSecond ?? 0;
    final s = Platform.isAndroid && modificata > 0 && modificata < creata
        ? modificata
        : creata;
    return s == 0 ? null : DateTime.fromMillisecondsSinceEpoch(s * 1000);
  }

  /// Riferimento da scrivere nel `.scrlproj` (campo solo mobile `asset`).
  MediaAsset get riferimento => MediaAsset(
    platform: Galleria.piattaforma,
    id: entita.id,
    name: entita.title ?? '',
  );
}

/// Cartella della galleria: su Android una cartella del telefono (Camera, Screenshots, WhatsApp Images…), su iOS un
/// album. [tutte] le comprende tutte.
@immutable
class CartellaGalleria {
  const CartellaGalleria({required this.id, required this.nome});

  final String id;

  /// Nome come lo dà il telefono (vuoto per [tutte], che ha un nome tradotto).
  final String nome;

  static const CartellaGalleria tutte = CartellaGalleria(id: '', nome: '');

  bool get eTutte => id.isEmpty;

  /// Cartella delle foto scattate col telefono: va in cima all'elenco.
  bool get eFotocamera => nome.toLowerCase() == 'camera';

  @override
  bool operator ==(Object other) =>
      other is CartellaGalleria && other.id == id && other.nome == nome;

  @override
  int get hashCode => Object.hash(id, nome);
}

class Galleria {
  const Galleria();

  /// Piattaforma scritta in `asset.platform`: un collegamento vale solo sulla stessa piattaforma.
  static String get piattaforma => Platform.isIOS ? 'ios' : 'android';

  static const _opzioni = PermissionRequestOption(
    androidPermission: AndroidPermission(
      type: RequestType.common,
      mediaLocation: false,
    ),
  );

  static AccessoGalleria _da(PermissionState s) => switch (s) {
    PermissionState.authorized => AccessoGalleria.completo,
    PermissionState.limited => AccessoGalleria.parziale,
    PermissionState.notDetermined => AccessoGalleria.daChiedere,
    _ => AccessoGalleria.negato,
  };

  /// Stato attuale, senza chiedere niente.
  Future<AccessoGalleria> stato() async =>
      _da(await PhotoManager.getPermissionState(requestOption: _opzioni));

  /// Chiede il permesso (mostra la finestra di sistema solo se non è già stato deciso).
  Future<AccessoGalleria> chiedi() async =>
      _da(await PhotoManager.requestPermissionExtend(requestOption: _opzioni));

  /// Impostazioni dell'app, dove si può concedere il permesso dopo averlo negato.
  Future<void> apriImpostazioni() => PhotoManager.openSetting();

  /// Accesso parziale: riapre la scelta di sistema per aggiungere altre foto.
  Future<void> scegliAltre() =>
      PhotoManager.presentLimited(type: RequestType.common);

  /// Data di scatto su Android. Chi non ce l'ha (immagini delle chat, schermate, e anche foto con l'EXIF ma copiate
  /// da un altro telefono: Android non si fida) prende la più vecchia tra data di modifica e data di arrivo.
  /// La sola `date_added` non basta: dopo un cambio di telefono è uguale per tutte le foto copiate.
  static const _dataScattoAndroid =
      'coalesce(nullif(datetaken/1000,0),'
      'min(nullif(date_modified,0),date_added),date_added)';

  /// Il telefono ha rifiutato [_dataScattoAndroid]: si ordina per data di arrivo.
  static bool _soloDataArrivo = false;

  static PMFilter _filtro(
    bool recentiPrima, {
    String dove = '',
  }) => CustomFilter.sql(
    where: dove,
    orderBy: [
      OrderByItem(
        Platform.isAndroid && !_soloDataArrivo
            ? _dataScattoAndroid
            : CustomColumns.base.createDate,
        !recentiPrima,
      ),
      // A pari data (raffiche, foto copiate insieme) l'ordine resta sempre lo stesso da una pagina all'altra
      if (Platform.isAndroid) OrderByItem(CustomColumns.base.id, !recentiPrima),
    ],
  );

  static Future<T> _conRipiego<T>(Future<T> Function() leggi) async {
    try {
      return await leggi();
    } on PlatformException {
      if (!Platform.isAndroid || _soloDataArrivo) rethrow;
      _soloDataArrivo = true;
      try {
        return await leggi();
      } on PlatformException {
        // Non era colpa dell'ordine
        _soloDataArrivo = false;
        rethrow;
      }
    }
  }

  /// Le immagini nella radice della memoria hanno una cartella senza nome, e `photo_manager` si ferma lì senza dare
  /// neanche le altre: si vedono solo in [CartellaGalleria.tutte]. (1 = immagini, 3 = video: con una condizione
  /// propria il pacchetto non aggiunge più la sua sul tipo.)
  static const _conNomeAndroid =
      '(media_type=1 OR media_type=3) AND bucket_display_name IS NOT NULL';

  static AssetPathEntity _percorso(CartellaGalleria c, bool recentiPrima) =>
      AssetPathEntity(
        id: c.id,
        name: c.nome,
        filterOption: _filtro(recentiPrima),
      );

  /// Cartelle con almeno una foto o un video ([CartellaGalleria.tutte] esclusa): prima la fotocamera, poi in ordine
  /// alfabetico.
  Future<List<CartellaGalleria>> cartelle() async {
    final l = await _conRipiego(
      () => PhotoManager.getAssetPathList(
        hasAll: false,
        type: RequestType.common,
        filterOption: _filtro(
          true,
          dove: Platform.isAndroid ? _conNomeAndroid : '',
        ),
      ),
    );
    return [
      for (final p in l)
        // Su iOS `albumType` 2 è una cartella di album: non contiene foto
        if (!p.isAll && p.albumType == 1)
          CartellaGalleria(id: p.id, nome: p.name),
    ]..sort((a, b) {
      if (a.eFotocamera != b.eFotocamera) return a.eFotocamera ? -1 : 1;
      final n = a.nome.toLowerCase().compareTo(b.nome.toLowerCase());
      return n != 0 ? n : a.id.compareTo(b.id);
    });
  }

  /// Dove sta [cartella] sul telefono («Pictures/Viaggi»), per distinguere due cartelle con lo stesso nome.
  /// Null se il sistema non lo dice (iOS).
  Future<String?> posizione(CartellaGalleria cartella) =>
      _percorso(cartella, true).relativePathAsync;

  /// Numero di foto e video in [cartella].
  Future<int> quante(CartellaGalleria cartella) => _conRipiego(
    () => cartella.eTutte
        ? PhotoManager.getAssetCount(
            type: RequestType.common,
            filterOption: _filtro(true),
          )
        : _percorso(cartella, true).assetCountAsync,
  );

  /// Foto e video di [cartella] in ordine di data di scatto, a pagine di [perPagina].
  Future<List<ElementoGalleria>> elenco({
    int pagina = 0,
    int perPagina = 60,
    CartellaGalleria cartella = CartellaGalleria.tutte,
    bool recentiPrima = true,
  }) async {
    final l = await _conRipiego(
      () => cartella.eTutte
          ? PhotoManager.getAssetListPaged(
              page: pagina,
              pageCount: perPagina,
              type: RequestType.common,
              filterOption: _filtro(recentiPrima),
            )
          : _percorso(
              cartella,
              recentiPrima,
            ).getAssetListPaged(page: pagina, size: perPagina),
    );
    return [for (final e in l) ElementoGalleria(e)];
  }

  /// Miniatura quadrata per la griglia di scelta (null se il sistema non riesce a farla).
  Future<Uint8List?> miniatura(AssetEntity e) async {
    try {
      return await e.thumbnailDataWithSize(const ThumbnailSize.square(240));
    } catch (_) {
      return null;
    }
  }

  /// Elemento collegato, o null se non esiste più (cancellato, o non più concesso con l'accesso parziale).
  Future<AssetEntity?> entita(MediaAsset a) async {
    if (a.platform != piattaforma) return null;
    try {
      return await AssetEntity.fromId(a.id);
    } catch (_) {
      return null;
    }
  }

  /// Controllo all'apertura del progetto: il collegamento esiste ancora.
  Future<bool> esiste(MediaAsset a) async => await entita(a) != null;

  /// Versione ridotta (JPEG) col lato lungo [lato], decodificata e ruotata dal sistema in sRGB.
  /// Per i video è il primo fotogramma.
  Future<Uint8List?> ridotta(AssetEntity e, int lato) {
    final s = e.orientatedSize;
    final lungo = s.width > s.height ? s.width : s.height;
    final k = lungo > 0 && lungo > lato ? lato / lungo : 1.0;
    final w = (s.width * k).round().clamp(1, 1 << 14);
    final h = (s.height * k).round().clamp(1, 1 << 14);
    // Misure come appare la foto: Glide (Android) e PHImageManager (iOS) tengono conto della rotazione
    return e.thumbnailDataWithSize(ThumbnailSize(w, h), quality: 92);
  }

  /// File originale (solo per leggerlo, mai copiarlo nel progetto).
  Future<File?> originale(AssetEntity e) => e.originFile;

  /// Toglie le copie temporanee che il sistema ha fatto per darci gli originali (`originFile` su Android 10+).
  Future<void> pulisciTemporanei() async {
    try {
      await PhotoManager.clearFileCache();
    } on Exception {
      // Non è essenziale: lo spazio si libera da solo con la cache dell'app
    }
  }

  /// Ricerca automatica per nome (piano §6, «Foto mancanti»): scorre la galleria, dalle foto più recenti, e
  /// raccoglie gli elementi il cui nome file coincide (senza badare alle maiuscole) con uno di [nomi].
  /// Con più elementi dallo stesso nome restano tutti, nell'ordine di scoperta: sceglie chi chiama.
  /// [progresso] riceve quanti elementi ha guardato; [annullato] si controlla a ogni pagina.
  /// Si ferma quando li ha trovati tutti o dopo [massimo] elementi (come `MAX_SCAN_FILES` del desktop).
  Future<Map<String, List<ElementoGalleria>>> cercaPerNome(
    Set<String> nomi, {
    int massimo = 50000,
    void Function(int guardati)? progresso,
    bool Function()? annullato,
  }) async {
    final cercati = {for (final n in nomi) n.toLowerCase()};
    final trovati = <String, List<ElementoGalleria>>{};
    if (cercati.isEmpty) return trovati;
    final percorsi = await PhotoManager.getAssetPathList(
      type: RequestType.common,
      onlyAll: true,
    );
    if (percorsi.isEmpty) return trovati;
    final tutte = percorsi.first;
    const pagina = 200;
    var guardati = 0;
    for (var p = 0; guardati < massimo; p++) {
      if (annullato?.call() ?? false) break;
      final l = await tutte.getAssetListPaged(page: p, size: pagina);
      for (final e in l) {
        // Su iOS il nome non è nei dati letti in blocco: si chiede a parte
        final nome = (e.title ?? (Platform.isIOS ? await e.titleAsync : ''))
            .toLowerCase();
        if (cercati.contains(nome)) {
          trovati.putIfAbsent(nome, () => []).add(ElementoGalleria(e));
        }
      }
      guardati += l.length;
      progresso?.call(guardati);
      if (l.length < pagina || trovati.length == cercati.length) break;
    }
    return trovati;
  }

  /// Sorgente per `scrl_video` (URI `content://` su Android).
  Future<String?> sorgenteVideo(AssetEntity e) async {
    if (Platform.isAndroid) return (await e.getMediaUrl());
    return (await e.originFile)?.path;
  }

  /// Album della galleria dove finiscono le esportazioni (piano §11).
  static const String album = 'ScrolleR Studio';

  /// Salva l'immagine [dati] in galleria, nell'album [album] (su Android la cartella `Pictures/ScrolleR Studio`).
  /// [data] è la data di creazione: le pagine di un carosello si salvano con date crescenti, così restano in
  /// sequenza. Chiede il permesso solo se serve; lancia [AccessoGalleriaNegato] se è negato.
  Future<void> salvaImmagine(
    Uint8List dati,
    String nomeFile, {
    required DateTime data,
  }) async {
    var accesso = await stato();
    if (accesso == AccessoGalleria.daChiedere ||
        accesso == AccessoGalleria.negato) {
      accesso = await chiedi();
    }
    if (accesso == AccessoGalleria.negato) {
      throw const AccessoGalleriaNegato();
    }
    final e = await PhotoManager.editor.saveImage(
      dati,
      filename: nomeFile,
      title: nomeFile,
      relativePath: Platform.isAndroid ? 'Pictures/$album' : null,
      creationDate: data,
    );
    if (Platform.isIOS) await _inAlbumIos(e);
  }

  /// Salva l'MP4 [file] in galleria, nello stesso album delle immagini (così le pagine di un carosello restano
  /// insieme e in ordine). Stesse regole di [salvaImmagine] per il permesso.
  Future<void> salvaVideo(
    File file,
    String nomeFile, {
    required DateTime data,
  }) async {
    var accesso = await stato();
    if (accesso == AccessoGalleria.daChiedere ||
        accesso == AccessoGalleria.negato) {
      accesso = await chiedi();
    }
    if (accesso == AccessoGalleria.negato) {
      throw const AccessoGalleriaNegato();
    }
    final e = await PhotoManager.editor.saveVideo(
      file,
      title: nomeFile,
      relativePath: Platform.isAndroid ? 'Pictures/$album' : null,
      creationDate: data,
    );
    if (Platform.isIOS) await _inAlbumIos(e);
  }

  /// iOS: l'immagine nasce tra gli «Recenti»; la si mette anche nell'album, che si crea la prima volta.
  Future<void> _inAlbumIos(AssetEntity e) async {
    try {
      final tutti = await PhotoManager.getAssetPathList(
        type: RequestType.image,
      );
      var a = tutti.where((p) => p.name == album && !p.isAll).firstOrNull;
      a ??= await PhotoManager.editor.darwin.createAlbum(album);
      if (a != null) {
        await PhotoManager.editor.copyAssetToPath(asset: e, pathEntity: a);
      }
    } catch (_) {
      // L'album è un di più: l'immagine è comunque salvata in galleria
    }
  }
}
