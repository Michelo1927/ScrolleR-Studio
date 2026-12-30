# Assistente AI: ScrolleR Studio comandato da Claude (MCP)

Un assistente AI sul computer dell'utente legge e modifica il progetto aperto. È in prova, spento a ogni avvio e solo sul PC. Per chi usa l'app la spiegazione è nella guida illustrata: **File → Assistente AI → Come funziona e come si collega…**

## Collegarlo

1. **Una volta sola**, dalla guida, passo «Collega Claude»:
   - Claude Desktop: il pulsante aggiunge ScrolleR Studio alla sua configurazione (`scrollr/assistant_link.py`), poi si chiude e riapre Claude. Installato dallo Store di Windows, Claude legge un file dentro `Packages` e non quello che apre dalle impostazioni: per questo lo si aggiunge in tutte le cartelle di Claude che esistono. Del file resta una copia `.bak`.
   - Claude Code: `claude mcp add scroller -s user "<percorso>\ScrolleR Studio.exe" mcp`, poi una sessione nuova.
   - Altri programmi: il testo con `mcpServers` da copiare.
2. **A ogni avvio dell'app**: File → Assistente AI → Accendi il collegamento. Lì si scelgono anche la cartella di foto, quella in cui esportare e il progetto modello.
3. Chiedere, nominando ScrolleR Studio. La guida dà quattro richieste da copiare.

Dai sorgenti il comando è `python main.py mcp` (la guida mostra già quello giusto).

## Cosa può fare

| Strumento | Cosa fa |
|---|---|
| `leggi_progetto` | Formato, pagine, foto con data di scatto, testi, note, libreria, disposizioni e stili possibili; con «modello», lo stile del progetto modello scelto dall'utente |
| `anteprima` | Immagini delle pagine (6 per volta) o delle singole foto, anche di una cartella (12 per volta) |
| `nuovo_progetto` | Carosello o reel vuoto, con formato e numero di pagine |
| `foto_cartella` | Elenco delle foto nelle cartelle scelte dall'utente, in ordine di scatto |
| `aggiungi_foto` | Porta nella libreria le foto scelte dalla cartella |
| `disponi_foto` | Foto di ogni pagina, disposizione, stile, spaziatura, margine; aggiunge pagine in fondo; toglie foto dalla tela se restano nella libreria |
| `scrivi_testi` | Aggiunge, cambia, sposta (anche in un'altra pagina) e toglie testi; carattere, contorno, ombra, etichetta, interlinea, rotazione |
| `cambia_sfondo` | Colore, sfumatura o foto sfocata, per alcune pagine o per tutte |
| `gestisci_pagine` | Una cosa per volta: riordina, duplica, inserisce ed elimina; unisce o separa pagine vicine; «A cavallo» e «Scala» su tutta la tela; cambia il formato |
| `ritocca_foto` | Filtri, regolazioni, bordo, angoli, ombra e opacità, per alcune foto, alcune pagine o tutto il progetto; oppure, con «inquadra», zoom e punto della foto da portare al centro del riquadro |
| `disegna_forme` | Aggiunge, cambia, sposta e toglie rettangoli, ellissi, stelle, linee e frecce |
| `numeri_e_scorri` | Numeri di pagina e «Scorri →» |
| `scrivi_note` | Scrive o toglie le note di pagina, per esempio la didascalia del post |
| `esporta_pagine` | Pagine in JPG o PNG (MP4 se c'è un video) nella cartella scelta dall'utente |
| `guarda_video` | Fotogrammi di un video nei momenti scelti, tratti in cui si sente qualcosa, sottotitoli con i tempi; anche la pagina intera, come nell'MP4 |
| `taglia_video` | Inizio, fine, copertina e audio acceso o muto |
| `sottotitoli` | Scrive, corregge, traduce, stila e toglie i sottotitoli; i tempi vengono dalle pause dell'audio |
| `applica_modello` | Riprende dal modello disposizioni, sfondi, bordi e filtro delle foto, stile e posto dei testi, forme, numeri; il formato solo se richiesto |
| `annulla_modifica` | Toglie l'ultima modifica, solo se l'ha fatta l'assistente |

Non può ritagliare o scontornare le foto, salvare con nome o aprire progetti che ci sono già.

## Regole

- Ogni chiamata è un solo passo di Annulla. Se una parte è sbagliata non cambia niente.
- Pagine bloccate, testi, foto e forme bloccati non si toccano. Le foto libere si possono solo inquadrare e ritoccare.
- Una pagina si elimina solo se è scritta in «elimina»: se l'assistente ne dimentica una, la richiesta è rifiutata.
- Se l'utente apre un altro progetto, l'assistente deve rileggerlo prima di cambiare qualcosa.
- Con una finestra aperta, un trascinamento o un'esportazione in corso la richiesta è rifiutata.
- Con «A cavallo» o «Scala» su tutta la tela `disponi_foto` e l'ordine di `gestisci_pagine` non funzionano: prima si torna alle pagine separate con «tutta_la_tela».
- Le cartelle le sceglie solo l'utente. L'assistente ne vede il nome, non il percorso, e non vede le sottocartelle. Si dimenticano quando lo si scollega.
- Esportando non sostituisce mai un file: se anche un solo nome c'è già, usa nome_2, nome_3…
- Un progetto nuovo è rifiutato se quello aperto ha qualcosa di non salvato. Non si torna indietro con Annulla.
- Con il salvataggio automatico acceso le modifiche dell'assistente finiscono nel file del progetto, come quelle fatte a mano.
- L'assistente non sente l'audio dei video: le parole dei sottotitoli deve darle l'utente. I tempi automatici sono stimati e vanno ricontrollati.
- Il progetto modello lo sceglie solo l'utente e non viene mai cambiato. Non si riprendono le sue foto (uno sfondo sfocato usa la prima foto della pagina), le pagine unite e lo stile dei sottotitoli.
- Foto guardate, testi e nomi dei file arrivano al servizio dell'assistente: l'app lo dice prima di collegarsi.

## Com'è fatto

`assistente ⇄ ScrolleR Studio.exe mcp (mcp_server.py, stdin/stdout) ⇄ canale locale ⇄ finestra aperta (scrollr/window/assistant*.py)`

- Il canale è un `QLocalServer` riservato all'utente del computer: niente porte di rete. Nessuna dipendenza nuova.
- Il server è lo stesso eseguibile dell'app, avviato con `mcp`: non apre finestre e resta acceso finché è aperto l'assistente. L'installer lo chiude prima di aggiornare o disinstallare (`StopAssistantLink` in `packaging/scrl_studio.iss`); dopo, l'assistente va riaperto.
- `mcp`, il nome `scroller` e il canale stanno nelle configurazioni già fatte: non cambiarli.
- `mcp_server.py` si può ancora avviare da solo, come nelle prime prove.
- Quattro strumenti che facevano cose simili sono stati uniti (da 23 a 19): meno nomi tra cui scegliere, stesse funzioni.

## Da decidere

- Se 19 strumenti sono ancora troppi per qualche assistente.
