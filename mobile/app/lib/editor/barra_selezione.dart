/// Passo 03 Modifica con un elemento selezionato (ridisegno R4, al posto della barra a due livelli): in cima ✕ e il
/// nome di ciò che è selezionato, sotto le tessere dei suoi strumenti a colonne di due che scorrono di lato.
/// - Foto: Ritaglia, Scambia, Inquadra, Ruota, Filtri, Regola, Cornice, Effetti, Ombra, Sagoma, Libera; i video in più
///   Riproduci, Taglia, Copertina, Audio, Sottotitoli (e niente colori né sagoma).
/// - Testo: Scrivi, Carattere, Dimensione, Formato, Spaziatura, Colore, Contorno, Etichetta, Ombra, Opacità.
/// - Forma: Tipo, Riempimento, Bordo, Angoli, Opacità, Ruota.
/// - Sottotitoli: Sottotitoli, Larghezza, gli strumenti del testo e Traduzione.
/// - Sempre Elimina (il cestino in cima), Seleziona più, Duplica, Disponi e Altro. Con più elementi vengono per primi i
///   comandi per cui si scelgono insieme: Scambia (due foto), Gruppo, Disponi.
/// Gruppo, Disponi e Altro mostrano le loro tessere al posto delle altre, con ‹ (e il nome del gruppo) per tornare;
/// anche il gesto «indietro» di sistema ci torna. Chiuso uno strumento con ✓ o ✕ si torna qui, nello stesso gruppo.
/// Il gruppo aperto lo tiene la zona inferiore dell'editor, così resta mentre uno strumento è aperto.
library;

import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';
import 'package:scrl_engine/scrl_engine.dart' hide Rect;

import '../export/consegna.dart';
import '../export/sagoma_png.dart';
import '../l10n/app_localizations.dart';
import '../media/cache_media.dart' show chiaveMedia;
import '../settings/registro_errori.dart';
import '../theme/tokens.dart';
import 'indietro.dart';
import 'mancanti_ui.dart';
import 'menu_pressione_lunga.dart';
import 'pagina_ritaglio.dart';
import 'pagina_sottotitoli.dart';
import 'passi.dart';
import 'stato.dart';
import 'widget_comuni.dart';

/// Una tessera del passo Modifica: uno strumento ([onTap] agisce o apre il suo pannello), una tessera fatta a parte
/// ([tessera]) o un gruppo (Disponi, Gruppo, Altro, Traduzione) che mostra le sue [voci] al posto delle altre.
class _Voce {
  const _Voce(
    this.chiave,
    this.icona,
    this.etichetta, {
    this.onTap,
    this.voci = const [],
    this.attiva = false,
    this.spenta = false,
    this.colore,
    this.tessera,
    this.breve,
  });

  final String chiave;
  final IconData icona;
  final String etichetta;
  final VoidCallback? onTap;
  final List<_Voce> voci;
  final bool attiva;
  final bool spenta;
  final Color? colore;
  final Widget? tessera;

  /// Vedi [VoceBarra.breve].
  final String? breve;

  bool get gruppo => onTap == null && tessera == null;
}

/// Firma della selezione: quando cambia il tipo di cosa è selezionata, il gruppo aperto non vale più.
String tipoSelezione(StatoEditor s) {
  final sel = s.elementiSelezionati;
  if (sel.isEmpty) return '';
  final foto = sel.whereType<PhotoItem>();
  return [
    if (foto.any((p) => !p.isVideo)) 'f',
    if (foto.any((p) => p.isVideo)) 'v',
    if (sel.any((e) => e is TextItem)) 't',
    if (sel.any((e) => e is ShapeItem)) 's',
    if (sel.any((e) => e is CaptionItem)) 'c',
    if (sel.length > 1) 'm',
  ].join();
}

/// Il nome di ciò che è selezionato, in cima al passo: il tipo dell'elemento o quanti sono.
String nomeSelezione(Testi t, List<CanvasElement> sel) {
  if (sel.length != 1) return t.selElementi(sel.length);
  return switch (sel.first) {
    final PhotoItem p => p.isVideo ? t.catVideo : t.barraFoto,
    TextItem() => t.testo,
    ShapeItem() => t.forma,
    CaptionItem() => t.strSottotitoli,
  };
}

class BarraSelezione extends ConsumerWidget {
  const BarraSelezione({
    super.key,
    required this.categoria,
    required this.onCategoria,
  });

