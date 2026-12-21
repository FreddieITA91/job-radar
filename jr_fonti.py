"""Fonti degli annunci: API di aggregatori (Adzuna, Jooble) e pagine carriere pubbliche delle aziende
(Greenhouse, Lever, SmartRecruiters, Recruitee, Workday). Ogni funzione restituisce annunci normalizzati.

Nessuna fonte richiede login. Le chiavi degli aggregatori arrivano dalle variabili d'ambiente
ADZUNA_APP_ID, ADZUNA_APP_KEY e JOOBLE_KEY (secret del repository); senza chiave la fonte viene saltata.
"""
from __future__ import annotations

import html
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

UA = "job-radar/1.0 (+https://github.com/)"
TIMEOUT = 25
_ADZUNA_LOCK, _ADZUNA_PAUSA, _adzuna_ultima = threading.Lock(), 2.6, [0.0]  # piano gratuito: 25 richieste al minuto


def http(url: str, dati: dict | None = None, metodo: str | None = None) -> object:
    corpo = json.dumps(dati).encode() if dati is not None else None
    req = urllib.request.Request(url, data=corpo, method=metodo or ("POST" if corpo else "GET"),
                                 headers={"User-Agent": UA, "Accept": "application/json", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def pulisci(h: str | None) -> str:
    """HTML (anche già codificato come testo) in testo semplice, mantenendo gli a capo dei blocchi."""
    t = html.unescape(h or "")
    t = re.sub(r"(?i)<\s*(br|/p|/li|/h\d|/div|/tr)\s*/?>", "\n", t)
    t = re.sub(r"(?i)<\s*li[^>]*>", "\n• ", t)
    t = re.sub(r"<[^>]+>", " ", t)
    t = html.unescape(t)
    t = re.sub(r"[ \t\u00a0]+", " ", t)
    return re.sub(r"\n\s*\n+", "\n", t).strip()


def iso(x) -> str:
    if x in (None, ""):
        return ""
    if isinstance(x, (int, float)):
        return datetime.fromtimestamp(x / 1000 if x > 1e11 else x, timezone.utc).date().isoformat()
    return str(x)[:10]


def annuncio(**k) -> dict:
    base = dict(id="", fonte="", titolo="", azienda="", sede="", paese="", remoto=None, testo="", completo=False,
                ral_min=None, ral_max=None, ral_testo="", link="", data="", settore_noto=False, solo_remoto=False)
    base.update({a: b for a, b in k.items() if b is not None})
    base["titolo"] = re.sub(r"\s+", " ", pulisci(base["titolo"]))
    return base


# ------------------------------------------------------------------ aggregatori

def adzuna(q: dict) -> list[dict]:
    app_id, app_key = os.environ.get("ADZUNA_APP_ID"), os.environ.get("ADZUNA_APP_KEY")
    if not (app_id and app_key):
        return []
    paese = q.get("paese", "it")
    par = {"app_id": app_id, "app_key": app_key, "results_per_page": q.get("n", 50), "what": q["cosa"],
           "max_days_old": q.get("giorni", 3), "sort_by": "date", "content-type": "application/json"}
    if q.get("dove"):
        par["where"] = q["dove"]
    url = f"https://api.adzuna.com/v1/api/jobs/{paese}/search/1?" + urllib.parse.urlencode(par)
    with _ADZUNA_LOCK:
        attesa = _adzuna_ultima[0] + _ADZUNA_PAUSA - time.monotonic()
        if attesa > 0:
            time.sleep(attesa)
        try:
            risultati = http(url).get("results", [])
        finally:
            _adzuna_ultima[0] = time.monotonic()
    out = []
    for j in risultati:
        stimato = str(j.get("salary_is_predicted", "0")) == "1"
        out.append(annuncio(
            id=f"adzuna:{j.get('id')}", fonte="Adzuna", titolo=j.get("title"),
            azienda=(j.get("company") or {}).get("display_name", ""),
            sede=", ".join((j.get("location") or {}).get("area", [])[::-1]) or (j.get("location") or {}).get("display_name", ""),
            paese=paese, testo=pulisci(j.get("description")), completo=False,
            ral_min=None if stimato else j.get("salary_min"), ral_max=None if stimato else j.get("salary_max"),
            link=j.get("redirect_url"), data=iso(j.get("created"))))
    return out


def jooble(q: dict) -> list[dict]:
    key = os.environ.get("JOOBLE_KEY")
    if not key:
        return []
    r = http(f"https://jooble.org/api/{key}", {"keywords": q["cosa"], "location": q.get("dove", ""), "page": "1"})
    out = []
    for j in r.get("jobs", []):
        out.append(annuncio(
            id=f"jooble:{j.get('id')}", fonte="Jooble", titolo=j.get("title"), azienda=j.get("company"),
            sede=j.get("location"), paese=q.get("paese", ""), testo=pulisci(j.get("snippet")), completo=False,
            ral_testo=j.get("salary") or "", link=j.get("link"), data=iso(j.get("updated"))))
    return out


# ------------------------------------------------------------------ pagine carriere

def greenhouse(az: dict) -> list[dict]:
    r = http(f"https://boards-api.greenhouse.io/v1/boards/{az['token']}/jobs?content=true")
    return [annuncio(id=f"gh:{az['token']}:{j['id']}", fonte="Greenhouse", titolo=j.get("title"), azienda=az["nome"],
                     sede=(j.get("location") or {}).get("name", ""), testo=pulisci(j.get("content")), completo=True,
                     link=j.get("absolute_url"), data=iso(j.get("first_published") or j.get("updated_at")),
                     settore_noto=az.get("settore", True))
            for j in r.get("jobs", [])]


def lever(az: dict) -> list[dict]:
    dominio = "api.eu.lever.co" if az.get("eu") else "api.lever.co"
    out = []
    for j in http(f"https://{dominio}/v0/postings/{az['token']}?mode=json"):
        cat = j.get("categories") or {}
        parti = [j.get("descriptionPlain") or ""]
        for l in j.get("lists") or []:
            parti.append((l.get("text") or "") + "\n" + pulisci(l.get("content")))
        parti.append(j.get("additionalPlain") or "")
        wt = (j.get("workplaceType") or "").lower()
        out.append(annuncio(id=f"lever:{az['token']}:{j['id']}", fonte="Lever", titolo=j.get("text"), azienda=az["nome"],
                            sede=" / ".join(filter(None, [cat.get("location")] + (cat.get("allLocations") or []))),
                            remoto=True if wt in ("remote", "hybrid") else (False if wt == "onsite" else None), solo_remoto=wt == "remote",
                            paese=(j.get("country") or "").lower(), testo="\n".join(parti), completo=True,
                            link=j.get("hostedUrl"), data=iso(j.get("createdAt")), settore_noto=az.get("settore", True)))
    return out


def smartrecruiters(az: dict, dettagli: bool = True) -> list[dict]:
    base = f"https://api.smartrecruiters.com/v1/companies/{az['token']}/postings"
    out = []
    for j in http(base + "?limit=100").get("content", []):
        loc = j.get("location") or {}
        a = annuncio(id=f"sr:{az['token']}:{j['id']}", fonte="SmartRecruiters", titolo=j.get("name"), azienda=az["nome"],
                     sede=", ".join(filter(None, [loc.get("city"), loc.get("region"), loc.get("country")])),
                     paese=(loc.get("country") or "").lower(), remoto=True if loc.get("remote") or loc.get("hybrid") else None, solo_remoto=bool(loc.get("remote")),
                     link=f"https://jobs.smartrecruiters.com/{az['token']}/{j['id']}", data=iso(j.get("releasedDate")),
                     settore_noto=az.get("settore", True))
        out.append(a)
    if dettagli:
        for a in out:
            a["_dettaglio"] = base + "/" + a["id"].rsplit(":", 1)[1]
    return out


def smartrecruiters_dettaglio(a: dict) -> None:
    d = http(a.pop("_dettaglio"))
    sez = ((d.get("jobAd") or {}).get("sections") or {})
    a["testo"] = "\n".join(pulisci((sez.get(k) or {}).get("text")) for k in ("jobDescription", "qualifications", "additionalInformation"))
    a["completo"] = bool(a["testo"].strip())
    a["link"] = d.get("postingUrl") or a["link"]


def recruitee(az: dict) -> list[dict]:
    r = http(f"https://{az['token']}.recruitee.com/api/offers/")
    out = []
    for j in r.get("offers", []):
        out.append(annuncio(id=f"rec:{az['token']}:{j['id']}", fonte="Recruitee", titolo=j.get("title"), azienda=az["nome"],
                            sede=", ".join(filter(None, [j.get("city"), j.get("country")])),
                            paese=(j.get("country_code") or "").lower(),
                            remoto=True if j.get("remote") or j.get("hybrid") else None, solo_remoto=bool(j.get("remote")),
                            testo=pulisci((j.get("description") or "") + "\n" + (j.get("requirements") or "")), completo=True,
                            link=j.get("careers_url"), data=iso(j.get("published_at") or j.get("created_at")),
                            settore_noto=az.get("settore", True)))
    return out


def workday(az: dict, ricerche: list[str]) -> list[dict]:
    """Workday: az ha host (es. azienda.wd3.myworkdayjobs.com), tenant e sito. Una ricerca per parola chiave."""
    base = f"https://{az['host']}/wday/cxs/{az['tenant']}/{az['sito']}"
    visti, out = set(), []
    for cosa in ricerche:
        r = http(base + "/jobs", {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": cosa})
        for j in r.get("jobPostings", []):
            path = j.get("externalPath")
            if not path or path in visti:
                continue
            visti.add(path)
            a = annuncio(id=f"wd:{az['tenant']}:{path.rsplit('_', 1)[-1]}", fonte="Workday", titolo=j.get("title"),
                         azienda=az["nome"], sede=j.get("locationsText", ""),
                         link=f"https://{az['host']}/{az['sito']}{path}", settore_noto=az.get("settore", True))
            a["_dettaglio"] = base + path
            out.append(a)
    return out


def workday_dettaglio(a: dict) -> None:
    d = (http(a.pop("_dettaglio")) or {}).get("jobPostingInfo") or {}
    a["testo"] = pulisci(d.get("jobDescription"))
    a["completo"] = bool(a["testo"])
    a["sede"] = ", ".join(filter(None, [d.get("location")] + (d.get("additionalLocations") or []))) or a["sede"]
    paese = d.get("country") if isinstance(d.get("country"), dict) else {}
    if paese.get("descriptor") and paese["descriptor"].lower() not in a["sede"].lower():
        a["sede"] += ", " + paese["descriptor"]
    rt = (d.get("remoteType") or "").lower()
    if "remote" in rt or "hybrid" in rt or "ibrid" in rt:
        a["remoto"] = True
    a["data"] = iso(d.get("startDate")) or a["data"]
    a["link"] = d.get("externalUrl") or a["link"]


# ------------------------------------------------------------------ fonti gratuite senza chiave

def _ente(j: dict) -> str:
    for k in ("ente", "enteNome", "nomeEnte", "denominazioneEnte", "enteRiferimento", "amministrazione", "entiRiferimento"):
        v = j.get(k)
        if isinstance(v, list) and v:
            v = v[0]
        if isinstance(v, dict):
            v = v.get("denominazione") or v.get("nome") or v.get("descrizione")
        if isinstance(v, str) and v.strip():
            return v.strip()
    return f"PA ({j.get('codice') or str(j.get('id', ''))[:8]})"


def inpa(q: dict) -> list[dict]:
    """Portale del reclutamento della Pubblica Amministrazione (inPA): bandi e avvisi aperti, i più recenti per primi."""
    r = http("https://portale.inpa.gov.it/concorsi-smart/api/concorso-public-area/search-better?page=0&size=50", {"text": q["cosa"]})
    out = []
    for j in r.get("content", []):
        if j.get("calculatedStatus") != "OPEN":
            continue
        titolo = j.get("figuraRicercata") or j.get("titolo") or ""
        scad = iso(j.get("dataScadenza"))
        out.append(annuncio(id=f"inpa:{j.get('id')}", fonte="inPA", titolo=titolo[:200], azienda=_ente(j),
                            sede=", ".join(reversed(j.get("sedi") or [])), paese="it", remoto=None,
                            testo=(j.get("titolo") or "") + "\n" + pulisci(j.get("descrizione")) + (f"\nScadenza: {scad}" if scad else ""),
                            completo=True, settore_noto=True, data=iso(j.get("dataPubblicazione")),
                            link=f"https://www.inpa.gov.it/bandi-e-avvisi/dettaglio-bando-avviso/?concorso_id={j.get('id')}"))
    return out


def himalayas(q: dict) -> list[dict]:
    """Himalayas: lavori da remoto; con "paese" restano solo quelli aperti a chi vive in quel paese."""
    par = {"q": q["cosa"]}
    if q.get("paese"):
        par["country"] = q["paese"]
    out = []
    for pagina in range(1, q.get("pagine", 2) + 1):
        par["page"] = pagina
        r = http("https://himalayas.app/jobs/api/search?" + urllib.parse.urlencode(par))
        for j in r.get("jobs", []):
            annua = (j.get("salaryPeriod") or "annual") == "annual"
            out.append(annuncio(id=f"himalayas:{j.get('guid')}", fonte="Himalayas", solo_remoto=True, titolo=j.get("title"), azienda=j.get("companyName"),
                                sede=", ".join(j.get("locationRestrictions") or []) or "Remote", remoto=True,
                                testo=pulisci(j.get("description")), completo=True,
                                ral_min=j.get("minSalary") if annua and (j.get("currency") in (None, "EUR")) else None,
                                ral_max=j.get("maxSalary") if annua and (j.get("currency") in (None, "EUR")) else None,
                                link=j.get("applicationLink") or j.get("guid"), data=iso(j.get("pubDate"))))
        if len(r.get("jobs", [])) < 20:
            break
    return out


def jobicy(q: dict) -> list[dict]:
    par = {"count": 50, "geo": q.get("geo", "europe")}
    if q.get("tag"):
        par["tag"] = q["tag"]
    r = http("https://jobicy.com/api/v2/remote-jobs?" + urllib.parse.urlencode(par))
    return [annuncio(id=f"jobicy:{j.get('id')}", fonte="Jobicy", solo_remoto=True, titolo=j.get("jobTitle"), azienda=j.get("companyName"),
                     sede=j.get("jobGeo") or "Remote", remoto=True, testo=pulisci(j.get("jobDescription")), completo=True,
                     ral_min=j.get("annualSalaryMin") if j.get("salaryCurrency") == "EUR" else None,
                     ral_max=j.get("annualSalaryMax") if j.get("salaryCurrency") == "EUR" else None,
                     link=j.get("url"), data=iso(j.get("pubDate")))
            for j in r.get("jobs", [])]


def remotive(q: dict) -> list[dict]:
    r = http("https://remotive.com/api/remote-jobs?" + urllib.parse.urlencode({"category": q.get("categoria", "project-management")}))
    return [annuncio(id=f"remotive:{j.get('id')}", fonte="Remotive", solo_remoto=True, titolo=j.get("title"), azienda=j.get("company_name"),
                     sede=j.get("candidate_required_location") or "Remote", remoto=True, testo=pulisci(j.get("description")),
                     completo=True, ral_testo=j.get("salary") or "", link=j.get("url"), data=iso(j.get("publication_date")))
            for j in r.get("jobs", [])]


def remoteok(q: dict) -> list[dict]:
    r = http("https://remoteok.com/api?" + urllib.parse.urlencode({"tag": q.get("tag", "project-manager")}))
    return [annuncio(id=f"remoteok:{j.get('id')}", fonte="Remote OK", solo_remoto=True, titolo=j.get("position"), azienda=j.get("company"),
                     sede=j.get("location") or "Remote", remoto=True, testo=pulisci(j.get("description")), completo=True,
                     link=j.get("url"), data=iso(j.get("date")))
            for j in r if isinstance(j, dict) and j.get("position")]


def arbeitnow(q: dict) -> list[dict]:
    r = http("https://www.arbeitnow.com/api/job-board-api")
    return [annuncio(id=f"arbeitnow:{j.get('slug')}", fonte="Arbeitnow", titolo=j.get("title"), azienda=j.get("company_name"),
                     sede=j.get("location") or "", remoto=True if j.get("remote") else None, testo=pulisci(j.get("description")),
                     completo=True, link=j.get("url"), data=iso(j.get("created_at")), solo_remoto=bool(j.get("remote")))
            for j in r.get("data", [])]


def workingnomads(q: dict) -> list[dict]:
    return [annuncio(id=f"wn:{j.get('url')}", fonte="Working Nomads", solo_remoto=True, titolo=j.get("title"), azienda=j.get("company_name"),
                     sede=j.get("location") or "Remote", remoto=True, testo=pulisci(j.get("description")), completo=True,
                     link=j.get("url"), data=iso(j.get("pub_date")))
            for j in http("https://www.workingnomads.com/api/exposed_jobs/")]


LIBERE = {"inpa": inpa, "himalayas": himalayas, "jobicy": jobicy, "remotive": remotive, "remoteok": remoteok,
          "arbeitnow": arbeitnow, "workingnomads": workingnomads}


ATS = {"greenhouse": greenhouse, "lever": lever, "smartrecruiters": smartrecruiters, "recruitee": recruitee}
DETTAGLIO = {"SmartRecruiters": smartrecruiters_dettaglio, "Workday": workday_dettaglio}


def errore(e: Exception) -> str:
    if isinstance(e, urllib.error.HTTPError):
        return f"HTTP {e.code}"
    return type(e).__name__ + (f": {e.reason}" if hasattr(e, "reason") else f": {e}")[:120]
