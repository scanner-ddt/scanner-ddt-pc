import os, sys, shutil, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import core

def pdf_finto(p: Path, testo: str):
    import pymupdf
    d = pymupdf.open(); pg = d.new_page(); pg.insert_text((72, 72), testo, fontsize=20); d.save(p); d.close()

T = Path(tempfile.mkdtemp())
drive, arch, bk = T/"Drive"/"Scanner DDT", T/"Archivio DDT", T/"DiscoEsterno"
(drive/"Da inviare").mkdir(parents=True); (drive/"Inviati"/"2026-12-21").mkdir(parents=True)
pdf_finto(drive/"Da inviare"/"BD_6619.pdf", "DDT 6619 in attesa")
pdf_finto(drive/"Inviati"/"2026-12-21"/"BD_6034.pdf", "DDT 6034 gia inviato")
pdf_finto(drive/"Inviati"/"2026-12-21"/"BD_10012.pdf", "DDT 10012 gia inviato")
(drive/"Inviati"/"2026-12-21"/"BD_999.pdf").write_bytes(b"")  # file vuoto: archiviato comunque, hash valido
imp = core.Impostazioni(cartella_drive=str(drive), cartella_archivio=str(arch), cartella_backup=str(bk))
a = core.Archivio(arch)

print("--- 1° giro (backup NON collegato)")
e = core.sincronizza(imp, a); print(e.riepilogo(), e.avvisi, e.errori)
assert sorted(e.nuovi) == ["BD_10012.pdf", "BD_6034.pdf", "BD_6619.pdf", "BD_999.pdf"]
assert (drive/"Da inviare"/"BD_6619.pdf").exists(), "il DDT in attesa NON deve essere cancellato"
assert not (drive/"Inviati"/"2026-12-21").exists(), "cartella del giorno vuota rimossa"
assert len(e.rimossi_da_drive) == 3
assert any("non è collegato" in x for x in e.avvisi)

print("--- 2° giro: nulla di nuovo")
e = core.sincronizza(imp, a); print(e.riepilogo()); assert not e.nuovi and not e.rimossi_da_drive

print("--- lo script invia BD_6619: viene spostato in Inviati")
(drive/"Inviati"/"2026-12-22").mkdir(parents=True)
shutil.move(drive/"Da inviare"/"BD_6619.pdf", drive/"Inviati"/"2026-12-22"/"BD_6619.pdf")
e = core.sincronizza(imp, a); print(e.riepilogo())
assert e.rimossi_da_drive == ["BD_6619.pdf"] and not e.nuovi
assert a.db.execute("select inviato, rimosso_da_drive from ddt where nome_file='BD_6619.pdf'").fetchone()[:] == (1, 1)

print("--- stesso nome ma contenuto diverso (nuovo ticket con numero già usato)")
pdf_finto(drive/"Da inviare"/"BD_6034.pdf", "ALTRO documento")
e = core.sincronizza(imp, a); print(e.riepilogo())
nomi = sorted(p.name for p in (arch).rglob("*.pdf")); print(nomi)
assert any(n == "BD_6034_2.pdf" for n in nomi)

print("--- copia in archivio danneggiata: NON deve cancellare da Drive")
r = a.db.execute("select percorso from ddt where nome_file='BD_6034.pdf' and percorso like '%_2.pdf'").fetchone()
(arch/r[0]).write_bytes(b"rovinato")
(drive/"Inviati"/"x").mkdir(parents=True)
shutil.move(drive/"Da inviare"/"BD_6034.pdf", drive/"Inviati"/"x"/"BD_6034.pdf")
e = core.sincronizza(imp, a); print(e.riepilogo(), e.avvisi, e.errori)
assert any("ripristinata" in x for x in e.avvisi), "la copia rovinata va riparata da Drive"
assert core.sha256_file(arch/r[0]) == a.db.execute("select sha256 from ddt where percorso=?", (r[0],)).fetchone()[0]
assert not (drive/"Inviati"/"x"/"BD_6034.pdf").exists(), "dopo la riparazione il file va liberato da Drive"

print("--- copia rovinata ma originale gia tolto da Drive: il backup non deve copiarla")
r2 = a.db.execute("select percorso from ddt where nome_file='BD_10012.pdf'").fetchone()[0]
(arch/r2).write_bytes(b"rovinato")
print("--- backup collegato")
bk.mkdir()
e = core.sincronizza(imp, a); print(e.riepilogo())
assert (bk/core.NOME_DB).exists() and len(list(bk.rglob("*.pdf"))) == 4 and not (bk/r2).exists()
assert any("danneggiata" in x for x in e.errori)

print("--- elenchi e associazione")
f1 = a.aggiungi_voce("fornitori", "Oleificio Rossi"); f2 = a.aggiungi_voce("fornitori", "Agricola Bianchi")
t1 = a.aggiungi_voce("trasportatori", "Trasporti Verdi")
assert a.aggiungi_voce("fornitori", "oleificio rossi") == f1  # niente doppioni (maiuscole)
id6619 = a.db.execute("select id from ddt where nome_file='BD_6619.pdf'").fetchone()[0]
a.associa(id6619, f1, t1, "sansa")
print("elimina usato ->", a.elimina_voce("fornitori", f1), "| elimina non usato ->", a.elimina_voce("fornitori", f2))
assert [r["nome"] for r in a.elenco("fornitori")] == [] and len(a.elenco("fornitori", False)) == 1
righe = a.ddt(); print([(r["nome_file"], r["stato"], r["fornitore"]) for r in righe])
assert [r["nome_file"] for r in righe if r["data"] == righe[0]["data"]][:3] == sorted([r["nome_file"] for r in righe if r["data"] == righe[0]["data"]], key=core.chiave_naturale)[:3]
print("da associare:", a.conta_da_associare(), "| mesi:", a.mesi())

print("--- export Excel")
mese = a.mesi()[0]
f = core.esporta_excel(a, mese, arch/"Export"); print(f)
from openpyxl import load_workbook
wb = load_workbook(f); ws = wb["DDT"]
for row in ws.iter_rows(values_only=True): print(row)
print("riepilogo:", list(wb["Riepilogo"].iter_rows(values_only=True)))
print("\nTUTTI I TEST SUPERATI")
