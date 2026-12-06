/// «Foto o video» dal telefono (passi Foto e Modifica del ridisegno): le foto scelte nella galleria entrano nella
/// libreria e, nell'ordine, nella pagina corrente (nel passo Foto solo nella libreria, già scelte).
library;

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../home/scelta_foto.dart';
import '../project/crea_progetto.dart';
import 'stato.dart';

/// Apre la scelta delle foto del telefono e mette quelle scelte nella libreria e, con [sullaTela], nella pagina
/// corrente. Rende le chiavi delle voci aggiunte (vuota se non si è scelto niente).
Future<List<String>> aggiungiFotoDalTelefono(
  BuildContext context,
  WidgetRef ref, {
  bool sullaTela = true,
}) async {
  final s = ref.read(sessioneProvider);
  final ctrl = ref.read(editorProvider.notifier);
  final scelte = await Navigator.of(context).push<List<FotoScelta>>(
    MaterialPageRoute(
      builder: (_) => SceltaFotoPage(cartellaPerCopie: () async => s.cartella),
    ),
  );
  if (scelte == null || scelte.isEmpty) return const [];
  for (final f in scelte) {
    s.ricordaMisura(f.chiave, f.w, f.h);
  }
  final voci = [for (final f in scelte) f.voce];
  ctrl.aggiungiAllaLibreria(voci);
  if (sullaTela) ctrl.aggiungiATela(voci);
  return [for (final f in scelte) f.chiave];
}
