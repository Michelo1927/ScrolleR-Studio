/// I quattro passi dell'editor (ridisegno «Camera oscura guidata», `docs/piano-ridisegno-mobile.md`):
/// 01 Foto · 02 Impagina · 03 Modifica · 04 Esporta. Le schede stanno sotto la barra superiore; sotto la pagina c'è il
/// pannello del passo aperto, a tessere, da cui si aprono gli strumenti (che tornano qui con ✓ e ✕). Toccare un
/// elemento sulla pagina porta al passo Modifica.
library;

import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';
import 'package:scrl_engine/scrl_engine.dart' hide Rect;

import '../export/passo_esporta.dart';
import '../l10n/app_localizations.dart';
import '../theme/tokens.dart';
import 'barra_selezione.dart';
import 'pagina_panoramica.dart';
import 'pannello_aggiungi.dart';
import 'pannello_disposizione.dart' show nomeDisposizione;
import 'pannello_libreria.dart';
import 'stato.dart';
import 'widget_comuni.dart';

/// Nome del passo [p].
String nomePasso(Testi t, PassoEditor p) => switch (p) {
  PassoEditor.foto => t.passoNomeFoto,
  PassoEditor.impagina => t.passoNomeImpagina,
  PassoEditor.modifica => t.passoNomeModifica,
  PassoEditor.esporta => t.passoNomeEsporta,
};

/// Le quattro schede dei passi. Con uno strumento aperto sono spente: prima si chiude lo strumento con ✕ o ✓.
class SchedePassi extends ConsumerWidget {
  const SchedePassi({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final t = Testi.of(context);
    final passo = ref.watch(editorProvider.select((s) => s.passo));
    // Con uno strumento aperto o mentre si esporta dal passo 04 non si cambia passo
    final libero =
        ref.watch(
          editorProvider.select((s) => s.strumento == Strumento.nessuno),
        ) &&
        !ref.watch(esportazionePassoProvider.select((e) => e.inCorso));
    final ctrl = ref.read(editorProvider.notifier);
    return Container(
      height: MisureScrl.schedePassi,
      decoration: const BoxDecoration(
        color: ColoriScrl.barra,
        border: Border(bottom: BorderSide(color: ColoriScrl.separatore)),
      ),
      padding: const EdgeInsets.symmetric(horizontal: MisureScrl.spazioPiccolo),
      child: Row(
        children: [
          for (final p in PassoEditor.values)
            Expanded(
              child: _SchedaPasso(
                numero: p.index + 1,
                nome: nomePasso(t, p),
                scelta: p == passo,
                onTap: libero ? () => ctrl.toccaPasso(p) : null,
              ),
            ),
        ],
      ),
    );
  }
}

class _SchedaPasso extends StatelessWidget {
  const _SchedaPasso({
    required this.numero,
    required this.nome,
    required this.scelta,
    required this.onTap,
  });

