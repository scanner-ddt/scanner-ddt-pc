"""Aggiornamento automatico del programma da GitHub (release «ultima»), come l'app del telefono."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

URL_RELEASE = "https://api.github.com/repos/scanner-ddt/scanner-ddt-pc/releases/tags/ultima"
NOME_EXE = "ScannerDDT-PC.exe"


def numero_build(testo: str) -> int | None:
    m = re.search(r"build\s*(\d+)", testo or "", re.I)
    return int(m.group(1)) if m else None


def eseguibile() -> Path | None:
    """Percorso dell'.exe in uso; None se il programma gira da sorgente (sviluppo)."""
    return Path(sys.executable).resolve() if getattr(sys, "frozen", False) else None


def cerca(versione_attuale: str, timeout: float = 15) -> tuple[int, str] | None:
    """-> (build nuova, url di download) se su GitHub c'è una versione più recente, altrimenti None."""
    req = urllib.request.Request(URL_RELEASE, headers={"Accept": "application/vnd.github+json",
                                                       "User-Agent": "ScannerDDT-PC"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        dati = json.load(r)
    nuova = numero_build(dati.get("body", ""))
    url = next((a["browser_download_url"] for a in dati.get("assets", []) if a.get("name") == NOME_EXE), None)
    attuale = numero_build(versione_attuale)
    if nuova and url and (attuale is None or nuova > attuale):
        return nuova, url
    return None


def scarica(url: str, destinazione: Path, avanzamento=None) -> None:
    """Scarica in un file temporaneo e controlla che sia davvero un programma Windows."""
    tmp = destinazione.with_name(destinazione.name + ".parziale")
    req = urllib.request.Request(url, headers={"User-Agent": "ScannerDDT-PC"})
    with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
        totale = int(r.headers.get("Content-Length") or 0)
        letti = 0
        while blocco := r.read(256 * 1024):
            f.write(blocco)
            letti += len(blocco)
            if avanzamento and totale:
                avanzamento(letti / totale)
    with open(tmp, "rb") as f:
        intestazione = f.read(2)
    if intestazione != b"MZ" or tmp.stat().st_size < 1_000_000 or (totale and tmp.stat().st_size != totale):
        tmp.unlink(missing_ok=True)
        raise RuntimeError("Il file scaricato non è completo. Riprova più tardi.")
    os.replace(tmp, destinazione)


def installa_e_riavvia(nuovo: Path, exe: Path) -> None:
    """Windows non permette di sovrascrivere un .exe in uso, ma permette di rinominarlo:
    l'attuale diventa .vecchio (cancellato al prossimo avvio), il nuovo prende il suo posto e parte."""
    vecchio = exe.with_name(exe.name + ".vecchio")
    vecchio.unlink(missing_ok=True)
    os.replace(exe, vecchio)
    try:
        os.replace(nuovo, exe)
    except Exception:
        os.replace(vecchio, exe)  # rimette tutto com'era
        raise
    env = {k: v for k, v in os.environ.items() if not k.startswith(("_MEI", "_PYI"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"  # il nuovo .exe non deve riusare i file temporanei di questo
    subprocess.Popen([str(exe)], env=env, close_fds=True)


def pulisci_vecchio() -> None:
    exe = eseguibile()
    if exe:
        for f in (exe.with_name(exe.name + ".vecchio"), exe.with_name(exe.name + ".nuovo"),
                  exe.with_name(exe.name + ".nuovo.parziale")):
            try:
                f.unlink(missing_ok=True)
            except OSError:
                pass  # il vecchio processo sta ancora chiudendo: ci riprova al prossimo avvio


def exe_installato() -> Path | None:
    """Dove lo mette il programma di installazione (per l'utente, senza permessi di amministratore)."""
    base = os.environ.get("LOCALAPPDATA")
    return Path(base) / "Programs" / "Scanner DDT" / NOME_EXE if base else None


def copia_fuori_posto() -> Path | None:
    """Se si sta usando un .exe scaricato a parte (es. in Download) mentre il programma è installato,
    restituisce il percorso di quello installato, che è sempre quello aggiornato."""
    exe, inst = eseguibile(), exe_installato()
    if not exe or not inst or not inst.is_file():
        return None
    try:
        if exe.resolve() == inst.resolve():
            return None
    except OSError:
        return None
    return inst


def avvia(percorso: Path) -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("_MEI", "_PYI"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    subprocess.Popen([str(percorso)], env=env, close_fds=True)
