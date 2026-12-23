"""Scanner DDT – PC: motore di archiviazione.

Legge i PDF che l'app del telefono carica su Google Drive (cartella sincronizzata
con Google Drive per desktop), li copia nell'archivio sul PC verificandone
l'integrità, li registra nel database e libera Drive solo quando è sicuro:
  - il file è già stato inviato (lo script lo ha spostato in "Inviati");
  - la copia in archivio esiste e ha la stessa impronta SHA-256.

Il database (SQLite) è pensato per essere ripreso così com'è dal futuro methasync.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import shutil
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

NOME_DB = "archivio_ddt.sqlite"
CARTELLA_DA_INVIARE = "Da inviare"
CARTELLA_INVIATI = "Inviati"

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (chiave TEXT PRIMARY KEY, valore TEXT);
CREATE TABLE IF NOT EXISTS fornitori (
    id INTEGER PRIMARY KEY, nome TEXT NOT NULL UNIQUE COLLATE NOCASE, attivo INTEGER NOT NULL DEFAULT 1,
    codice TEXT NOT NULL DEFAULT '');   -- ID del fornitore come nel gestionale Excel
CREATE TABLE IF NOT EXISTS trasportatori (
    id INTEGER PRIMARY KEY, nome TEXT NOT NULL UNIQUE COLLATE NOCASE, attivo INTEGER NOT NULL DEFAULT 1,
    codice TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS ddt (
    id INTEGER PRIMARY KEY,
    nome_file TEXT NOT NULL,          -- nome originale, es. BD_6619.pdf
    sigla TEXT,                       -- es. BD
    progressivo TEXT,                 -- ID del ticket pesa (N. Progressivo), es. 6619 – modificabile
    data TEXT NOT NULL,               -- giorno di scansione AAAA-MM-GG
    data_ticket TEXT,                 -- data stampata sul ticket AAAA-MM-GG – modificabile
    netto_kg INTEGER,                 -- peso netto dal ticket – modificabile
    numero_ddt TEXT NOT NULL DEFAULT '',  -- numero e/o nomenclatura del DDT
    ora TEXT,                         -- HH:MM
    sha256 TEXT NOT NULL UNIQUE,      -- impronta del file: identifica il documento
    byte INTEGER,
    percorso TEXT NOT NULL,           -- percorso relativo nell'archivio, es. 2026/12/BD_6619.pdf
    fornitore_id INTEGER REFERENCES fornitori(id),
    trasportatore_id INTEGER REFERENCES trasportatori(id),
    note TEXT DEFAULT '',
    inviato INTEGER NOT NULL DEFAULT 0,       -- 1 = visto nella cartella "Inviati"
    rimosso_da_drive INTEGER NOT NULL DEFAULT 0,
    archiviato_il TEXT NOT NULL
);
"""

# colonne aggiunte nella versione 2: per gli archivi creati con la versione 1
MIGRAZIONI = [
    ("ddt", "data_ticket", "TEXT"),
    ("ddt", "netto_kg", "INTEGER"),
    ("ddt", "numero_ddt", "TEXT NOT NULL DEFAULT ''"),
    ("fornitori", "codice", "TEXT NOT NULL DEFAULT ''"),
    ("trasportatori", "codice", "TEXT NOT NULL DEFAULT ''"),
]


# ----------------------------------------------------------------- utilità

def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for blocco in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blocco)
    return h.hexdigest()


def separa_nome(nome_file: str) -> tuple[str, str]:
    """BD_6619.pdf -> ('BD', '6619'). Se il nome non segue lo schema, restituisce ('', nome senza estensione)."""
    base = Path(nome_file).stem
    m = re.match(r"^([A-Za-z]{2})_(.+)$", base)
    return (m.group(1).upper(), m.group(2)) if m else ("", base)


def chiave_naturale(s: str):
    """Ordinamento naturale: BD_999 prima di BD_1000."""
    # ogni pezzo è (tipo, valore): numeri e testo si confrontano sempre senza errori
    return [(0, int(t), "") if t.isdigit() else (1, 0, t.lower()) for t in re.split(r"(\d+)", s or "") if t]


# ----------------------------------------------------------- impostazioni

