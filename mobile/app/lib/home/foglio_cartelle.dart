/// Foglio con le cartelle della galleria (Camera, Screenshots, WhatsApp Images…): copertina, nome e quante foto ci
/// sono. Si apre dalla scelta delle foto.
library;

import 'dart:async';
import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';

import '../l10n/app_localizations.dart';
import '../media/galleria.dart';
import '../theme/tokens.dart';

/// Nome da mostrare: quello del telefono, tradotto solo per «Tutte le foto».
String nomeCartella(Testi t, CartellaGalleria c) =>
    c.eTutte ? t.tutteLeFoto : c.nome;

/// Fa scegliere una cartella tra [cartelle] (con «Tutte le foto» in cima); null se si chiude senza scegliere.
Future<CartellaGalleria?> mostraCartelle(
  BuildContext context, {
  required Galleria galleria,
  required List<CartellaGalleria> cartelle,
  required CartellaGalleria attuale,
}) {
  final voci = [CartellaGalleria.tutte, ...cartelle];
  final quanteColNome = <String, int>{};
  for (final c in cartelle) {
    quanteColNome.update(c.nome.toLowerCase(), (n) => n + 1, ifAbsent: () => 1);
  }
  return showModalBottomSheet<CartellaGalleria>(
    context: context,
    sheetAnimationStyle: MotoScrl.foglio(context),
    isScrollControlled: true,
    useSafeArea: true,
    constraints: BoxConstraints(
      maxHeight: MediaQuery.sizeOf(context).height * 0.75,
    ),
    builder: (context) => SafeArea(
      top: false,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.all(MisureScrl.spazio),
            child: Semantics(
              header: true,
              child: Text(
                Testi.of(context).scegliCartella,
                style: Theme.of(context).textTheme.titleMedium,
              ),
            ),
          ),
          Flexible(
            child: ListView.builder(
              shrinkWrap: true,
              itemCount: voci.length,
              itemBuilder: (context, i) {
                final c = voci[i];
                return _RigaCartella(
                  key: ValueKey('cartella-${c.id}'),
                  galleria: galleria,
                  cartella: c,
                  scelta: c.id == attuale.id,
                  // Due cartelle con lo stesso nome («Sent» di più chat) si distinguono da dove stanno
                  conPosizione: (quanteColNome[c.nome.toLowerCase()] ?? 0) > 1,
                );
              },
            ),
          ),
        ],
      ),
    ),
  );
}

class _RigaCartella extends StatefulWidget {
  const _RigaCartella({
    super.key,
    required this.galleria,
    required this.cartella,
    required this.scelta,
    required this.conPosizione,
  });

  final Galleria galleria;
  final CartellaGalleria cartella;
  final bool scelta;
  final bool conPosizione;

  @override
  State<_RigaCartella> createState() => _RigaCartellaState();
}

class _RigaCartellaState extends State<_RigaCartella> {
  static const double _lato = 52;

  int? _quante;
  String? _posizione;
  Uint8List? _copertina;

  @override
  void initState() {
    super.initState();
    unawaited(_leggi());
  }

  /// Numero e copertina si leggono solo per le righe che si vedono.
  Future<void> _leggi() async {
    final g = widget.galleria;
    try {
      final n = await g.quante(widget.cartella);
      final dove = widget.conPosizione
          ? await g.posizione(widget.cartella)
          : null;
      if (!mounted) return;
      setState(() {
        _quante = n;
        _posizione = dove;
      });
      final l = await g.elenco(perPagina: 1, cartella: widget.cartella);
      if (l.isEmpty || !mounted) return;
      final dati = await g.miniatura(l.first.entita);
      if (mounted) setState(() => _copertina = dati);
    } on Exception catch (e) {
      debugPrint('Cartella non leggibile: $e');
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = Testi.of(context);
    final n = _quante;
    final sotto = [
      if (n != null) t.elementiCartella(n),
      if (_posizione != null) _posizione!.replaceAll(RegExp(r'/+$'), ''),
    ].join(' · ');
    return MergeSemantics(
      child: Semantics(
        button: true,
        selected: widget.scelta,
        child: InkWell(
          onTap: () => Navigator.of(context).pop(widget.cartella),
          child: Padding(
            padding: const EdgeInsets.symmetric(
              horizontal: MisureScrl.spazio,
              vertical: 6,
            ),
            child: Row(
              children: [
                ClipRRect(
                  borderRadius: BorderRadius.circular(MisureScrl.spazioPiccolo),
                  child: SizedBox(
                    width: _lato,
                    height: _lato,
                    child: _copertina == null
                        ? const ColoredBox(
                            color: ColoriScrl.rilievo,
                            child: Icon(
                              Icons.folder_outlined,
                              color: ColoriScrl.testo,
                            ),
                          )
                        : Image.memory(
                            _copertina!,
                            fit: BoxFit.cover,
                            excludeFromSemantics: true,
                          ),
                  ),
                ),
                const SizedBox(width: MisureScrl.spazio),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        nomeCartella(t, widget.cartella),
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          fontSize: TestoScrl.normale,
                          fontWeight: TestoScrl.marcato,
                          color: widget.scelta
                              ? ColoriScrl.accentoTesto
                              : ColoriScrl.testo,
                        ),
                      ),
                      Text(
                        sotto,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: Theme.of(context).textTheme.bodySmall,
                      ),
                    ],
                  ),
                ),
                if (widget.scelta)
                  const Icon(Icons.check_rounded, color: ColoriScrl.accento),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
