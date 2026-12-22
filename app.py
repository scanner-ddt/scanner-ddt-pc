"""Scanner DDT – PC: finestra principale (Windows, Tkinter)."""
from __future__ import annotations

import base64
import datetime as dt
import os
import string
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import aggiorna
import core

try:  # scritto da GitHub durante la compilazione
    from versione import VERSIONE
except ImportError:
    VERSIONE = "sviluppo"

BLU, BLU_CHIARO, ROSSO, VERDE, CARTA, INCHIOSTRO, GRIGIO = (
    "#2340C9", "#E7EBFF", "#D7263D", "#1D7A45", "#F6F4EF", "#141A2E", "#5D6377")
FONT = "Segoe UI" if sys.platform == "win32" else "DejaVu Sans"


def risorsa(nome: str) -> Path:
    """Percorso di un file incluso nel programma (funziona anche dentro l'.exe)."""
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / nome


def apri_file(p: Path) -> None:
    if hasattr(os, "startfile"):
        os.startfile(p)  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["xdg-open", str(p)])


def trova_cartella_drive() -> Path | None:
    """Cerca la cartella «Scanner DDT» di Google Drive per desktop (di solito G:\\Il mio Drive\\Scanner DDT)."""
    candidati = []
    if sys.platform == "win32":
        for lettera in string.ascii_uppercase[2:]:
            for nome in ("Il mio Drive", "My Drive"):
                candidati.append(Path(f"{lettera}:\\") / nome / "Scanner DDT")
    for nome in ("Google Drive/Il mio Drive", "Google Drive/My Drive", "Google Drive"):
        candidati.append(Path.home() / nome / "Scanner DDT")
    for c in candidati:
        try:
            if c.is_dir():
                return c
        except OSError:
            pass
    return None


def etichetta(r) -> str:
    """Come appare un fornitore/trasportatore nelle tendine: «ID – Nome»."""
    return f"{r['codice']} – {r['nome']}" if r["codice"] else r["nome"]


