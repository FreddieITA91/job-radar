import json
import os
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT))

import jr_cripto
import jr_filtro
import jr_fonti
import jr_run

CAMPIONI = ROOT / "tests" / "campioni"


def carica():
    return {a["id"]: a for a in json.loads((CAMPIONI / "annunci.json").read_text(encoding="utf-8"))}


class Filtro(unittest.TestCase):
    def setUp(self):
        self.c = jr_filtro.carica_criteri({"ral_min": 44000})
        self.a = carica()

    def v(self, i):
        return jr_filtro.valuta(self.a[i], self.c)

    def test_idonea_roma(self):
        r = self.v("gh:x:1")
        self.assertEqual(r["esito"], "idonea", r)
        self.assertEqual(r["area"], "Roma")
        self.assertEqual(r["ral"], 52000)

    def test_fuori_roma_in_sede(self):
        r = self.v("gh:x:2")
        self.assertEqual(r["esito"], "scartata")
        self.assertIn("Fuori Roma senza remoto o ibrido", r["motivi"])

    def test_magistrale_e_tedesco(self):
        m = " ".join(self.v("lever:x:3")["motivi"])
        self.assertIn("Titolo di studio", m)
        self.assertIn("tedesco", m)

    def test_bachelor_or_master_e_pmp_plus_ma_inglese_b2(self):
        r = self.v("lever:x:4")
        m = " ".join(r["motivi"])
        self.assertNotIn("Titolo di studio", m)
        self.assertNotIn("PMP", m)
        self.assertIn("Inglese sopra il B1", m)
        self.assertEqual(r["area"], "UE")

    def test_junior_escluso(self):
        self.assertTrue(any("junior" in x for x in self.v("adzuna:5")["motivi"]))

    def test_ral_bassa(self):
        self.assertTrue(any("RAL sotto soglia" in x for x in self.v("adzuna:6")["motivi"]))

    def test_estratto_ibrido_pnrr(self):
        r = self.v("adzuna:7")
        self.assertEqual(r["esito"], "idonea", r)
        self.assertEqual(r["area"], "Italia")

    def test_fuori_ue(self):
        self.assertIn("Sede fuori dall'Unione Europea", self.v("lever:x:8")["motivi"])

    def test_it_e_magistrale_pmp(self):
        self.assertTrue(any("Titolo escluso" in x for x in self.v("gh:x:10")["motivi"]))
        m = " ".join(self.v("gh:x:11")["motivi"])
        self.assertIn("Titolo di studio", m)
        self.assertIn("PMP", m)

    def test_parole_intere(self):
        self.assertFalse(jr_filtro.trova("International Project Manager", ["intern"]))
        self.assertTrue(jr_filtro.trova("sistemi satellitari", ["satellit*"]))
        self.assertFalse(jr_filtro.trova("retention", ["rete"]))

    def test_importi(self):
        self.assertEqual(jr_filtro.importi("RAL 40k-48k"), [40000, 48000])
        self.assertEqual(jr_filtro.importi("stipendio 2.500 € al mese"), [])
        self.assertEqual(jr_filtro.importi("team di 12.000 persone"), [])


class Ciclo(unittest.TestCase):
    def test_ciclo_completo_cifrato_e_dedup(self):
        with tempfile.TemporaryDirectory() as d:
            os.environ["JR_PAGE_KEY"] = "frase-di-prova-lunga"
            os.environ["JR_CRITERI"] = '{"ral_min": 44000}'
            stato, site = Path(d, "stato.enc"), Path(d, "site")
            r = jr_run.main(["--stato", str(stato), "--site", str(site), "--campioni", str(CAMPIONI), "--oggi", "2026-12-20"])
            self.assertEqual(r["raccolti"], 11)
            dati = jr_cripto.decifra(json.loads((site / "data.enc").read_text()), "frase-di-prova-lunga")
            fibra = [x for x in dati["annunci"] if x["titolo"] == "Project Manager Fibra FTTH"]
            self.assertEqual(len(fibra), 1)                       # Greenhouse e Jooble uniti
            self.assertEqual(set(fibra[0]["fonti"]), {"Greenhouse", "Jooble"})
            self.assertTrue(fibra[0]["completo"] if "completo" in fibra[0] else True)
            self.assertEqual(fibra[0]["esito"], "idonea")           # l'estratto Jooble non sovrascrive la descrizione intera
            self.assertNotIn(b"Fibra", (site / "data.enc").read_bytes())
            self.assertNotIn(b"Fibra", stato.read_bytes())
            r2 = jr_run.main(["--stato", str(stato), "--site", str(site), "--campioni", str(CAMPIONI), "--oggi", "2026-12-21"])
            self.assertEqual(r2["nuove"], 0)
            self.assertTrue(dati["linkedin"][0]["url"].startswith("https://www.linkedin.com/jobs/search/?"))

    def test_rifiuta_senza_chiave(self):
        os.environ["JR_PAGE_KEY"] = "corta"
        with self.assertRaises(SystemExit):
            jr_run.main(["--campioni", str(CAMPIONI)])


