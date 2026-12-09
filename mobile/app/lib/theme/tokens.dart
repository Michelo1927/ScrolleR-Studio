/// Token del design system (piano §4.7): l'unico posto dove compaiono colori, misure e durate.
///
/// Aspetto «Camera oscura» (ridisegno, `docs/piano-ridisegno-mobile.md`): nero e grigi neutri senza dominanti
/// (servono a giudicare i colori delle foto) e **un solo accento**, ambra. Nei widget non si scrivono mai esadecimali: si usano questi token.
library;

import 'package:flutter/widgets.dart';

/// Colori dell'interfaccia (solo tema scuro nella v1).
abstract final class ColoriScrl {
  /// Fondo attorno alla pagina: nero, come una camera oscura.
  static const Color fondo = Color(0xFF000000);

  /// Barre superiore e inferiore: tutt'uno con il fondo.
  static const Color barra = Color(0xFF000000);

  /// Superficie dei pannelli che salgono dal basso, un tono sopra il fondo.
  static const Color pannello = Color(0xFF121212);

  /// Pulsanti e tessere.
  static const Color rilievo = Color(0xFF1C1C1C);

  /// Elemento premuto o evidenziato.
  static const Color premuto = Color(0xFF2A2A2A);

  /// Separatori sottili.
  static const Color separatore = Color(0xFF1F1F1F);

  /// Contorni di campi e tessere.
  static const Color bordo = Color(0xFF333333);

  /// Testo principale.
  static const Color testo = Color(0xFFF2F2F2);

  /// Testo secondario.
  static const Color testoSecondario = Color(0xFFA6A6A6);

  /// Testo disattivato.
  static const Color testoSpento = Color(0xFF5E5E5E);

  /// L'unico accento, ambra: azioni principali e selezione.
  static const Color accento = Color(0xFFFFB547);

  /// Testo e icone sopra un riempimento d'accento (`accentoPieno`): scuro, perché l'ambra è chiara.
  static const Color suAccento = Color(0xFF111111);

  /// Azioni distruttive.
  static const Color pericolo = Color(0xFFE34850);

  // Tinte derivate per il contrasto AA (4,5:1 sul testo piccolo, piano §4.7). L'accento resta uno solo, `accento`:
  // selezioni, cursori, bordi e icone. Queste servono solo dove c'è del TESTO: testo colorato sui pannelli
  // (`accentoTesto`, un po' più chiaro) e testo scuro `suAccento` sul riempimento `accentoPieno`.

  /// Accento schiarito: testo e icone colorati con l'accento sui pannelli e sulle tessere (≥ 4,5:1 fino a `premuto`).
  static const Color accentoTesto = Color(0xFFFFC56E);

  /// Riempimento d'accento (pulsanti, pillole) con il testo scuro `suAccento` (≥ 4,5:1).
  static const Color accentoPieno = Color(0xFFFFB547);

  /// Pericolo schiarito, per testo e icone di azioni distruttive sui pannelli.
  static const Color pericoloTesto = Color(0xFFFF868C);

  /// Pericolo scurito, per i pulsanti distruttivi con testo bianco `suPericolo`.
  static const Color pericoloPieno = Color(0xFFC4333C);

  /// Testo e icone sui pulsanti distruttivi (`pericoloPieno`).
  static const Color suPericolo = Color(0xFFFFFFFF);

  /// Segni bianchi sopra le foto e la tela (maniglie, spunte, icone dei video, cornici del ritaglio): non dipendono
  /// dall'accento.
  static const Color bianco = Color(0xFFFFFFFF);

  /// Blu del logo, lo stesso dell'icona dell'app (`THEME["accent"]` del desktop). Solo per l'inizio dell'animazione
  /// d'avvio, che poi passa ad [accento]: non è un accento dell'interfaccia.
  static const Color logo = Color(0xFF2680EB);

  /// Guide di centro.
  static const Color guida = Color(0xFF29D5F5);

  /// Linee di aggancio.
  static const Color aggancio = Color(0xFFFF3DCB);

  /// Fondo scuro semitrasparente delle etichette sopra le foto (durata dei video).
  static const Color veloEtichetta = Color(0xA6000000);

