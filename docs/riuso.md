# Riuso nella pubblica amministrazione

Questa pagina è per l'ufficio tecnico di un Comune, di una Provincia o di una
Regione che vuole sapere, dopo un terremoto, **quanto ha tremato il proprio
centro abitato** secondo le mappe di scuotimento di INGV, e quanto ci si può
fidare di quel numero.

## Cosa fa

La pagina (`make app-up`, poi <http://localhost:3010>) mostra per un Comune e
per un terremoto alla volta:

- l'accelerazione di picco stimata da INGV nel centro del Comune, con
  l'intervallo che la contiene 68 volte su 100;
- l'intensità e la velocità di picco;
- la stazione più vicina che ha registrato, a quanti chilometri è e cosa ha
  registrato;
- la versione della mappa e se è ancora automatica, cioè non rivista da un
  sismologo;
- lo stesso centro nei terremoti più forti dei dintorni, in ordine.

Un esempio dai dati: ad Amatrice, per il terremoto del 24 agosto 2016, la
mappa stima 0,486 g, con un intervallo tra 0,281 e 0,840 g. La stazione AMT,
a un chilometro, ha registrato 0,868 g.

## Cosa non fa

- **Non è un'allerta** e non dice cosa fare: valgono le indicazioni del
  Dipartimento della Protezione Civile e del Comune.
- **Non stima i danni.** Lo scuotimento non è il danno: dipende dagli
  edifici, che la mappa non conosce.
- **Non parla di frane, di rischio, di previsioni.** Il quadro d'insieme è
  compito di [Limen](https://github.com/agent-engineering-studio/limen).
- **Non usa un modello di intelligenza artificiale.** I numeri vengono dai
  file di INGV, le frasi da un programma. Chi costruisce un assistente sulle
  funzioni della libreria può far controllare ogni numero della risposta con
  `check_facts`.

## I limiti da conoscere

- Il Comune è **un punto**: il centro abitato sede del municipio. Le
  frazioni possono aver tremato in modo diverso.
- Dove non c'è una stazione vicina la mappa è un modello. A Finale Emilia,
  il 20 maggio 2012, la stazione più vicina era a 19 km: l'intervallo va da
  0,143 a 0,529 g, quasi un fattore 4.
- Le mappe cambiano. Quella del terremoto del 23 ottobre 2026 nel Tirreno è
  alla quinta elaborazione, l'ultima 26 giorni dopo la scossa. INGV pubblica
  solo l'ultima versione: la pagina conserva sul disco ogni versione che
  scarica.
- Non tutti i terremoti hanno una mappa: per i più vecchi e i più piccoli
  la pagina dice «non calcolato», che non vuol dire scuotimento nullo.

## Cosa resta all'ente

Il software è libero (Apache-2.0) e gira su un computer dell'ente con Docker,
senza account e senza chiavi: i dati di INGV sono aperti (il catalogo è
CC BY 4.0; le ShakeMap vanno citate come INGV). Si
configura con variabili d'ambiente: il nome dell'ente, il Comune su cui si
apre, quali terremoti elencare (vedi `app/README.md`). Nessun dato personale
è raccolto. La mappa di sfondo è OpenStreetMap, che vede l'indirizzo di chi
apre la pagina: si può sostituire con un servizio dell'ente.
