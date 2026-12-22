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
print("TEST IMPORT SUPERATI")
