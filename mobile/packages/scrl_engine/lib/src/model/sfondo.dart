/// Sfondi della tela: quello comune a tutte le pagine e quelli propri di alcune pagine (`page_bgs` del desktop,
/// `CollageScene.common_background` / `own_background` / `page_background`).
library;

import 'argb.dart';
import 'canvas_state.dart';
import 'elements.dart';
import 'json_read.dart';

/// Campo solo mobile dentro `canvas`: collegamento alla galleria della foto di sfondo (`bg_blur_asset`).
const String campoSfondoAsset = 'bg_blur_asset';

/// Campo solo mobile dentro uno sfondo di pagina: collegamento alla galleria della sua foto sfocata.
const String campoSfondoPaginaAsset = 'blur_asset';

/// Uno sfondo: tinta unita, sfumatura o foto sfocata (con la sua foto: percorso, `rel` e galleria).
class Sfondo {
  final String mode;
  final int color;
  final int color2;
  final String direction;
  final String blurPath;
  final String? blurRel;
  final MediaAsset? blurAsset;
  final int blurAmount;
  final int dim;

  const Sfondo({
    required this.mode,
    required this.color,
    required this.color2,
    required this.direction,
    required this.blurPath,
    required this.blurRel,
    required this.blurAsset,
    required this.blurAmount,
    required this.dim,
  });

  /// Lo stesso sfondo con i campi dati cambiati (quelli che possono essere null passano da una funzione).
  Sfondo copyWith({
    String? mode,
    int? color,
    int? color2,
    String? direction,
    String? blurPath,
    String? Function()? blurRel,
    MediaAsset? Function()? blurAsset,
    int? blurAmount,
    int? dim,
  }) => Sfondo(
    mode: mode ?? this.mode,
    color: color ?? this.color,
    color2: color2 ?? this.color2,
    direction: direction ?? this.direction,
    blurPath: blurPath ?? this.blurPath,
    blurRel: blurRel == null ? this.blurRel : blurRel(),
    blurAsset: blurAsset == null ? this.blurAsset : blurAsset(),
    blurAmount: blurAmount ?? this.blurAmount,
    dim: dim ?? this.dim,
  );

  /// Lo sfondo ha una foto sfocata da caricare (in modo «blur»).
  bool get conFoto =>
      mode == 'blur' &&
      (blurPath.isNotEmpty || blurRel != null || blurAsset != null);

  /// Chiave della foto sfocata pronta: file, sfocatura e scurimento.
  String get chiaveFoto =>
      '$blurPath|$blurRel|${blurAsset?.platform}:${blurAsset?.id}|$blurAmount|$dim';

  @override
  bool operator ==(Object other) =>
      other is Sfondo &&
      other.mode == mode &&
      other.color == color &&
      other.color2 == color2 &&
      other.direction == direction &&
      other.blurPath == blurPath &&
      other.blurRel == blurRel &&
      other.blurAsset?.platform == blurAsset?.platform &&
      other.blurAsset?.id == blurAsset?.id &&
      other.blurAmount == blurAmount &&
      other.dim == dim;

  @override
  int get hashCode => Object.hash(
    mode,
    color,
    color2,
    direction,
    blurPath,
    blurRel,
    blurAsset?.id,
    blurAmount,
    dim,
  );
}

/// Sfondi della tela letti da [CanvasState].
extension SfondiTela on CanvasState {
  /// Sfondi propri delle pagine così come sono nel progetto (`page_bgs`: null = quello comune). Il campo resta
  /// tra quelli che il motore riscrive tali e quali.
  List<Map<String, Object?>?> get pageBgs => [
    for (final v in asList(extra['page_bgs']))
      v is Map && v.isNotEmpty ? asMap(v) : null,
  ];

  /// `common_background`: lo sfondo comune a tutte le pagine.
  Sfondo get sfondoComune => Sfondo(
    mode: bgMode,
    color: bgColor,
    color2: bgColor2,
    direction: bgDirection,
    blurPath: bgBlurPath,
    blurRel: bgBlurRel,
    blurAsset: MediaAsset.fromJson(extra[campoSfondoAsset]),
    blurAmount: bgBlurAmount,
    dim: bgDim,
  );

  /// `own_background`: lo sfondo proprio della pagina [k], così com'è nel progetto (null = usa quello comune).
  Map<String, Object?>? sfondoProprio(int k) {
    final bgs = pageBgs;
    return 0 <= k && k < bgs.length ? bgs[k] : null;
  }

  /// `page_background`: lo sfondo in uso nella pagina [k] (i valori propri non nulli sopra quelli comuni).
  Sfondo sfondoPagina(int k) {
    final c = sfondoComune;
    final own = sfondoProprio(k);
    if (own == null) return c;
    // La foto propria (percorso, `rel` e galleria) vale tutta insieme, come `blur_rel` accanto a `blur_path`
    final path = own['blur_path'];
    final propria = path is String;
    return Sfondo(
      mode: own['mode'] is String ? own['mode']! as String : c.mode,
      color: own['color'] != null ? parseArgb(own['color'], c.color) : c.color,
      color2: own['color2'] != null
          ? parseArgb(own['color2'], c.color2)
          : c.color2,
      direction: own['direction'] is String
          ? own['direction']! as String
          : c.direction,
      blurPath: propria ? path : c.blurPath,
      blurRel: propria ? readStringOrNull(own, 'blur_rel') : c.blurRel,
      blurAsset: propria
          ? MediaAsset.fromJson(own[campoSfondoPaginaAsset])
          : c.blurAsset,
      blurAmount: _intero(own['blur_amount']) ?? c.blurAmount,
      dim: _intero(own['dim']) ?? c.dim,
    );
  }

  /// La pagina [k] ha uno sfondo suo.
  bool haSfondoProprio(int k) => sfondoProprio(k) != null;
}

int? _intero(Object? v) => v is num && v is! bool ? v.toInt() : null;
