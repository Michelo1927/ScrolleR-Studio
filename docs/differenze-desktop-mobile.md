# Differenze tra app desktop e app mobile

Registro delle differenze di **comportamento** tra `scrollr/` (PC) e `mobile/` (telefono).
Serve a distinguere quelle volute da quelle dimenticate: lo legge l'agente `parita-mobile`.

Quando un documento più vecchio (per esempio la tabella del §6 di [`piano-app-mobile.md`](piano-app-mobile.md),
scritta per il desktop 1.8.1) dice una cosa diversa, **vale questo registro**.

**Desktop allineato fino a:** `v1.15.1`
(ultima versione le cui novità sono state tutte portate sul telefono o registrate qui)

Controllate dall'agente il 2026-12-25: 1.16.0 e 1.19.0. Restano da controllare 1.16.1, 1.16.2, 1.17.0 e 1.18.0.

**Stati**

- `voluta`: decisa, non è un problema.
- `da portare`: deciso di portarla, non ancora fatta.
- `da decidere`: trovata, l'autore non ha ancora scelto.

Le differenze di sola interfaccia (pannelli dal basso, gesti, nomi corti, quattro passi) non si registrano:
sono la regola del progetto (piano mobile, §1 e §3).

## Aperte

| Funzione | Desktop | Telefono | Dalla versione | Stato |
|---|---|---|---|---|
| Colori sui video (`adjust`) | Filtri e regolazioni su tela, riproduzione e MP4 | Azzerati quando il progetto si apre: non si vedono, non escono nell'MP4 e risalvando si perdono (`scrl_engine/lib/src/model/elements.dart`) | 1.16.0 | da decidere |
| Copertina dentro il taglio (`poster`) | Resta tra Inizio e Fine, anche aprendo i progetti vecchi | Può restare fuori dal taglio (`edit/video.dart`) | 1.16.0 | da decidere |
| Copertina di un video mancante | Senza fine del taglio torna sull'Inizio, e salvando la scelta si perde: da correggere sul PC (`canvas/video_item.py`, `clamp_poster`) | La conserva | 1.16.0 | da decidere |
| Note di pagina (`page_notes`) | Seguono la pagina | Conservate ma non mostrate né spostate: riordinando, aggiungendo o eliminando pagine finiscono su quella sbagliata (`pages/pages.dart`) | 1.17.0 | da decidere |
| Uscita da «A cavallo» e «Scala» | Le foto tornano nelle pagine di prima | Ogni foto resta nella pagina in cui si trova | 1.18.0 | da decidere |
| Cartella collegata (`library_folder`) | La libreria segue una cartella | Conservata nel file, senza effetto | 1.15.0 | da decidere |

## Volute

| Funzione | Desktop | Telefono | Perché e dove è deciso |
|---|---|---|---|
| Campi sconosciuti del progetto | Li perde quando risalva, compreso `asset` | Li conserva | Il ritorno dal PC passa dallo `.zip` (piano, §7) |
| Foto della galleria | Percorso del file | Campo `asset`; il PC le mostra come «Foto mancante» | Le foto restano collegate, non copiate (piano, §7 e §9) |
| Salvataggio e recupero | Automatico dopo il primo salvataggio, copia di recupero | Continuo, senza «Salva» né recupero | Piano, §2.2 e §6 |
| Finestra di avvio, Apri recenti | Finestra sopra l'editor | Home con miniature | Piano, §6 |
| Raccogli progetto | Cartella | «Condividi progetto» in `.zip` | Piano, §6 |
| Carattere dei testi | Quelli del PC | Elenco incluso nell'app; il nome originale resta nel file, le misure cambiano un po' | Piano, §8.5 |
| Video oltre la durata massima | Accorciati quando si aggiungono e all'apertura | Accorciati solo con i cursori e nella conversione; l'MP4 si ferma comunque al massimo | Roadmap, §0 |
| Anteprima e colori | Pillow | Shader: può cambiare di poco, non a occhio | Piano, §8.4 e §13 |
| Collage intero molto grande | Avvisa se manca la memoria | Limite di dimensione, propone 1× o pagine separate | Piano, §11 |
| Sottotitoli su iOS | – | La voce non compare | Funzioni nuove solo per Android e PC (roadmap, §1 e §4) |
| Tempi dei sottotitoli | Scritti anche in cifre | Ritocco di ±0,1 s | Roadmap, §1, passo S2 |
| Scelta delle foto | Finestra di sistema | Prima Google Foto (copiate), accanto le cartelle (collegate) | Deciso il 2026-12-25 (`mobile/CLAUDE.md`) |
| Numeri di pagina e «scorri» da spenti | Scelte grigie finché non si accendono | Scegliere formato, posizione, stile o testo li accende | Corretto il 2026-12-25: sul telefono sembrava che non funzionasse |
| Scorciatoie, rotella, selezione a riquadro, Spazio + trascina | Sì | No | Piano, §6 |
| Pagine in fila o a scacchiera | Sì | Una pagina alla volta e «Riordina pagine» | Piano, §6 |
| Contatore di fps e fluidità della tela | Sì | No | Riguarda solo il disegno della tela Qt |
| Assistente AI | In prova, dal menu File | No | Serve un assistente installato sullo stesso computer (`docs/assistente-ai.md`) |

## Come si aggiorna

- Portata una funzione, si toglie la riga da «Aperte».
- Presa una decisione, si cambia lo stato; se è `voluta` la riga passa in «Volute» con il motivo.
- «Desktop allineato fino a» avanza solo quando tutte le novità di quella versione sono portate o scritte qui.