@dataclass
class Impostazioni:
    cartella_drive: str = ""        # es. G:\Il mio Drive\Scanner DDT
    cartella_archivio: str = ""     # es. C:\Users\...\Documents\Archivio DDT
    cartella_backup: str = ""       # facoltativa, es. E:\Backup DDT (disco esterno)
    intervallo_sec: int = 60
    libera_drive: bool = True       # cancella da Drive i file già inviati e archiviati

    @staticmethod
    def file_config() -> Path:
        base = os.environ.get("APPDATA") or str(Path.home() / ".config")
        return Path(base) / "ScannerDDT-PC" / "impostazioni.json"

    @classmethod
    def carica(cls) -> "Impostazioni":
        f = cls.file_config()
        if f.exists():
            try:
                dati = json.loads(f.read_text(encoding="utf-8"))
                return cls(**{k: v for k, v in dati.items() if k in cls.__dataclass_fields__})
            except Exception:
                pass
        return cls()

    def salva(self) -> None:
        f = self.file_config()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(self.__dict__, indent=2, ensure_ascii=False), encoding="utf-8")

    def pronte(self) -> bool:
        return bool(self.cartella_drive and self.cartella_archivio)


# --------------------------------------------------------------- database

class Archivio:
    def __init__(self, cartella_archivio: str | Path):
        self.radice = Path(cartella_archivio)
        self.radice.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.radice / NOME_DB, timeout=30, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)
        for tabella, colonna, tipo in MIGRAZIONI:
            esistenti = {r[1] for r in self.db.execute(f"PRAGMA table_info({tabella})")}
            if colonna not in esistenti:
                self.db.execute(f"ALTER TABLE {tabella} ADD COLUMN {colonna} {tipo}")
        self.db.execute("CREATE INDEX IF NOT EXISTS ddt_data ON ddt(data)")
        self.db.execute("INSERT OR REPLACE INTO meta VALUES ('versione_schema', '2')")
        self.db.commit()

    def chiudi(self):
        self.db.close()

    # ---- elenchi fornitori / trasportatori (con codice/ID come nel gestionale)
    def elenco(self, tabella: str, solo_attivi: bool = True) -> list[sqlite3.Row]:
        assert tabella in ("fornitori", "trasportatori")
        q = f"SELECT id, codice, nome, attivo FROM {tabella}" + (" WHERE attivo = 1" if solo_attivi else "")
        righe = self.db.execute(q).fetchall()
        return sorted(righe, key=lambda r: (chiave_naturale(r["codice"]) if r["codice"] else [(2, 0, "")], r["nome"].lower()))

    def _controlla_codice(self, tabella: str, codice: str, escludi_id: int | None = None) -> None:
        if not codice:
            return
        r = self.db.execute(f"SELECT id, nome FROM {tabella} WHERE codice = ? AND attivo = 1", (codice,)).fetchone()
        if r and r["id"] != escludi_id:
            raise ValueError(f"L'ID {codice} è già usato da «{r['nome']}»")

    def aggiungi_voce(self, tabella: str, nome: str, codice: str = "") -> int:
        assert tabella in ("fornitori", "trasportatori")
        nome, codice = nome.strip(), str(codice or "").strip()
        if not nome:
            raise ValueError("Il nome è vuoto")
        r = self.db.execute(f"SELECT id FROM {tabella} WHERE nome = ?", (nome,)).fetchone()
        self._controlla_codice(tabella, codice, r["id"] if r else None)
        if r:
            self.db.execute(f"UPDATE {tabella} SET attivo = 1" + (", codice = ?" if codice else "") + " WHERE id = ?",
                            ((codice, r["id"]) if codice else (r["id"],)))
            self.db.commit()
            return r["id"]
        cur = self.db.execute(f"INSERT INTO {tabella}(nome, codice) VALUES (?, ?)", (nome, codice))
        self.db.commit()
        return cur.lastrowid

    def rinomina_voce(self, tabella: str, id_: int, nome: str, codice: str | None = None) -> None:
        assert tabella in ("fornitori", "trasportatori")
        nome = nome.strip()
        if not nome:
            raise ValueError("Il nome è vuoto")
        if codice is None:
            self.db.execute(f"UPDATE {tabella} SET nome = ? WHERE id = ?", (nome, id_))
        else:
            codice = str(codice).strip()
            self._controlla_codice(tabella, codice, id_)
            self.db.execute(f"UPDATE {tabella} SET nome = ?, codice = ? WHERE id = ?", (nome, codice, id_))
        self.db.commit()

    def elimina_voce(self, tabella: str, id_: int) -> str:
        """Se la voce è già usata in qualche DDT la nasconde soltanto, così lo storico resta corretto."""
        assert tabella in ("fornitori", "trasportatori")
        col = "fornitore_id" if tabella == "fornitori" else "trasportatore_id"
        usata = self.db.execute(f"SELECT COUNT(*) FROM ddt WHERE {col} = ?", (id_,)).fetchone()[0]
        if usata:
            self.db.execute(f"UPDATE {tabella} SET attivo = 0 WHERE id = ?", (id_,))
            esito = "nascosta"
        else:
            self.db.execute(f"DELETE FROM {tabella} WHERE id = ?", (id_,))
            esito = "eliminata"
        self.db.commit()
        return esito

    def importa_voci(self, tabella: str, voci: list[tuple[str, str]]) -> tuple[int, int, list[str]]:
        """Importa (codice, nome): aggiorna il nome se il codice esiste già, altrimenti aggiunge.
        Un ID che compare più volte nel file è ambiguo: quelle righe vengono saltate (mai sovrascritte).
        -> (aggiunti, aggiornati, descrizione delle righe saltate)"""
        from collections import Counter
        pulite = [(str(c or "").strip(), str(n or "").strip()) for c, n in voci]
        pulite = [(c, n) for c, n in pulite if n]
        ripetuti = {c for c, k in Counter(c for c, _ in pulite if c).items() if k > 1}
        aggiunti = aggiornati = 0
        saltati: list[str] = []
        for codice, nome in pulite:
            if codice in ripetuti:
                saltati.append(f"{codice} – {nome} (ID ripetuto nel file)")
                continue
            per_codice = self.db.execute(f"SELECT id FROM {tabella} WHERE codice = ? AND codice <> ''", (codice,)).fetchone()
            per_nome = self.db.execute(f"SELECT id FROM {tabella} WHERE nome = ?", (nome,)).fetchone()
            if per_codice:
                if per_nome and per_nome["id"] != per_codice["id"]:
                    saltati.append(f"{codice} – {nome} (nome già usato da un'altra voce)")
                    continue
                self.db.execute(f"UPDATE {tabella} SET nome = ?, attivo = 1 WHERE id = ?", (nome, per_codice["id"]))
                aggiornati += 1
            elif per_nome:
                self.db.execute(f"UPDATE {tabella} SET codice = ?, attivo = 1 WHERE id = ?", (codice, per_nome["id"]))
                aggiornati += 1
            else:
                self.db.execute(f"INSERT INTO {tabella}(nome, codice) VALUES (?, ?)", (nome, codice))
                aggiunti += 1
        self.db.commit()
        return aggiunti, aggiornati, saltati

    # ---- DDT
    # campi da compilare perché un DDT sia «Completo» (le note sono facoltative)
    CAMPI_OBBLIGATORI = (("progressivo", "ID ticket"), ("data_ticket", "data ticket"), ("netto_kg", "peso netto"),
                         ("numero_ddt", "N. DDT"))
    _SQL_NON_COMPLETO = ("(d.fornitore_id IS NULL OR d.trasportatore_id IS NULL OR COALESCE(d.progressivo, '') = '' "
                         "OR d.data_ticket IS NULL OR d.netto_kg IS NULL OR COALESCE(d.numero_ddt, '') = '')")

    @classmethod
    def mancanti(cls, r: dict) -> list[str]:
        """Cosa manca a un DDT per essere completo, in parole («fornitore», «N. DDT»…)."""
        m = [] if r.get("fornitore_id") else ["fornitore"]
        if not r.get("trasportatore_id"):
            m.append("trasportatore")
        m += [nome for campo, nome in cls.CAMPI_OBBLIGATORI if r.get(campo) in (None, "")]
        return m

    @classmethod
    def stato_di(cls, r: dict) -> str:
        """«Da associare» (manca fornitore o trasportatore), «Incompleto» (manca un altro campo), «Completo»."""
        if not r.get("fornitore_id") or not r.get("trasportatore_id"):
            return "Da associare"
        return "Incompleto" if cls.mancanti(r) else "Completo"

    def ddt(self, mese: str = "", solo_da_associare: bool = False, cerca: str = "",
            fornitori_ids: list[int] | None = None, trasportatori_ids: list[int] | None = None) -> list[dict]:
        q = """SELECT d.*, COALESCE(d.data_ticket, d.data) AS data_doc,
                      f.nome AS fornitore, f.codice AS codice_fornitore,
                      t.nome AS trasportatore, t.codice AS codice_trasportatore
               FROM ddt d LEFT JOIN fornitori f ON f.id = d.fornitore_id
                          LEFT JOIN trasportatori t ON t.id = d.trasportatore_id WHERE 1=1"""
        par: list = []
        if mese:
            q += " AND substr(COALESCE(d.data_ticket, d.data), 1, 7) = ?"
            par.append(mese)
        if solo_da_associare:  # tutti quelli non completi: da associare e incompleti
            q += " AND " + self._SQL_NON_COMPLETO
        for colonna, ids in (("d.fornitore_id", fornitori_ids), ("d.trasportatore_id", trasportatori_ids)):
            if ids is not None:  # lista vuota = nessuna voce corrisponde al filtro: nessun DDT
                q += f" AND {colonna} IN ({','.join('?' * len(ids))})" if ids else " AND 0"
                par += [int(i) for i in ids]
        if cerca:
            q += """ AND (d.nome_file LIKE ? OR d.progressivo LIKE ? OR d.numero_ddt LIKE ? OR f.nome LIKE ?
                      OR f.codice LIKE ? OR t.nome LIKE ? OR t.codice LIKE ? OR d.note LIKE ?)"""
            par += [f"%{cerca}%"] * 8
        righe = [dict(r) for r in self.db.execute(q, par).fetchall()]
        for r in righe:
            r["mancanti"] = self.mancanti(r)
            r["stato"] = self.stato_di(r)
        righe.sort(key=lambda r: (r["data_doc"], chiave_naturale(r["progressivo"] or r["nome_file"]), r["id"]))
        return righe

    def aggiorna_ddt(self, id_ddt: int, **campi) -> None:
        """Campi modificabili: progressivo, data_ticket (AAAA-MM-GG o None), netto_kg, numero_ddt,
        fornitore_id, trasportatore_id, note."""
        ammessi = {"progressivo", "data_ticket", "netto_kg", "numero_ddt", "fornitore_id", "trasportatore_id", "note"}
        campi = {k: v for k, v in campi.items() if k in ammessi}
        if not campi:
            return
        insieme = ", ".join(f"{k} = ?" for k in campi)
        self.db.execute(f"UPDATE ddt SET {insieme} WHERE id = ?", (*campi.values(), id_ddt))
        self.db.commit()

    def mesi(self) -> list[str]:
        return [r[0] for r in self.db.execute(
            "SELECT DISTINCT substr(COALESCE(data_ticket, data),1,7) FROM ddt ORDER BY 1 DESC")]

    def associa(self, id_ddt: int, fornitore_id: int | None, trasportatore_id: int | None, note: str = "") -> None:
        self.aggiorna_ddt(id_ddt, fornitore_id=fornitore_id, trasportatore_id=trasportatore_id, note=note.strip())

    def percorso_pdf(self, riga: dict) -> Path:
        return self.radice / riga["percorso"]

    def conta_da_associare(self) -> int:
        """DDT non completi (da associare o incompleti)."""
        return self.db.execute("SELECT COUNT(*) FROM ddt d WHERE " + self._SQL_NON_COMPLETO).fetchone()[0]


