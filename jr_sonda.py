"""Sonda temporanea: struttura del primo annuncio di ogni fonte gratuita."""
import json, urllib.request
UA = "Mozilla/5.0 (compatible; job-radar/1.0)"
def get(url, body=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None, headers={"User-Agent": UA, "Accept": "application/json", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.loads(r.read())
def show(n, x):
    print("SONDA", n, json.dumps(x, ensure_ascii=False)[:1800])
try:
    r = get("https://portale.inpa.gov.it/concorsi-smart/api/concorso-public-area/search-better?page=0&size=3", {"text": "project manager"})
    show("inpa-keys", {k: v for k, v in r.items() if k != "content"}); show("inpa-1", r["content"][0])
    r2 = get("https://portale.inpa.gov.it/concorsi-smart/api/concorso-public-area/search-better?page=0&size=3", {"text": "PNRR project manager", "status": ["OPEN"]})
    show("inpa-open", [c.get("titolo") for c in r2["content"]] + [r2.get("totalElements")])
except Exception as e: print("SONDA inpa ERR", e)
for n, u in [("himalayas", "https://himalayas.app/jobs/api/search?q=project%20manager&country=Italy"),
             ("jobicy", "https://jobicy.com/api/v2/remote-jobs?count=5&geo=europe&tag=project%20manager"),
             ("remotive", "https://remotive.com/api/remote-jobs?category=project-management&limit=3"),
             ("arbeitnow", "https://www.arbeitnow.com/api/job-board-api"),
             ("workingnomads", "https://www.workingnomads.com/api/exposed_jobs/")]:
    try:
        r = get(u)
        lst = r if isinstance(r, list) else next(v for v in r.values() if isinstance(v, list) and v and isinstance(v[0], dict))
        show(n + "-meta", {k: (v if not isinstance(v, list) else len(v)) for k, v in (r.items() if isinstance(r, dict) else [])})
        it = dict(lst[0]); [it.__setitem__(k, str(v)[:150]) for k, v in it.items() if isinstance(v, str)]
        show(n, it)
    except Exception as e: print("SONDA", n, "ERR", e)
