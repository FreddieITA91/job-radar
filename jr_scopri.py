"""Scoperta delle pagine carriere: prova per ogni azienda candidata i nomi più probabili su Greenhouse, Lever,
SmartRecruiters, Recruitee e Workday, e scrive quali rispondono e con quanti annunci (e quanti pertinenti).

Uso (in GitHub Actions, dove gli host sono raggiungibili):  python3 jr_scopri.py > scoperta.json
Il risultato serve per aggiornare a mano la lista "aziende" di fonti.json.
"""
from __future__ import annotations

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import jr_filtro
import jr_fonti

# Aziende di TLC, infrastrutture, spazio e difesa con sede o uffici in Italia/UE; i nomi sono tentativi da verificare.
CANDIDATE = {
    "Open Fiber": ["openfiber", "open-fiber"], "Fastweb": ["fastweb"], "WINDTRE": ["windtre", "wind-tre"],
    "Iliad": ["iliad", "iliaditalia"], "INWIT": ["inwit"], "EI Towers": ["eitowers"], "Cellnex": ["cellnex", "cellnextelecom"],
    "Sirti": ["sirti"], "Sielte": ["sielte"], "Retelit": ["retelit"], "Unidata": ["unidata"], "Eolo": ["eolo"],
    "Tiscali": ["tiscali"], "Aruba": ["aruba", "arubaspa"], "Ericsson": ["ericsson"], "Nokia": ["nokia"], "Prysmian": ["prysmian"],
    "Telespazio": ["telespazio"], "Thales Alenia Space": ["thalesaleniaspace"], "Leonardo": ["leonardo", "leonardocompany"],
    "Avio": ["avio", "avioaero"], "D-Orbit": ["d-orbit", "dorbit"], "Argotec": ["argotec"], "AIKO": ["aiko", "aikospace"],
    "Eutelsat": ["eutelsat", "eutelsatoneweb", "oneweb"], "SES": ["ses", "sessatellites"], "ICEYE": ["iceye"],
    "Isar Aerospace": ["isaraerospace", "isar-aerospace"], "The Exploration Company": ["theexplorationcompany", "exploration-company"],
    "Open Cosmos": ["open-cosmos", "opencosmos"], "Loft Orbital": ["loftorbital", "loft-orbital"], "Satellogic": ["satellogic"],
    "Exotrail": ["exotrail"], "Unseenlabs": ["unseenlabs"], "Kineis": ["kineis"], "Constellr": ["constellr"],
    "Rocket Factory Augsburg": ["rfa", "rocketfactoryaugsburg"], "OHB": ["ohb"], "Helsing": ["helsing"],
    "Quantum Systems": ["quantum-systems", "quantumsystems"], "Tekever": ["tekever"], "ARX Robotics": ["arx-robotics", "arxrobotics"],
    "Anduril": ["andurilindustries", "anduril"], "Shield AI": ["shieldai"], "Planet": ["planetlabs", "planet"],
    "Spire": ["spire"], "Starlab": ["starlab"], "Vantage Data Centers": ["vantagedatacenters", "vantage"],
    "Data4": ["data4", "data4group"], "Equinix": ["equinix"], "Digital Realty": ["digitalrealty"], "Stack Infrastructure": ["stackinfrastructure"],
    "Colt": ["colt", "colttechnologyservices"], "Vodafone": ["vodafone"], "Telenor": ["telenor"], "Elisa": ["elisa"],
    "Deutsche Glasfaser": ["deutscheglasfaser", "deutsche-glasfaser"], "Ufinet": ["ufinet"], "Netomnia": ["netomnia"],
    "Proximus": ["proximus"], "KPN": ["kpn"], "Tele2": ["tele2"], "Swisscom": ["swisscom"], "Nexi": ["nexi"],
    "Almaviva": ["almaviva"], "Engineering": ["engineering", "engineeringgroup"], "Webuild": ["webuild"], "RINA": ["rina"],
    "Terna": ["terna"], "Enel": ["enel"], "Fincantieri": ["fincantieri"], "Elettronica": ["elettronica", "elt-group"],
    "MBDA": ["mbda"], "Airbus": ["airbus"], "Thales": ["thales"], "Rheinmetall": ["rheinmetall"], "Saab": ["saab"],
    "Hensoldt": ["hensoldt"], "Indra": ["indra", "indracompany"], "GMV": ["gmv"], "Sener": ["sener"],
}
WORKDAY = [  # host, tenant, sito: tentativi da verificare
    ("Thales", "thales.wd3.myworkdayjobs.com", "thales", "Careers"),
    ("Airbus", "ag.wd3.myworkdayjobs.com", "ag", "Airbus"),
    ("Nokia", "nokia.wd3.myworkdayjobs.com", "nokia", "Nokia"),
    ("Ericsson", "ericsson.wd3.myworkdayjobs.com", "ericsson", "External"),
    ("Vodafone", "vodafone.wd3.myworkdayjobs.com", "vodafone", "VodafoneCareers"),
    ("Equinix", "equinix.wd1.myworkdayjobs.com", "equinix", "External"),
    ("Cellnex", "cellnex.wd3.myworkdayjobs.com", "cellnex", "Cellnex"),
    ("Digital Realty", "dlr.wd1.myworkdayjobs.com", "dlr", "careers"),
    ("Colt", "colt.wd3.myworkdayjobs.com", "colt", "Colt"),
    ("Hensoldt", "hensoldt.wd3.myworkdayjobs.com", "hensoldt", "HENSOLDT"),
    ("SES", "ses.wd3.myworkdayjobs.com", "ses", "SES"),
    ("Eutelsat", "eutelsat.wd3.myworkdayjobs.com", "eutelsat", "Eutelsat"),
]