# ------------------------------------------------------- sincronizzazione

@dataclass
class EsitoSync:
    nuovi: list[str] = field(default_factory=list)
    rimossi_da_drive: list[str] = field(default_factory=list)
    salvati_in_backup: int = 0
    errori: list[str] = field(default_factory=list)
    avvisi: list[str] = field(default_factory=list)

    def riepilogo(self) -> str:
        parti = []
        if self.nuovi:
            parti.append(f"{len(self.nuovi)} DDT nuovi archiviati")
        if self.rimossi_da_drive:
            parti.append(f"{len(self.rimossi_da_drive)} liberati da Drive")
        if self.salvati_in_backup:
            parti.append(f"{self.salvati_in_backup} copiati nel backup")
        if self.errori:
            parti.append(f"{len(self.errori)} errori")
        return ", ".join(parti) if parti else "Nessuna novità"


def data_iso(testo: str) -> str | None:
    """'30/10/2026', '30/10/26', '2026-10-30' -> '2026-10-30'. None se vuota o non valida."""
    testo = (testo or "").strip()
    if not testo:
        return None
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", testo)
    g, me, a = (m.group(3), m.group(2), m.group(1)) if m else (None, None, None)
    if not m:
        m = re.match(r"^(\d{1,2})\s*[/.\-]\s*(\d{1,2})\s*[/.\-]\s*(\d{2,4})$", testo)
        if not m:
            return None
        g, me, a = m.groups()
    a = int(a) + (2000 if len(a) == 2 else 0)
    try:
        return dt.date(a, int(me), int(g)).isoformat()
    except ValueError:
        return None