  final int numero;
  final String nome;
  final bool scelta;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final t = Testi.of(context);
    final attiva = onTap != null;
    final colore = scelta
        ? ColoriScrl.testo
        : attiva
        ? ColoriScrl.testoSecondario
        : ColoriScrl.testoSpento;
    final stile = TextStyle(
      fontSize: TestoScrl.etichetta,
      fontWeight: TestoScrl.marcato,
      letterSpacing: TestoScrl.spaziaturaEtichetta,
      color: colore,
    );
    return Semantics(
      button: true,
      selected: scelta,
      enabled: attiva,
      label: t.passoSemantica(numero, nome),
      excludeSemantics: true,
      child: InkWell(
        key: ValueKey('passo-$numero'),
        onTap: onTap,
        child: Container(
          decoration: BoxDecoration(
            border: Border(
              bottom: BorderSide(
                color: scelta ? ColoriScrl.accento : Colors.transparent,
                width: 2,
              ),
            ),
          ),
          alignment: Alignment.center,
          // Il margine tiene staccate due schede vicine anche quando la scritta si rimpicciolisce per starci
          padding: const EdgeInsets.symmetric(horizontal: 6),
          child: FittedBox(
            fit: BoxFit.scaleDown,
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(
                  numero.toString().padLeft(2, '0'),
                  style: stile.copyWith(
                    color: scelta ? ColoriScrl.accentoTesto : colore,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                const SizedBox(width: 4),
                Text(nome.toUpperCase(), style: stile),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// Pannello del passo aperto (nessuno strumento aperto): sempre alto uguale, così passando da un passo all'altro la
/// pagina non salta. La categoria aperta della barra di selezione la tiene la zona inferiore.
class PannelloPasso extends ConsumerWidget {
  const PannelloPasso({
    super.key,
    required this.categoria,
    required this.onCategoria,
  });

  final String? categoria;
  final ValueChanged<String?> onCategoria;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final t = Testi.of(context);
    final passo = ref.watch(editorProvider.select((s) => s.passo));
    final haSelezione = ref.watch(
      editorProvider.select((s) => s.selezione.isNotEmpty || s.selezionePiu),
    );
    final Widget corpo = switch (passo) {
      PassoEditor.foto => const PassoFoto(),
      PassoEditor.impagina => _Impagina(
        tessere: _tessereImpagina(context, ref, t),
      ),
      PassoEditor.modifica when haSelezione => BarraSelezione(
        key: const ValueKey('selezione'),
        categoria: categoria,
        onCategoria: onCategoria,
      ),
      PassoEditor.modifica => Column(
        children: [
          SizedBox(
            height: MisureScrl.tocco,
            child: _Aiuto(t.passoAiutoModifica),
          ),
          const SizedBox(height: MisureScrl.spazioPiccolo),
          Expanded(
            child: FileTessere(
              chiaveLista: const ValueKey('modifica-tessere'),
              tessere: tessereAggiungi(context, ref, t),
            ),
          ),
        ],
      ),
      PassoEditor.esporta => const PassoEsporta(),
    };
    return SizedBox(
      key: ValueKey('pannello-passo-${passo.name}'),
      height: MisureScrl.pannelloPasso,
      child: corpo,
    );
  }

  static Widget _tessera(
    String chiave,
    IconData icona,
    String etichetta,
    VoidCallback onTap, {
    bool attiva = false,
    String? breve,
  }) => TesseraVoce(
    key: ValueKey(chiave),
    icona: icona,
    etichetta: etichetta,
    breve: breve,
    attiva: attiva,
    larghezza: null,
    margine: false,
    onTap: onTap,
  );

  /// Le tessere del passo Impagina, nell'ordine in cui si leggono (a colonne di due).
  List<Widget> _tessereImpagina(BuildContext context, WidgetRef ref, Testi t) {
    final ctrl = ref.read(editorProvider.notifier);
    final sessione = ref.read(sessioneProvider);
    final guide = ref.watch(editorProvider.select((s) => s.mostraGuide));
    final aggancio = ref.watch(editorProvider.select((s) => s.aggancioAttivo));
    final snap = ref.watch(editorProvider.select((s) => s.snapshot));
    final reel = snap.canvas.projectType == 'reel';
    final cross = Scene(snap, sessione.ctx).canvasMode;
    return [
      _tessera(
        'passo-disposizione',
        Icons.dashboard_outlined,
        t.parDisposizione,
        () => ctrl.apriStrumento(Strumento.disposizione),
      ),
      _tessera(
        'passo-pagine',
        Icons.view_carousel_outlined,
        t.barraPagine,
        () => ctrl.apriStrumento(Strumento.pagine),
      ),
      _tessera(
        'stile-sfondo',
        Icons.wallpaper_rounded,
        t.stileSfondo,
        () => ctrl.apriStrumento(Strumento.sfondo),
      ),
      _tessera(
        'passo-rimescola',
        Icons.shuffle_rounded,
        t.rimescola,
        ctrl.rimescola,
      ),
      _tessera(
        'stile-numeri',
        Icons.pin_outlined,
        t.stileNumeri,
        () => ctrl.apriStrumento(Strumento.numeriPagina),
        breve: t.stileNumeriBreve,
      ),
      if (!reel)
        _tessera(
          'passo-a-cavallo',
          Icons.view_week_outlined,
          t.dispACavallo,
          () => ctrl.applica(
            toggleCanvasMode(
              ref.read(editorProvider).snapshot,
              LayoutModes.seam,
              sessione.ctx,
            ),
          ),
          attiva: cross == LayoutModes.seam,
        ),
      _tessera(
        'stile-scorri',
        Icons.swipe_rounded,
        t.stileScorri,
        () => ctrl.apriStrumento(Strumento.scorri),
        breve: t.stileScorriBreve,
      ),
      _tessera(
        'passo-formato',
        Icons.aspect_ratio_rounded,
        t.pagFormato,
        () => ctrl.apriStrumento(
          Strumento.pagine,
          scheda: 'pagine-scheda-formato',
        ),
      ),
      _tessera(
        'passo-panoramica',
        Icons.grid_view_rounded,
        t.panoramica,
        () => unawaited(apriPanoramica(context)),
      ),
      _tessera(
        'stile-guide',
        Icons.grid_3x3_rounded,
        t.stileGuide,
        ctrl.alternaGuide,
        attiva: guide,
      ),
      _tessera(
        'stile-aggancio',
        Icons.border_style_rounded,
        t.stileAggancio,
        ctrl.alternaAggancio,
        attiva: aggancio,
      ),
    ];
  }

  /// Le tessere per aggiungere (passo Modifica senza selezione, e «Aggiungi» con un elemento selezionato).
  static List<Widget> tessereAggiungi(
    BuildContext context,
    WidgetRef ref,
    Testi t,
  ) {
    final ctrl = ref.read(editorProvider.notifier);
    return [
      _tessera('aggiungi-testo', Icons.title_rounded, t.testo, ctrl.nuovoTesto),
      _tessera(
        'aggiungi-forma',
        Icons.category_outlined,
        t.forma,
        () => ctrl.apriStrumento(Strumento.formaNuova),
      ),
      _tessera(
        'aggiungi-foto',
        Icons.add_photo_alternate_outlined,
        t.fotoOVideo,
        () => unawaited(aggiungiFotoDalTelefono(context, ref)),
        breve: t.fotoOVideoBreve,
      ),
      _tessera(
        'aggiungi-pagina',
        Icons.note_add_outlined,
        t.paginaNuova,
        ctrl.aggiungiPagina,
        breve: t.paginaNuovaBreve,
      ),
      // Un filtro per tutte le foto del progetto, senza sceglierle una per una
      if (ref.watch(editorProvider.select(_conFoto)))
        _tessera(
          'filtro-tutte',
          Icons.auto_awesome_outlined,
          t.filtroATutte,
          ctrl.filtroATutteLeFoto,
        ),
    ];
  }

  static bool _conFoto(StatoEditor s) => s.snapshot.allElements.any(
    (e) => e is PhotoItem && !e.isVideo && !e.pageLocked,
  );
}

/// Riga d'aiuto del passo, centrata.
class _Aiuto extends StatelessWidget {
  const _Aiuto(this.testo);

  final String testo;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(horizontal: MisureScrl.spazio + 4),
    child: Center(
      child: Text(
        testo,
        textAlign: TextAlign.center,
        maxLines: 2,
        overflow: TextOverflow.ellipsis,
        style: Theme.of(context).textTheme.bodySmall,
      ),
    ),
  );
}

/// Passo Impagina: in cima l'ambito («Solo pagina N» / «Tutte le pagine», con più pagine e senza una disposizione
/// su tutto il progetto), sotto le tessere a colonne di due che scorrono di lato (se ne vedono quattro e mezza, così
/// si capisce che ce ne sono altre).
class _Impagina extends ConsumerWidget {
  const _Impagina({required this.tessere});

  final List<Widget> tessere;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final t = Testi.of(context);
    final ctrl = ref.read(editorProvider.notifier);
    final sessione = ref.read(sessioneProvider);
    final snap = ref.watch(editorProvider.select((s) => s.snapshot));
    final k = ref.watch(editorProvider.select((s) => s.pagina));
    final tutte = ref.watch(editorProvider.select((s) => s.ambitoTutte));
    final n = snap.canvas.numFrames;
    final cross = Scene(snap, sessione.ctx).canvasMode;
    final Widget ambito;
    if (cross != null) {
      ambito = _Aiuto(t.notaTuttoIlProgetto(nomeDisposizione(t, cross)));
    } else if (n > 1) {
      // Le due metà dividono la larghezza; col testo grande la scritta si rimpicciolisce invece di uscire
      Widget meta(String chiave, String testo, bool attivo, bool valore) =>
          Expanded(
            child: FittedBox(
              fit: BoxFit.scaleDown,
              child: ChipParametro(
                key: ValueKey(chiave),
                etichetta: testo,
                attivo: attivo,
                onTap: () => ctrl.impostaAmbito(tutte: valore),
              ),
            ),
          );
      ambito = Padding(
        padding: const EdgeInsets.symmetric(horizontal: MisureScrl.spazio),
        child: Row(
          children: [
            meta('ambito-pagina', t.ambitoPagina(k + 1), !tutte, false),
            const SizedBox(width: MisureScrl.spazioPiccolo),
            meta('ambito-tutte', t.ambitoTutte, tutte, true),
          ],
        ),
      );
    } else {
      ambito = const SizedBox.shrink();
    }
    return Column(
      children: [
        SizedBox(height: MisureScrl.tocco, child: ambito),
        const SizedBox(height: MisureScrl.spazioPiccolo),
        Expanded(
          child: FileTessere(
            chiaveLista: const ValueKey('impagina-tessere'),
            tessere: tessere,
          ),
        ),
      ],
    );
  }
}
