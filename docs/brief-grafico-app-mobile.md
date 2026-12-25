# ScrolleR Studio Mobile — brief per il progetto grafico interattivo

> **Istruzioni per te (Gemini).** Questo documento descrive un'app mobile già funzionante (Flutter, Android, versione 1.0.0).
> Ti chiedo di **progettarne graficamente l'interfaccia** e di costruire un **prototipo interattivo cliccabile**
> (una pagina HTML/React a misura di telefono, 390×844 circa) che mostri tutte le schermate e i pannelli descritti sotto,
> con dati finti (foto segnaposto). Le **funzioni non si cambiano e non si tolgono**: cambia solo come sono organizzate,
> disegnate e animate. Dove trovi «**libero**», proponi tu; dove trovi «**vincolo**», rispettalo.
> Testi dell'interfaccia **in italiano**, brevi (una o due parole per comando).

---

## 1. Che cos'è

**ScrolleR Studio** è un editor di **collage e caroselli** di foto e video per i social (soprattutto Instagram).
Si compone una lunga «striscia» divisa in **pagine** (le slide del carosello): le foto si dispongono da sole con
disposizioni automatiche (griglia, mosaico…), si possono spostare a mano, ritoccare, e si aggiungono testi e forme.
Alla fine si esportano le pagine come immagini (o MP4 se contengono un video), pronte da pubblicare in sequenza.

Esiste da tempo una versione desktop (Windows). L'app mobile ha **le stesse funzioni**, con un'interfaccia pensata
per il tocco, e i progetti passano dal telefono al PC e viceversa.

Utente tipo: chi pubblica caroselli su Instagram (creator, piccoli negozi, fotografi, viaggi). Gratis, niente account,
niente pubblicità, niente tracciamento.

---

## 2. Principi di progettazione

Vincoli (decisi, da rispettare):

1. **Il contenuto è il protagonista.** La pagina del carosello occupa tutto lo spazio libero; l'interfaccia è **scura,
   neutra, grigi senza dominanti** (servono a giudicare i colori delle foto). Solo tema scuro.
2. **Una cosa alla volta.** Una pagina sullo schermo, uno strumento aperto, un parametro regolato.
3. **Tutto sale dal basso.** Niente menu a tendina, niente pannelli laterali, niente tooltip, niente finestre al centro
   (tranne le conferme distruttive, es. «Eliminare il progetto?»).
4. **La pagina non viene mai coperta.** Quando un pannello sale, la pagina si rimpicciolisce e si ricentra nello spazio
   rimasto, con animazione. Pannello alto al massimo **~40% dello schermo**.
5. **Anteprima dal vivo, poi ✓ o ✕.** Ogni strumento mostra subito l'effetto; ✓ conferma, ✕ torna com'era.
   Il gesto «indietro» del telefono o il trascinamento del pannello verso il basso = ✕.
6. **Niente si perde.** Salvataggio automatico continuo (non esiste un pulsante «Salva»), Annulla sempre visibile,
   cronologia con i nomi dei passaggi.
7. **Zona del pollice.** Le azioni frequenti stanno nel terzo inferiore; in alto solo ciò che si usa di rado.
8. **Nessuno scorrimento verticale dentro i pannelli degli strumenti** (al massimo orizzontale).
9. Solo **telefono in verticale**.
10. **Accessibilità**: aree toccabili ≥ 48 dp, contrasto AA, testo che può crescere fino a 1,3× senza tagliarsi,
    nessuna informazione affidata al solo colore, rispetto di «riduci animazioni».

Ispirazione dichiarata: **Snapseed** (ispirarsi, non copiare). L'utente ha detto: «conta la UX/UI, non somigliare
all'originale desktop».

---

## 3. Design system attuale (punto di partenza, **libero** da migliorare)

**Colori** (un solo accento):

