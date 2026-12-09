/// Animazione all'avvio dell'app: il logo delle tre schede si compone, compare il nome, poi tutto sfuma sulla Home.
///
/// Sta sopra l'app già pronta (la Home si carica sotto, nel frattempo): non ritarda niente. Un tocco la salta;
/// con «Riduci animazioni» del sistema non compare affatto. Solo all'avvio a freddo, mai al ritorno in primo piano.
library;

import 'package:material_ui/material_ui.dart';

import '../l10n/app_localizations.dart';
import '../theme/tokens.dart';

/// Durata intera dell'animazione, uscita compresa.
const Duration durataAvvio = Duration(milliseconds: 1100);

/// Lato del logo nella schermata d'avvio, in dp.
const double _latoLogo = 128;

/// Inizio dell'uscita, in frazione della durata: un tocco salta qui.
const double _inizioUscita = 0.66;

/// Il logo è sparito: poco dopo, da qui, il nero si apre sulla Home.
const double _inizioHome = 0.84;

/// Chiave del velo dell'animazione (per le prove).
const Key chiaveVeloAvvio = ValueKey('velo-avvio');

/// Mostra l'animazione d'avvio sopra [child] e poi la toglie.
class AvvioAnimato extends StatefulWidget {
  const AvvioAnimato({super.key, required this.child});

  final Widget child;

  @override
  State<AvvioAnimato> createState() => _AvvioAnimatoState();
}