def prova(nome, ats, token, criteri, eu=False):
    az = dict(nome=nome, ats=ats, token=token, eu=eu)
    try:
        r = jr_fonti.ATS[ats](az) if ats != "smartrecruiters" else jr_fonti.smartrecruiters(az, dettagli=False)
    except Exception as e:
        return dict(nome=nome, ats=ats, token=token, eu=eu, errore=jr_fonti.errore(e))
    pert = [a for a in r if jr_filtro.trova(a["titolo"], criteri["ruoli"])]
    ita = [a for a in r if jr_filtro.area(a, criteri)[0] in ("Roma", "Italia")]
    return dict(nome=nome, ats=ats, token=token, eu=eu, annunci=len(r), pertinenti=len(pert), italia=len(ita))


def prova_wd(nome, host, tenant, sito, criteri):
    az = dict(nome=nome, ats="workday", host=host, tenant=tenant, sito=sito)
    try:
        r = jr_fonti.workday(az, ["project manager"])
    except Exception as e:
        return dict(az, errore=jr_fonti.errore(e))
    return dict(az, annunci=len(r), pertinenti=sum(1 for a in r if jr_filtro.trova(a["titolo"], criteri["ruoli"])))


def main():
    criteri = jr_filtro.carica_criteri(os.environ.get("JR_CRITERI"))
    lavori = []
    for nome, slugs in CANDIDATE.items():
        for s in slugs:
            for ats in ("greenhouse", "smartrecruiters", "recruitee"):
                lavori.append((prova, (nome, ats, s, criteri)))
            lavori.append((prova, (nome, "lever", s, criteri, False)))
            lavori.append((prova, (nome, "lever", s, criteri, True)))
    for w in WORKDAY:
        lavori.append((prova_wd, (*w, criteri)))
    with ThreadPoolExecutor(12) as ex:
        esiti = list(ex.map(lambda l: l[0](*l[1]), lavori))
    trovati = [e for e in esiti if e.get("annunci")]
    print(json.dumps(dict(trovati=trovati, provati=len(esiti)), ensure_ascii=False, indent=1))
    somm = os.environ.get("GITHUB_STEP_SUMMARY")
    if somm:
        with open(somm, "a", encoding="utf-8") as f:
            f.write(f"### Scoperta pagine carriere\n\nProvati {len(esiti)} indirizzi, trovati {len(trovati)}.\n\n"
                    "| Azienda | ATS | Nome | Annunci | Pertinenti | In Italia |\n|---|---|---|---|---|---|\n" +
                    "".join(f"| {e['nome']} | {e['ats']}{' EU' if e.get('eu') else ''} | {e.get('token') or e.get('tenant')} | "
                            f"{e['annunci']} | {e['pertinenti']} | {e.get('italia', '')} |\n" for e in trovati))


if __name__ == "__main__":
    sys.exit(main())