| Ruolo | Colore |
|---|---|
| Fondo attorno alla pagina | `#1E1E1E` |
| Barre | `#252525` |
| Pannelli | `#323232` |
| Rilievo (tessere, campi) | `#3D3D3D` |
| Premuto | `#4A4A4A` |
| Bordo / separatore | `#4F4F4F` / `#181818` |
| Testo / secondario / spento | `#DADADA` / `#A3A3A3` / `#696969` |
| **Accento** (selezione, cursori, icone attive) | `#2680EB` |
| Accento per testo su scuro / riempimento con testo bianco | `#8CBCFA` / `#1F6FD0` |
| Pericolo (Elimina) | `#E34850` (testo `#FF868C`, riempimento `#C4333C`) |
| Guide di centro sulla tela | ciano `#29D5F5` |
| Linee di aggancio | magenta `#FF3DCB` |

Campioni rapidi di colore (12): bianco, nero, grigio, rosso, arancio, giallo, verde, verde acqua, blu, indaco, viola, rosa.

**Tipografia**: font di sistema (Roboto / San Francisco), 3 misure (12, 14, 17), 2 pesi (normale, semigrassetto).
**Misure**: barra superiore 48 dp, striscia pagine 32 dp, barra inferiore 64 dp, angoli dei pannelli 16 dp,
tessere 12 dp, pulsanti a pillola, spaziature 8/16. **Movimento**: pannelli ~220 ms con decelerazione.
**Icone**: Material arrotondate per i comandi; le icone delle disposizioni, degli stili del mosaico e delle forme sono
disegnate apposta (piccoli schemi geometrici). **Aptica** leggera su aggancio, scatti di rotazione, zero del cursore,
cambio pagina.

---

## 4. Mappa delle schermate

```
Home (progetti)
 ├─ Nuovo progetto → Formato → Scelta foto → Editor
 ├─ Progetto esistente → Editor
 ├─ Importa progetto (.zip / .scrlproj)
 └─ Impostazioni (Aiuto · Aggiornamenti · Registro errori · Informazioni) → Gesti

Editor
 ├─ Barra inferiore «niente selezionato»: Foto · Impagina · Aggiungi · Pagine · Stile
 ├─ Barra inferiore «elemento selezionato»: categorie → strumenti
 ├─ Pannelli degli strumenti (salgono dal basso)
 ├─ Menu della pressione lunga (foglio dal basso)
 ├─ Cronologia (foglio dal basso)
 ├─ Ritaglio (schermo intero)
 ├─ Anteprima carosello (schermo intero)
 ├─ Panoramica pagine (griglia)
 ├─ Foto mancanti (foglio)
 └─ Esporta (foglio → avanzamento → fatto)
```

---

## 5. Home

- Titolo «ScrolleR Studio»; in alto le icone **Importa progetto** e **Impostazioni**.
- **Griglia dei progetti**, i più recenti per primi: miniatura della prima pagina, nome, «N pagine · data».
- Pulsante grande **«＋ Nuovo»** in basso.
- **Pressione lunga** su un progetto → foglio dal basso: Rinomina · Duplica · Condividi progetto (.zip) · Elimina
  (+ «Occupa 2,4 MB sul telefono» con nota «le foto della galleria non sono contate»).
  Elimina chiede conferma: «Eliminare “Nome”? Il progetto sparisce da questo telefono. Le foto della galleria non vengono toccate.»
- **Stato vuoto**: icona, «Nessun progetto», «Crea il tuo primo carosello», un'unica azione evidente.
- **Avviso aggiornamento** (striscia): «È disponibile la versione X» · Scarica · ✕.
- Si può anche aprire un progetto dall'esterno («Apri con» / «Condividi con ScrolleR Studio» dalla galleria o dai file).

## 6. Nuovo progetto (due passi)

**Passo 1 — Formato** (una schermata):
- **«I più usati»** (formati Instagram): 3:4 «Post nel feed» (dal 2026-12-26, prima 4:5), 9:16 «Storie e Reel», 4:5.
- **«Altri formati»**: 4:3 orizzontale, 1:1 quadrato, 16:9 panoramico, 2:3 foto verticale, 3:2 foto orizzontale,
  Personalizzato (larghezza e altezza in px, 200–6000).