class Fonti(unittest.TestCase):
    def test_pulisci_html_codificato(self):
        t = jr_fonti.pulisci("&lt;p&gt;Ciao&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Uno&lt;/li&gt;&lt;/ul&gt;")
        self.assertIn("Ciao", t)
        self.assertIn("• Uno", t)

    def test_greenhouse_normalizza(self):
        orig = jr_fonti.http
        jr_fonti.http = lambda url, *a, **k: {"jobs": [{"id": 7, "title": "PMO", "location": {"name": "Rome, Italy"},
                                                     "content": "&lt;p&gt;5G rollout&lt;/p&gt;", "absolute_url": "https://x/7",
                                                     "updated_at": "2026-12-19T10:00:00Z"}]}
        try:
            a = jr_fonti.greenhouse({"nome": "X", "token": "x"})[0]
        finally:
            jr_fonti.http = orig
        self.assertEqual((a["id"], a["sede"], a["completo"], a["data"]), ("gh:x:7", "Rome, Italy", True, "2026-12-19"))

    def test_lever_workplace(self):
        orig = jr_fonti.http
        jr_fonti.http = lambda url, *a, **k: [{"id": "ab", "text": "Program Manager", "categories": {"location": "Milan"},
                                               "workplaceType": "hybrid", "descriptionPlain": "Fiber", "lists": [], "createdAt": 1766000000000,
                                               "hostedUrl": "https://jobs.lever.co/x/ab"}]
        try:
            a = jr_fonti.lever({"nome": "X", "token": "x"})[0]
        finally:
            jr_fonti.http = orig
        self.assertTrue(a["remoto"])


if __name__ == "__main__":
    unittest.main()


class FontiLibere(unittest.TestCase):
    def finta(self, risposta, f, q):
        orig = jr_fonti.http
        jr_fonti.http = lambda url, *a, **k: risposta
        try:
            return f(q)
        finally:
            jr_fonti.http = orig

    def test_inpa_solo_aperti_e_roma(self):
        r = {"content": [
            {"id": "abc", "codice": "D1", "calculatedStatus": "OPEN", "sedi": ["Lazio", "Roma"], "figuraRicercata": "Project Manager",
             "titolo": "Avviso per 1 Project Manager PNRR", "descrizione": "<p>Laurea triennale</p>",
             "dataPubblicazione": "2026-12-14T11:00:00Z", "dataScadenza": "2026-12-29T22:59:00Z"},
            {"id": "old", "codice": "D0", "calculatedStatus": "CLOSED", "titolo": "Chiuso"}]}
        out = self.finta(r, jr_fonti.inpa, {"cosa": "project manager"})
        self.assertEqual(len(out), 1)
        a = out[0]
        self.assertEqual((a["azienda"], a["sede"], a["data"]), ("PA (D1)", "Roma, Lazio", "2026-12-14"))
        self.assertIn("Scadenza: 2026-12-29", a["testo"])
        v = jr_filtro.valuta(a, jr_filtro.carica_criteri())
        self.assertEqual((v["esito"], v["area"]), ("idonea", "Roma"))

    def test_himalayas_remoto_italia(self):
        r = {"jobs": [{"title": "Project Manager Fiber Rollout", "companyName": "X", "locationRestrictions": ["Italy"],
                       "description": "<p>FTTH network</p>", "minSalary": 50000, "maxSalary": 60000, "salaryPeriod": "annual",
                       "currency": "EUR", "pubDate": 1795107161, "guid": "https://himalayas.app/j/1", "applicationLink": "https://himalayas.app/j/1"}]}
        a = self.finta(r, jr_fonti.himalayas, {"cosa": "project manager", "paese": "Italy"})[0]
        v = jr_filtro.valuta(a, jr_filtro.carica_criteri({"ral_min": 44000}))
        self.assertEqual((v["esito"], v["area"], v["remoto"], v["ral"]), ("idonea", "Italia", True, 60000))

    def test_remoteok_salta_avviso_legale(self):
        r = [{"legal": "..."}, {"id": 1, "position": "Program Manager", "company": "Y", "location": "Europe", "url": "https://remoteok.com/1"}]
        self.assertEqual(len(self.finta(r, jr_fonti.remoteok, {})), 1)


class EsteroSoloRemoto(unittest.TestCase):
    def v(self, **k):
        a = dict(titolo="Program Manager Telecom", azienda="X", testo="Telecom network programme.", completo=True, paese="", remoto=None, sede="")
        a.update(k)
        return jr_filtro.valuta(a, jr_filtro.carica_criteri())

    def test_estero_in_presenza_scartato(self):
        r = self.v(sede="Amsterdam, Netherlands", paese="nl")
        self.assertIn("Estero in presenza o ibrido: valgono solo i ruoli interamente da remoto", r["motivi"])

    def test_estero_ibrido_scartato(self):
        r = self.v(sede="Munich, Germany", remoto=True, testo="Telecom programme, hybrid 3 days in office.")
        self.assertEqual(r["esito"], "scartata")

    def test_remoto_europa_idoneo(self):
        r = self.v(sede="Europe", solo_remoto=True)
        self.assertEqual((r["esito"], r["area"]), ("idonea", "Remoto"))

    def test_remoto_paese_ue_idoneo(self):
        r = self.v(sede="Berlin, Germany", paese="de", testo="Telecom programme. This is a fully remote role.")
        self.assertEqual(r["area"], "Remoto")

    def test_remoto_solo_usa_scartato(self):
        r = self.v(sede="Anywhere in the United States", solo_remoto=True)
        self.assertEqual(r["area"], "fuori UE")
        self.assertEqual(r["esito"], "scartata")

    def test_remoto_senza_regione_avvisa(self):
        r = self.v(sede="Remote", solo_remoto=True)
        self.assertEqual(r["area"], "Remoto")
        self.assertIn("Remoto: verificare che sia aperto a chi vive in Italia", r["avvisi"])
