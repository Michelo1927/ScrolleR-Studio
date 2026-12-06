# Piano del ridisegno dell'app mobile («Camera oscura guidata»)

Riferimento visivo: la direzione **D** della tela di design (mockup interattivo, dicembre 2026).
Grafica della direzione B (nero, un solo accento ambra, etichette in maiuscoletto, strumenti a tessere) con i
quattro passi guidati della C (01 Foto · 02 Impagina · 03 Modifica · 04 Esporta), **senza togliere nessuna funzione**.

Regole che restano: quelle di `mobile/CLAUDE.md` (colori solo dai token, un solo accento, testi solo dagli `.arb`,
etichette per i lettori di schermo, 48 dp, contrasto AA controllato da `test/fase10_test.dart`, niente scorrimento
verticale nei pannelli degli strumenti, pagina sempre visibile). Il desktop non si tocca.

## R1 · Aspetto, Home, Nuovo progetto

- Token: fondo nero, pannelli e tessere grigio molto scuro, accento ambra (`#FFB547`), testo sull'accento scuro.
  Le coppie di contrasto della prova Fase 10 si aggiornano.
- Etichette di sezione in maiuscoletto spaziato (stile `.cap` del mockup).
- Home: pulsante grande **«Crea nuovo»** (non «carosello»), scheda **«Continua»** col progetto più recente in
  grande, sotto **«Altri progetti»** in elenco con miniatura, tipo (carosello / reel), pagine e data.
  Pressione lunga e ⋯ aprono le azioni di sempre (Rinomina, Duplica, Condividi, Elimina).
- Nuovo progetto: resta in due passi (formato → foto, «Salta» = tela vuota), con le tessere e i colori nuovi.
- Carattere: Space Grotesk (OFL) come font dell'interfaccia, se approvato il file nei `assets`.

## R2 · Telaio dell'editor

- Testata: ‹ Progetti · nome e «Pagina N di M» · Annulla (pressione lunga = cronologia) · Ripeti · Anteprima.
- Sotto la testata le quattro schede dei passi: 01 Foto · 02 Impagina · 03 Modifica · 04 Esporta.
- Striscia delle pagine con miniature vere, «+» e Panoramica.
- Pannello del passo ad altezza fissa sotto la pagina: aprendo uno strumento la pagina non salta;
  gli strumenti si aprono **dentro** il pannello con il piede ✕ · nome · ◐ · ✓ (il telaio `intelaiatura.dart` resta).
- Toccare un elemento sulla tela porta al passo 03 con i suoi strumenti.

Stato (2026-12-05): fatto, non committato. `editor/passi.dart` (schede e pannello del passo, tessere in righe da 4),
`editor/striscia_pagine.dart` (miniature vere a 0,2 pixel per unità), `StatoEditor.passo` e `vaiAlPasso`; tolti i
menu `Strumento.aggiungi` e `Strumento.stile` (le loro voci sono tessere dei passi). In attesa di prova sul Pixel 7.
Provvisorio fino a R3–R5: il passo 01 ha solo Libreria e Dal telefono, il 04 apre il foglio di esportazione di oggi.

## R3 · Passi 01 Foto e 02 Impagina

- 01 Foto: la libreria con scelta multipla (in ordine) e le azioni Dal telefono, Sulla pagina, Foto libera,
  Solo queste, Metti tutte, Ridistribuisci, Svuota tela, Rimuovi.
- 02 Impagina: tessere Disposizione, Spazi, Rimescola, Pagine, Sfondo, Numeri, «Scorri», A cavallo, Formato,
  Guide, Panoramica, A tutte; ambito «Solo pagina N / Tutte le pagine» dove serve.

Stato (2026-12-05): fatto, non committato. Scelte:
- La libreria sta **nel pannello del passo 01** (`PassoFoto` in `editor/pannello_libreria.dart`): niente più
  strumento `Strumento.libreria`. Le foto scelte hanno il numero d'ordine ed entrano in quell'ordine; aggiunte dal
  passo 01 non si selezionano (la selezione porterebbe al passo 03). «Dal telefono» qui aggiunge solo alla libreria,
  già scelte; dal passo 03 le mette anche sulla pagina.