- Ogni formato è disegnato come una **sagoma proporzionata**. Aiuto: «Il formato vale per ogni pagina del carosello.»
- Continua.

**Passo 2 — Scegli le foto** dalla galleria del telefono: griglia, selezione multipla con numero d'ordine,
pulsante «Crea con N foto», oppure «Salta» (tela vuota).
Stati del permesso galleria: accesso completo / solo foto scelte («Scegli altre foto») / negato («Apri impostazioni»,
oppure «Scegli dal telefono» copiando i file). Messaggio chiave: *le foto restano nella galleria, il progetto le collega senza copiarle.*
Le foto scelte vanno in libreria e sulla tela con disposizione Griglia.

---

## 7. Editor — struttura fissa

```
┌──────────────────────────────────────┐
│ ←      ↶  ↷               [Esporta] │  barra superiore: indietro (Home), Annulla, Ripeti, Esporta (pillola)
│                                  ▶ ⤢ │  (Anteprima; «Centra la pagina» quando c'è zoom)
├──────────────────────────────────────┤
│   Pagina 2 · Bloccata · 3 foto       │  etichetta della pagina
│ ▏      PAGINA CORRENTE             ▕ │  tela: una pagina, si vede un lembo (12 dp) delle vicine
├──────────────────────────────────────┤
│        ‹  ● ○ ○ ○ ○   2/5  ›  ⊞     │  striscia pagine: puntini, lucchetto, trattino tra pagine «a cavallo», Panoramica
├──────────────────────────────────────┤
│  Foto  Impagina  Aggiungi  Pagine  Stile │  barra inferiore (cambia con la selezione)
└──────────────────────────────────────┘
```

