"""Filtro a regole: decide se un annuncio è idoneo, da verificare o da scartare, e perché.

Nessuna AI: solo parole chiave e regole esplicite, tutte in criteri.esempio.json (più il secret JR_CRITERI).
Un annuncio normalizzato è un dict con: titolo, azienda, sede, paese (codice ISO o ""), remoto (True/False/None),
testo, completo (True se il testo è la descrizione intera e non un estratto), ral_min, ral_max, settore_noto.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent

UE = {
    "at": ["austria", "österreich", "wien", "vienna"], "be": ["belgium", "belgio", "belgique", "brussels", "bruxelles"],
    "bg": ["bulgaria", "sofia"], "hr": ["croatia", "croazia", "zagreb"], "cy": ["cyprus", "cipro"],
    "cz": ["czech", "czechia", "repubblica ceca", "prague", "praga"], "dk": ["denmark", "danimarca", "copenhagen"],
    "ee": ["estonia", "tallinn"], "fi": ["finland", "finlandia", "helsinki", "espoo"],
    "fr": ["france", "francia", "paris", "parigi", "toulouse", "lyon", "nice", "sophia antipolis"],
    "de": ["germany", "germania", "deutschland", "berlin", "berlino", "munich", "münchen", "monaco di baviera", "frankfurt",
           "hamburg", "bremen", "darmstadt", "stuttgart", "düsseldorf", "cologne", "köln"],
    "gr": ["greece", "grecia", "athens", "atene"], "hu": ["hungary", "ungheria", "budapest"],
    "ie": ["ireland", "irlanda", "dublin", "dublino", "cork"], "it": [],
    "lv": ["latvia", "lettonia", "riga"], "lt": ["lithuania", "lituania", "vilnius"],
    "lu": ["luxembourg", "lussemburgo", "betzdorf"], "mt": ["malta"],
    "nl": ["netherlands", "paesi bassi", "olanda", "nederland", "amsterdam", "rotterdam", "the hague", "noordwijk", "eindhoven", "delft"],
    "pl": ["poland", "polonia", "warsaw", "varsavia", "krakow", "kraków", "wroclaw", "gdansk"],
    "pt": ["portugal", "portogallo", "lisbon", "lisbona", "porto"], "ro": ["romania", "bucharest", "bucarest"],
    "sk": ["slovakia", "slovacchia", "bratislava"], "si": ["slovenia", "ljubljana"],
    "es": ["spain", "spagna", "españa", "madrid", "barcelona", "barcellona", "valencia", "sevilla"],
    "se": ["sweden", "svezia", "sverige", "stockholm", "stoccolma", "gothenburg", "kiruna"],
}
EUROPA_REMOTO = ["europe", "europa", "emea", "eu", "european union", "unione europea"]
FULL_REMOTO = re.compile(r"full(y|-)?\s*remote|100\s*%\s*remote|remote[- ]first|work from anywhere|lavoro (completamente|interamente) da remoto|"
                         r"totalmente da remoto|100\s*%\s*(da )?remoto|remote\s*\((europe|emea|eu)\)", re.I)
APERTO_OVUNQUE = ["worldwide", "anywhere", "global", "ovunque"]
FUORI_UE = ["united kingdom", "uk", "england", "london", "londra", "scotland", "switzerland", "svizzera", "schweiz", "suisse",
            "zurich", "zürich", "geneva", "ginevra", "lausanne", "norway", "norvegia", "oslo", "usa", "united states", "canada",
            "india", "singapore", "australia", "dubai", "uae", "israel", "turkey", "serbia", "ukraine", "brazil", "mexico",
            "japan", "china", "philippines", "egypt", "saudi", "qatar", "south africa"]

PREFERENZA = re.compile(
    r"preferib|preferred|preferably|preferable|\bplus\b|nice to have|is an asset|an asset|desirable|gradit|titolo preferenziale|"
    r"advantage|vantaggio|ideally|idealmente|would be a bonus|bonus|optional|facoltativ|costituir[aà] (un )?(titolo|valore)|"
    r"apprezzat|welcome|benvenut|beneficial|considerat[oa] un", re.I)
TITOLO_ALTO = re.compile(
    r"master'?s?\s+(degree|in\b|of\b|level)|masters\b|master universitario|master di (i|ii|1|2|primo|secondo)\b|"
    r"\bmaster (universitario|post|di specializzazione)|laurea (magistrale|specialistica|quinquennale|di secondo livello|v\.?o\.?)|"
    r"\bmagistrale\b|vecchio ordinamento|\bm\.?sc\.?\b|\bmba\b|\bm\.?eng\b|\b(advanced|post-?graduate|graduate)\s+degree|"
    r"university master|ingegnere magistrale|\bdiplom-ingenieur\b|\bdipl\.?-ing\b", re.I)
TRIENNALE_OK = re.compile(
    r"bachelor|triennale|laurea di primo livello|\bb\.?sc\b|\bb\.?eng\b|\bb\.?s\.?\b|or equivalent|o equivalente|equivalent experience|"
    r"esperienza equivalente|or relevant experience|or similar experience", re.I)
CERT = re.compile(r"\b(pmp|prince\s?2|pgmp|apmp|apm\s+(?:pmq|pfq|certif\w*))\b", re.I)
INGLESE = re.compile(r"\b(english|inglese|anglais|englisch|ingl[eé]s)\b", re.I)
LIVELLO_ALTO = re.compile(r"\b(b2|c1|c2)\b|madrelingua|native|bilingu", re.I)
FLUENTE = re.compile(r"fluent|fluency|fluente|ottim[ao]|eccellente|excellent|proficien|advanced|avanzat|business level|"
                     r"professional working|full professional|scritto e parlato|written and spoken", re.I)
RICHIESTO = re.compile(r"requir|richiest|necessari|indispensabil|essenziale|essential|must|obbligatori|mandatory|needed|"
                       r"\b(b1|b2|c1|c2)\b|fluent|fluency|fluente|ottim|eccellent|excellent|proficien|madrelingua|native|"
                       r"conoscenza|knowledge|speak|parl|skills? in|level|livello|competenz|command of|working", re.I)
ANNI = re.compile(r"(\d{1,2})\s*\+?\s*(?:[-–]\s*(\d{1,2})\s*)?(?:years?|anni|jahre|ans|años|jaar)", re.I)
IMPORTO = re.compile(r"(\d{2,3})(?:[.,\s'](\d{3}))?(?:[.,]\d{2})?\s*(k\b|mila\b|000\b)?", re.I)
CONTESTO_SOLDI = re.compile(r"ral|salar|retribuzion|stipendio|compenso|€|eur\b|euro|gehalt|salaire|salario|pay|compensation|"
                            r"remunerat|lordi|gross|annu", re.I)
FRASI = re.compile(r"(?<=[.!?;:])\s+|\n+|•|·|\u2022|\s-\s")
PAROLE_LINGUA = {
    "tedesco": [" und ", " der ", " die ", " mit ", " für ", " wir ", " sie ", " ihre ", " das "],
    "francese": [" et ", " les ", " des ", " pour ", " avec ", " nous ", " vous ", " une ", " dans "],
    "olandese": [" en ", " het ", " van ", " voor ", " met ", " wij ", " jij ", " een ", " zijn "],
    "spagnolo": [" y ", " los ", " para ", " las ", " nuestro ", " experiencia ", " sus ", " trabajo ", " equipo "],
    "svedese": [" och ", " att ", " för ", " med ", " som ", " vi ", " du ", " är ", " på "],
}
PAROLE_INGLESE = [" and ", " the ", " with ", " for ", " you ", " our ", " will ", " are ", " of "]
PAROLE_ITALIANO = [" e ", " il ", " per ", " con ", " della ", " dei ", " che ", " una ", " delle "]


def carica_criteri(extra: str | dict | None = None) -> dict:
    c = json.loads((ROOT / "criteri.esempio.json").read_text(encoding="utf-8"))
    if isinstance(extra, str) and extra.strip():
        extra = json.loads(extra)
    if isinstance(extra, dict):
        c.update({k: v for k, v in extra.items() if not k.startswith("_")})
    return c


@lru_cache(maxsize=4096)
def _rx(parola: str) -> re.Pattern:
    radice = parola.endswith("*")
    p = re.escape(parola.rstrip("*")).replace(r"\ ", r"[\s\-]+")
    return re.compile(r"(?<![\w])" + p + (r"" if radice else r"(?![\w])"), re.I)


def trova(testo: str, parole) -> list[str]:
    return [p for p in parole if _rx(p).search(testo or "")]


def frasi(testo: str) -> list[str]:
    return [f.strip() for f in FRASI.split(testo or "") if f and f.strip()]


def importi(testo: str) -> list[int]:
    """Cifre annue plausibili (20.000-400.000) vicine a parole su retribuzione o euro."""
    out = []
    for m in IMPORTO.finditer(testo or ""):
        finestra = testo[max(0, m.start() - 40): m.end() + 25]
        if not CONTESTO_SOLDI.search(finestra):
            continue
        a, b, suff = m.group(1), m.group(2), (m.group(3) or "").lower()
        if b:
            v = int(a + b)
        elif suff in ("k", "mila", "000"):
            v = int(a) * 1000
        else:
            continue
        if re.search(r"mese|month|monat|mois|/m\b|mensil", finestra, re.I):
            continue
        if 20_000 <= v <= 400_000:
            out.append(v)
    return out


def lingua_prevalente(testo: str) -> str:
    t = " " + re.sub(r"\s+", " ", (testo or "").lower()) + " "
    conta = {k: sum(t.count(w) for w in ws) for k, ws in PAROLE_LINGUA.items()}
    conta["inglese"] = sum(t.count(w) for w in PAROLE_INGLESE)
    conta["italiano"] = sum(t.count(w) for w in PAROLE_ITALIANO)
    lingua, n = max(conta.items(), key=lambda kv: kv[1])
    return lingua if n >= 8 else ""


def area(a: dict, c: dict) -> tuple[str, bool | None]:
    """Restituisce (area, remoto): area è Roma, Italia, UE, fuori UE oppure "" se non determinabile."""
    sede = " ".join(x for x in (a.get("sede"), a.get("titolo")) if x)
    tutto = " ".join(x for x in (sede, a.get("testo")) if x)
    remoto = a.get("remoto")
    if remoto is None and trova(sede, c["remoto"]):
        remoto = True
    if remoto is None and trova(a.get("testo", ""), c["remoto"]):
        remoto = True
    paese = (a.get("paese") or "").lower()
    if trova(sede, c["sedi_roma"]):
        return "Roma", remoto
    if paese == "it" or trova(sede, c["citta_italia"]):
        return "Italia", remoto
    if paese in UE or any(trova(sede, v) for v in UE.values()):
        return "UE", remoto
    if trova(sede, FUORI_UE) or (paese and paese not in UE):
        return "fuori UE", remoto
    if remoto and trova(sede or tutto, EUROPA_REMOTO):
        return "UE", remoto
    return "", remoto


def valuta(a: dict, c: dict) -> dict:
    titolo, testo = a.get("titolo") or "", a.get("testo") or ""
    tutto = " ".join(x for x in (titolo, a.get("azienda") or "", testo) if x)
    motivi, avvisi, punti = [], [], 0

    if not trova(titolo, c["ruoli"]):
        motivi.append("Ruolo non pertinente")
    esclusi = trova(titolo, c["escludi_titolo"]) + [r for r in c.get("escludi_titolo_regex", []) if re.search(r, titolo, re.I)]
    if esclusi:
        motivi.append("Titolo escluso (" + ", ".join(e.rstrip("*") for e in esclusi[:3]) + ")")

    settore = a.get("settore_noto") or bool(trova(tutto, c["settori"]))
    if settore:
        punti += 3
    elif a.get("completo"):
        motivi.append("Settore non pertinente (nessun riferimento a TLC, infrastrutture, PA/PNRR, spazio o difesa)")
    else:
        avvisi.append("Settore da verificare")

    zona, remoto = area(a, c)
    if zona in ("UE", "fuori UE", ""):
        # all'estero conta solo il lavoro interamente da remoto dall'Italia, non il trasferimento
        sede = a.get("sede") or ""
        full = a.get("solo_remoto") or trova(sede, ["remote", "remoto"]) or FULL_REMOTO.search(testo)
        europa = trova(sede, EUROPA_REMOTO + ["italy", "italia"]) or any(trova(sede, v) for v in UE.values() if v)
        ovunque = trova(sede, APERTO_OVUNQUE) and not trova(sede, FUORI_UE)
        if full and (zona != "fuori UE" or europa or ovunque):
            if not (europa or ovunque or zona == "UE"):
                avvisi.append("Remoto: verificare che sia aperto a chi vive in Italia")
            zona, remoto = "Remoto", True
    if zona == "UE":
        motivi.append("Estero in presenza o ibrido: valgono solo i ruoli interamente da remoto")
    elif zona == "fuori UE":
        motivi.append("Sede fuori dall'Unione Europea")
    elif zona == "Italia" and not remoto:
        if a.get("completo") or remoto is False:
            motivi.append("Fuori Roma senza remoto o ibrido")
        else:
            avvisi.append("Fuori Roma: verificare remoto o ibrido")
    elif zona == "":
        avvisi.append("Sede da verificare")
    punti += {"Roma": 2, "Italia": 1, "Remoto": 1}.get(zona, 0) + (1 if remoto else 0)

    cifre = [v for v in (a.get("ral_min"), a.get("ral_max")) if v] or importi(testo) or importi(a.get("ral_testo") or "")
    ral = max(cifre) if cifre else None
    if ral and c.get("ral_min") and ral < c["ral_min"]:
        motivi.append(f"RAL sotto soglia ({ral:,} €)".replace(",", "."))
    elif ral:
        punti += 2
    else:
        avvisi.append("RAL non indicata")

    for f in frasi(testo):
        pref = bool(PREFERENZA.search(f))
        if TITOLO_ALTO.search(f) and not TRIENNALE_OK.search(f) and not pref:
            motivi.append("Titolo di studio superiore alla triennale richiesto: «" + f[:140] + "»")
        m = CERT.search(f)
        if m and not pref:
            motivi.append(f"Certificazione {m.group(1).upper()} richiesta: «" + f[:140] + "»")
        if INGLESE.search(f) and not pref:
            if LIVELLO_ALTO.search(f):
                motivi.append("Inglese sopra il B1 richiesto: «" + f[:140] + "»")
            elif FLUENTE.search(f):
                avvisi.append("Inglese fluente richiesto")
        for lingua, nomi in c["lingue_escluse"].items():
            if trova(f, nomi) and RICHIESTO.search(f) and not pref:
                motivi.append(f"Lingua locale richiesta ({lingua}): «" + f[:140] + "»")
        for m in ANNI.finditer(f):
            n = max(int(x) for x in m.groups() if x)
            if c.get("anni_avviso") and n >= c["anni_avviso"] and n <= 40:
                avvisi.append(f"Richiesti {n} anni di esperienza: verificare il settore")
    if a.get("completo"):
        lp = lingua_prevalente(testo)
        if lp in c["lingue_escluse"]:
            motivi.append(f"Annuncio scritto in {lp}: lingua locale quasi certamente richiesta")
        punti += 1
    elif testo:
        avvisi.append("Requisiti da leggere nell'annuncio (estratto breve)")

    motivi, avvisi = list(dict.fromkeys(motivi)), list(dict.fromkeys(avvisi))
    if motivi:
        esito = "scartata"
    elif any(x.startswith(("Settore", "Fuori Roma", "Sede", "Remoto:")) for x in avvisi):
        esito = "da_verificare"
    else:
        esito = "idonea"
    return dict(esito=esito, motivi=motivi, avvisi=avvisi, area=zona, remoto=remoto, ral=ral, punti=punti)