  /// Gruppo aperto (la chiave della sua tessera; null = le tessere dell'elemento).
  final String? categoria;
  final ValueChanged<String?> onCategoria;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final t = Testi.of(context);
    final ctrl = ref.read(editorProvider.notifier);
    final stato = ref.watch(editorProvider);
    final sel = stato.elementiSelezionati;
    final deseleziona = PulsanteIcona(
      key: const ValueKey('barra-deseleziona'),
      icona: Icons.close_rounded,
      etichetta: t.deseleziona,
      onTap: ctrl.deseleziona,
    );
    if (sel.isEmpty) {
      // «Seleziona più» senza niente di scelto: si toccano gli elementi sulla pagina
      return Column(
        children: [
          SizedBox(
            height: MisureScrl.tocco,
            child: Row(
              children: [
                deseleziona,
                Expanded(
                  child: Text(
                    t.selezionaPiuAiuto,
                    style: Theme.of(context).textTheme.bodyMedium,
                  ),
                ),
              ],
            ),
          ),
        ],
      );
    }
    final voci = _voci(context, ref, t, stato);
    // «Aggiungi» (testo, forma, foto, pagina) resta a portata anche con un elemento selezionato: senza, si dovrebbe
    // trovare un punto vuoto della pagina per togliere la selezione
    final aggiungi = categoria == _aggiungi;
    final aperta = aggiungi
        ? _Voce(_aggiungi, Icons.add_rounded, t.barraAggiungi)
        : voci.where((v) => v.gruppo && v.chiave == categoria).firstOrNull;
    final Widget testata;
    if (aperta == null) {
      testata = Row(
        children: [
          deseleziona,
          const SizedBox(width: MisureScrl.spazioPiccolo),
          Expanded(
            child: stato.selezionePiu
                ? _NomeConAiuto(
                    nome: nomeSelezione(t, sel),
                    aiuto: t.selezionaPiuAltri,
                  )
                : EtichettaSezione(nomeSelezione(t, sel)),
          ),
          PulsanteIcona(
            key: const ValueKey('voce-elimina'),
            icona: Icons.delete_outline_rounded,
            etichetta: t.elimina,
            colore: ColoriScrl.pericoloTesto,
            onTap: ctrl.eliminaSelezione,
          ),
          // Uno sull'altro, larghi uguali: il cestino resta fermo e non finisce dove un attimo prima c'era «Aggiungi»
          IndexedStack(
            index: stato.selezionePiu ? 1 : 0,
            alignment: Alignment.centerRight,
            children: [
              TextButton.icon(
                key: const ValueKey('barra-aggiungi'),
                onPressed: () => onCategoria(_aggiungi),
                icon: const Icon(Icons.add_rounded, size: 20),
                label: Text(t.barraAggiungi),
              ),
              TextButton(
                key: const ValueKey('barra-fatto'),
                onPressed: () => ctrl.impostaSelezionePiu(false),
                child: Text(t.fatto),
              ),
            ],
          ),
        ],
      );
    } else {
      testata = Row(
        children: [
          PulsanteIcona(
            key: const ValueKey('barra-indietro'),
            icona: Icons.arrow_back_rounded,
            etichetta: '${t.indietro}, ${aperta.etichetta}',
            onTap: () => onCategoria(null),
          ),
          const SizedBox(width: MisureScrl.spazioPiccolo),
          Expanded(
            child: EtichettaSezione(
              '${nomeSelezione(t, sel)} · ${aperta.etichetta}',
              colore: ColoriScrl.accentoTesto,
            ),
          ),
        ],
      );
    }
    final corpo = Column(
      children: [
        SizedBox(height: MisureScrl.tocco, child: testata),
        const SizedBox(height: MisureScrl.spazioPiccolo),
        Expanded(
          child: FileTessere(
            key: ValueKey('modifica-${aperta?.chiave ?? 'elemento'}'),
            chiaveLista: const ValueKey('modifica-tessere'),
            tessere: aggiungi
                ? PannelloPasso.tessereAggiungi(context, ref, t)
                : [for (final v in aperta?.voci ?? voci) _tessera(v)],
          ),
        ),
      ],
    );
    if (aperta == null) return corpo;
    return RitornoLocale(onIndietro: () => onCategoria(null), child: corpo);
  }

  /// Chiave del gruppo «Aggiungi».
  static const _aggiungi = 'cat-aggiungi';

  Widget _tessera(_Voce v) =>
      v.tessera ??
      TesseraVoce(
        key: ValueKey(v.chiave),
        icona: v.icona,
        etichetta: v.etichetta,
        breve: v.breve,
        attiva: v.attiva,
        spenta: v.spenta,
        colore: v.colore,
        larghezza: null,
        margine: false,
        onTap: v.onTap ?? () => onCategoria(v.chiave),
      );

  List<_Voce> _voci(
    BuildContext context,
    WidgetRef ref,
    Testi t,
    StatoEditor stato,
  ) {
    final ctrl = ref.read(editorProvider.notifier);
    final sel = stato.elementiSelezionati;
    final foto = sel.whereType<PhotoItem>().toList();
    final tutteLibere = foto.isNotEmpty && foto.every((p) => p.free);
    final conColori = foto.any((p) => !p.isVideo);
    final conVideo = foto.any((p) => p.isVideo);
    final videoGira =
        conVideo &&
        foto.any((p) => p.isVideo && stato.videoInRiproduzione.contains(p.uid));
    final testi = sel.whereType<TextItem>().toList();
    final forme = sel.whereType<ShapeItem>().toList();
    final sottotitoli = sel.whereType<CaptionItem>().toList();
    // Gli strumenti di foto, testi e forme valgono quando la selezione è fatta di un solo tipo; con tipi diversi restano
    // i comandi per più elementi (Allinea, Distribuisci, Raggruppa, Blocca…)
    final senzaSottotitoli = sottotitoli.isEmpty;
    final soloFoto =
        testi.isEmpty && forme.isEmpty && senzaSottotitoli && foto.isNotEmpty;
    final soloTesti =
        foto.isEmpty && forme.isEmpty && senzaSottotitoli && testi.isNotEmpty;
    final soloForme =
        foto.isEmpty && testi.isEmpty && senzaSottotitoli && forme.isNotEmpty;
    final soloSottotitoli =
        foto.isEmpty && testi.isEmpty && forme.isEmpty && !senzaSottotitoli;
    // Lo stile su cui lavorano gli strumenti del testo (un testo, o lo stile del blocco di sottotitoli)
    final stileTesto = soloTesti
        ? testi.first
        : (soloSottotitoli ? sottotitoli.first.stile : null);
    // Sottotitoli solo per un video alla volta, e solo dove il telefono sa leggerne l'audio (Android)
    final unVideo = soloFoto && foto.length == 1 && foto.first.isVideo;
    // La sagoma vale per la prima foto (come il ritaglio), mai per un video
    final conSagoma = soloFoto && !foto.first.isVideo;
    final multi = sel.length > 1;
    // Una foto selezionata che non si trova più: «Ricollega» sta in testa
    final mancanteSel = ref
        .watch(mancantiProvider)
        .value
        ?.where((m) => foto.any((p) => chiaveMedia(p) == m.chiave))
        .firstOrNull;
    final inGruppi = selezioneHaGruppi(stato.snapshot, stato.selezione);
    final unGruppo = selezioneEUnGruppo(stato.snapshot, stato.selezione);
    final bloccati = sel.isNotEmpty && sel.every((e) => e.locked);
    final tutteLinee = soloForme && forme.every((f) => f.isLine);
    final conAngoli = soloForme && forme.any((f) => f.kind == 'rect');
    void apri(Strumento s) => ctrl.apriStrumento(s);
    _Voce v(
      String chiave,
      IconData icona,
      String etichetta,
      VoidCallback onTap, {
      bool attiva = false,
      bool spenta = false,
      Color? colore,
      String? breve,
    }) => _Voce(
      chiave,
      icona,
      etichetta,
      breve: breve,
      onTap: onTap,
      attiva: attiva,
      spenta: spenta,
      colore: colore,
    );

    // Disponi: livelli e spostamento, allineamento, distribuzione; per i testi anche Ruota, per le foto Sposta in pagina
    final disponi = _Voce(
      'cat-disponi',
      Icons.open_with_rounded,
      t.strDisponi,
      voci: [
        if (soloTesti)
          v(
            'voce-ruota',
            Icons.rotate_right_rounded,
            t.strRuota,
            () => apri(Strumento.testoRuota),
          ),
        v(
          'voce-disponi',
          Icons.layers_outlined,
          t.dispLivello,
          () => apri(Strumento.disponi),
        ),
        v(
          'voce-allinea',
          Icons.align_horizontal_left_rounded,
          t.strAllinea,
          () => apri(Strumento.allinea),
        ),
        if (multi)
          v(
            'voce-distribuisci',
            Icons.horizontal_distribute_rounded,
            t.strDistribuisci,
            () => apri(Strumento.distribuisci),
          ),
        if (soloFoto)
          v(
            'voce-sposta-pagina',
            Icons.drive_file_move_outlined,
            t.menuSpostaInPagina,
            () => unawaited(mostraMenuElemento(context, soloPagina: true)),
            breve: t.menuSpostaInPaginaBreve,
          ),
      ],
    );
    // Gruppo (più elementi): raggruppa o separa, blocca
    final gruppo = _Voce(
      'cat-gruppo',
      Icons.workspaces_outline,
      t.catGruppo,
      voci: [
        if (!unGruppo)
          v(
            'voce-raggruppa',
            Icons.workspaces_outline,
            t.strRaggruppa,
            ctrl.raggruppaSelezione,
          ),
        if (inGruppi)
          v(
            'voce-separa',
            Icons.workspaces_filled,
            t.strSepara,
            ctrl.separaSelezione,
          ),
        v(
          'voce-blocca',
          bloccati ? Icons.lock_open_rounded : Icons.lock_outline,
          bloccati ? t.strSblocca : t.strBlocca,
          ctrl.bloccaSelezione,
          attiva: bloccati,
        ),
      ],
    );
    // Altro: copia, stile e sagoma (foto), separa (un elemento in un gruppo). Vuoto per i sottotitoli: non compare
    final altro = _Voce(
      'cat-altro',
      Icons.more_horiz_rounded,
      t.catAltro,
      voci: [
        if (!soloSottotitoli)
          v(
            'voce-copia',
            Icons.content_copy_rounded,
            t.menuCopia,
            ctrl.copiaSelezione,
          ),
        if (soloFoto) ...[
          v(
            'voce-copia-stile',
            Icons.colorize_rounded,
            t.strCopiaStile,
            ctrl.copiaStile,
          ),
          v(
            'voce-incolla-stile',
            Icons.format_paint_rounded,
            t.strIncollaStile,
            ctrl.incollaStileCopiato,
            spenta: stato.stileCopiato == null,
          ),
          if (foto.length == 1 && haSagoma(foto.first))
            v(
              'voce-salva-sagoma',
              Icons.download_rounded,
              t.strSalvaSagoma,
              () => unawaited(_salvaSagoma(context, ref, foto.first)),
            ),
          if (foto.any(haSagoma))
            v(
              'voce-togli-sagoma',
              Icons.hide_image_outlined,
              t.strTogliSagoma,
              ctrl.togliSagoma,
              breve: t.strTogliSagomaBreve,
            ),
        ],
        if (!multi && inGruppi)
          v(
            'voce-separa',
            Icons.workspaces_filled,
            t.strSepara,
            ctrl.separaSelezione,
          ),
      ],
    );
    final selezionaPiu = v(
      'voce-seleziona-piu',
      Icons.checklist_rounded,
      t.menuSelezionaPiu,
      () => ctrl.impostaSelezionePiu(!stato.selezionePiu),
      attiva: stato.selezionePiu,
    );
    // Con due foto lo scambio è immediato; con una si tocca poi l'altra sulla pagina
    final dueFoto = foto.length == 2 && sel.length == 2;
    final unaFoto = foto.length == 1 && !multi && stato.puoScambiare;
    final scambia = v(
      'voce-scambia',
      Icons.swap_horiz_rounded,
      t.strScambia,
      dueFoto ? ctrl.scambiaFoto : () => ctrl.iniziaScambio(foto.first.uid),
    );

    return [
      if (soloFoto && mancanteSel != null)
        v(
          'voce-ricollega',
          Icons.link_rounded,
          t.strRicollega,
          () => unawaited(ricollegaUna(context, ref, mancanteSel)),
        ),
      if (dueFoto) scambia,
      if (multi) ...[gruppo, disponi],
      if (soloFoto && conVideo) ...[
        v(
          'voce-riproduci',
          videoGira ? Icons.pause_rounded : Icons.play_arrow_rounded,
          videoGira ? t.videoPausa : t.videoRiproduci,
          ctrl.alternaRiproduzione,
          attiva: videoGira,
        ),
        v(
          'voce-taglia',
          Icons.content_cut_rounded,
          t.strTaglia,
          () => apri(Strumento.videoTaglia),
        ),
        v(
          'voce-copertina',
          Icons.image_outlined,
          t.strCopertina,
          () => apri(Strumento.videoCopertina),
        ),
        _Voce(
          'voce-audio',
          Icons.volume_up_rounded,
          t.strAudio,
          tessera: const _VoceAudio(key: ValueKey('voce-audio')),
        ),
        if (unVideo && sottotitoliDisponibili)
          v(
            'voce-sottotitoli',
            Icons.subtitles_outlined,
            t.strSottotitoli,
            () => unawaited(apriSottotitoli(context, ref, foto.first.uid)),
          ),
      ],
      if (soloFoto) ...[
        v(
          'voce-ritaglia',
          Icons.crop_rounded,
          t.strRitaglia,
          () => unawaited(_ritaglia(context, ref)),
        ),
        if (unaFoto) scambia,
        v(
          'voce-inquadra',
          Icons.center_focus_strong_outlined,
          t.strInquadra,
          () => apri(Strumento.inquadra),
        ),
        v(
          'voce-ruota',
          Icons.rotate_right_rounded,
          t.strRuota,
          () => apri(Strumento.ruota),
        ),
        if (conColori) ...[
          v(
            'voce-filtri',
            Icons.auto_awesome_outlined,
            t.strFiltri,
            () => apri(Strumento.filtri),
          ),
          v(
            'voce-regola',
            Icons.tune_rounded,
            t.strRegola,
            () => apri(Strumento.regola),
          ),
        ],
        v(
          'voce-cornice',
          Icons.rounded_corner_rounded,
          t.strCornice,
          () => apri(Strumento.cornice),
        ),
        selezionaPiu,
        if (conColori)
          v(
            'voce-effetti',
            Icons.auto_fix_high_rounded,
            t.strEffetti,
            () => apri(Strumento.effetti),
          ),
        v(
          'voce-ombra',
          Icons.blur_on_rounded,
          t.strOmbra,
          () => apri(Strumento.ombra),
        ),
        if (conSagoma)
          v(
            'voce-sagoma',
            Icons.gesture_rounded,
            t.ritModoSagoma,
            () => unawaited(_ritaglia(context, ref, sagoma: true)),
          ),
        v(
          'voce-libera',
          tutteLibere ? Icons.grid_view_rounded : Icons.open_with_rounded,
          tutteLibere ? t.inDisposizione : t.libera,
          ctrl.liberaSelezione,
          breve: tutteLibere ? t.inDisposizioneBreve : null,
        ),
      ],
      if (soloSottotitoli) ...[
        if (sottotitoliDisponibili)
          v(
            'voce-sottotitoli',
            Icons.subtitles_outlined,
            t.strSottotitoli,
            () => unawaited(
              apriSottotitoli(context, ref, sottotitoli.first.videoUid),
            ),
          ),
        v(
          'voce-larghezza',
          Icons.width_normal_outlined,
          t.strLarghezza,
          () => apri(Strumento.sottotitoliLarghezza),
        ),
      ],
      if (soloTesti)
        v(
          'voce-scrivi',
          Icons.edit_outlined,
          t.strScrivi,
          () => apri(Strumento.testoModifica),
        ),
      if (stileTesto != null) ...[
        v(
          'voce-carattere',
          Icons.font_download_outlined,
          t.strCarattere,
          () => apri(Strumento.testoCarattere),
        ),
        v(
          'voce-dimensione',
          Icons.format_size_rounded,
          t.strDimensione,
          () => apri(Strumento.testoDimensione),
        ),
        v(
          'voce-formato',
          Icons.format_bold_rounded,
          t.strFormato,
          () => apri(Strumento.testoFormato),
        ),
        v(
          'voce-spaziatura',
          Icons.format_line_spacing_rounded,
          t.strSpaziatura,
          () => apri(Strumento.testoSpaziatura),
        ),
        v(
          'voce-colore',
          Icons.format_color_text_rounded,
          t.parColore,
          () => apri(Strumento.testoColore),
        ),
        v(
          'voce-contorno',
          Icons.border_color_outlined,
          t.strContorno,
          () => apri(Strumento.testoContorno),
        ),
        v(
          'voce-etichetta',
          Icons.label_outline_rounded,
          t.strEtichetta,
          () => apri(Strumento.testoEtichetta),
          attiva: stileTesto.box,
        ),
        v(
          'voce-ombra-testo',
          Icons.blur_on_rounded,
          t.strOmbra,
          ctrl.alternaOmbraTesto,
          attiva: stileTesto.shadow,
        ),
        v(
          'voce-opacita',
          Icons.opacity_rounded,
          t.parOpacita,
          () => apri(Strumento.testoOpacita),
        ),
      ],
      if (soloSottotitoli)
        _Voce(
          'cat-traduzione',
          Icons.translate_rounded,
          t.sotTraduzione,
          voci: [
            v(
              'voce-mostra-traduzione',
              Icons.subtitles_outlined,
              t.sotMostraTraduzione,
              () => ctrl.comandoSottotitoli(
                (c, ctx) =>
                    conTraduzioneVisibile(c, !sottotitoli.first.trShow, ctx),
              ),
              attiva: sottotitoli.first.trShow,
            ),
            v(
              'voce-colore-traduzione',
              Icons.format_color_text_rounded,
              t.parColore,
              () => apri(Strumento.sottotitoliColoreTraduzione),
            ),
            v(
              'voce-dimensione-traduzione',
              Icons.format_size_rounded,
              t.strDimensione,
              () => apri(Strumento.sottotitoliDimensioneTraduzione),
            ),
            v(
              'voce-corsivo-traduzione',
              Icons.format_italic_rounded,
              t.azCorsivo,
              () => ctrl.comandoSottotitoli(
                (c, _) => conCorsivoTraduzione(c, !sottotitoli.first.trItalic),
              ),
              attiva: sottotitoli.first.trItalic,
            ),
          ],
        ),
      if (soloForme) ...[
        v(
          'voce-tipo',
          Icons.category_outlined,
          t.strTipo,
          () => apri(Strumento.formaTipo),
        ),
        if (!tutteLinee)
          v(
            'voce-riempimento',
            Icons.format_color_fill_rounded,
            t.strRiempimento,
            () => apri(Strumento.formaRiempimento),
            breve: t.strRiempimentoBreve,
          ),
        v(
          'voce-bordo',
          Icons.line_weight_rounded,
          tutteLinee ? t.parLinea : t.parBordo,
          () => apri(Strumento.formaBordo),
        ),
        if (conAngoli)
          v(
            'voce-angoli',
            Icons.rounded_corner_rounded,
            t.parAngoli,
            () => apri(Strumento.formaAngoli),
          ),
        v(
          'voce-opacita',
          Icons.opacity_rounded,
          t.parOpacita,
          () => apri(Strumento.formaOpacita),
        ),
        v(
          'voce-ruota',
          Icons.rotate_right_rounded,
          t.strRuota,
          () => apri(Strumento.formaRuota),
        ),
      ],
      if (!soloFoto) selezionaPiu,
      // I sottotitoli non si duplicano: ogni video ne ha un blocco solo
      if (!soloSottotitoli)
        v(
          'voce-duplica',
          Icons.control_point_duplicate_rounded,
          t.duplica,
          ctrl.duplicaSelezione,
        ),
      if (!multi) disponi,
      if (altro.voci.isNotEmpty) altro,
    ];
  }

  /// Ritaglio a schermo intero (con [sagoma] si apre già nel modo «Sagoma»): si apre una pagina nuova e, con ✓, il
  /// ritaglio o la sagoma entrano in cronologia.
  Future<void> _ritaglia(
    BuildContext context,
    WidgetRef ref, {
    bool sagoma = false,
  }) async {
    final ctrl = ref.read(editorProvider.notifier);
    final s = ref.read(sessioneProvider);
    final foto = ctrl.fotoSelezionate;
    if (foto.isEmpty) return;
    final r = await Navigator.of(context).push<RisultatoRitaglio>(
      MaterialPageRoute(
        fullscreenDialog: true,
        builder: (_) =>
            PaginaRitaglio(sessione: s, foto: foto.first, sagoma: sagoma),
      ),
    );
    if (r == null) return;
    final forma = r.sagoma;
    if (forma != null) {
      // La sagoma vale per la foto mostrata nella pagina Ritaglia (come il desktop, una foto alla volta)
      ctrl.applicaSagoma(foto.first.uid, forma, r.morbidezza);
    } else {
      ctrl.applicaRitaglio(r.ritaglio, adattaRiquadro: r.adattaRiquadro);
    }
  }

  /// «Salva PNG»: il soggetto scontornato va in Galleria (album «ScrolleR Studio»). Mentre si prepara c'è
  /// un'attesa con «Annulla»; annullando il risultato non si salva.
  Future<void> _salvaSagoma(
    BuildContext context,
    WidgetRef ref,
    PhotoItem foto,
  ) async {
    final ctrl = ref.read(editorProvider.notifier);
    final s = ref.read(sessioneProvider);
    final consegna = ref.read(consegnaProvider);
    final registro = ref.read(registroErroriProvider);
    final navigator = Navigator.of(context);
    var annullato = false;
    var aperta = true;
    unawaited(
      showDialog<void>(
        context: context,
        barrierDismissible: false,
        builder: (context) => _AttesaSagoma(
          onAnnulla: () {
            annullato = true;
            Navigator.of(context).pop();
          },
        ),
      ).whenComplete(() => aperta = false),
    );
    try {
      final dati = await pngSagoma(foto, s.cache, s.cartella.path);
      if (annullato) return;
      if (dati == null) {
        ctrl.messaggio(MessaggioEditor.sagomaNonSalvata);
        return;
      }
      await consegna.salvaInGalleria(dati, nomePngSagoma(foto), DateTime.now());
      if (!annullato) ctrl.messaggio(MessaggioEditor.sagomaSalvata);
    } catch (e, traccia) {
      registro.registra(e, traccia, contesto: 'Salva sagoma');
      if (!annullato) ctrl.messaggio(MessaggioEditor.sagomaNonSalvata);
    } finally {
      if (aperta && !annullato) navigator.pop();
    }
  }
}

