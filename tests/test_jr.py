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