  /// Scacchiera della trasparenza (risultato della sagoma), come `checker_light` / `checker_dark` del desktop.
  static const Color scacchiChiari = Color(0xFFCACACA);
  static const Color scacchiScuri = Color(0xFF9C9C9C);

  /// Velo sulla parte della foto esclusa dal ritaglio o dalla sagoma.
  static const Color veloEscluso = Color(0x96000000);
}

/// Tipografia: Space Grotesk (incluso nell'app, licenza OFL in `assets/fonts/LICENZE.txt`), 3 misure e 2 pesi.
abstract final class TestoScrl {
  /// Carattere dell'interfaccia. Non è tra quelli proposti per i testi del collage (`render/caratteri.dart`).
  static const String famiglia = 'Space Grotesk';

  static const double piccolo = 12;
  static const double normale = 14;
  static const double grande = 17;

  /// Etichette di sezione in maiuscoletto (aspetto «Camera oscura»), con la loro spaziatura.
  static const double etichetta = 11;
  static const double spaziaturaEtichetta = 1.3;

  static const FontWeight regolare = FontWeight.w400;
  static const FontWeight marcato = FontWeight.w600;

  /// Ingrandimento massimo del testo di sistema che l'interfaccia segue.
  static const double scalaMassima = 1.3;
}

/// Misure in dp.
abstract final class MisureScrl {
  static const double barraSuperiore = 48;
  static const double barraInferiore = 64;

  /// Schede dei quattro passi sotto la barra superiore dell'editor.
  static const double schedePassi = 44;

  /// Striscia delle pagine sotto la tela e altezza delle sue miniature.
  static const double strisciaPagine = 60;
  static const double miniaturaPagina = 44;

  /// Pannello del passo aperto (sempre alto uguale: la pagina non salta) e altezza delle sue tessere.
  static const double pannelloPasso = 176;
  static const double tesseraPasso = 64;

  /// Area toccabile minima, anche quando il disegno è più piccolo.
  static const double tocco = 48;

  /// Angoli superiori dei pannelli che salgono dal basso.
  static const double angoloPannello = 16;

  /// Angoli delle tessere.
  static const double angoloTessera = 12;

  /// Angoli delle schede grandi (la scheda «Continua» della Home).
  static const double angoloScheda = 18;

  /// Altezza del pulsante principale di una schermata («Crea nuovo», «Continua», «Crea»).
  static const double pulsanteGrande = 60;

  /// Altezza della miniatura nella scheda «Continua» della Home.
  static const double miniaturaContinua = 240;

  /// Altezza massima di un pannello, in frazione dello schermo.
  static const double pannelloMassimo = 0.4;

  /// Lembo della pagina vicina visibile ai lati della tela.
  static const double lemboPagina = 12;

  static const double spazioPiccolo = 8;
  static const double spazio = 16;
}

/// Movimento: pannelli tra 200 e 250 ms con decelerazione.
abstract final class MotoScrl {
  static const Duration pannello = Duration(milliseconds: 220);
  static const Duration breve = Duration(milliseconds: 150);
  static const Curve curva = Curves.easeOutCubic;

  /// [d] oppure zero se il sistema chiede «riduci animazioni» (piano §4.7).
  static Duration durata(BuildContext context, Duration d) =>
      MediaQuery.disableAnimationsOf(context) ? Duration.zero : d;

  /// Animazione dei fogli dal basso: nessuna se il sistema chiede di ridurre il movimento.
  static AnimationStyle? foglio(BuildContext context) =>
      MediaQuery.disableAnimationsOf(context)
      ? AnimationStyle.noAnimation
      : null;
}

/// Colori rapidi per i contenuti del collage (bordi, forme, testi): `SWATCHES` del desktop. Non sono colori
/// dell'interfaccia, per questo stanno fuori da [ColoriScrl].
abstract final class CampioniScrl {
  static const List<Color> rapidi = [
    Color(0xFFFFFFFF),
    Color(0xFF000000),
    Color(0xFF8E8E93),
    Color(0xFFFF3B30),
    Color(0xFFFF9500),
    Color(0xFFFFCC00),
    Color(0xFF34C759),
    Color(0xFF00C7BE),
    Color(0xFF007AFF),
    Color(0xFF5856D6),
    Color(0xFFAF52DE),
    Color(0xFFFF2D55),
  ];
}
