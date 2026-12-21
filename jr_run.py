"""Ciclo giornaliero: raccoglie gli annunci, li filtra a regole, li unisce allo storico e pubblica la pagina cifrata.

Uso:  python3 jr_run.py --stato stato.enc --site site
Variabili: JR_PAGE_KEY (obbligatoria per pubblicare), JR_CRITERI (JSON opzionale), ADZUNA_APP_ID, ADZUNA_APP_KEY, JOOBLE_KEY.
Lo storico (annunci già visti, con esito) è cifrato con la stessa frase e non contiene dati personali.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import unicodedata
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import jr_cripto
import jr_filtro
import jr_fonti

ROOT = Path(__file__).resolve().parent
TIENI_GIORNI = 90       # oltre, un annuncio non più visto esce dallo storico
MOSTRA_GIORNI = 45      # finestra della pagina
MOSTRA_SCARTATE = 7     # le scartate restano visibili (in fondo) per una settimana


def chiave_dup(a: dict) -> str:
    norm = lambda s: re.sub(r"[^a-z0-9]+", " ", unicodedata.normalize("NFKD", (s or "").lower()).encode("ascii", "ignore").decode()).strip()
    az = re.sub(r"\b(s ?p ?a|s ?r ?l|spa|srl|group|gruppo|italia|italy|ltd|gmbh|inc|sa|nv|bv|ag)\b", "", norm(a["azienda"])).strip()
    return f"{az}|{norm(a['titolo'])}"


def raccogli(fonti: dict, log: list) -> list[dict]:
    lavori = []
    for q in fonti.get("adzuna", []):
        lavori.append((f"Adzuna {q.get('paese', 'it')} «{q['cosa']}»", jr_fonti.adzuna, q))
    for q in fonti.get("jooble", []):
        lavori.append((f"Jooble «{q['cosa']}» {q.get('dove', '')}".strip(), jr_fonti.jooble, q))
    for nome, f in jr_fonti.LIBERE.items():
        for q in fonti.get(nome, []):
            etichetta = q.get("cosa") or q.get("tag") or q.get("geo") or q.get("categoria") or ""
            lavori.append((f"{nome} «{etichetta}»" if etichetta else nome, f, q))
    for az in fonti.get("aziende", []):
        if az.get("ats") == "workday":
            lavori.append((f"{az['nome']} (Workday)", lambda x: jr_fonti.workday(x, fonti.get("ricerche_workday", ["project manager"])), az))
        elif az.get("ats") in jr_fonti.ATS:
            lavori.append((f"{az['nome']} ({az['ats']})", jr_fonti.ATS[az["ats"]], az))

    def esegui(l):
        nome, f, arg = l
        try:
            r = f(arg)
            return nome, r, None
        except Exception as e:  # una fonte che non risponde non ferma le altre
            return nome, [], jr_fonti.errore(e)

    annunci = []
    with ThreadPoolExecutor(8) as ex:
        for nome, r, err in ex.map(esegui, lavori):
            log.append(dict(fonte=nome, annunci=len(r), errore=err))
            annunci += r
    return annunci


def completa(annunci: list[dict], criteri: dict, log: list) -> None:
    """Scarica la descrizione intera solo dove serve (SmartRecruiters, Workday) e solo per titoli pertinenti."""
    da_fare = [a for a in annunci if a.get("_dettaglio")]
    utili = [a for a in da_fare if jr_filtro.trova(a["titolo"], criteri["ruoli"])]
    for a in da_fare:
        if a not in utili:
            a.pop("_dettaglio", None)

    def uno(a):
        try:
            jr_fonti.DETTAGLIO[a["fonte"]](a)
            return None
        except Exception as e:
            a.pop("_dettaglio", None)
            return jr_fonti.errore(e)

    with ThreadPoolExecutor(8) as ex:
        errori = [e for e in ex.map(uno, utili) if e]
    if utili:
        log.append(dict(fonte="dettagli annunci", annunci=len(utili), errore=f"{len(errori)} non letti" if errori else None))


def unisci(storico: dict, annunci: list[dict], criteri: dict, oggi: str) -> dict:
    voci = storico.setdefault("annunci", {})
    for a in annunci:
        k = chiave_dup(a)
        v = voci.get(k)
        esito = jr_filtro.valuta(a, criteri)
        if v is None:
            v = voci[k] = dict(primo_visto=oggi, fonti={})
        elif v.get("completo") and not a.get("completo"):
            # un estratto non sostituisce la descrizione intera già vista da un'altra fonte
            v["fonti"][a["fonte"]] = a["link"]
            v["ultimo_visto"] = oggi
            continue
        v.update({x: a[x] for x in ("titolo", "azienda", "sede", "link", "data", "completo", "fonte")})
        v["fonti"][a["fonte"]] = a["link"]
        v["ultimo_visto"] = oggi
        v.update(esito)
    limite = (date.fromisoformat(oggi) - timedelta(days=TIENI_GIORNI)).isoformat()
    storico["annunci"] = {k: v for k, v in voci.items() if v.get("ultimo_visto", oggi) >= limite}
    return storico


def link_linkedin(fonti: dict) -> list[dict]:
    out = []
    for r in fonti.get("linkedin", []):
        par = {"keywords": r["cosa"], "location": r.get("dove", "Italia"), "f_TPR": "r604800", "sortBy": "DD"}
        if r.get("remoto"):
            par["f_WT"] = "2" if r["remoto"] == "solo" else "2,3"
        etichetta = {"solo": " · solo remoto", True: " · remoto/ibrido"}.get(r.get("remoto"), "")
        out.append(dict(nome=r["cosa"] + " · " + r.get("dove", "Italia") + etichetta,
                        url="https://www.linkedin.com/jobs/search/?" + urllib.parse.urlencode(par)))
    return out


def pagina(storico: dict, log: list, fonti: dict, oggi: str) -> dict:
    da = (date.fromisoformat(oggi) - timedelta(days=MOSTRA_GIORNI)).isoformat()
    da_sc = (date.fromisoformat(oggi) - timedelta(days=MOSTRA_SCARTATE)).isoformat()
    righe = []
    for k, v in storico["annunci"].items():
        if v.get("primo_visto", oggi) < da:
            continue
        if v.get("esito") == "scartata" and v.get("primo_visto", oggi) < da_sc:
            continue
        righe.append(dict(k=k, **{x: v.get(x) for x in ("titolo", "azienda", "sede", "area", "remoto", "ral", "esito", "motivi",
                                                         "avvisi", "punti", "link", "fonti", "primo_visto", "ultimo_visto", "data")},
                          nuova=v.get("primo_visto") == oggi, attiva=v.get("ultimo_visto") == oggi))
    ordine = {"idonea": 0, "da_verificare": 1, "scartata": 2}
    righe.sort(key=lambda r: (ordine[r["esito"]], -int((r["primo_visto"] or "0").replace("-", "")), -(r["punti"] or 0)))
    conta = {e: sum(1 for r in righe if r["esito"] == e) for e in ("idonea", "da_verificare", "scartata")}
    nuove = sum(1 for r in righe if r["nuova"] and r["esito"] != "scartata")
    return dict(generato=datetime.now(timezone.utc).isoformat(timespec="minutes"), oggi=oggi, annunci=righe, conta=conta,
                nuove=nuove, fonti=log, linkedin=link_linkedin(fonti))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--stato", default="stato.enc")
    ap.add_argument("--site", default="site_out")
    ap.add_argument("--fonti", default=str(ROOT / "fonti.json"))
    ap.add_argument("--campioni", help="cartella di annunci normalizzati (JSON) da usare al posto delle fonti, per le prove")
    ap.add_argument("--oggi", default=date.today().isoformat())
    args = ap.parse_args(argv)

    frase = os.environ.get("JR_PAGE_KEY", "")
    if len(frase) < jr_cripto.MIN_CHIAVE:
        sys.exit(f"JR_PAGE_KEY assente o più corta di {jr_cripto.MIN_CHIAVE} caratteri: il ciclo non parte")
    criteri = jr_filtro.carica_criteri(os.environ.get("JR_CRITERI"))
    fonti = json.loads(Path(args.fonti).read_text(encoding="utf-8"))

    stato_p = Path(args.stato)
    storico = jr_cripto.decifra(json.loads(stato_p.read_text()), frase) if stato_p.exists() else {"annunci": {}}

    log = []
    if args.campioni:
        annunci = [a for f in sorted(Path(args.campioni).glob("*.json")) for a in json.loads(f.read_text(encoding="utf-8"))]
        log.append(dict(fonte="campioni", annunci=len(annunci), errore=None))
    else:
        annunci = raccogli(fonti, log)
        completa(annunci, criteri, log)
    storico = unisci(storico, annunci, criteri, args.oggi)
    storico["ultimo_ciclo"] = dict(oggi=args.oggi, fonti=log)

    stato_p.write_text(json.dumps(jr_cripto.cifra(storico, frase)))
    site = Path(args.site)
    site.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "site" / "index.html", site / "index.html")
    (site / ".nojekyll").write_text("")
    dati = pagina(storico, log, fonti, args.oggi)
    (site / "data.enc").write_text(json.dumps(jr_cripto.cifra(dati, frase)))

    riepilogo = dict(oggi=args.oggi, raccolti=len(annunci), **dati["conta"], nuove=dati["nuove"],
                     fonti_ok=sum(1 for l in log if not l["errore"]), fonti_ko=[f"{l['fonte']}: {l['errore']}" for l in log if l["errore"]])
    print(json.dumps(riepilogo, ensure_ascii=False, indent=1))
    somm = os.environ.get("GITHUB_STEP_SUMMARY")
    if somm:  # solo conteggi e nomi delle fonti: nessun annuncio né criterio nel registro pubblico delle Actions
        with open(somm, "a", encoding="utf-8") as f:
            f.write(f"### Job radar {args.oggi}\n\nRaccolti {len(annunci)} · idonei {dati['conta']['idonea']} · "
                    f"da verificare {dati['conta']['da_verificare']} · scartati {dati['conta']['scartata']} · nuovi {dati['nuove']}\n\n"
                    "| Fonte | Annunci | Errore |\n|---|---|---|\n" +
                    "".join(f"| {l['fonte']} | {l['annunci']} | {l['errore'] or ''} |\n" for l in log))
    return riepilogo


if __name__ == "__main__":
    main()