- Passo 02: ambito «Solo pagina N / Tutte le pagine» in cima (`StatoEditor.ambitoTutte`, solo con più pagine e senza
  A cavallo/Scala). Con «Tutte» Rimescola rimescola ogni pagina (un passo solo) e il ✓ di Disposizione e Sfondo copia
  la pagina in vista sulle altre. Al posto della tessera «A tutte» c'è l'ambito (l'azione «A tutte le pagine» resta
  dentro Disposizione e Sfondo).
- Spazi e Formato aprono Disposizione e Pagine sulla scheda giusta (`apriStrumento(…, scheda:)`); A cavallo è un
  interruttore. Le 12 tessere stanno su due file che scorrono di lato.

## R4 · Passo 03 Modifica (al posto della barra a due livelli)

- Senza selezione: Aggiungi Testo, Forma, Foto o video, Pagina; un filtro per tutte le foto.
- Foto: Ritaglia, Inquadra, Ruota, Sagoma, Filtri, Regola, Effetti, Cornice, Ombra, Libera, Disponi, Altro.
- Video: Riproduci, Taglia, Copertina, Audio, Sottotitoli, Ritaglia, Inquadra, Cornice, Ombra, Libera, Disponi, Altro.
- Testo: Scrivi, Carattere, Dimensione, Formato, Spaziatura, Colore, Contorno, Etichetta, Ombra, Opacità, Disponi, Altro.
- Forma: Tipo, Riempimento, Bordo, Angoli, Opacità, Ruota, Disponi, Altro.
- Più elementi: Gruppo e le azioni comuni. Ogni strumento di oggi resta raggiungibile.

Stato (2026-12-06): fatto, non committato. Scelte:
- `BarraSelezione` (`editor/barra_selezione.dart`) occupa tutto il pannello del passo: in cima ✕ e il nome di ciò
  che è selezionato («Foto», «Testo», «3 elementi»), sotto le tessere a colonne di due che scorrono di lato
  (`FileTessere` in `widget_comuni.dart`, la stessa fila di Impagina).
- Disponi, Gruppo, Altro e Traduzione (sottotitoli) sono gruppi: mostrano le loro tessere al posto delle altre, con ‹
  e «Foto · Altro» in cima. Ruota del testo resta in Disponi; Salva PNG e Togli sagoma stanno in Altro.
- «Sagoma» apre Ritaglia già nel modo Sagoma (`PaginaRitaglio(sagoma: true)`), solo per foto (non video).
- «Modifica» del testo si chiama «Scrivi» (dentro il passo Modifica il nome era doppio).
- Senza selezione: Testo, Forma, Foto o video, Pagina e «Filtro a tutte» (sceglie tutte le foto del progetto, non i
  video né le pagine bloccate, e apre Filtri).

## R5 · Passo 04 Esporta

- Tutte le pagine / Questa / Collage, miniature, riga del peso con «Opzioni» (formato, qualità, scala),
  pulsante grande «Salva N immagini in Galleria», poi Condividi e Salva in File; avanzamento nel pulsante.
- Video e reel: le opzioni video di oggi nello stesso posto.

Stato (2026-12-06): fatto, non committato. Scelte:
- `PassoEsporta` (`export/passo_esporta.dart`): modi «Tutte le pagine / Questa pagina / Collage intero», riga del
  peso (formato, scala, misure, MP4 se ci sono video) con «Opzioni», pulsante «Salva N immagini in Galleria»
  («N pagine» con video) e accanto Condividi e Salva in File a sola icona.
- L'avanzamento sta nel pulsante, con «Annulla» al posto degli altri due; il gesto «indietro» annulla; durante il
  lavoro i passi non si cambiano. L'esito resta nella riga del peso finché non si cambia modo o opzioni. Il lavoro
  vive in `esportazionePassoProvider` (con l'editor), così continua anche se il pannello sparisce.
- Le pagine non si scelgono una per una nel passo (si vedono già nella striscia sopra): «Opzioni» apre il foglio
  completo di sempre (miniature da scegliere, formato, qualità, scala, nome dei file, note sui video), da cui si
  esporta come prima. I controlli prima di esportare (foto e originali mancanti, tela vuota, collage troppo grande)
  sono funzioni comuni in `foglio_esporta.dart`.
- Le tessere Esporta questa, Anteprima e Panoramica del passo provvisorio sono tolte: «Questa pagina» è un modo,
  Anteprima sta nella testata, Panoramica nella striscia delle pagine.

Ogni fase si chiude con `flutter analyze --fatal-infos`, `flutter test` aggiornati e una prova sul Pixel 7
prima di passare alla successiva.
