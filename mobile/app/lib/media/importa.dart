/// Foto e video scelti con il selettore di sistema e **copiati** in `media/` del progetto (piano §9). Su Android è
/// quello di Google Foto (ricerca, persone, album, foto nel cloud) ed è la scelta che si apre per prima; su iOS
/// (PHPicker) è il ripiego quando il permesso alla galleria è negato. Non chiede permessi, ma i file scelti non si
/// possono collegare in modo stabile, quindi si copiano.
library;

import 'dart:io';

import 'package:image_picker/image_picker.dart';
import 'package:image_picker_android/image_picker_android.dart';
import 'package:image_picker_platform_interface/image_picker_platform_interface.dart';
import 'package:scrl_engine/scrl_engine.dart' show estensioniVideo;

/// Un file copiato nel progetto: `rel` (= `path`) è relativo alla cartella del progetto, es. `media/foto.jpg`.
class FileImportato {
  final String rel;
  final bool video;
  const FileImportato(this.rel, {required this.video});
}

/// Il file è un video (estensioni del desktop, `VIDEO_EXTS`).
bool eVideo(String nome) {
  final l = nome.toLowerCase();
  return estensioniVideo.any(l.endsWith);
}

/// Nome libero nella cartella (`_unique_name` del desktop): con due file omonimi aggiunge `_2`, `_3`…;
/// [usati] contiene i nomi già presi in minuscolo e riceve quello scelto.
String nomeLibero(String nome, Set<String> usati) {
  final punto = nome.lastIndexOf('.');
  final radice = punto > 0 ? nome.substring(0, punto) : nome;
  final estensione = punto > 0 ? nome.substring(punto) : '';
  var candidato = nome;
  var n = 2;
  while (usati.contains(candidato.toLowerCase())) {
    candidato = '${radice}_$n$estensione';
    n++;
  }
  usati.add(candidato.toLowerCase());
  return candidato;
}

/// Un file da portare nel progetto: dove sta ora e come si chiama.
typedef FileDaImportare = ({String percorso, String nome});

/// Copia [sorgenti] in `media/` di [cartellaProgetto] con nomi liberi. La copia passa dal disco (niente originali
/// in memoria). Con [sposta] i file si spostano, se si può: è immediato anche con i video lunghi.
/// Se un file non si copia (memoria piena) si tolgono anche quelli già arrivati: o tutti o nessuno.
Future<List<FileImportato>> copiaInMedia(
  List<FileDaImportare> sorgenti,
  Directory cartellaProgetto, {
  bool sposta = false,
}) async {
  final media = Directory('${cartellaProgetto.path}/media');
  await media.create(recursive: true);
  final usati = {
    for (final f in media.listSync().whereType<File>())
      f.uri.pathSegments.last.toLowerCase(),
  };
  final out = <FileImportato>[];
  for (final s in sorgenti) {
    final nome = nomeLibero(nomePulito(s.nome), usati);
    final file = File(s.percorso);
    final arrivo = '${media.path}/$nome';
    out.add(FileImportato('media/$nome', video: eVideo(nome)));
    try {
      if (!sposta || !await _spostato(file, arrivo)) await file.copy(arrivo);
    } on FileSystemException {
      await eliminaTemporanei([
        for (final f in out)
          (percorso: '${cartellaProgetto.path}/${f.rel}', nome: f.rel),
      ]);
      rethrow;
    }
  }
  return out;
}

/// Prova a spostare [file]; falso se non si può (è su un altro disco).
Future<bool> _spostato(File file, String arrivo) async {
  try {
    await file.rename(arrivo);
    return true;
  } on FileSystemException {
    return false;
  }
}

/// Nome di file senza cartelle né caratteri vietati su Windows (il progetto può tornare al PC).
String nomePulito(String nome) {
  final base = nome.split(RegExp(r'[/\\]')).last.trim();
  final p = base.replaceAll(RegExp(r'[<>:"|?*\x00-\x1F]'), '_');
  return p.isEmpty ? 'media' : p;
}

/// Selettore di foto del telefono: quello di Google Foto su Android, PHPicker su iOS. Le prove ne usano uno finto.
class SelettoreTelefono {
  const SelettoreTelefono();

  /// Si apre da solo quando si aggiungono foto, prima delle cartelle del telefono (su Android).
  bool get predefinito => Platform.isAndroid;

  /// Apre il selettore (foto e video, più di uno se non [singola]) e rende le copie temporanee dei file scelti,
  /// nell'ordine dato dal sistema. Lista vuota se si chiude senza scegliere; [PlatformException] se un file non si
  /// può leggere (per esempio una foto solo nel cloud, senza rete).
  Future<List<FileDaImportare>> scegli({bool singola = false}) async {
    final sistema = ImagePickerPlatform.instance;
    if (sistema is ImagePickerAndroid) {
      // Da Android 16 è già così; prima, senza dirlo, si aprirebbe la vecchia scelta dei file
      sistema.useAndroidPhotoPicker = true;
    }
    final scelti = singola
        ? [?await ImagePicker().pickMedia(requestFullMetadata: false)]
        : await ImagePicker().pickMultipleMedia(requestFullMetadata: false);
    return [for (final x in scelti) (percorso: x.path, nome: x.name)];
  }
}

/// Su Android il selettore mette ogni copia in una sua cartella, con un UUID per nome.
final RegExp _cartellaTemporanea = RegExp(
  r'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$',
);

/// Elimina le copie temporanee del selettore, con la loro cartella; quelle già spostate o sparite non contano.
Future<void> eliminaTemporanei(List<FileDaImportare> file) async {
  for (final f in file) {
    final copia = File(f.percorso);
    try {
      if (copia.existsSync()) await copia.delete();
      final cartella = copia.parent;
      final nome = cartella.uri.pathSegments.lastWhere((s) => s.isNotEmpty);
      // Senza `recursive`: se dentro c'è altro resta dov'è
      if (_cartellaTemporanea.hasMatch(nome)) await cartella.delete();
    } on FileSystemException {
      // In uso o già sparita: niente da fare
    }
  }
}

/// Apre il selettore di sistema e porta i file scelti nel progetto. Lista vuota se non si sceglie niente.
Future<List<FileImportato>> scegliECopia(Directory cartellaProgetto) async {
  final scelti = await const SelettoreTelefono().scegli();
  try {
    return await copiaInMedia(scelti, cartellaProgetto, sposta: true);
  } finally {
    await eliminaTemporanei(scelti);
  }
}