def peso_kg(testo) -> int | None:
    cifre = re.sub(r"[^0-9]", "", str(testo or ""))
    return int(cifre) if cifre else None


def dati_ticket(pdf: Path) -> dict:
    """Legge {id, data, netto} che l'app del telefono scrive nel campo Soggetto del PDF."""
    try:
        import pymupdf
        with pymupdf.open(pdf) as d:
            soggetto = (d.metadata or {}).get("subject") or ""
        dati = json.loads(soggetto) if soggetto.strip().startswith("{") else {}
        return dati if isinstance(dati, dict) else {}
    except Exception:
        return {}


def _pdf_in(cartella: Path) -> list[Path]:
    if not cartella.is_dir():
        return []
    return sorted(p for p in cartella.rglob("*") if p.is_file() and p.suffix.lower() == ".pdf")


def _destinazione_libera(cartella: Path, nome: str) -> Path:
    dest = cartella / nome
    n = 2
    while dest.exists():
        dest = cartella / f"{Path(nome).stem}_{n}{Path(nome).suffix}"
        n += 1
    return dest


def sincronizza(imp: Impostazioni, archivio: Archivio) -> EsitoSync:
    esito = EsitoSync()
    drive = Path(imp.cartella_drive)
    if not drive.is_dir():
        esito.errori.append(f"Cartella di Drive non trovata: {drive}. Google Drive per desktop è avviato?")
        return esito
    da_inviare = drive / CARTELLA_DA_INVIARE
    inviati = drive / CARTELLA_INVIATI
    if not da_inviare.is_dir() and not inviati.is_dir():
        esito.avvisi.append(f'In {drive} non vedo le cartelle "{CARTELLA_DA_INVIARE}" e "{CARTELLA_INVIATI}": '
                            "controlla di aver scelto la cartella \"Scanner DDT\" di Drive.")

    for sorgente, gia_inviato in [(p, False) for p in _pdf_in(da_inviare)] + [(p, True) for p in _pdf_in(inviati)]:
        try:
            impronta = sha256_file(sorgente)
            riga = archivio.db.execute("SELECT * FROM ddt WHERE sha256 = ?", (impronta,)).fetchone()

            if riga is None:
                # 1) nuovo documento: copia nell'archivio AAAA/MM e verifica
                mtime = dt.datetime.fromtimestamp(sorgente.stat().st_mtime)
                cartella = archivio.radice / f"{mtime:%Y}" / f"{mtime:%m}"
                cartella.mkdir(parents=True, exist_ok=True)
                dest = _destinazione_libera(cartella, sorgente.name)
                tmp = dest.with_name(dest.name + ".parziale")
                shutil.copyfile(sorgente, tmp)
                if sha256_file(tmp) != impronta:
                    tmp.unlink(missing_ok=True)
                    raise IOError("la copia non coincide con l'originale")
                os.replace(tmp, dest)
                sigla, progr = separa_nome(sorgente.name)
                ticket = dati_ticket(dest)
                progr = str(ticket.get("id") or "").strip() or progr
                archivio.db.execute(
                    """INSERT INTO ddt(nome_file, sigla, progressivo, data, ora, data_ticket, netto_kg, sha256, byte,
                                       percorso, inviato, archiviato_il) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (sorgente.name, sigla, progr, f"{mtime:%Y-%m-%d}", f"{mtime:%H:%M}",
                     data_iso(ticket.get("data", "")), peso_kg(ticket.get("netto")), impronta,
                     sorgente.stat().st_size, dest.relative_to(archivio.radice).as_posix(),
                     1 if gia_inviato else 0, dt.datetime.now().isoformat(timespec="seconds")))
                archivio.db.commit()
                riga = archivio.db.execute("SELECT * FROM ddt WHERE sha256 = ?", (impronta,)).fetchone()
                esito.nuovi.append(sorgente.name)
            else:
                if gia_inviato and not riga["inviato"]:
                    archivio.db.execute("UPDATE ddt SET inviato = 1 WHERE id = ?", (riga["id"],))
                    archivio.db.commit()
                # se la copia sul PC manca o è rovinata, la ripara dall'originale ancora presente su Drive
                copia = archivio.radice / riga["percorso"]
                if not copia.is_file() or sha256_file(copia) != impronta:
                    copia.parent.mkdir(parents=True, exist_ok=True)
                    tmp = copia.with_name(copia.name + ".parziale")
                    shutil.copyfile(sorgente, tmp)
                    if sha256_file(tmp) == impronta:
                        os.replace(tmp, copia)
                        esito.avvisi.append(f"{copia.name}: copia sul PC ripristinata da Drive")
                    else:
                        tmp.unlink(missing_ok=True)

            # 2) libera Drive solo se già inviato e se la copia in archivio è integra
            if gia_inviato and imp.libera_drive:
                copia = archivio.radice / riga["percorso"]
                if copia.is_file() and sha256_file(copia) == impronta:
                    sorgente.unlink()
                    archivio.db.execute("UPDATE ddt SET rimosso_da_drive = 1 WHERE id = ?", (riga["id"],))
                    archivio.db.commit()
                    esito.rimossi_da_drive.append(sorgente.name)
                else:
                    esito.errori.append(f"{sorgente.name}: copia in archivio mancante o diversa, NON cancellato da Drive")
        except Exception as e:  # un file non leggibile (es. non ancora scaricato) si riprova al giro dopo
            esito.errori.append(f"{sorgente.name}: {e}")

    # 3) toglie le cartelle del giorno rimaste vuote in "Inviati"
    if inviati.is_dir() and imp.libera_drive:
        for d in sorted((p for p in inviati.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
            try:
                if not any(d.iterdir()):
                    d.rmdir()
            except OSError:
                pass

    # 4) copia di sicurezza (es. disco esterno), se configurata e collegata
    if imp.cartella_backup:
        esito.salvati_in_backup = backup(archivio, Path(imp.cartella_backup), esito)
    return esito


def backup(archivio: Archivio, destinazione: Path, esito: EsitoSync) -> int:
    """Copia nel backup i PDF che mancano e una copia aggiornata del database."""
    if not destinazione.exists():
        esito.avvisi.append(f"Backup non eseguito: {destinazione} non è collegato.")
        return 0
    copiati = 0
    for r in archivio.db.execute("SELECT percorso, sha256 FROM ddt").fetchall():
        src = archivio.radice / r["percorso"]
        dst = destinazione / r["percorso"]
        if src.is_file() and not dst.exists():
            if sha256_file(src) != r["sha256"]:
                esito.errori.append(f"{src.name}: copia sul PC danneggiata, non la copio nel backup")
                continue
            try:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dst)
                copiati += 1
            except OSError as e:
                esito.errori.append(f"Backup di {src.name}: {e}")
    try:
        # copia coerente del database anche mentre è in uso
        dest_db = sqlite3.connect(destinazione / NOME_DB)
        with dest_db:
            archivio.db.backup(dest_db)
        dest_db.close()
    except Exception as e:
        esito.errori.append(f"Backup del database: {e}")
    return copiati


# ------------------------------------------------- import elenchi da Excel

def fogli_excel(file: Path) -> list[str]:
    from openpyxl import load_workbook
    wb = load_workbook(file, read_only=True, data_only=True)
    try:
        return list(wb.sheetnames)
    finally:
        wb.close()


def _testo_cella(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def righe_excel(file: Path, foglio: str) -> list[list[str]]:
    """Tutte le righe del foglio come testo (celle vuote = "")."""
    from openpyxl import load_workbook
    wb = load_workbook(file, read_only=True, data_only=True)
    try:
        return [[_testo_cella(v) for v in r] for r in wb[foglio].iter_rows(values_only=True)]
    finally:
        wb.close()


_RE_INTEST_ID = re.compile(r"^(id|cod\.?|codice|cod\. ?fornitore|codice fornitore|n\.|n°|nr\.?|num\.?|numero|prog\.?|progressivo)$")
_RE_INTEST_DETTAGLIO = [re.compile(x) for x in (r"feedstock", r"matric", r"prodott", r"biomass", r"material")]
_RE_INTEST_NOME = re.compile(r"fornitor|trasportat|nome|ragione|denominaz|ditta")


def rileva_colonne(righe: list[list[str]]) -> tuple[int, int, int]:
    """Cerca nelle prime 15 righe un'intestazione «ID» + «nome». -> (prima riga dati, colonna ID, colonna nome).
    Se non la trova: dati dalla riga 0, ID in colonna A, nome in colonna B."""
    for i, r in enumerate(righe[:15]):
        celle = [v.lower().strip() for v in r]
        cod = next((j for j, v in enumerate(celle) if _RE_INTEST_ID.match(v)), None)
        nom = next((j for j, v in enumerate(celle) if j != cod and _RE_INTEST_NOME.search(v)), None)
        if cod is not None and nom is not None:
            return i + 1, cod, nom
    return 0, 0, 1


def rileva_dettaglio(righe: list[list[str]], inizio: int, c_cod: int, c_nome: int) -> int:
    """Colonna da aggiungere al nome quando lo stesso fornitore compare con più ID (es. una riga per biomassa).
    Cerca nell'intestazione «feedstock», «matrice», «prodotto», «biomassa»… (non le colonne «cod.»). -1 se non serve."""
    if inizio < 1:
        return -1
    nomi = [r[c_nome] for r in righe[inizio:] if c_nome < len(r) and r[c_nome]]
    if len(nomi) == len({n.lower() for n in nomi}):
        return -1  # ogni fornitore compare una volta sola: il nome basta
    intest = [v.lower() for v in righe[inizio - 1]]
    for rx in _RE_INTEST_DETTAGLIO:
        for j, v in enumerate(intest):
            if j not in (c_cod, c_nome) and rx.search(v) and not v.startswith("cod"):
                return j
    return -1


def voci_da_righe(righe: list[list[str]], inizio: int, c_cod: int, c_nome: int,
                  c_dettaglio: int = -1) -> list[tuple[str, str]]:
    """Estrae (ID, nome) dalle righe. c_cod = -1: nessuna colonna ID. c_dettaglio >= 0: il suo valore
    viene aggiunto al nome («Soc. Agr. Rossi – Paglia»), così ogni ID ha un nome riconoscibile.
    Righe identiche (stesso ID e stesso nome) contano una volta; se due ID diversi avrebbero lo stesso
    nome, al nome viene aggiunto «(ID …)» perché nessuno vada perso."""
    voci, visti = [], set()
    for r in righe[inizio:]:
        cod = r[c_cod] if 0 <= c_cod < len(r) else ""
        nome = r[c_nome] if c_nome < len(r) else ""
        if not nome:
            continue
        det = r[c_dettaglio] if 0 <= c_dettaglio < len(r) else ""
        if det:
            nome = f"{nome} – {det}"
        chiave = (cod.lower(), nome.lower())
        if chiave in visti:
            continue
        visti.add(chiave)
        voci.append((cod, nome))
    # nomi uguali con ID diversi: li distingue con l'ID
    from collections import Counter
    conta = Counter(n.lower() for _, n in voci)
    return [(c, f"{n} (ID {c})" if conta[n.lower()] > 1 and c else n) for c, n in voci]


def leggi_elenco_excel(file: Path, foglio: str) -> list[tuple[str, str]]:
    """Lettura automatica (intestazione riconosciuta o colonne A/B). Restituisce [(codice, nome), ...]."""
    righe = righe_excel(file, foglio)
    inizio, c_cod, c_nome = rileva_colonne(righe)
    return voci_da_righe(righe, inizio, c_cod, c_nome, rileva_dettaglio(righe, inizio, c_cod, c_nome))


# ------------------------------------------------------------ export Excel

def numero_se_possibile(v):
    """'12' -> 12 (così nel gestionale l'ID resta un numero); altrimenti il testo così com'è."""
    v = (v or "").strip()
    return int(v) if v.isdigit() else v


def esporta_excel(archivio: Archivio, mese: str, destinazione: Path) -> Path:
    """Crea DDT_AAAA-MM.xlsx (compatibile Excel 2013) con i DDT del mese."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    righe = archivio.ddt(mese=mese)
    wb = Workbook()
    ws = wb.active
    ws.title = "DDT"
    intest = ["Data documento", "ID ticket", "N. DDT", "ID fornitore", "Fornitore", "Trasportatore",
              "Peso netto (kg)", "Vasca / Trincea", "Note", "Stato", "Data scansione", "File PDF"]
    ws.append(intest)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F6F4A")
        c.alignment = Alignment(vertical="center", wrap_text=True)
    ws.cell(1, 8).fill = PatternFill("solid", fgColor="D7263D")  # unica colonna da compilare nel gestionale
    for r in righe:
        progr = r["progressivo"] or ""
        ws.append([dt.date.fromisoformat(r["data_doc"]), int(progr) if progr.isdigit() else progr,
                   r["numero_ddt"] or "", numero_se_possibile(r["codice_fornitore"]), r["fornitore"] or "",
                   r["trasportatore"] or "", r["netto_kg"], "", r["note"] or "",
                   r["stato"] if r["stato"] == "Completo" else f"{r['stato']} – manca {', '.join(r['mancanti'])}",
                   dt.date.fromisoformat(r["data"]), r["nome_file"]])
        riga = ws.max_row
        ws.cell(riga, 1).number_format = "DD/MM/YYYY"
        ws.cell(riga, 11).number_format = "DD/MM/YYYY"
        ws.cell(riga, 7).number_format = "#,##0"
        ws.cell(riga, 8).fill = PatternFill("solid", fgColor="FDECEE")
        cella = ws.cell(riga, 12)
        cella.hyperlink = str(archivio.percorso_pdf(r))
        cella.font = Font(color="1F6F4A", underline="single")
        if r["stato"] != "Completo":
            ws.cell(riga, 10).font = Font(color="B45309" if r["stato"] == "Incompleto" else "D7263D", bold=True)
    larghezze = [13, 10, 14, 12, 30, 26, 14, 16, 28, 30, 13, 18]
    for i, w in enumerate(larghezze, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    if righe:
        ws.auto_filter.ref = f"A1:L{ws.max_row}"

    # foglio di riepilogo per fornitore
    rs = wb.create_sheet("Riepilogo")
    rs.append(["ID fornitore", "Fornitore", "N. DDT", "Peso netto (kg)"])
    for c in rs[1]:
        c.font = Font(bold=True)
    gruppi: dict[tuple, list] = {}
    for r in righe:
        k = (r["codice_fornitore"] or "", r["fornitore"] or "(da associare)")
        g = gruppi.setdefault(k, [0, 0])
        g[0] += 1
        g[1] += r["netto_kg"] or 0
    for (cod, nome), (n, kg) in sorted(gruppi.items(), key=lambda x: x[0][1].lower()):
        rs.append([numero_se_possibile(cod), nome, n, kg])
        rs.cell(rs.max_row, 4).number_format = "#,##0"
    rs.append(["", "Totale", sum(g[0] for g in gruppi.values()), sum(g[1] for g in gruppi.values())])
    for c in rs[rs.max_row]:
        c.font = Font(bold=True)
    rs.cell(rs.max_row, 4).number_format = "#,##0"
    for col, w in zip("ABCD", (14, 34, 10, 16)):
        rs.column_dimensions[col].width = w

    destinazione.mkdir(parents=True, exist_ok=True)
    f = destinazione / f"DDT_{mese}.xlsx"
    wb.save(f)
    return f
