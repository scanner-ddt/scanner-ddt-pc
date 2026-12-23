import sys, shutil, sqlite3, tempfile, datetime as dt
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import core

def pdf(p: Path, testo: str, soggetto: str | None = None):
    import pymupdf
    d = pymupdf.open(); pg = d.new_page(); pg.insert_text((72, 72), testo)
    if soggetto is not None: d.set_metadata({"subject": soggetto, "title": p.stem})
    d.save(p); d.close()

T = Path(tempfile.mkdtemp())
drive, arch = T / "Drive", T / "Archivio"
(drive / "Da inviare").mkdir(parents=True)

print("--- archivio della versione 1: viene aggiornato senza perdere dati")
arch.mkdir()
v1 = sqlite3.connect(arch / core.NOME_DB)
v1.executescript("""CREATE TABLE meta (chiave TEXT PRIMARY KEY, valore TEXT);
CREATE TABLE fornitori (id INTEGER PRIMARY KEY, nome TEXT NOT NULL UNIQUE COLLATE NOCASE, attivo INTEGER NOT NULL DEFAULT 1);
CREATE TABLE trasportatori (id INTEGER PRIMARY KEY, nome TEXT NOT NULL UNIQUE COLLATE NOCASE, attivo INTEGER NOT NULL DEFAULT 1);
CREATE TABLE ddt (id INTEGER PRIMARY KEY, nome_file TEXT NOT NULL, sigla TEXT, progressivo TEXT, data TEXT NOT NULL, ora TEXT,
 sha256 TEXT NOT NULL UNIQUE, byte INTEGER, percorso TEXT NOT NULL, fornitore_id INTEGER, trasportatore_id INTEGER,
 note TEXT DEFAULT '', inviato INTEGER NOT NULL DEFAULT 0, rimosso_da_drive INTEGER NOT NULL DEFAULT 0, archiviato_il TEXT NOT NULL);
INSERT INTO meta VALUES ('versione_schema','1'); INSERT INTO fornitori(nome) VALUES ('Vecchio Fornitore');
INSERT INTO ddt(nome_file,sigla,progressivo,data,ora,sha256,byte,percorso,archiviato_il) VALUES ('BD_100.pdf','BD','100','2026-12-01','08:00','abc',1,'2026/12/BD_100.pdf','x');""")
v1.commit(); v1.close()
a = core.Archivio(arch)
print([dict(r) for r in a.db.execute("select * from meta")], a.elenco("fornitori", False)[0]["nome"], a.ddt()[0]["netto_kg"])
assert a.db.execute("select valore from meta where chiave='versione_schema'").fetchone()[0] == "2"

print("--- PDF dal telefono con data e peso netto (come lo scrive l'app, con \\/ di Android)")
if Path("/tmp/pdft/BD_6619.pdf").exists():      # creato dal generatore Java dell'app (prova locale)
    shutil.copy("/tmp/pdft/BD_6619.pdf", drive / "Da inviare" / "BD_6619.pdf")
else:                                             # su GitHub: stesso contenuto delle proprietà
    pdf(drive / "Da inviare" / "BD_6619.pdf", "t", '{"id":"6619","data":"14\\/11\\/2026","netto":"20420"}')
pdf(drive / "Da inviare" / "BD_6620.pdf", "x", '{"id":"6620","data":"28\\/11\\/2026","netto":"18500"}')
pdf(drive / "Da inviare" / "BD_6598.pdf", "y", '{"id":"6598","data":"05/12/2026","netto":""}')
pdf(drive / "Da inviare" / "BD_6601.pdf", "z")                                      # PDF vecchio, senza dati
imp = core.Impostazioni(cartella_drive=str(drive), cartella_archivio=str(arch))
e = core.sincronizza(imp, a); print(e.riepilogo(), e.errori)
for r in a.ddt(): print(f'{r["data_doc"]}  ID={r["progressivo"]:>5}  netto={r["netto_kg"]}  ticket={r["data_ticket"]}')
r = {x["progressivo"]: x for x in a.ddt()}
assert r["6619"]["data_ticket"] == "2026-11-14" and r["6619"]["netto_kg"] == 20420
assert r["6620"]["data_ticket"] == "2026-11-28" and r["6620"]["netto_kg"] == 18500
assert r["6598"]["netto_kg"] is None and r["6601"]["data_ticket"] is None
ordine = [x["progressivo"] for x in a.ddt()]
assert ordine[:2] == ["6619", "6620"], ordine   # ordinati per data del ticket, poi ID