def migliaia(n) -> str:
    return "" if n is None else f"{n:,}".replace(",", ".")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Scanner DDT – Archivio")
        self.geometry("1366x820")
        self.minsize(1100, 680)
        self.configure(bg=CARTA)
        try:
            self.iconbitmap(str(risorsa("icona.ico")))
        except Exception:
            pass
        self.imp = core.Impostazioni.carica()
        self.archivio: core.Archivio | None = None
        self.righe: list[dict] = []
        self.sel: dict | None = None
        self.pagina = 0
        self.zoom_modo = "larghezza"   # "larghezza" | "pagina" | "libero"
        self.zoom = 1.0
        self._doc = None
        self._doc_percorso = None
        self._img = None
        self._ridisegno = None
        self.in_sync = False
        self.ultimi_errori: list[str] = []
        self.voci: dict[str, dict[str, int]] = {"fornitori": {}, "trasportatori": {}}
        self._stili()
        self._costruisci()
        self.after(300, self._avvio)

    # ------------------------------------------------------------ aspetto
    def _stili(self):
        s = ttk.Style(self)
        try:
            s.theme_use("clam")
        except tk.TclError:
            pass
        s.configure(".", font=(FONT, 10), background=CARTA, foreground=INCHIOSTRO)
        s.configure("Treeview", rowheight=28, font=(FONT, 10), fieldbackground="white", background="white")
        s.configure("Treeview.Heading", font=(FONT, 10, "bold"), background=BLU_CHIARO, foreground=INCHIOSTRO)
        s.map("Treeview", background=[("selected", BLU)], foreground=[("selected", "white")])
        s.configure("Testata.TButton", font=(FONT, 10, "bold"), padding=(12, 6), background="white", foreground=BLU)
        s.map("Testata.TButton", background=[("active", BLU_CHIARO)])
        s.configure("Primario.TButton", font=(FONT, 11, "bold"), padding=(14, 8), background=BLU, foreground="white")
        s.map("Primario.TButton", background=[("active", "#1A33A8"), ("disabled", "#9AA6E0")])
        s.configure("TButton", padding=(10, 5))
        s.configure("Piccolo.TButton", padding=(6, 3))
        s.configure("Card.TFrame", background="white")
        s.configure("Card.TLabel", background="white")
        s.configure("Campo.TLabel", background="white", foreground=GRIGIO, font=(FONT, 9))
        s.configure("Titolo.TLabel", background="white", font=(FONT, 14, "bold"))

    def _costruisci(self):
        top = tk.Frame(self, bg=BLU, padx=18, pady=12)
        top.pack(fill="x")
        tk.Label(top, text="Archivio DDT", bg=BLU, fg="white", font=(FONT, 20, "bold")).pack(side="left")
        self.lbl_da_associare = tk.Label(top, text="", bg=BLU, fg="white", font=(FONT, 11))
        self.lbl_da_associare.pack(side="left", padx=18)
        for testo, cmd in [("Impostazioni", self.apri_impostazioni), ("Fornitori e trasportatori", self.apri_elenchi),
                           ("Esporta Excel del mese", self.esporta), ("Controlla ora", self.ciclo_manuale)]:
            ttk.Button(top, text=testo, style="Testata.TButton", command=cmd).pack(side="right", padx=4)

        filtri = tk.Frame(self, bg=CARTA, padx=16, pady=10)
        filtri.pack(fill="x")
        ttk.Label(filtri, text="Mese").pack(side="left")
        self.cb_mese = ttk.Combobox(filtri, state="readonly", width=12)
        self.cb_mese.pack(side="left", padx=(6, 16))
        self.cb_mese.bind("<<ComboboxSelected>>", lambda e: self.ricarica())
        self.var_da_assoc = tk.BooleanVar(value=False)
        ttk.Checkbutton(filtri, text="Solo da associare", variable=self.var_da_assoc,
                        command=self.ricarica).pack(side="left", padx=(0, 16))
        ttk.Label(filtri, text="Cerca").pack(side="left")
        self.var_cerca = tk.StringVar()
        ttk.Entry(filtri, textvariable=self.var_cerca, width=24).pack(side="left", padx=6)
        self.var_cerca.trace_add("write", lambda *a: self.ricarica())
        self.lbl_conteggio = ttk.Label(filtri, text="", foreground=GRIGIO)
        self.lbl_conteggio.pack(side="left", padx=12)

        # barra di stato (prima del corpo, così resta sempre visibile)
        self.barra = tk.Frame(self, bg="white", padx=16, pady=6)
        self.barra.pack(fill="x", side="bottom")
        self.lbl_stato = tk.Label(self.barra, text="", bg="white", fg=GRIGIO, font=(FONT, 9), anchor="w")
        self.lbl_stato.pack(side="left", fill="x", expand=True)
        self.btn_dettagli = ttk.Button(self.barra, text="Dettagli errori", command=self.mostra_errori)
        ttk.Button(self.barra, text="Aggiorna programma", command=lambda: self.controlla_aggiornamento(True)).pack(side="right")
        tk.Label(self.barra, text=f"Versione {VERSIONE}", bg="white", fg=GRIGIO, font=(FONT, 9)).pack(side="right", padx=8)
        self.btn_nuova = tk.Button(self.barra, text="", bg=VERDE, fg="white", relief="flat", padx=10,
                                   font=(FONT, 9, "bold"), cursor="hand2", command=lambda: self.controlla_aggiornamento(True))

        self.corpo = ttk.PanedWindow(self, orient="horizontal")
        self.corpo.pack(fill="both", expand=True, padx=16, pady=(0, 8))

        # ---- elenco a sinistra
        sx = ttk.Frame(self.corpo, style="Card.TFrame", padding=12)
        elenco = ttk.Frame(sx, style="Card.TFrame")
        colonne = ("data", "id", "ddt", "fornitore", "netto", "stato")
        self.tree = ttk.Treeview(elenco, columns=colonne, show="headings", selectmode="browse")
        for c, t, w, al in [("data", "Data", 96, "w"), ("id", "ID ticket", 72, "w"), ("ddt", "N. DDT", 70, "w"),
                            ("fornitore", "Fornitore", 140, "w"), ("netto", "Netto kg", 76, "e"), ("stato", "Stato", 104, "w")]:
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, minwidth=50, anchor=al, stretch=(c == "fornitore"))
        self.tree.tag_configure("da", foreground=ROSSO)
        sb = ttk.Scrollbar(elenco, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.seleziona())
        self.tree.bind("<Double-1>", lambda e: self.apri_pdf())

        # ---- anteprima grande e scheda a destra
        dx = ttk.Frame(self.corpo, style="Card.TFrame", padding=12)

        testa = ttk.Frame(dx, style="Card.TFrame")
        testa.pack(fill="x")
        self.lbl_nome = ttk.Label(testa, text="Seleziona un DDT", style="Titolo.TLabel")
        self.lbl_nome.pack(side="left")
        self.lbl_info = ttk.Label(testa, text="", style="Card.TLabel", foreground=GRIGIO)
        self.lbl_info.pack(side="left", padx=12)

        # pulsanti e campi in basso (impacchettati prima: l'anteprima prende tutto lo spazio che resta)
        bott = ttk.Frame(sx, style="Card.TFrame")
        bott.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(bott, text="Salva e vai al prossimo da associare", style="Primario.TButton",
                   command=lambda: self.salva(prossimo=True)).pack(side="right")
        ttk.Button(bott, text="Salva", command=self.salva).pack(side="right", padx=8)
        self.lbl_errore = ttk.Label(bott, text="", style="Card.TLabel", foreground=ROSSO)
        self.lbl_errore.pack(side="left")

        form = ttk.Frame(sx, style="Card.TFrame")
        form.pack(side="bottom", fill="x", pady=(8, 0))
        for c in (1, 3):
            form.columnconfigure(c, weight=1)
        self.var_id, self.var_data, self.var_netto, self.var_numddt, self.var_note = (tk.StringVar() for _ in range(5))

        def campo(riga, col, testo, var, larghezza=14):
            ttk.Label(form, text=testo, style="Campo.TLabel").grid(row=riga, column=col, sticky="w", padx=(0 if col == 0 else 14, 6), pady=3)
            e = ttk.Entry(form, textvariable=var, width=larghezza)
            e.grid(row=riga, column=col + 1, sticky="ew", pady=3)
            e.bind("<Return>", lambda ev: self.salva(prossimo=True))
            return e

        self.e_id = campo(0, 0, "ID ticket", self.var_id)
        campo(0, 2, "Data (gg/mm/aaaa)", self.var_data)
        campo(1, 0, "Peso netto (kg)", self.var_netto)
        campo(1, 2, "N. DDT", self.var_numddt)
        ttk.Label(form, text="Fornitore (ID – nome)", style="Campo.TLabel").grid(row=2, column=0, sticky="w", pady=3)
        self.cb_forn = ttk.Combobox(form)
        self.cb_forn.grid(row=2, column=1, columnspan=3, sticky="ew", pady=3)
        ttk.Label(form, text="Trasportatore", style="Campo.TLabel").grid(row=3, column=0, sticky="w", pady=3)
        self.cb_trasp = ttk.Combobox(form)
        self.cb_trasp.grid(row=3, column=1, columnspan=3, sticky="ew", pady=3)
        ttk.Label(form, text="Note", style="Campo.TLabel").grid(row=4, column=0, sticky="w", pady=3)
        e = ttk.Entry(form, textvariable=self.var_note)
        e.grid(row=4, column=1, columnspan=3, sticky="ew", pady=3)
        for w in (self.cb_forn, self.cb_trasp, e):
            w.bind("<Return>", lambda ev: self.salva(prossimo=True))

        # l'elenco prende lo spazio che resta sopra i campi
        elenco.pack(fill="both", expand=True)

        # barra dell'anteprima: pagine e zoom
        nav = ttk.Frame(dx, style="Card.TFrame")
        nav.pack(side="bottom", fill="x", pady=(6, 0))
        ttk.Button(nav, text="◀", width=3, style="Piccolo.TButton", command=lambda: self.cambia_pagina(-1)).pack(side="left")
        self.lbl_pagina = ttk.Label(nav, text="", style="Card.TLabel")
        self.lbl_pagina.pack(side="left", padx=6)
        ttk.Button(nav, text="▶", width=3, style="Piccolo.TButton", command=lambda: self.cambia_pagina(1)).pack(side="left")
        ttk.Button(nav, text="Apri PDF", command=self.apri_pdf).pack(side="right")
        ttk.Button(nav, text="+", width=3, style="Piccolo.TButton", command=lambda: self.zoom_di(1.25)).pack(side="right", padx=(2, 12))
        self.lbl_zoom = ttk.Label(nav, text="", style="Card.TLabel", width=6, anchor="center")
        self.lbl_zoom.pack(side="right")
        ttk.Button(nav, text="−", width=3, style="Piccolo.TButton", command=lambda: self.zoom_di(0.8)).pack(side="right", padx=2)
        ttk.Button(nav, text="Intera", style="Piccolo.TButton", command=lambda: self.imposta_zoom("pagina")).pack(side="right", padx=2)
        ttk.Button(nav, text="Larghezza", style="Piccolo.TButton", command=lambda: self.imposta_zoom("larghezza")).pack(side="right", padx=2)

        pv = ttk.Frame(dx, style="Card.TFrame")
        pv.pack(fill="both", expand=True, pady=(6, 0))
        pv.rowconfigure(0, weight=1)
        pv.columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(pv, bg="#D9DDEB", highlightthickness=0)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        vs = ttk.Scrollbar(pv, orient="vertical", command=self.canvas.yview)
        vs.grid(row=0, column=1, sticky="ns")
        hs = ttk.Scrollbar(pv, orient="horizontal", command=self.canvas.xview)
        hs.grid(row=1, column=0, sticky="ew")
        self.canvas.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        self.canvas.bind("<Configure>", lambda e: self._ridisegna_presto())
        self.canvas.bind("<MouseWheel>", self._rotellina)                       # Windows
        self.canvas.bind("<Button-4>", lambda e: self.canvas.yview_scroll(-3, "units"))
        self.canvas.bind("<Button-5>", lambda e: self.canvas.yview_scroll(3, "units"))
        self.canvas.bind("<ButtonPress-1>", lambda e: self.canvas.scan_mark(e.x, e.y))
        self.canvas.bind("<B1-Motion>", lambda e: self.canvas.scan_dragto(e.x, e.y, gain=1))

        # a sinistra elenco e campi, a destra l'anteprima a tutta altezza
        self.corpo.add(sx, weight=2)
        self.corpo.add(dx, weight=3)

    # ------------------------------------------------------------ avvio
    def _avvio(self):
        try:  # all'apertura l'anteprima (a destra) occupa circa il 58% della larghezza
            self.corpo.sashpos(0, int(self.corpo.winfo_width() * 0.42))
        except tk.TclError:
            pass
        if not self.imp.pronte():
            self.primo_avvio()
        elif not Path(self.imp.cartella_archivio).is_dir():
            if messagebox.askyesno("Archivio non raggiungibile",
                                   f"La cartella dell'archivio\n{self.imp.cartella_archivio}\nnon è raggiungibile "
                                   "(disco scollegato?).\n\nVuoi sceglierne un'altra?\n"
                                   "Rispondi No se vuoi prima collegare il disco: riproverò al prossimo controllo."):
                self.scegli_archivio()
            else:
                self.stato("Archivio non raggiungibile: collega il disco.", ROSSO)
        else:
            self._apri_archivio()
        self.after(1500, self.ciclo)
        aggiorna.pulisci_vecchio()
        self.after(4000, lambda: self.controlla_aggiornamento(False))

    # ------------------------------------------------------------ aggiornamento del programma
    def controlla_aggiornamento(self, chiesto: bool):
        """All'avvio (chiesto=False) controlla in silenzio e mostra il pulsante verde se c'è una novità.
        Dal pulsante (chiesto=True) chiede conferma, scarica, sostituisce l'.exe e riavvia."""
        def lavoro():
            try:
                esito = aggiorna.cerca(VERSIONE)
                self.after(0, lambda: fine(esito, None))
            except Exception as e:
                self.after(0, lambda e=e: fine(None, e))

        def fine(esito, errore):
            if esito:
                self.btn_nuova.config(text=f"Nuova versione disponibile (build {esito[0]}) – Aggiorna")
                self.btn_nuova.pack(side="right", padx=8)
            if not chiesto:
                return
            if errore:
                messagebox.showwarning("Aggiornamento", f"Non riesco a controllare gli aggiornamenti:\n{errore}\n\n"
                                                        "Controlla la connessione a internet.")
            elif not esito:
                messagebox.showinfo("Aggiornamento", f"Hai già l'ultima versione ({VERSIONE}).")
            else:
                self.installa_aggiornamento(*esito)

        threading.Thread(target=lavoro, daemon=True).start()

    def installa_aggiornamento(self, build: int, url: str):
        exe = aggiorna.eseguibile()
        if not exe:
            messagebox.showinfo("Aggiornamento", f"È disponibile la build {build}, ma il programma è avviato da sorgente:\n"
                                                 "aggiorna i file a mano.")
            return
        if not messagebox.askyesno("Aggiornamento", f"È disponibile la build {build} (tu hai la {VERSIONE}).\n\n"
                                                    "Scarico e installo adesso? Il programma si riavvierà da solo.\n"
                                                    "Archivio, dati e impostazioni restano come sono."):
            return
        nuovo = exe.with_name(exe.name + ".nuovo")
        self.stato("Scarico la nuova versione…", BLU)

        def avanz(fr):
            self.after(0, lambda: self.stato(f"Scarico la nuova versione… {int(fr * 100)}%", BLU))

        def lavoro():
            try:
                aggiorna.scarica(url, nuovo, avanz)
                self.after(0, completa)
            except Exception as e:
                self.after(0, lambda e=e: (self.stato("Aggiornamento non riuscito.", ROSSO),
                                           messagebox.showerror("Aggiornamento", f"Download non riuscito:\n{e}")))

        def completa():
            if self.in_sync:
                self.stato("Attendo la fine del controllo in corso per aggiornare…", BLU)
                self.after(1000, completa)
                return
            self.in_sync = True  # da qui non parte più nessun controllo di Drive
            try:
                aggiorna.installa_e_riavvia(nuovo, exe)
            except Exception as e:
                self.in_sync = False
                messagebox.showerror("Aggiornamento", f"Non riesco a sostituire il programma:\n{e}\n\n"
                                                      "Puoi scaricarlo a mano dalla pagina Releases su GitHub.")
                return
            try:
                if self.archivio:
                    self.archivio.chiudi()
            except Exception:
                pass
            self.destroy()
            os._exit(0)

        threading.Thread(target=lavoro, daemon=True).start()

    def scegli_archivio(self) -> bool:
        iniziale = self.imp.cartella_archivio if Path(self.imp.cartella_archivio or "").is_dir() else str(Path.home() / "Documents")
        scelta = filedialog.askdirectory(parent=self, title="Cartella sul PC o sul disco dove copiare i DDT",
                                         initialdir=iniziale, mustexist=False)
        if not scelta:
            return False
        if self.imp.cartella_drive and Path(scelta).resolve().is_relative_to(Path(self.imp.cartella_drive).resolve()):
            messagebox.showwarning("Archivio", "L'archivio deve stare sul PC o su un disco, fuori dalla cartella di Drive.")
            return False
        self.imp.cartella_archivio = scelta
        self.imp.salva()
        self._apri_archivio()
        return True

    def primo_avvio(self):
        messagebox.showinfo("Benvenuto", "Per iniziare scegli la cartella sul PC (o su un disco) in cui copiare "
                                         "i DDT che arrivano da Google Drive.\n\nLì il programma tiene anche il registro dei DDT.")
        if not self.scegli_archivio():
            messagebox.showwarning("Archivio", "Senza la cartella dell'archivio il programma non può copiare i DDT.\n"
                                               "Puoi indicarla quando vuoi da Impostazioni.")
            return
        drive = trova_cartella_drive()
        if not (drive and messagebox.askyesno("Google Drive", f"Ho trovato la cartella di Drive:\n{drive}\n\nUsare questa?")):
            messagebox.showinfo("Google Drive", "Ora scegli la cartella «Scanner DDT» di Google Drive per desktop "
                                                "(di solito G:\\Il mio Drive\\Scanner DDT).")
            scelta = filedialog.askdirectory(parent=self, title="Cartella «Scanner DDT» di Google Drive")
            drive = Path(scelta) if scelta else None
        if drive:
            self.imp.cartella_drive = str(drive)
        if messagebox.askyesno("Backup", "Vuoi indicare anche una cartella di backup, per esempio su un disco esterno?\n"
                                         "Potrai farlo anche più tardi da Impostazioni."):
            scelta = filedialog.askdirectory(parent=self, title="Cartella di backup")
            if scelta:
                self.imp.cartella_backup = scelta
        self.imp.salva()
        if self.imp.pronte():
            self.avvia_sync(manuale=True)
        else:
            self.apri_impostazioni()

    # ------------------------------------------------------------ archivio
    def _apri_archivio(self):
        if self.archivio:
            self.archivio.chiudi()
        try:
            self.archivio = core.Archivio(self.imp.cartella_archivio)
        except Exception as e:
            self.archivio = None
            messagebox.showerror("Archivio", f"Non riesco ad aprire l'archivio:\n{e}")
            return
        self.aggiorna_elenchi()
        self.aggiorna_mesi()
        self.ricarica()

    def aggiorna_mesi(self):
        if not self.archivio:
            return
        mesi = self.archivio.mesi()
        corrente = self.cb_mese.get()
        self.cb_mese["values"] = ["Tutti"] + mesi
        if not corrente or corrente not in self.cb_mese["values"]:
            self.cb_mese.set("Tutti")  # così un DDT appena arrivato con data di un altro mese si vede sempre

    def aggiorna_elenchi(self):
        if not self.archivio:
            return
        for tabella, cb in (("fornitori", self.cb_forn), ("trasportatori", self.cb_trasp)):
            righe = self.archivio.elenco(tabella)
            self.voci[tabella] = {etichetta(r): r["id"] for r in righe}
            cb["values"] = list(self.voci[tabella])

    def _etichetta_di(self, tabella: str, id_) -> str:
        if not id_ or not self.archivio:
            return ""
        for r in self.archivio.elenco(tabella, solo_attivi=False):
            if r["id"] == id_:
                return etichetta(r)
        return ""

    def ricarica(self, mantieni_id: int | None = None):
        if not self.archivio:
            return
        mese = self.cb_mese.get()
        self.righe = self.archivio.ddt(mese="" if mese in ("", "Tutti") else mese,
                                       solo_da_associare=self.var_da_assoc.get(), cerca=self.var_cerca.get().strip())
        self.tree.delete(*self.tree.get_children())
        for r in self.righe:
            forn = f"{r['codice_fornitore']} – {r['fornitore']}" if r["codice_fornitore"] else (r["fornitore"] or "—")
            self.tree.insert("", "end", iid=str(r["id"]), tags=(() if r["stato"] == "Associato" else ("da",)),
                             values=(dt.date.fromisoformat(r["data_doc"]).strftime("%d/%m/%Y"), r["progressivo"],
                                     r["numero_ddt"], forn, migliaia(r["netto_kg"]), r["stato"]))
        n_da = self.archivio.conta_da_associare()
        self.lbl_conteggio.config(text=f"{len(self.righe)} DDT in elenco · ordinati per data e ID")
        self.lbl_da_associare.config(text=f"{n_da} da associare" if n_da else "Tutti i DDT sono associati")
        if mantieni_id and self.tree.exists(str(mantieni_id)):
            self.tree.selection_set(str(mantieni_id))
            self.tree.see(str(mantieni_id))

    # --------------------------------------------------------- selezione
    def seleziona(self):
        s = self.tree.selection()
        if not s:
            return
        nuovo = next((r for r in self.righe if str(r["id"]) == s[0]), None)
        if not nuovo:
            return
        cambiato = not self.sel or self.sel["id"] != nuovo["id"]
        self.sel = r = nuovo
        self.lbl_nome.config(text=f"ID {r['progressivo']}")
        self.lbl_info.config(text=f"{r['nome_file']} · scansionato il "
                                  f"{dt.date.fromisoformat(r['data']).strftime('%d/%m/%Y')} alle {r['ora']} · "
                                  f"{'inviato' if r['inviato'] else 'in attesa di invio'}")
        self.var_id.set(r["progressivo"] or "")
        self.var_data.set(dt.date.fromisoformat(r["data_ticket"]).strftime("%d/%m/%Y") if r["data_ticket"] else "")
        self.var_netto.set("" if r["netto_kg"] is None else str(r["netto_kg"]))
        self.var_numddt.set(r["numero_ddt"] or "")
        self.var_note.set(r["note"] or "")
        self.cb_forn.set(self._etichetta_di("fornitori", r["fornitore_id"]))
        self.cb_trasp.set(self._etichetta_di("trasportatori", r["trasportatore_id"]))
        self.lbl_errore.config(text="")
        if cambiato:
            self.pagina = 0
            self.disegna_anteprima(in_cima=True)

    # --------------------------------------------------------- anteprima
    def _apri_doc(self):
        import pymupdf
        percorso = self.archivio.percorso_pdf(self.sel)
        if self._doc_percorso != percorso:
            if self._doc:
                self._doc.close()
            self._doc, self._doc_percorso = pymupdf.open(percorso), percorso
        return self._doc

    def _ridisegna_presto(self):
        if self._ridisegno:
            self.after_cancel(self._ridisegno)
        self._ridisegno = self.after(120, self.disegna_anteprima)

    def disegna_anteprima(self, in_cima: bool = False):
        self._ridisegno = None
        self.canvas.delete("all")
        if not self.sel or not self.archivio:
            return
        cw, ch = max(50, self.canvas.winfo_width()), max(50, self.canvas.winfo_height())
        try:
            import pymupdf
            doc = self._apri_doc()
            self.pagina = max(0, min(self.pagina, doc.page_count - 1))
            pg = doc[self.pagina]
            pw, ph = pg.rect.width, pg.rect.height
            if self.zoom_modo == "larghezza":
                self.zoom = (cw - 24) / pw
            elif self.zoom_modo == "pagina":
                self.zoom = min((cw - 24) / pw, (ch - 24) / ph)
            self.zoom = max(0.2, min(self.zoom, 6.0))
            z = self.zoom
            while pw * z * ph * z > 30_000_000:  # limite di memoria per zoom molto alti
                z *= 0.8
            pix = pg.get_pixmap(matrix=pymupdf.Matrix(z, z))
            self._img = tk.PhotoImage(data=base64.b64encode(pix.tobytes("png")))
            x = max(12, (cw - pix.width) // 2)
            self.canvas.create_image(x, 12, image=self._img, anchor="nw")
            self.canvas.configure(scrollregion=(0, 0, max(cw, pix.width + 24), pix.height + 24))
            if in_cima:
                self.canvas.yview_moveto(0)
                self.canvas.xview_moveto(0)
            self.lbl_pagina.config(text=f"Pagina {self.pagina + 1} di {doc.page_count}")
            self.lbl_zoom.config(text=f"{round(self.zoom * 100)}%")
        except Exception as e:
            self.canvas.create_text(cw // 2, ch // 2, text=f"Anteprima non disponibile\n{e}", fill=ROSSO, width=cw - 40)
            self.lbl_pagina.config(text="")

    def imposta_zoom(self, modo: str):
        self.zoom_modo = modo
        self.disegna_anteprima()

    def zoom_di(self, fattore: float):
        self.zoom_modo = "libero"
        self.zoom *= fattore
        self.disegna_anteprima()

    def _rotellina(self, e):
        if e.state & 0x0004:  # Ctrl + rotellina = zoom
            self.zoom_di(1.15 if e.delta > 0 else 1 / 1.15)
        else:
            self.canvas.yview_scroll(int(-e.delta / 40), "units")

    def cambia_pagina(self, d: int):
        self.pagina += d
        self.disegna_anteprima(in_cima=True)

    def apri_pdf(self):
        if self.sel and self.archivio:
            apri_file(self.archivio.percorso_pdf(self.sel))

    # ------------------------------------------------------------ salvataggio
    def _id_voce(self, tabella: str, testo: str, etichetta_tabella: str) -> int | None | bool:
        """Restituisce l'id; se il nome è nuovo chiede se aggiungerlo. False = annullato."""
        testo = testo.strip()
        if not testo:
            return None
        if testo in self.voci[tabella]:
            return self.voci[tabella][testo]
        nome = testo.split(" – ", 1)[1].strip() if " – " in testo else testo
        for r in self.archivio.elenco(tabella, solo_attivi=False):
            if r["nome"].lower() == nome.lower() or (r["codice"] and r["codice"] == testo):
                if not r["attivo"]:
                    self.archivio.aggiungi_voce(tabella, r["nome"])
                    self.aggiorna_elenchi()
                return r["id"]
        if messagebox.askyesno("Nuovo nome", f"«{nome}» non è nell'elenco dei {etichetta_tabella}.\n"
                                             "Vuoi aggiungerlo? (l'ID lo puoi inserire da «Fornitori e trasportatori»)"):
            id_ = self.archivio.aggiungi_voce(tabella, nome)
            self.aggiorna_elenchi()
            return id_
        return False

    def salva(self, prossimo: bool = False):
        if not self.sel or not self.archivio:
            return
        id_ticket = self.var_id.get().strip().upper()
        if not id_ticket:
            self.lbl_errore.config(text="Manca l'ID del ticket")
            self.e_id.focus_set()
            return
        data_testo = self.var_data.get().strip()
        data_ticket = core.data_iso(data_testo)
        if data_testo and not data_ticket:
            self.lbl_errore.config(text="Data non valida: usa gg/mm/aaaa")
            return
        netto_testo = self.var_netto.get().strip()
        netto = core.peso_kg(netto_testo)
        if netto_testo and netto is None:
            self.lbl_errore.config(text="Peso netto non valido")
            return
        f = self._id_voce("fornitori", self.cb_forn.get(), "fornitori")
        if f is False:
            return
        t = self._id_voce("trasportatori", self.cb_trasp.get(), "trasportatori")
        if t is False:
            return
        id_corrente = self.sel["id"]
        self.archivio.aggiorna_ddt(id_corrente, progressivo=id_ticket, data_ticket=data_ticket, netto_kg=netto,
                                   numero_ddt=self.var_numddt.get().strip(), fornitore_id=f, trasportatore_id=t,
                                   note=self.var_note.get().strip())
        self.lbl_errore.config(text="")
        self.aggiorna_mesi()
        self.ricarica(mantieni_id=id_corrente)
        if prossimo:
            ids = [r["id"] for r in self.righe]
            pos = ids.index(id_corrente) if id_corrente in ids else -1
            dopo = [r for r in self.righe[pos + 1:] + self.righe[:pos + 1] if r["stato"] != "Associato"]
            if dopo:
                self.tree.selection_set(str(dopo[0]["id"]))
                self.tree.see(str(dopo[0]["id"]))
            else:
                self.stato("Tutti i DDT in elenco sono associati.", VERDE)

    # ------------------------------------------------------ sincronizzazione
    def ciclo(self):
        self.avvia_sync()
        self.after(max(15, int(self.imp.intervallo_sec)) * 1000, self.ciclo)

    def ciclo_manuale(self):
        self.avvia_sync(manuale=True)

    def avvia_sync(self, manuale: bool = False):
        if self.in_sync or not self.imp.pronte():
            if manuale and not self.imp.pronte():
                self.apri_impostazioni()
            return
        if not Path(self.imp.cartella_archivio).is_dir():
            self.stato(f"Archivio non raggiungibile: {self.imp.cartella_archivio} (disco scollegato?)", ROSSO)
            return
        if not self.archivio:
            self._apri_archivio()
        self.in_sync = True
        self.stato("Controllo Drive…", GRIGIO)
        imp = core.Impostazioni(**self.imp.__dict__)

        def lavoro():
            try:
                arch = core.Archivio(imp.cartella_archivio)
                try:
                    esito = core.sincronizza(imp, arch)
                finally:
                    arch.chiudi()
            except Exception as e:
                esito = core.EsitoSync(errori=[str(e)])
            self.after(0, lambda: self.fine_sync(esito))

        threading.Thread(target=lavoro, daemon=True).start()

    def fine_sync(self, esito: core.EsitoSync):
        self.in_sync = False
        msg = f"Ultimo controllo alle {dt.datetime.now():%H:%M}: {esito.riepilogo()}"
        if esito.avvisi:
            msg += " · " + " · ".join(esito.avvisi)
        self.ultimi_errori = esito.errori
        self.stato(msg, ROSSO if esito.errori else (VERDE if esito.nuovi else GRIGIO))
        if esito.errori:
            self.btn_dettagli.pack(side="right", padx=8)
        else:
            self.btn_dettagli.pack_forget()
        if esito.nuovi:
            self.aggiorna_mesi()
            self.ricarica(mantieni_id=self.sel["id"] if self.sel else None)
            self.bell()

    def stato(self, testo: str, colore: str = GRIGIO):
        self.lbl_stato.config(text=testo, fg=colore)

    def mostra_errori(self):
        messagebox.showwarning("Dettagli", "\n".join(self.ultimi_errori[-30:]) or "Nessun errore")

    # ---------------------------------------------------------- finestre
    def apri_impostazioni(self):
        win = tk.Toplevel(self)
        win.title("Impostazioni")
        win.configure(bg="white", padx=20, pady=16)
        win.transient(self)
        win.grab_set()
        campi = [
            ("cartella_archivio", "Cartella sul PC o sul disco dove copiare i DDT (archivio)", "Es. Documenti\\Archivio DDT"),
            ("cartella_drive", "Cartella «Scanner DDT» di Google Drive (sul PC)", "Es. G:\\Il mio Drive\\Scanner DDT"),
            ("cartella_backup", "Cartella di backup (facoltativa, es. disco esterno)", "Lasciala vuota se non usi un backup"),
        ]
        variabili = {}
        for i, (chiave, testo, aiuto) in enumerate(campi):
            tk.Label(win, text=testo, bg="white", font=(FONT, 10, "bold")).grid(row=i * 3, column=0, sticky="w", pady=(8, 0))
            v = tk.StringVar(value=getattr(self.imp, chiave))
            variabili[chiave] = v
            ttk.Entry(win, textvariable=v, width=64).grid(row=i * 3 + 1, column=0, sticky="ew")
            ttk.Button(win, text="Sfoglia…", command=lambda v=v: v.set(
                filedialog.askdirectory(parent=win, initialdir=v.get() or str(Path.home())) or v.get())
                       ).grid(row=i * 3 + 1, column=1, padx=6)
            tk.Label(win, text=aiuto, bg="white", fg=GRIGIO, font=(FONT, 9)).grid(row=i * 3 + 2, column=0, sticky="nw")
        r = len(campi) * 3
        trovata = trova_cartella_drive()
        if trovata and not variabili["cartella_drive"].get():
            variabili["cartella_drive"].set(str(trovata))
        var_int = tk.IntVar(value=self.imp.intervallo_sec)
        tk.Label(win, text="Controlla Drive ogni (secondi)", bg="white").grid(row=r, column=0, sticky="w", pady=(12, 0))
        ttk.Spinbox(win, from_=15, to=3600, textvariable=var_int, width=8).grid(row=r, column=1, sticky="w", pady=(12, 0))
        var_lib = tk.BooleanVar(value=self.imp.libera_drive)
        ttk.Checkbutton(win, text="Libera Drive: cancella i DDT già inviati, dopo averne verificato la copia sul PC",
                        variable=var_lib).grid(row=r + 1, column=0, columnspan=2, sticky="w", pady=8)

        def salva():
            d, a = variabili["cartella_drive"].get().strip(), variabili["cartella_archivio"].get().strip()
            if not d or not a:
                messagebox.showwarning("Impostazioni", "Indica la cartella dell'archivio e quella di Drive.", parent=win)
                return
            if not Path(d).is_dir() and not messagebox.askyesno(
                    "Impostazioni", f"La cartella\n{d}\nnon esiste (ancora). Salvare comunque?", parent=win):
                return
            if Path(a).resolve() == Path(d).resolve() or Path(a).resolve().is_relative_to(Path(d).resolve()):
                messagebox.showwarning("Impostazioni", "L'archivio deve stare sul PC o su un disco, fuori dalla cartella di Drive.", parent=win)
                return
            cambiato = a != self.imp.cartella_archivio
            self.imp.cartella_drive, self.imp.cartella_archivio = d, a
            self.imp.cartella_backup = variabili["cartella_backup"].get().strip()
            try:
                self.imp.intervallo_sec = max(15, int(var_int.get()))
            except (tk.TclError, ValueError):
                self.imp.intervallo_sec = 60
            self.imp.libera_drive = var_lib.get()
            self.imp.salva()
            win.destroy()
            if cambiato or not self.archivio:
                self._apri_archivio()
            self.avvia_sync()

        ttk.Button(win, text="Salva", style="Primario.TButton", command=salva).grid(row=r + 2, column=0, columnspan=2, sticky="e")

    def apri_elenchi(self):
        if not self.archivio:
            messagebox.showinfo("Elenchi", "Imposta prima la cartella dell'archivio.")
            return
        win = tk.Toplevel(self)
        win.title("Fornitori e trasportatori")
        win.configure(bg="white", padx=16, pady=16)
        win.transient(self)
        for col, (tabella, titolo) in enumerate([("fornitori", "Fornitori"), ("trasportatori", "Trasportatori")]):
            f = tk.Frame(win, bg="white", padx=8)
            f.grid(row=0, column=col, sticky="nsew")
            tk.Label(f, text=titolo, bg="white", font=(FONT, 13, "bold")).pack(anchor="w")
            lb = tk.Listbox(f, width=40, height=18, font=(FONT, 10), activestyle="none", selectbackground=BLU)
            lb.pack(fill="both", expand=True, pady=6)
            riga = tk.Frame(f, bg="white")
            riga.pack(fill="x")
            tk.Label(riga, text="ID", bg="white", fg=GRIGIO).pack(side="left")
            var_cod = tk.StringVar()
            ttk.Entry(riga, textvariable=var_cod, width=8).pack(side="left", padx=(4, 10))
            tk.Label(riga, text="Nome", bg="white", fg=GRIGIO).pack(side="left")
            var_nome = tk.StringVar()
            ttk.Entry(riga, textvariable=var_nome).pack(side="left", fill="x", expand=True, padx=4)
            ids: list[int] = []

            def carica(lb=lb, tabella=tabella, ids=ids):
                lb.delete(0, "end")
                ids.clear()
                for r in self.archivio.elenco(tabella):
                    lb.insert("end", etichetta(r))
                    ids.append(r["id"])

            def scegli(e, lb=lb, tabella=tabella, ids=ids, var_cod=var_cod, var_nome=var_nome):
                s = lb.curselection()
                if s:
                    r = next(x for x in self.archivio.elenco(tabella) if x["id"] == ids[s[0]])
                    var_cod.set(r["codice"])
                    var_nome.set(r["nome"])

            lb.bind("<<ListboxSelect>>", scegli)

            def dopo_modifica(carica=carica):
                carica()
                self.aggiorna_elenchi()
                self.ricarica(mantieni_id=self.sel["id"] if self.sel else None)

            def aggiungi(tabella=tabella, var_cod=var_cod, var_nome=var_nome, dopo=dopo_modifica, titolo=titolo):
                try:
                    self.archivio.aggiungi_voce(tabella, var_nome.get(), var_cod.get())
                    var_cod.set("")
                    var_nome.set("")
                    dopo()
                except ValueError as e:
                    messagebox.showwarning(titolo, str(e), parent=win)

            def modifica(tabella=tabella, var_cod=var_cod, var_nome=var_nome, lb=lb, ids=ids, dopo=dopo_modifica):
                s = lb.curselection()
                if not s:
                    messagebox.showinfo("Modifica", "Seleziona una voce, correggi ID e/o nome e premi Modifica.", parent=win)
                    return
                try:
                    self.archivio.rinomina_voce(tabella, ids[s[0]], var_nome.get(), var_cod.get())
                except Exception as e:
                    messagebox.showwarning("Modifica", f"Non riesco a modificare: {e}", parent=win)
                    return
                dopo()

            def elimina(tabella=tabella, lb=lb, ids=ids, dopo=dopo_modifica):
                s = lb.curselection()
                if s and messagebox.askyesno("Elimina", f"Eliminare «{lb.get(s[0])}» dall'elenco?\n"
                                             "Se è già usato in qualche DDT viene solo nascosto.", parent=win):
                    self.archivio.elimina_voce(tabella, ids[s[0]])
                    dopo()

            def importa(tabella=tabella, dopo=dopo_modifica, titolo=titolo):
                file = filedialog.askopenfilename(parent=win, title=f"Importa {titolo.lower()} da Excel",
                                                  filetypes=[("File Excel", "*.xlsx *.xlsm"), ("Tutti i file", "*.*")])
                if not file:
                    return
                try:
                    fogli = core.fogli_excel(Path(file))
                except Exception as e:
                    messagebox.showerror("Importa", f"Non riesco ad aprire il file:\n{e}\n\n"
                                                   "Se è aperto in Excel, chiudilo e riprova.", parent=win)
                    return
                foglio = fogli[0] if len(fogli) == 1 else self._scegli_foglio(win, fogli)
                if not foglio:
                    return
                try:
                    righe = core.righe_excel(Path(file), foglio)
                except Exception as e:
                    messagebox.showerror("Importa", f"Non riesco a leggere il foglio:\n{e}", parent=win)
                    return
                if not any(any(c for c in r) for r in righe):
                    messagebox.showinfo("Importa", "Il foglio scelto è vuoto.", parent=win)
                    return
                scelta = self._scegli_colonne(win, righe, titolo)
                if not scelta:
                    return
                voci = core.voci_da_righe(righe, *scelta)
                if not voci:
                    messagebox.showinfo("Importa", "Con queste colonne non ho trovato nomi da importare.", parent=win)
                    return
                agg, mod, saltati = self.archivio.importa_voci(tabella, voci)
                dopo()
                msg = f"Aggiunti {agg}, aggiornati {mod}."
                if saltati:
                    msg += f"\n\nNon importati {len(saltati)}:\n" + "\n".join(saltati[:12])
                    if len(saltati) > 12:
                        msg += f"\n… e altri {len(saltati) - 12}"
                    msg += "\n\nPuoi aggiungerli a mano con ID + Nome → Aggiungi."
                messagebox.showinfo("Importa", msg, parent=win)

            bt = tk.Frame(f, bg="white")
            bt.pack(fill="x", pady=6)
            ttk.Button(bt, text="Aggiungi", command=aggiungi).pack(side="left")
            ttk.Button(bt, text="Modifica", command=modifica).pack(side="left", padx=6)
            ttk.Button(bt, text="Elimina", command=elimina).pack(side="left")
            ttk.Button(bt, text="Importa da Excel…", command=importa).pack(side="right")
            carica()

    def _scegli_colonne(self, padre, righe: list[list[str]], titolo: str):
        """Mostra le prime righe del foglio e fa scegliere colonna ID, colonna nome, eventuale colonna
        da aggiungere al nome e riga di partenza. -> (prima riga dati, col. ID o -1, col. nome, col. dettaglio o -1)."""
        from collections import Counter
        from openpyxl.utils import get_column_letter
        n_col = max(1, min(max(len(r) for r in righe), 40))
        lettere = [get_column_letter(i + 1) for i in range(n_col)]
        inizio0, cod0, nom0 = core.rileva_colonne(righe)
        det0 = core.rileva_dettaglio(righe, inizio0, cod0, nom0)

        win = tk.Toplevel(padre)
        win.title(f"Importa {titolo.lower()}: scegli le colonne")
        win.configure(bg="white", padx=14, pady=10)
        win.transient(padre)
        win.grab_set()
        risultato: dict = {}

        # pulsanti e scelte vanno impacchettati PRIMA della tabella, in basso: restano sempre visibili
        bott = tk.Frame(win, bg="white")
        bott.pack(side="bottom", fill="x", pady=(8, 0))
        lbl = tk.Label(win, bg="white", justify="left", anchor="nw", font=(FONT, 9))
        lbl.pack(side="bottom", fill="x", pady=(8, 0))
        f = tk.Frame(win, bg="white")
        f.pack(side="bottom", fill="x", pady=(8, 0))

        tk.Label(win, text="Ecco le prime righe del foglio. Indica dove sono l'ID e il nome, e da quale riga partono i dati.",
                 bg="white").pack(side="top", anchor="w")
        cornice = tk.Frame(win, bg="white")
        cornice.pack(side="top", fill="both", expand=True, pady=(6, 0))
        tv = ttk.Treeview(cornice, columns=["riga"] + lettere, show="headings", height=8)
        tv.heading("riga", text="Riga")
        tv.column("riga", width=44, anchor="e", stretch=False)
        for l in lettere:
            tv.heading(l, text=l)
            tv.column(l, width=120, stretch=False)
        for i, r in enumerate(righe[:60]):
            tv.insert("", "end", values=[i + 1] + [(r[j] if j < len(r) else "") for j in range(n_col)])
        sx = ttk.Scrollbar(cornice, orient="horizontal", command=tv.xview)
        sy = ttk.Scrollbar(cornice, orient="vertical", command=tv.yview)
        tv.configure(xscrollcommand=sx.set, yscrollcommand=sy.set)
        tv.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        cornice.columnconfigure(0, weight=1)
        cornice.rowconfigure(0, weight=1)

        opz_id = ["(nessun ID)"] + [f"Colonna {l}" for l in lettere]
        opz_nome = [f"Colonna {l}" for l in lettere]
        opz_det = ["(niente)"] + [f"Colonna {l}" for l in lettere]
        tk.Label(f, text="Colonna ID:", bg="white").grid(row=0, column=0, sticky="w")
        cb_id = ttk.Combobox(f, values=opz_id, state="readonly", width=12)
        cb_id.set(opz_id[cod0 + 1] if cod0 < n_col else opz_id[0])
        cb_id.grid(row=0, column=1, padx=(4, 14), sticky="w")
        tk.Label(f, text="Colonna nome:", bg="white").grid(row=0, column=2, sticky="w")
        cb_nome = ttk.Combobox(f, values=opz_nome, state="readonly", width=12)
        cb_nome.set(opz_nome[min(nom0, n_col - 1)])
        cb_nome.grid(row=0, column=3, padx=(4, 14), sticky="w")
        tk.Label(f, text="I dati iniziano dalla riga:", bg="white").grid(row=0, column=4, sticky="w")
        sp = ttk.Spinbox(f, from_=1, to=max(1, len(righe)), width=6)
        sp.set(inizio0 + 1)
        sp.grid(row=0, column=5, padx=4, sticky="w")
        tk.Label(f, text="Aggiungi al nome (facoltativo):", bg="white").grid(row=1, column=0, columnspan=2,
                                                                              sticky="w", pady=(6, 0))
        cb_det = ttk.Combobox(f, values=opz_det, state="readonly", width=12)
        cb_det.set(opz_det[det0 + 1] if 0 <= det0 < n_col else opz_det[0])
        cb_det.grid(row=1, column=2, columnspan=2, sticky="w", pady=(6, 0))
        tk.Label(f, text="utile se lo stesso fornitore ha più ID (es. uno per biomassa)", bg="white", fg=GRIGIO,
                 font=(FONT, 8)).grid(row=1, column=3, columnspan=3, sticky="w", padx=(110, 0), pady=(6, 0))

        def valori():
            try:
                inizio = max(0, int(sp.get()) - 1)
            except ValueError:
                inizio = 0
            return inizio, opz_id.index(cb_id.get()) - 1, opz_nome.index(cb_nome.get()), opz_det.index(cb_det.get()) - 1

        def aggiorna(*_):
            voci = core.voci_da_righe(righe, *valori())
            rip = sum(1 for c, k in Counter(c for c, _ in voci if c).items() if k > 1)
            testo = f"Verranno importate {len(voci)} voci. Prime righe:\n" + "\n".join(
                f"   {c or '(senza ID)'} – {n}" for c, n in voci[:4])
            if rip:
                testo += f"\n⚠ {rip} ID compaiono più volte: forse la colonna ID non è quella giusta."
            lbl.config(text=testo, fg="#b00020" if rip else INCHIOSTRO)

        for w in (cb_id, cb_nome, cb_det):
            w.bind("<<ComboboxSelected>>", aggiorna)
        sp.configure(command=aggiorna)
        sp.bind("<KeyRelease>", aggiorna)
        aggiorna()

        def ok():
            risultato["v"] = valori()
            win.destroy()

        tk.Button(bott, text="Importa", command=ok, bg=BLU, fg="white", relief="flat", padx=18, pady=4,
                  font=(FONT, 10, "bold"), cursor="hand2").pack(side="right")
        ttk.Button(bott, text="Annulla", command=win.destroy).pack(side="right", padx=8)
        win.bind("<Return>", lambda e: ok())

        # dimensione adatta allo schermo (anche con lo zoom di Windows al 125-150%)
        win.update_idletasks()
        larg = min(980, win.winfo_screenwidth() - 80)
        alt = min(620, win.winfo_screenheight() - 120)
        win.geometry(f"{larg}x{alt}+40+30")
        win.minsize(600, 420)
        padre.wait_window(win)
        return risultato.get("v")

    def _scegli_foglio(self, padre, fogli: list[str]) -> str | None:
        win = tk.Toplevel(padre)
        win.title("Scegli il foglio")
        win.configure(bg="white", padx=20, pady=16)
        win.transient(padre)
        win.grab_set()
        tk.Label(win, text="In quale foglio si trova l'elenco (colonne ID e nome)?", bg="white").pack(anchor="w")
        cb = ttk.Combobox(win, values=fogli, state="readonly", width=32)
        cb.set(next((x for x in fogli if any(k in x.lower() for k in ("fornit", "anagraf", "trasport"))), fogli[0]))
        cb.pack(anchor="w", pady=8)
        scelta = {"v": None}
        ttk.Button(win, text="OK", style="Primario.TButton",
                   command=lambda: (scelta.update(v=cb.get()), win.destroy())).pack(anchor="e")
        win.wait_window()
        return scelta["v"]

    def esporta(self):
        if not self.archivio:
            return
        mesi = self.archivio.mesi()
        if not mesi:
            messagebox.showinfo("Esporta", "Non ci sono ancora DDT in archivio.")
            return
        win = tk.Toplevel(self)
        win.title("Esporta Excel")
        win.configure(bg="white", padx=20, pady=16)
        win.transient(self)
        tk.Label(win, text="Mese da esportare", bg="white", font=(FONT, 11, "bold")).pack(anchor="w")
        cb = ttk.Combobox(win, values=mesi, state="readonly", width=14)
        scelto = self.cb_mese.get()
        cb.set(scelto if scelto in mesi else mesi[0])
        cb.pack(anchor="w", pady=8)
        tk.Label(win, text="Il file DDT_AAAA-MM.xlsx va nella cartella «Export» dell'archivio.\n"
                           "Nel gestionale resta da compilare solo la colonna «Vasca / Trincea».",
                 bg="white", fg=GRIGIO, justify="left").pack(anchor="w")

        def vai():
            mese = cb.get()
            da = len(self.archivio.ddt(mese=mese, solo_da_associare=True))
            if da and not messagebox.askyesno("Esporta", f"Nel mese {mese} ci sono {da} DDT ancora da associare.\n"
                                              "Esportare comunque?", parent=win):
                return
            try:
                f = core.esporta_excel(self.archivio, mese, self.archivio.radice / "Export")
            except PermissionError:
                messagebox.showerror("Esporta", "Il file Excel è aperto: chiudilo e riprova.", parent=win)
                return
            win.destroy()
            self.stato(f"Esportato {f}", VERDE)
            apri_file(f.parent)

        ttk.Button(win, text="Esporta", style="Primario.TButton", command=vai).pack(anchor="e", pady=(12, 0))


def main():
    if sys.platform == "win32":
        try:  # testi nitidi sugli schermi ad alta risoluzione
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    App().mainloop()


if __name__ == "__main__":
    main()