/// In cima al passo con «Seleziona più» acceso: quanti elementi sono scelti e cosa fare.
class _NomeConAiuto extends StatelessWidget {
  const _NomeConAiuto({required this.nome, required this.aiuto});

  final String nome;
  final String aiuto;

  @override
  Widget build(BuildContext context) => FittedBox(
    fit: BoxFit.scaleDown,
    alignment: Alignment.centerLeft,
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        EtichettaSezione(nome),
        Text(aiuto, style: Theme.of(context).textTheme.bodySmall),
      ],
    ),
  );
}

/// Attesa mentre si prepara il PNG della sagoma, con «Annulla».
class _AttesaSagoma extends StatelessWidget {
  const _AttesaSagoma({required this.onAnnulla});

  final VoidCallback onAnnulla;

  @override
  Widget build(BuildContext context) {
    final t = Testi.of(context);
    return PopScope(
      canPop: false,
      child: AlertDialog(
        backgroundColor: ColoriScrl.pannello,
        content: Row(
          children: [
            const SizedBox(
              width: 28,
              height: 28,
              child: CircularProgressIndicator(strokeWidth: 3),
            ),
            const SizedBox(width: MisureScrl.spazio),
            Expanded(
              child: Text(
                t.sagSalvataggio,
                style: Theme.of(context).textTheme.bodyMedium,
              ),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: onAnnulla,
            child: Text(t.sagAnnullaSalvataggio),
          ),
        ],
      ),
    );
  }
}

/// «Audio» del video selezionato (`chk_video_audio`): acceso o spento nell'MP4 esportato, un tocco = un passo.
/// Un video senza traccia audio ha la voce spenta, e il tocco lo dice.
class _VoceAudio extends ConsumerWidget {
  const _VoceAudio({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final t = Testi.of(context);
    final ctrl = ref.read(editorProvider.notifier);
    final risorse = ref.read(sessioneProvider).risorse;
    final video = ref.watch(
      editorProvider.select(
        (s) => s.elementiSelezionati
            .whereType<PhotoItem>()
            .where((p) => p.isVideo)
            .firstOrNull,
      ),
    );
    if (video == null) return const SizedBox.shrink();
    return ListenableBuilder(
      listenable: risorse,
      builder: (context, _) {
        final audio = risorse.infoVideo(video)?.audio ?? false;
        final acceso = audio && !video.muted;
        return TesseraVoce(
          icona: acceso ? Icons.volume_up_rounded : Icons.volume_off_rounded,
          etichetta: t.strAudio,
          attiva: acceso,
          spenta: !audio,
          larghezza: null,
          margine: false,
          onTap: audio
              ? ctrl.alternaAudioVideo
              : () => ctrl.messaggio(MessaggioEditor.videoSenzaAudio),
        );
      },
    );
  }
}