print("--- modifica di ID, data, netto, N. DDT (errore riscontrato)")
a.aggiorna_ddt(r["6601"]["id"], progressivo="6600", data_ticket=core.data_iso("01/12/26"), netto_kg=core.peso_kg("12.300"), numero_ddt="DDT 145/A")
x = [d for d in a.ddt() if d["id"] == r["6601"]["id"]][0]
print(x["progressivo"], x["data_ticket"], x["netto_kg"], x["numero_ddt"]); assert (x["progressivo"], x["data_ticket"], x["netto_kg"]) == ("6600", "2026-12-01", 12300)
assert core.data_iso("31/02/2026") is None and core.data_iso("2026-12-05") == "2026-12-05"

print("--- fornitori con ID: import da Excel stile gestionale")
from openpyxl import Workbook
wb = Workbook(); ws = wb.active; ws.title = "Anagrafiche"
ws.append(["GESTIONALE BIOMETANO 2026"]); ws.append([])
ws.append(["ID", "Ragione sociale", "Matrice"])
for row in [(1, "Oleificio Rossi srl", "sansa"), (2, "Azienda Agricola Bianchi", "trinciato"), (3.0, "Vecchio Fornitore", "letame"), (4, "Oleificio Rossi srl", "dup")]:
    ws.append(list(row))
wb.create_sheet("Altro"); f = T / "GESTIONALE_2026.xlsx"; wb.save(f)
print("fogli:", core.fogli_excel(f))
voci = core.leggi_elenco_excel(f, "Anagrafiche"); print("voci:", voci)
assert voci == [("1", "Oleificio Rossi srl – sansa"), ("2", "Azienda Agricola Bianchi – trinciato"),
                ("3", "Vecchio Fornitore – letame"), ("4", "Oleificio Rossi srl – dup")]
print("import:", a.importa_voci("fornitori", voci))
print([(x["codice"], x["nome"]) for x in a.elenco("fornitori")])
assert [x["codice"] for x in a.elenco("fornitori")] == ["1", "2", "3", "4", ""]
print("re-import:", a.importa_voci("fornitori", voci))
try:
    a.aggiungi_voce("fornitori", "Nuovo", "2"); print("ERRORE: doppio ID accettato")
except ValueError as ex:
    print("doppio ID bloccato:", ex)
t = a.aggiungi_voce("trasportatori", "Trasporti Verdi")
a.associa(r["6619"]["id"], a.elenco("fornitori")[0]["id"], t)
# filtri per fornitore e trasportatore
tutti = len(a.ddt())
assert [x["id"] for x in a.ddt(fornitori_ids=[a.elenco("fornitori")[0]["id"]])] == [r["6619"]["id"]]
assert [x["id"] for x in a.ddt(trasportatori_ids=[t])] == [r["6619"]["id"]]
assert a.ddt(fornitori_ids=[]) == [] and len(a.ddt(fornitori_ids=None)) == tutti
assert len(a.ddt(cerca="Trasporti Verdi")) == 1
print("filtri fornitore/trasportatore ok")
# stati nel database: 6619 associato ma senza N. DDT -> Incompleto; con N. DDT -> Completo
x = [d for d in a.ddt() if d["id"] == r["6619"]["id"]][0]
print("stato 6619:", x["stato"], x["mancanti"])
assert x["stato"] == "Incompleto" and "N. DDT" in x["mancanti"]
prima = a.conta_da_associare()
a.aggiorna_ddt(x["id"], numero_ddt="10126", netto_kg=x["netto_kg"] or 20420, data_ticket=x["data_ticket"] or "2026-11-14")
x = [d for d in a.ddt() if d["id"] == r["6619"]["id"]][0]
assert x["stato"] == "Completo", x
assert a.conta_da_associare() == prima - 1
assert all(d["stato"] != "Completo" for d in a.ddt(solo_da_associare=True))
print("stati ok")

print("--- export")
mese = "2026-11"; out = core.esporta_excel(a, mese, arch / "Export")
from openpyxl import load_workbook
wb = load_workbook(out)
for row in wb["DDT"].iter_rows(values_only=True): print(row)
for row in wb["Riepilogo"].iter_rows(values_only=True): print(row)
assert wb["DDT"].cell(1, 8).value == "Vasca / Trincea" and wb["DDT"].cell(2, 4).value == 1
print("\nTEST VERSIONE 2 SUPERATI")

# import fornitori (colonne e ID ripetuti)
import runpy; runpy.run_path(str(Path(__file__).resolve().parent / "test_import.py"))
