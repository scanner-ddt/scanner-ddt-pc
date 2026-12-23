"""Import fornitori: intestazioni ingannevoli e ID ripetuti non devono sovrascrivere nulla."""
import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import core
from openpyxl import Workbook

T = Path(tempfile.mkdtemp())
a = core.Archivio(T / "arch")

# 1) foglio con una colonna "Note"/"Nazione" prima dell'ID: prima veniva presa come ID (regex "n")
righe = [["Nazione", "Sigla", "Fornitore", "ID", "Note"],
         ["IT", "BD", "SOFI S.a.s", "1", ""],
         ["IT", "BL", "Oleificio San Luca", "2", ""],
         ["IT", "BD", "Azienda Rossi", "3", "nota"]]
assert core.rileva_colonne(righe) == (1, 3, 2), core.rileva_colonne(righe)

# 2) ID ripetuti nel file: le righe vengono saltate, mai sovrascritte
voci = core.voci_da_righe(righe, 1, 1, 2)          # colonna sbagliata scelta di proposito (Sigla)
agg, mod, saltati = a.importa_voci("fornitori", voci)
print("colonna sbagliata:", agg, mod, saltati)
assert agg == 1 and mod == 0 and len(saltati) == 2  # solo BL (unico) entra, i due BD saltati
# 3) reimport con la colonna giusta: BL corretto in 2, gli altri aggiunti
agg, mod, saltati = a.importa_voci("fornitori", core.voci_da_righe(righe, 1, 3, 2))
print("colonna giusta:", agg, mod, saltati)
el = [(x["codice"], x["nome"]) for x in a.elenco("fornitori")]
print(el)
assert el == [("1", "SOFI S.a.s"), ("2", "Oleificio San Luca"), ("3", "Azienda Rossi")]

# 4) nessuna colonna ID
assert core.voci_da_righe(righe, 1, -1, 2)[0] == ("", "SOFI S.a.s")

# 5) lettura da file reale
wb = Workbook(); ws = wb.active; ws.title = "Fornitori"
for r in righe: ws.append(r)
f = T / "g.xlsx"; wb.save(f)
assert core.righe_excel(f, "Fornitori")[1] == ["IT", "BD", "SOFI S.a.s", "1", ""]
assert core.leggi_elenco_excel(f, "Fornitori")[0] == ("1", "SOFI S.a.s")
# 6) foglio come il gestionale: PROG. = fornitore + biomassa, stesso fornitore su più righe
g = [[""], ["PROG.", "DENOMINAZIONE", "P.IVA", "COD. IMPIANTO", "CAT. BIOMASSA", "COD. BIOMASSA", "CAT. FEEDSTOCK", "COD. FEEDSTOCK"],
     ["0uno", "La Quercia Soc", "1800490714", "BD", "Effluenti", "EF", "Digestato Tal quale", "DQ"],
     ["0bis", "La Quercia Soc", "1800490714", "BD", "Effluenti", "EF", "Digestato Separato", "DS"],
     ["1", "Soc. Agr. Don Matteo", "4064520712", "BD", "Colture dedicate", "CD", "Insilato triticale", "IT"],
     ["2", "Soc. Agr. Don Matteo", "4064520712", "BD", "Sottoprod.", "SA", "Paglia", "PG"],
     ["3", "Soc. Agr. Don Matteo", "4064520712", "BD", "Sottoprod.", "SA", "Fieno", "FI"],
     ["4", "Di Carlo", "4064620711", "BD", "Colture dedicate", "CD", "Insilato triticale", "IT"],
     ["5", "Di Carlo", "4064620711", "BD", "Colture dedicate", "CD", "Insilato triticale", "IT"]]
ini, cc, cn = core.rileva_colonne(g)
assert (ini, cc, cn) == (2, 0, 1), (ini, cc, cn)
det = core.rileva_dettaglio(g, ini, cc, cn)
assert det == 6, det
v = core.voci_da_righe(g, ini, cc, cn, det)
print(v)
assert len(v) == 7 and v[3] == ("2", "Soc. Agr. Don Matteo – Paglia")
assert v[5][1].endswith("(ID 4)") and v[6][1].endswith("(ID 5)")  # stesso nome e biomassa, ID diversi: nessuno perso
b = core.Archivio(T / "arch2")
agg, mod, salt = b.importa_voci("fornitori", v)
assert (agg, mod, salt) == (7, 0, []), (agg, mod, salt)
assert core.rileva_dettaglio([["ID", "Nome"], ["1", "A"], ["2", "B"]], 1, 0, 1) == -1  # nomi unici: niente dettaglio
# 7) stati: Da associare / Incompleto / Completo
A = core.Archivio
base = {"fornitore_id": 1, "trasportatore_id": 2, "progressivo": "6753", "data_ticket": "2026-12-01",
        "netto_kg": 28640, "numero_ddt": "10126"}
assert A.stato_di(base) == "Completo" and A.mancanti(base) == []
assert A.stato_di({**base, "numero_ddt": ""}) == "Incompleto" and A.mancanti({**base, "numero_ddt": ""}) == ["N. DDT"]
assert A.mancanti({**base, "netto_kg": None, "data_ticket": None}) == ["data ticket", "peso netto"]
assert A.stato_di({**base, "trasportatore_id": None}) == "Da associare"
assert A.mancanti({**base, "fornitore_id": None, "numero_ddt": None}) == ["fornitore", "N. DDT"]
print("TEST IMPORT SUPERATI")
