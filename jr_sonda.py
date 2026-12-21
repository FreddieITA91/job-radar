"""Sonda temporanea: prova fonti gratuite senza chiave e stampa codice, dimensione e inizio della risposta."""
import json, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor
UA = "Mozilla/5.0 (compatible; job-radar/1.0)"
P = [
 ("inpa-search", "https://portale.inpa.gov.it/concorsi-smart/api/concorso-public-area/search-better?page=0&size=5", {"text": "project manager"}),
 ("inpa-search2", "https://portale.inpa.gov.it/concorsi-smart/api/concorso-public-area/search-better?page=0&size=5", {"text": "PMO", "categoriaId": None, "regioneId": None, "status": ["OPEN"]}),
 ("inpa-rss", "https://www.inpa.gov.it/feed/", None),
 ("arbeitnow", "https://www.arbeitnow.com/api/job-board-api", None),
 ("jobicy", "https://jobicy.com/api/v2/remote-jobs?count=20&geo=europe&tag=project%20manager", None),
 ("jobicy-it", "https://jobicy.com/api/v2/remote-jobs?count=20&geo=italy", None),
 ("remotive", "https://remotive.com/api/remote-jobs?category=project-management&limit=20", None),
 ("himalayas", "https://himalayas.app/jobs/api?limit=20", None),
 ("himalayas-search", "https://himalayas.app/jobs/api/search?q=project%20manager&country=Italy", None),
 ("remoteok", "https://remoteok.com/api?tag=project-manager", None),
 ("workingnomads", "https://www.workingnomads.com/api/exposed_jobs/", None),
 ("eures", "https://europa.eu/eures/eures-apps/searchengine/page/jv-search/search", {"resultsPerPage": 5, "page": 1, "sortSearch": "BEST_MATCH", "keywords": [{"keyword": "project manager", "specificSearchCode": "EVERYWHERE"}], "locationCodes": ["it"]}),
 ("careerjet", "http://public.api.careerjet.net/search?locale_code=it_IT&keywords=project%20manager&location=Roma&affid=0&user_ip=1.1.1.1&user_agent=x&url=https://x", None),
 ("indeed-rss", "https://it.indeed.com/rss?q=pmo&l=Roma", None),
 ("infojobs", "https://www.infojobs.it/", None),
 ("helplavoro", "https://www.helplavoro.it/rss", None),
 ("lavoro-gov", "https://www.cliclavoro.gov.it/", None),
 ("google-jobs-feed", "https://www.bancalavoro.anpal.gov.it/", None),
]
for s in ["fibercop", "sparkle", "tim", "timgroup", "posteitaliane", "infratel", "acea", "a2a", "hera", "italgas", "snam", "anas",
          "italferr", "fsitaliane", "nttdata", "almaviva", "openfiber", "flashfiber", "eolo", "fastweb", "linkem", "opnet", "irideos",
          "retelit", "wiit", "aruba", "elmec", "sielte", "sirti", "ceit", "valtellina", "ciet", "site", "telebit", "d-orbit", "argotec"]:
    P.append((f"workable:{s}", f"https://apply.workable.com/api/v1/widget/accounts/{s}", None))
    P.append((f"personio:{s}", f"https://{s}.jobs.personio.de/xml", None))
    P.append((f"inrecruiting:{s}", f"https://{s}.intervieweb.it/annunci.php?lang=it&LAC={s}&k=&d=&t=&format=rss", None))
    P.append((f"sr:{s}", f"https://api.smartrecruiters.com/v1/companies/{s}/postings?limit=1", None))
    P.append((f"gh:{s}", f"https://boards-api.greenhouse.io/v1/boards/{s}/jobs", None))
    P.append((f"lever:{s}", f"https://api.lever.co/v0/postings/{s}?mode=json&limit=1", None))
    P.append((f"lever-eu:{s}", f"https://api.eu.lever.co/v0/postings/{s}?mode=json&limit=1", None))

def go(p):
    n, url, body = p
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Accept": "application/json, application/xml, */*", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            b = r.read()
            return n, r.status, len(b), b[:300].decode("utf-8", "replace").replace("\n", " ")
    except urllib.error.HTTPError as e:
        return n, e.code, 0, ""
    except Exception as e:
        return n, type(e).__name__, 0, str(e)[:80]

with ThreadPoolExecutor(12) as ex:
    for n, s, l, h in ex.map(go, P):
        vuoto = s == 200 and (l < 120 or '"jobs":[]' in h or '"content":[]' in h or h.startswith("[]"))
        if not n.split(":")[0] in ("workable", "personio", "inrecruiting", "sr", "gh", "lever", "lever-eu") or (s == 200 and not vuoto):
            print(f"SONDA {n} | {s} | {l} | {h[:300]}")
