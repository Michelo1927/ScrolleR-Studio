# Prototipo: ScrolleR Studio comandato da un assistente AI (MCP)

Serve a capire se i caroselli composti da un assistente piacciono. Non è in nessuna release: la voce di menu compare solo avviando l'app dai sorgenti.

## Provarlo

1. Collegare il server all'assistente, una volta sola.

   Claude Code:

   ```powershell
   claude mcp add scroller -s user -- D:\_Progetti\SCRL\.venv\Scripts\python.exe D:\_Progetti\SCRL\mcp_server.py
   ```

   Claude Desktop: Impostazioni → Sviluppatore → Modifica configurazione, aggiungere questo e riavviarlo:

   ```json
   {
     "mcpServers": {
       "scroller": {
         "command": "D:\\_Progetti\\SCRL\\.venv\\Scripts\\python.exe",
         "args": ["D:\\_Progetti\\SCRL\\mcp_server.py"]
       }
     }
   }
   ```

2. Avviare l'app con `.venv\Scripts\python.exe main.py`, aggiungere le foto e accendere **File → Collega un assistente AI (prova)**. Va riacceso a ogni avvio.
3. Se deve prendere le foto da solo: **File → Cartella di foto per l'assistente…** (una alla volta, se ne possono scegliere più d'una). Se deve esportare: **File → Cartella in cui l'assistente può esportare…**. Se deve riprendere lo stile di un progetto salvato: **File → Progetto modello per l'assistente…**. Vanno scelti ogni volta che lo si collega.
4. Chiedere, per esempio: «In ScrolleR Studio ci sono le foto di Lisbona. Scegli le 12 migliori e fanne un carosello di 5 pagine, con la più bella in copertina e un titolo.» Oppure, partendo da una cartella: «Fai un progetto nuovo 4:5 con le foto della cartella che ho scelto, in ordine di scatto, ed esportalo.»

   Per un video: «Taglia il video dal secondo 2 al 15 e metti questi sottotitoli: …». Con un modello scelto: «Fai un carosello con queste foto nello stile del modello.»

## Cosa può fare

| Strumento | Cosa fa |
|---|---|
| `leggi_progetto` | Formato, pagine, foto con data di scatto, testi, note, libreria, disposizioni e stili possibili |
| `anteprima` | Immagini delle pagine (6 per volta) o delle singole foto, anche di una cartella (12 per volta) |
| `nuovo_progetto` | Carosello o reel vuoto, con formato e numero di pagine |
| `cambia_formato` | Formato delle pagine del progetto aperto |
| `foto_cartella` | Elenco delle foto nelle cartelle scelte dall'utente, in ordine di scatto |
| `aggiungi_foto` | Porta nella libreria le foto scelte dalla cartella |
| `disponi_foto` | Foto di ogni pagina, disposizione, stile, spaziatura, margine; aggiunge pagine in fondo; toglie foto dalla tela se restano nella libreria |
| `scrivi_testi` | Aggiunge, cambia, sposta (anche in un'altra pagina) e toglie testi; carattere, contorno, ombra, etichetta, interlinea, rotazione |
| `cambia_sfondo` | Colore, sfumatura o foto sfocata, per alcune pagine o per tutte |
| `gestisci_pagine` | Riordina, duplica, inserisce pagine vuote, elimina |
| `inquadra_foto` | Zoom e punto della foto da portare al centro del riquadro |
| `ritocca_foto` | Filtri, regolazioni, bordo, angoli, ombra e opacità, per alcune foto, alcune pagine o tutto il progetto |
| `disegna_forme` | Aggiunge, cambia, sposta e toglie rettangoli, ellissi, stelle, linee e frecce |
| `unisci_pagine` | Unisce o separa pagine vicine; «A cavallo» e «Scala» su tutta la tela |
| `numeri_e_scorri` | Numeri di pagina e «Scorri →» |
| `scrivi_note` | Scrive o toglie le note di pagina, per esempio la didascalia del post |
| `esporta_pagine` | Pagine in JPG o PNG (MP4 se c'è un video) nella cartella scelta dall'utente |
| `guarda_video` | Fotogrammi di un video nei momenti scelti, tratti in cui si sente qualcosa, sottotitoli con i tempi; anche la pagina intera, come nell'MP4 |
| `taglia_video` | Inizio, fine, copertina e audio acceso o muto |
| `sottotitoli` | Scrive, corregge, traduce, stila e toglie i sottotitoli; i tempi vengono dalle pause dell'audio |
| `leggi_modello` | Descrive lo stile del progetto modello scelto dall'utente |
| `applica_modello` | Riprende dal modello disposizioni, sfondi, bordi e filtro delle foto, stile e posto dei testi, forme, numeri; il formato solo se richiesto |
| `annulla_modifica` | Toglie l'ultima modifica, solo se l'ha fatta l'assistente |

Non può ritagliare o scontornare le foto, salvare con nome o aprire progetti che ci sono già.

## Regole

- Ogni chiamata è un solo passo di Annulla. Se una parte è sbagliata non cambia niente.
- Pagine bloccate, testi, foto e forme bloccati non si toccano. Le foto libere si possono solo inquadrare e ritoccare.
- Una pagina si elimina solo se è scritta in «elimina»: se l'assistente ne dimentica una, la richiesta è rifiutata.
- Se l'utente apre un altro progetto, l'assistente deve rileggerlo prima di cambiare qualcosa.
- Con una finestra aperta, un trascinamento o un'esportazione in corso la richiesta è rifiutata.
- Con «A cavallo» o «Scala» su tutta la tela `disponi_foto` e `gestisci_pagine` non funzionano: prima si torna alle pagine separate con `unisci_pagine`.
- Le cartelle le sceglie solo l'utente. L'assistente ne vede il nome, non il percorso, e non vede le sottocartelle. Si dimenticano quando lo si scollega.
- Esportando non sostituisce mai un file: se anche un solo nome c'è già, usa nome_2, nome_3…
- Un progetto nuovo è rifiutato se quello aperto ha qualcosa di non salvato. Non si torna indietro con Annulla.
- Con il salvataggio automatico acceso le modifiche dell'assistente finiscono nel file del progetto, come quelle fatte a mano.
- L'assistente non sente l'audio dei video: le parole dei sottotitoli deve darle l'utente. I tempi automatici sono stimati e vanno ricontrollati.
- Il progetto modello lo sceglie solo l'utente e non viene mai cambiato. Non si riprendono le sue foto (uno sfondo sfocato usa la prima foto della pagina), le pagine unite e lo stile dei sottotitoli.
- Foto guardate, testi e nomi dei file arrivano al servizio dell'assistente: l'app lo dice prima di collegarsi.

## Com'è fatto

`assistente ⇄ mcp_server.py (stdin/stdout) ⇄ canale locale ⇄ app aperta (scrollr/window/assistant.py, assistant_files.py, assistant_video.py e assistant_model.py)`

Il canale è un `QLocalServer` riservato all'utente del computer: niente porte di rete. Nessuna dipendenza nuova.

## Da decidere se diventa una funzione

- Come distribuire il server insieme all'app installata (oggi serve Python).
- Se 23 strumenti sono troppi per un assistente vero, e quali unire o togliere.
- Se segnalare meglio nell'app che un assistente è collegato.