class _AvvioAnimatoState extends State<AvvioAnimato>
    with SingleTickerProviderStateMixin {
  late final AnimationController _moto = AnimationController(
    vsync: this,
    duration: durataAvvio,
  )..addStatusListener(_alTermine);
  bool _finito = false;

  // Tempi delle parti, in frazioni della durata intera
  late final Animation<double> _centro = CurvedAnimation(
    parent: _moto,
    curve: const Interval(0, 0.32, curve: Curves.easeOutBack),
  );
  late final Animation<double> _comparsa = CurvedAnimation(
    parent: _moto,
    curve: const Interval(0, 0.16, curve: Curves.easeOut),
  );
  late final Animation<double> _lati = CurvedAnimation(
    parent: _moto,
    curve: const Interval(0.18, 0.48, curve: MotoScrl.curva),
  );
  late final Animation<double> _titolo = CurvedAnimation(
    parent: _moto,
    curve: const Interval(0.36, 0.6, curve: MotoScrl.curva),
  );
  // Il logo parte nel blu dell'icona (continuità col tocco sull'icona) e si accende nell'ambra dell'interfaccia
  late final Animation<double> _colore = CurvedAnimation(
    parent: _moto,
    curve: const Interval(0.3, 0.6, curve: Curves.easeInOut),
  );
  // Uscita in due tempi: prima logo e nome svaniscono sul nero allontanandosi appena; poco dopo il nero si apre
  // sulla Home, che si assesta da poco più piccola. Curve morbide ai due capi, niente strappo finale
  late final Animation<double> _svanisce = CurvedAnimation(
    parent: _moto,
    curve: const Interval(_inizioUscita, 0.8, curve: Curves.easeInOut),
  );
  late final Animation<double> _sfuma = CurvedAnimation(
    parent: _moto,
    curve: const Interval(_inizioHome, 1, curve: Curves.easeInOut),
  );
  late final Animation<double> _assesta = CurvedAnimation(
    parent: _moto,
    curve: const Interval(_inizioHome, 1, curve: MotoScrl.curva),
  );

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_finito || _moto.isAnimating) return;
    if (MediaQuery.disableAnimationsOf(context)) {
      _finito = true;
    } else if (_moto.value == 0) {
      _moto.forward();
    }
  }

  void _alTermine(AnimationStatus stato) {
    if (stato == AnimationStatus.completed && mounted) {
      setState(() => _finito = true);
    }
  }

  /// Un tocco salta subito all'uscita.
  void _salta() {
    // Impostare il valore ferma il controller: si riparte da lì verso la fine
    if (_moto.value < _inizioUscita) _moto.forward(from: _inizioUscita);
  }

  @override
  void dispose() {
    _moto.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final titolo = Testi.of(context).appTitolo;
    // L'albero resta lo stesso prima e dopo (la Home sempre al primo posto dello Stack): finita l'animazione non
    // si ricostruisce niente sotto, si toglie solo il velo
    return Stack(
      fit: StackFit.expand,
      children: [
        AnimatedBuilder(
          animation: _moto,
          builder: (context, home) => Transform.scale(
            scale: _finito ? 1 : 0.96 + 0.04 * _assesta.value,
            child: home,
          ),
          child: widget.child,
        ),
        if (!_finito)
          // Fuori dall'albero dei lettori di schermo: dura un attimo e non dice niente che la Home non dica
          ExcludeSemantics(
            key: chiaveVeloAvvio,
            child: GestureDetector(
              behavior: HitTestBehavior.opaque,
              onTap: _salta,
              child: AnimatedBuilder(
                animation: _moto,
                builder: (context, _) {
                  return Opacity(
                    opacity: 1 - _sfuma.value,
                    child: ColoredBox(
                      color: ColoriScrl.fondo,
                      child: Center(
                        child: Opacity(
                          opacity: 1 - _svanisce.value,
                          child: Transform.scale(
                            scale: 1 + 0.05 * _svanisce.value,
                            child: Column(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                CustomPaint(
                                  size: const Size.square(_latoLogo),
                                  painter: _PittoreLogo(
                                    centro: _centro.value,
                                    comparsa: _comparsa.value,
                                    lati: _lati.value,
                                    colore: Color.lerp(
                                      ColoriScrl.logo,
                                      ColoriScrl.accento,
                                      _colore.value,
                                    )!,
                                  ),
                                ),
                                const SizedBox(height: MisureScrl.spazio),
                                Opacity(
                                  opacity: _titolo.value,
                                  child: Transform.translate(
                                    offset: Offset(0, 10 * (1 - _titolo.value)),
                                    child: Text(
                                      titolo,
                                      textDirection: TextDirection.ltr,
                                      style: const TextStyle(
                                        fontFamily: TestoScrl.famiglia,
                                        fontSize: TestoScrl.grande,
                                        fontWeight: TestoScrl.marcato,
                                        letterSpacing:
                                            TestoScrl.spaziaturaEtichetta,
                                        color: ColoriScrl.testo,
                                        decoration: TextDecoration.none,
                                      ),
                                    ),
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ),
                      ),
                    ),
                  );
                },
              ),
            ),
          ),
      ],
    );
  }
}

/// Il logo del desktop (`icon_pixmap("logo")` in `scrollr/icons.py`), in una griglia di 24 unità: una scheda piena
/// al centro e due più tenui dietro, che durante l'animazione escono ai lati come un carosello che si apre, mentre
/// il colore passa dal blu dell'icona all'ambra dell'interfaccia.
class _PittoreLogo extends CustomPainter {
  const _PittoreLogo({
    required this.centro,
    required this.comparsa,
    required this.lati,
    required this.colore,
  });

  /// Crescita della scheda centrale (0 → 1, può superare 1 per il rimbalzo).
  final double centro;

  /// Opacità della scheda centrale (0 → 1).
  final double comparsa;

  /// Uscita delle schede laterali da dietro quella centrale (0 → 1).
  final double lati;

  /// Colore delle schede, dal blu dell'icona all'ambra dell'interfaccia.
  final Color colore;

  @override
  void paint(Canvas canvas, Size size) {
    canvas.save();
    canvas.scale(size.width / 24, size.height / 24);
    // Schede laterali: partono nascoste sotto quella centrale e scivolano fuori di 5 unità
    if (lati > 0) {
      final spostamento = 5 * (1 - lati);
      final tenue = Paint()..color = colore.withValues(alpha: 0.45 * lati);
      canvas.saveLayer(const Rect.fromLTWH(0, 0, 24, 24), Paint());
      canvas.drawRRect(
        RRect.fromLTRBR(
          1.5 + spostamento,
          6.5,
          9.5 + spostamento,
          17.5,
          const Radius.circular(1.8),
        ),
        tenue,
      );
      canvas.drawRRect(
        RRect.fromLTRBR(
          14.5 - spostamento,
          6.5,
          22.5 - spostamento,
          17.5,
          const Radius.circular(1.8),
        ),
        tenue,
      );
      // Lo stacco attorno alla scheda centrale, come `clear` del desktop (1,4 unità per lato)
      canvas.drawRect(
        const Rect.fromLTWH(6.5 - 1.4, 3.5 - 1.4, 11 + 2.8, 17 + 2.8),
        Paint()..blendMode = BlendMode.clear,
      );
      canvas.restore();
    }
    // Scheda centrale: cresce dal suo centro
    canvas.translate(12, 12);
    canvas.scale(0.6 + 0.4 * centro);
    canvas.translate(-12, -12);
    canvas.drawRRect(
      RRect.fromLTRBR(6.5, 3.5, 17.5, 20.5, const Radius.circular(2.2)),
      Paint()..color = colore.withValues(alpha: comparsa),
    );
    canvas.restore();
  }

  @override
  bool shouldRepaint(_PittoreLogo vecchio) =>
      vecchio.centro != centro ||
      vecchio.comparsa != comparsa ||
      vecchio.lati != lati ||
      vecchio.colore != colore;
}