- **Annulla tenuto premuto** = Cronologia.
- Pagina vuota: icona + «Tocca ＋ per aggiungere le foto».
- Sulla tela: riquadro di selezione con maniglie (d'angolo e laterali), pallino di rotazione per le forme,
  estremi trascinabili per linee e frecce, lucchetto sugli elementi bloccati, segno «Originale mancante» sulle foto perse,
  etichetta «0:12 · muto» sui video.
- **Primo avvio**: al massimo 3 suggerimenti, ognuno una volta sola: «Tocca una foto per selezionarla»,
  «Tieni premuto su un elemento per copiarlo, bloccarlo o eliminarlo», «Scorri di lato per cambiare pagina».
- **Messaggi brevi** in basso sopra la barra, con azione «Annulla» o «Ripristina» dove serve
  (es. «Elemento eliminato · Annulla», «Modifica scartata · Ripristina»).

### 7.1 Gesti sulla tela

| Gesto | Effetto |
|---|---|
| Tocco su un elemento | Lo seleziona (un gruppo si seleziona intero) |
| Tocco sul vuoto | Toglie la selezione |
| Trascina elemento selezionato | Lo sposta, con aggancio (linee magenta) e guide di centro (ciano); verso il bordo dello schermo passa alla pagina vicina |
| Scorri di lato sul vuoto | Cambia pagina |
| Pizzico sul vuoto | Zoom della vista; con zoom un dito sposta la vista; doppio tocco = adatta |
| Pizzico/rotazione su elemento | Ridimensiona e ruota (scatti a 0°, 90°, ogni 15°) |
| Maniglie d'angolo / laterali | Ridimensiona in proporzione / cambia forma del riquadro senza deformare la foto |
| Doppio tocco su foto | Apre **Inquadra** (un dito sposta la foto dentro il riquadro, due dita zoom e rotazione) |
| Doppio tocco su testo | Tastiera per scrivere |
| Pressione lunga su elemento | Menu: Copia · Taglia · Duplica · Blocca · Porta davanti · Manda dietro · Libera/In disposizione · Sposta in pagina… · Seleziona più · Elimina |
| Pressione lunga sul vuoto | Menu: Incolla qui · Aggiungi testo qui · Aggiungi forma qui · Seleziona tutto · Azioni della pagina |
| «Seleziona più» | Modalità multipla: barra con ✕ e «Tocca gli elementi da scegliere» |

---

## 8. Barra inferiore — niente selezionato (5 voci)

### Foto (Libreria)
Titolo «Libreria · N foto». Griglia di miniature con: segno su quelle già sulla tela, ▶ sui video, selezione multipla
(Tutte / Nessuna), riordino con pressione lunga + trascinamento (la tela segue l'ordine).
Azioni: **Aggiungi dal telefono** · Aggiungi alla tela · Come foto libera · Solo queste · Rimuovi dalla libreria ·
Metti tutte · Svuota tela. Vuota: «Aggiungi le foto dal telefono».

### Impagina (disposizione automatica)
Pannello con **molte schede** → oggi una **griglia di tessere** (nome + valore attuale, colorato se cambiato);
tocco = dettaglio del parametro con ‹ «Tutte le opzioni».
- **Disposizione**: Griglia · Mosaico · Righe · Colonne · Polaroid · A cavallo (6 tessere con icona schematica).
- **Mosaico** (stile): Automatico · Grande in alto · Grande in basso · Grande a sinistra · Grande a destra · Grande al centro ·
  Due grandi · Muratura.
- **Ambito**: Tutto il carosello / Solo questa pagina; interruttore «Una per pagina» (una disposizione per ogni pagina).
- **Pagine**: − / + (1–30).
- **Foto per pagina**: Auto o 1–20.
- **Foto qui** (in questa pagina): Auto o numero.
- **Spaziatura** 0–80 · **Margine** 0–120 (cursori).
- **Rimescola**.

### Aggiungi (＋)
Testo · Forma (apre la scelta tra 9 tipi) · Foto o video · Pagina nuova.

### Pagine
Schede: **Azioni** · **Formato** · **Misure** (se Personalizzato).
- Azioni sulla pagina corrente: Aggiungi prima · Aggiungi dopo · Duplica · Sposta a sinistra · Sposta a destra ·
  Blocca/Sblocca · Unisci a cavallo/Separa (con la successiva: una foto può stare «a cavallo» tra due slide) ·
  Esporta questa · Elimina (rossa) · Riordina (apre la Panoramica).
- Formato del carosello (stessi formati del Nuovo progetto). Con pagine bloccate il formato non si cambia.

### Stile (del carosello)
Elenco: **Sfondo** · **Numeri di pagina** · **Indicatore «scorri»** · interruttori **Guide** e **Aggancio**.
- **Sfondo**: tipo Tinta / Sfumatura / Foto sfocata.
  Tinta → colore. Sfumatura → Colore iniziale, Colore finale, Direzione (Dall'alto / Da sinistra / In diagonale).
  Foto sfocata → scelta della foto, Sfocatura 0–100, Scurisci 0–80.
- **Numeri di pagina**: acceso/spento, formato (es. «1 di 5», 4 formati), posizione (6: in basso/in alto a
  sinistra/centro/destra, centro a destra), stile (Etichetta scura / Etichetta chiara / Solo testo).
  Nota: «Il numero compare quando il carosello ha almeno 2 pagine».
- **Indicatore «scorri»** (invita a scorrere il carosello): acceso/spento, testo, posizione (2), stile (3).

---

## 9. Barra inferiore — elemento selezionato (due livelli)

Livello 1 = **categorie** (massimo 6, tutte nello schermo), a sinistra ✕ «Deseleziona».
Livello 2 = **strumenti della categoria**, a sinistra ‹ con il nome della categoria (in accento) per tornare.
Chiudendo uno strumento con ✓/✕ si torna nella stessa categoria.

| Selezione | Categorie → strumenti |
|---|---|
| **Foto** | (Ricollega, se l'originale manca) · **Ritaglia** → Ritaglia, Inquadra, Ruota · **Colore** → Filtri, Regola, Effetti · **Aspetto** → Cornice, Ombra · **Disponi** · **Altro** |
| **Video** | **Video** → Riproduci/Pausa, Taglia, Copertina, Audio (acceso/spento) · Ritaglia · Aspetto · Disponi · Altro (niente Colore) |
| **Testo** | **Modifica** (diretta) · **Carattere** → Carattere, Dimensione, Formato, Spaziatura · **Colore** → Colore, Contorno, Etichetta, Ombra (interruttore), Opacità · Disponi · Altro |
| **Forma** | **Tipo** (diretta) · **Colore** → Riempimento, Bordo (o Linea), Angoli (solo rettangolo), Opacità · Disponi · Altro |
| **Più elementi** | Disponi · **Gruppo** → Raggruppa, Separa, Scambia (solo 2 foto), Blocca/Sblocca · Altro |

- **Disponi** → (Ruota, per testi e forme) · Livello (Porta davanti, Manda dietro, frecce di spostamento fine 1/10 px) ·
  Allinea (A sinistra, Centro orizzontale, A destra, In alto, Centro verticale, In basso; un elemento solo si allinea alla pagina) ·
  Distribuisci (da 3 elementi: spazi uguali in orizzontale/verticale) · per le foto: Libera/In disposizione, Sposta in pagina…
- **Altro** → Copia stile, Incolla stile (foto) · Separa (se in un gruppo) · Duplica · Elimina (rossa).

---

## 10. Anatomia di uno strumento (pannello dal basso)

```
│            PAGINA (rimpicciolita)              │
├────────────────────────────────────────────────┤
│ [Segmenti: fino a 4 schede]  oppure griglia     │  schede/parametri
│          +24                                    │
│  ┊┊┊┊┊┊┊┊┊┊┊┊┊▼┊┊┊┊┊┊┊┊┊┊┊┊┊┊                   │  cursore «a righello»: tacche, marcatore, valore sopra
│  [Auto] [Applica a tutte] [90°]                 │  riga fissa di azioni (icona + nome)
│  ✕            Luminosità          ◐         ●✓ │  scarta · nome · confronta (tieni premuto) · conferma
└────────────────────────────────────────────────┘
```

- Un parametro alla volta, un solo cursore grande. Doppio tocco sul cursore = valore iniziale.
  I parametri con zero al centro (Luminosità, Calore, Angolo…) partono dal centro.
- ≤ 4 schede = controllo a segmenti; di più = griglia di tessere (nome + valore) → dettaglio con ‹ «Tutte le opzioni».
- L'altezza del pannello non cambia passando tra le schede (la pagina sopra non salta).
- Comandi singoli (Duplica, Elimina, Specchia, Davanti/Dietro) non aprono pannelli: agiscono e mostrano un messaggio con «Annulla».

### 10.1 Strumenti delle foto

| Strumento | Contenuto |
|---|---|
| **Ritaglia** | Schermo intero: rettangolo con angoli e lati trascinabili, griglia dei terzi; proporzioni Libera · Originale · Riquadro · 1:1 · 4:5 · 3:4 · 2:3 · 9:16; ⇄ scambia verticale/orizzontale; Foto intera; misura «Ritaglio: 1080 × 1350 px»; interruttore «Adatta il riquadro al ritaglio»; ✕ / ✓ |
| **Inquadra** | Zoom 100–400 · Orizzontale ±100 · Verticale ±100 · Ruota contenuto ±180 (anche con le dita sulla foto); azioni Riempi · Foto intera · Deforma (stira la foto) · Reimposta · Proporzioni foto · Riquadro di prima |
| **Ruota** | Angolo ±180; azioni 90° sx · 90° dx · Dritta · Specchia orizz. · Specchia vert. |
| **Filtri** | 9 tessere con anteprima sulla foto vera: Originale · Vivace · Estate · Pellicola · Vintage · B/N contrastato · Freddo · Morbido · Drammatico |
| **Regola** | Luminosità · Contrasto · Ombre · Luci · Saturazione · Calore · Tinta (±100); azioni Auto (miglioramento automatico) · B/N · Reimposta colori · Applica a tutte |
| **Effetti** | Nitidezza · Vignettatura · Sbiadito · Grana (0–100) |
| **Cornice** | Angoli 0–200 · Bordo 0–40 · Colore del bordo · Opacità 5–100 |
| **Ombra** | Ombra 0–100 |
| **◐ Confronta** | Tenuto premuto mostra la foto originale |

### 10.2 Video
Sulla tela come una foto (ritaglio, cornice, ombra, disposizioni, ma **niente colori**), etichetta con durata e «muto».
**Riproduci/Pausa** sulla tela (senza audio, a ripetizione). **Taglia**: Inizio e Fine (secondi, «Durata 0:45 · usati 0:12»,
avviso «Instagram accetta slide fino a 60 s»). **Copertina**: fotogramma da mostrare. **Audio**: acceso/spento nell'MP4.

### 10.3 Testo
- **Modifica**: tastiera, testo su più righe («Scrivi qui il testo»).
- **Carattere**: 20 font inclusi, divisi in categorie Senza grazie · Con grazie · Titolo · A mano · Monospazio (anteprima col nome scritto nel font).
- **Dimensione** 12–400. **Formato**: Grassetto, Corsivo, Sinistra/Centro/Destra.
- **Spaziatura**: Interlinea 60–250, Lettere −10…60.
- **Colore**, **Contorno** (spessore 0–40 + colore), **Etichetta** (riquadro dietro il testo, colore con trasparenza),
  **Ombra** (interruttore), **Opacità** 5–100, **Ruota**.

### 10.4 Forme
9 tipi: Rettangolo · Ellisse · Triangolo · Rombo · Stella · Cuore · Linea · Freccia · Doppia freccia.
**Tipo** (cambia mantenendo stile e posizione) · **Riempimento** (anche «Nessuno») · **Bordo**: colore, spessore 0–80,
tratto Continuo/Tratteggiato/A puntini · **Angoli** 0–300 (rettangolo) · **Opacità** · **Ruota**.
Una forma nuova riprende l'ultimo stile usato.

### 10.5 Selettore colore (comune)
12 campioni rapidi · colori già usati nel progetto · **Contagocce** («Tocca un punto della pagina per prelevarne il colore») ·
**Altro**: selettore completo tinta/saturazione/luminosità + campo esadecimale · trasparenza dove serve.
Per le forme il primo campione è «Nessuno».

---

## 11. Altre viste dell'editor

- **Panoramica** (⊞): tutte le pagine in griglia. Tocco = vai; trascina = riordina (le pagine «a cavallo» si spostano
  insieme); pressione lunga = azioni della pagina. Aiuto in una riga.
- **Anteprima** (▶): schermo intero, sfondo nero, si scorre come su Instagram, senza guide né selezione;
  pizzico per ingrandire; i video partono da soli senza audio. «Pagina 2 di 5», chiudi.
- **Cronologia** (Annulla tenuto premuto): elenco dal basso, «Passaggio 12: Foto spostata», «Attuale»; tocco = torna lì.
- **Foto mancanti**: le foto sono solo *collegate* alla galleria; se una viene cancellata resta visibile con l'anteprima salvata
  e il segno «Originale mancante». All'apertura: «3 foto del progetto non si trovano più» · Più tardi · Vedi elenco.
  L'elenco: miniatura, nome, «Usata 2 volte», Ricollega (scegli la foto) · **Cerca nella galleria per nome** (con avanzamento).
  Badge «N foto mancanti» nell'editor.

---

## 12. Esporta (foglio dal basso)

- Segmenti: **Pagine separate** · **Questa pagina** · **Collage intero** (tutta la striscia in un'immagine).
- Pagine separate: miniature delle pagine da scegliere (Tutte / Nessuna, «3 di 5 pagine»).
- Scheda opzioni: **Formato** PNG «massima qualità» / JPG «file leggeri» · **Qualità JPG** (5 livelli: 100/95/92/85/75) ·
  **Scala** 1× standard / 2× alta definizione · **Nome dei file** («frame» → «Esempio: frame_01.jpg») · misure risultanti
  («Ogni immagine: 2160×2700 px»).
- Note video: le pagine con un video escono in **MP4** (con audio dei video accesi); nel collage i video compaiono con la copertina.
- **Salva in** (fisso in fondo): Galleria (album «ScrolleR Studio») · Condividi · Salva in File.
- Avvisi prima di partire: foto mancanti (con Ricollega), tela vuota («Esporta comunque»), collage troppo grande (Usa 1× / Pagine separate).
- **Avanzamento** con fasi («Preparazione delle foto…», «Pagina 2 (2 di 5)…», «video MP4, fotogramma 120 di 360») e Annulla;
  poi **Fatto**: «5 immagini salvate nell'album ScrolleR Studio» · Fine. Esiti: incompleta, annullata, errore, permesso negato.

## 13. Scambio progetti

- **Condividi progetto** (dalla Home): crea uno `.zip` con il progetto e tutti gli originali, da aprire sul PC.
  Avanzamento («Copio IMG_1234.jpg»), «Progetto pronto · 24 file copiati · 85 MB», avvisi per foto senza originale, spazio insufficiente.
- **Importa progetto**: sceglie un `.zip` o `.scrlproj`; esito «“Nome” è stato importato» · Apri progetto; errori chiari.

## 14. Impostazioni (schede)

- **Aiuto**: Gesti (pagina con l'elenco dei gesti, divisa in «Sulla tela», «Nei pannelli e nelle barre», «Pagine e Panoramica»),
  Rivedi i suggerimenti.
- **Aggiornamenti**: interruttore «Cerca nuove versioni» (una volta al giorno, unico uso della rete), Controlla adesso, esito.
- **Registro errori**: stato (vuoto/pieno), Condividi il registro, Svuota il registro (con conferma).
- **Informazioni**: versione, Licenze, frase sulla privacy («Nessuna pubblicità, nessun tracciamento, nessun account…»).

---

## 15. Problemi noti dell'interfaccia attuale (su cui lavorare)

Dalle prove sul telefono (Pixel 7) l'utente ha segnalato:
- troppi pulsanti schiacciati nella barra delle foto (risolto in parte con i due livelli categorie → strumenti);
- schede che uscivano dallo schermo (es. Impagina: ora griglia di tessere);
- mancava sempre una via chiara per **tornare al menu precedente** (ora ‹ con il nome del livello);
- il foglio **Esporta** è da «ricreare meglio»;
- la Home è funzionale ma anonima.

## 16. Cosa mi aspetto dal prototipo

1. Una **proposta di identità visiva** coerente con i vincoli (scuro, neutro, un accento), con le varianti che ritieni utili.
2. **Tutte le schermate e i pannelli** dei §5–14, navigabili: tocco sulle voci della barra, apertura/chiusura dei pannelli
   con la pagina che si rimpicciolisce, ✓/✕, ‹ indietro, cambio pagina, selezione di foto/testo/forma, foglio Esporta con avanzamento finto.
3. Cursori, segmenti, tessere e selettore colore **funzionanti** (anche solo visivamente).
4. Dove proponi di riorganizzare (raggruppare, rinominare, spostare un comando), **dillo esplicitamente** con il motivo,
   senza togliere funzioni.
5. Misure in dp, aree toccabili ≥ 48 dp, e una tavola finale con i **componenti** (barra, voce della barra, tessera,
   cursore, segmenti, foglio, messaggio breve, pulsante pillola) e i **token** di colore/testo/spaziatura.
