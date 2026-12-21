# Job radar

Motore automatico, senza AI, che ogni mattina cerca annunci di lavoro e li filtra con regole esplicite.
Gira su GitHub Actions e pubblica una pagina su GitHub Pages con i dati **cifrati**: chi apre la pagina vede solo una richiesta di frase segreta.

## Come funziona

1. **Raccolta** (`jr_fonti.py`), tutta gratuita e senza chiavi: portale inPA della Pubblica Amministrazione (bandi aperti),
   Himalayas (lavori da remoto aperti a chi vive in Italia), Jobicy, Remotive, Remote OK, Arbeitnow, Working Nomads e le pagine carriere
   pubbliche delle aziende (Greenhouse, Lever, SmartRecruiters, Recruitee, Workday). Nessun login, nessuno scraping di LinkedIn.
   Adzuna e Jooble sono supportati ma opzionali: chiedono chiavi a pagamento e senza secret vengono saltati.
2. **Filtro a regole** (`jr_filtro.py`, criteri in `criteri.esempio.json`): ruolo, esclusioni nel titolo, settore, sede
   (Roma; resto d'Italia solo remoto o ibrido; estero solo interamente da remoto), RAL minima, titolo di studio richiesto, certificazioni richieste,
   livello d'inglese, lingue locali, anni di esperienza. Ogni annuncio esce come *idoneo*, *da verificare* o *scartato*, sempre con i motivi.
3. **Deduplica e storico** (`jr_run.py`): lo stesso annuncio visto da più fonti diventa una riga sola; lo storico degli annunci già visti
   resta cifrato nel ramo `stato` (un solo commit, riscritto a ogni ciclo).
4. **Pagina** (`site/index.html`): decifra nel browser (WebCrypto), filtri per area, «solo nuove», stato personale e note
   salvati solo nel browser, con esportazione. Una scheda **LinkedIn** offre le ricerche già pronte da aprire a mano.

Le soglie personali non stanno nel repository: arrivano dal secret `JR_CRITERI` (JSON, ad esempio `{"ral_min": 44000}`),
che sostituisce le chiavi omonime di `criteri.esempio.json`. Il riepilogo pubblico delle Actions riporta solo conteggi e nomi delle fonti.

## Impostazione (una volta)

Settings → Secrets and variables → Actions → *New repository secret*:

| Secret | Obbligatorio | Contenuto |
|---|---|---|
| `JR_PAGE_KEY` | sì | frase segreta della pagina, almeno 12 caratteri |
| `JR_CRITERI` | no | JSON con le soglie personali |
| `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, `JOOBLE_KEY` | no | solo se un giorno si vogliono gli aggregatori a pagamento |

Settings → Pages → *Build and deployment* → Source: **GitHub Actions**.

## Comandi

```
python3 -m unittest discover -s tests          # prove offline
python3 jr_run.py --stato stato.enc --site site_out --campioni tests/campioni   # ciclo con annunci di esempio (serve JR_PAGE_KEY)
python3 jr_scopri.py                            # quali pagine carriere rispondono (da Actions: «Run workflow» con «scopri»)
```

Per aggiungere un'azienda: una voce in `fonti.json` → `aziende`, ad esempio
`{"nome": "Esempio", "ats": "greenhouse", "token": "esempio"}` oppure
`{"nome": "Esempio", "ats": "workday", "host": "esempio.wd3.myworkdayjobs.com", "tenant": "esempio", "sito": "Careers"}`.
