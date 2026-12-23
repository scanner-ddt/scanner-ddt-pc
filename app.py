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

# palette della nuova grafica: verde impianto, ambra per «da associare», fondo grigio caldo
SCURO, ACCENTO, ACCENTO_SCURO, ACCENTO_CHIARO = "#17211C", "#1F6F4A", "#15523A", "#E8F1EC"
AMBRA, AMBRA_TESTO, AMBRA_CHIARO, VERDE_OK = "#D9731A", "#7A3E06", "#FBE9D9", "#2E9B63"
GIALLO, GIALLO_TESTO, GIALLO_CHIARO = "#E8C33A", "#6B5300", "#FBF3D0"   # «Incompleto»
FONDO, BORDO, BORDO_CAMPO, TESTA_TAB, SELEZIONE = "#F3F4F1", "#DDE1DA", "#CBD2C9", "#F7F8F5", "#DCEBE2"
INCHIOSTRO, GRIGIO, ROSSO = "#1B2420", "#56625B", "#B42318"
BLU, BLU_CHIARO, VERDE, CARTA = ACCENTO, ACCENTO_CHIARO, "#1D7A45", FONDO   # nomi usati dalle finestre secondarie
MESI_IT = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre",
           "ottobre", "novembre", "dicembre"]
GIORNI_IT = ["Lunedì", "Martedì", "Mercoledì", "Giovedì", "Venerdì", "Sabato", "Domenica"]
GIORNI_BREVI = ["Lun", "Mar", "Mer", "Gio", "Ven", "Sab", "Dom"]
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


def corrisponde(testo: str, voce: str) -> bool:
    """Tutte le parole scritte devono comparire nella voce (in qualsiasi ordine, maiuscole o minuscole)."""
    v = voce.lower()
    return all(p in v for p in testo.lower().split())


class CampoCerca(ttk.Frame):
    """Campo con tendina che si filtra mentre si scrive: «don pagl» trova «2 – Soc. Agr. Don Matteo – Paglia».
    Frecce su/giù per scorrere, Invio o clic per scegliere, Esc per chiudere, ▾ per vedere tutto l'elenco."""

    TASTI_NAVIGAZIONE = {"Up", "Down", "Return", "KP_Enter", "Escape", "Tab", "Shift_L", "Shift_R",
                         "Control_L", "Control_R", "Alt_L", "Alt_R", "Left", "Right", "Home", "End"}

    def __init__(self, padre, al_cambio=None, al_invio=None, larghezza: int = 30, segnaposto: str = "",
                 sfondo: str = "white"):
        super().__init__(padre, style="Bianco.TFrame" if sfondo == "white" else "TFrame")
        self.valori: list[str] = []
        self.al_cambio, self.al_invio = al_cambio, al_invio
        self.var = tk.StringVar()
        self.entry = ttk.Entry(self, textvariable=self.var, width=larghezza)
        self.entry.pack(side="left", fill="x", expand=True)
        self.btn = ttk.Button(self, text="▾", width=2, style="Freccia.TButton", command=self.mostra_tutto,
                              takefocus=False)
        self.btn.pack(side="left", fill="y")
        self.popup: tk.Toplevel | None = None
        self.lb: tk.Listbox | None = None
        self._ultimo = ""
        self.entry.bind("<KeyRelease>", self._tasto)
        self.entry.bind("<Down>", lambda e: self._muovi(1))
        self.entry.bind("<Up>", lambda e: self._muovi(-1))
        self.entry.bind("<Return>", self._invio)
        self.entry.bind("<KP_Enter>", self._invio)
        self.entry.bind("<Escape>", lambda e: self.chiudi())
        self.entry.bind("<FocusOut>", lambda e: (self.after(200, self._forse_chiudi), self.after(10, self._aiuto)))
        # testo grigio di aiuto quando il campo è vuoto (non fa parte del valore)
        self.lbl_aiuto = tk.Label(self.entry, text=segnaposto, fg="#8A958E", bg="white", font=(FONT, 10),
                                  cursor="xterm", anchor="w")
        self.lbl_aiuto.bind("<Button-1>", lambda e: self.entry.focus_set())
        self.var.trace_add("write", lambda *a: self._aiuto())
        self.entry.bind("<FocusIn>", lambda e: self._aiuto(), add="+")
        self._aiuto()

    def _aiuto(self):
        try:
            if self.lbl_aiuto.cget("text") and not self.var.get() and self.focus_get() != self.entry:
                self.lbl_aiuto.place(x=6, rely=0.5, anchor="w")
            else:
                self.lbl_aiuto.place_forget()
        except (KeyError, tk.TclError):
            pass

    # API compatibile con il Combobox usato prima
    def get(self) -> str:
        return self.var.get()

    def set(self, testo: str) -> None:
        self.var.set(testo or "")
        self._ultimo = self.var.get()

    def imposta_valori(self, valori: list[str]) -> None:
        self.valori = list(valori)

    def focus_set(self):
        self.entry.focus_set()

    # tendina
    def _apri(self, voci: list[str]):
        """La tendina è un riquadro disegnato DENTRO la finestra principale (non una finestra a parte):
        su Windows una finestrella separata, chiudendosi, può togliere la tastiera alla finestra principale
        e lasciare bloccate le altre caselle."""
        if not voci:
            self.chiudi()
            return
        radice = self.winfo_toplevel()
        if not self.popup:
            self.popup = tk.Frame(radice, bg="white", highlightthickness=1, highlightbackground=BORDO_CAMPO)
            self.lb = tk.Listbox(self.popup, font=(FONT, 10), activestyle="none", selectbackground=ACCENTO_CHIARO,
                                 selectforeground=ACCENTO_SCURO, bd=0, highlightthickness=0, exportselection=False,
                                 takefocus=0)
            sb = ttk.Scrollbar(self.popup, orient="vertical", command=self.lb.yview)
            self.lb.configure(yscrollcommand=sb.set)
            self.lb.pack(side="left", fill="both", expand=True)
            sb.pack(side="right", fill="y")
            self.lb.bind("<ButtonRelease-1>", lambda e: self._scegli())
            self.lb.bind("<MouseWheel>", lambda e: (self.lb.yview_scroll(int(-e.delta / 120), "units"), "break")[1])
        self.lb.delete(0, "end")
        for v in voci:
            self.lb.insert("end", v)
        corrente = self.var.get()
        if corrente in voci:
            i = voci.index(corrente)
            self.lb.selection_set(i)
            self.lb.see(i)
        self.lb.configure(height=min(10, len(voci)))
        self.update_idletasks()
        x = self.winfo_rootx() - radice.winfo_rootx()
        y = self.winfo_rooty() - radice.winfo_rooty() + self.winfo_height()
        larg = min(max(self.winfo_width(), 380), radice.winfo_width() - x - 8)
        alt = self.lb.winfo_reqheight() + 4
        if y + alt > radice.winfo_height() - 8:  # non c'è spazio sotto: apre verso l'alto
            y = max(0, y - self.winfo_height() - alt)
        self.popup.place(x=x, y=y, width=larg, height=alt)
        self.popup.lift()

    def chiudi(self):
        if self.popup:
            self.popup.destroy()
            self.popup = self.lb = None

    def aperta(self) -> bool:
        return self.popup is not None

    def _forse_chiudi(self):
        try:
            f = self.focus_get()
        except (KeyError, tk.TclError):
            f = None
        if f is not self.entry:
            self.chiudi()
            t = self.var.get().strip()
            if t and t not in self.valori:
                trovate = self.filtrate()
                if len(trovate) == 1:   # una sola voce corrisponde a quanto scritto: la completa
                    self.var.set(trovate[0])
            self._notifica()

    def mostra_tutto(self):
        if self.aperta():
            self.chiudi()
            return
        self.entry.focus_set()
        self._apri(self.valori)

    def filtrate(self) -> list[str]:
        t = self.var.get().strip()
        return [v for v in self.valori if corrisponde(t, v)] if t else list(self.valori)

    def _tasto(self, e):
        if e.keysym in self.TASTI_NAVIGAZIONE:
            return
        if self.var.get().strip():
            self._apri(self.filtrate())
        else:
            self.chiudi()
        self._notifica()

    def _muovi(self, passo: int):
        if not self.aperta():
            self._apri(self.filtrate())
            if not self.aperta():
                return "break"
        n = self.lb.size()
        s = self.lb.curselection()
        i = (s[0] + passo) if s else (0 if passo > 0 else n - 1)
        i = max(0, min(n - 1, i))
        self.lb.selection_clear(0, "end")
        self.lb.selection_set(i)
        self.lb.see(i)
        return "break"

    def _scegli(self):
        if self.lb and self.lb.curselection():
            self.var.set(self.lb.get(self.lb.curselection()[0]))
            self.entry.icursor("end")
        self.chiudi()
        self.entry.focus_set()
        self._notifica()

    def _invio(self, e=None):
        if self.aperta():
            if not self.lb.curselection() and self.lb.size() == 1:
                self.lb.selection_set(0)  # un solo risultato: Invio lo sceglie
            if self.lb.curselection():
                self._scegli()
                return "break"
            self.chiudi()
        if self.al_invio:
            self.al_invio()
        return "break"

    def _notifica(self):
        if self.var.get() != self._ultimo:
            self._ultimo = self.var.get()
            if self.al_cambio:
                self.al_cambio()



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
        self.protocol("WM_DELETE_WINDOW", self.chiudi_programma)
        self.after(300, self._avvio)

    # ------------------------------------------------------------ aspetto
    def _stili(self):
        s = ttk.Style(self)
        try:
            s.theme_use("clam")
        except tk.TclError:
            pass
        s.configure(".", font=(FONT, 10), background=FONDO, foreground=INCHIOSTRO, bordercolor=BORDO_CAMPO,
                    lightcolor="white", darkcolor=BORDO_CAMPO, troughcolor=FONDO, focuscolor=ACCENTO)
        s.configure("Bianco.TFrame", background="white")
        s.configure("Treeview", rowheight=30, font=(FONT, 10), fieldbackground="white", background="white",
                    foreground=INCHIOSTRO, borderwidth=0, indent=0)
        s.layout("Treeview.Item", [("Treeitem.padding", {"sticky": "nswe", "children": [
            ("Treeitem.image", {"side": "left", "sticky": ""}),
            ("Treeitem.text", {"side": "left", "sticky": ""})]})])  # niente triangolini dei gruppi
        s.configure("Treeview.Heading", font=(FONT, 9, "bold"), background=TESTA_TAB, foreground=GRIGIO,
                    relief="flat", borderwidth=0, padding=(6, 7))
        s.map("Treeview.Heading", background=[("active", "#ECEFEA")])
        s.map("Treeview", background=[("selected", SELEZIONE)], foreground=[("selected", INCHIOSTRO)])
        s.configure("TEntry", padding=(7, 5), fieldbackground="white", bordercolor=BORDO_CAMPO, lightcolor="white")
        s.map("TEntry", bordercolor=[("focus", ACCENTO)], lightcolor=[("focus", ACCENTO)])
        s.configure("TCombobox", padding=(7, 5), fieldbackground="white", background="white", arrowcolor=GRIGIO,
                    bordercolor=BORDO_CAMPO, lightcolor="white")
        s.map("TCombobox", fieldbackground=[("readonly", "white")], selectbackground=[("readonly", "white")],
              selectforeground=[("readonly", INCHIOSTRO)], bordercolor=[("focus", ACCENTO)])
        s.configure("Freccia.TButton", padding=(4, 3), background="white", bordercolor=BORDO_CAMPO, lightcolor="white",
                    darkcolor=BORDO_CAMPO, arrowcolor=GRIGIO, foreground=GRIGIO)
        s.map("Freccia.TButton", background=[("active", TESTA_TAB)])
        s.configure("TButton", padding=(12, 6), background="white", bordercolor=BORDO_CAMPO, lightcolor="white",
                    darkcolor=BORDO_CAMPO)
        s.map("TButton", background=[("active", TESTA_TAB)])
        s.configure("Primario.TButton", font=(FONT, 10, "bold"), padding=(16, 8), background=ACCENTO,
                    foreground="white", bordercolor=ACCENTO, lightcolor=ACCENTO, darkcolor=ACCENTO)
        s.map("Primario.TButton", background=[("active", ACCENTO_SCURO), ("disabled", "#9DBBAA")])
        s.configure("Piccolo.TButton", padding=(8, 4))
        s.configure("TScrollbar", background="#E4E7E1", bordercolor=FONDO, arrowcolor=GRIGIO, troughcolor="white")
        s.configure("Vertical.TScrollbar", gripcount=0)
        s.configure("TPanedwindow", background=FONDO)
        s.configure("Sash", sashthickness=10, background=FONDO, gripcount=0)
        # stili usati dalle finestre secondarie
        s.configure("Card.TFrame", background="white")
        s.configure("Card.TLabel", background="white")
        s.configure("Campo.TLabel", background="white", foreground=GRIGIO, font=(FONT, 9))
        s.configure("Titolo.TLabel", background="white", font=(FONT, 14, "bold"))
        s.configure("Testata.TButton", font=(FONT, 10, "bold"), padding=(12, 6))
        s.configure("TCheckbutton", background="white")

    @staticmethod
    def _pallino(colore: str, d: int = 10) -> tk.PhotoImage:
        """Piccolo cerchio colorato (stato del DDT nell'elenco)."""
        img = tk.PhotoImage(width=d + 4, height=d)
        r = d / 2
        for y in range(d):
            riga = []
            for x in range(d + 4):
                dist = ((x - r + 0.5) ** 2 + (y - r + 0.5) ** 2) ** 0.5
                riga.append(colore if dist <= r - 0.3 and x < d else "")
            for x, c in enumerate(riga):
                if c:
                    img.put(c, (x, y))
        return img

    def _bottone(self, padre, testo, comando, tipo="scuro"):
        """Pulsanti piatti della nuova grafica. tipo: scuro (testata), primario, secondario, link, segmento."""
        stili = {
            "scuro": dict(bg=SCURO, fg="white", activebackground="#24302A", activeforeground="white",
                          highlightbackground="#3B4A42"),
            "primario": dict(bg=ACCENTO, fg="white", activebackground=ACCENTO_SCURO, activeforeground="white",
                             highlightbackground=ACCENTO),
            "secondario": dict(bg="white", fg=INCHIOSTRO, activebackground=TESTA_TAB, activeforeground=INCHIOSTRO,
                               highlightbackground=BORDO_CAMPO),
            "link": dict(bg="white", fg=ACCENTO, activebackground="white", activeforeground=ACCENTO_SCURO,
                         highlightbackground="white"),
        }[tipo]
        b = tk.Button(padre, text=testo, command=comando, relief="flat", bd=0, cursor="hand2", padx=14, pady=6,
                      highlightthickness=1, highlightcolor=stili["highlightbackground"],
                      font=(FONT, 10, "bold" if tipo in ("primario", "link") else "normal"), **stili)
        return b

    def _costruisci(self):
        self.img_stato = {"Da associare": self._pallino(AMBRA), "Incompleto": self._pallino(GIALLO),
                          "Completo": self._pallino(VERDE_OK)}

        # ---- testata scura: titolo, contatori, comandi
        top = tk.Frame(self, bg=SCURO, padx=20, pady=12)
        top.pack(fill="x")
        tk.Label(top, text="DDT", bg=ACCENTO, fg="white", font=(FONT, 10, "bold"), width=4, height=2).pack(side="left")
        tit = tk.Frame(top, bg=SCURO)
        tit.pack(side="left", padx=(12, 22))
        tk.Label(tit, text="Archivio DDT", bg=SCURO, fg="white", font=(FONT, 15, "bold")).pack(anchor="w")
        self.lbl_sotto = tk.Label(tit, text="Scanner DDT", bg=SCURO, fg="#A9B8B0", font=(FONT, 9))
        self.lbl_sotto.pack(anchor="w")
        p1 = tk.Frame(top, bg="#24302A", padx=12, pady=6)
        p1.pack(side="left")
        self.lbl_num_mese = tk.Label(p1, text="0", bg="#24302A", fg="white", font=(FONT, 12, "bold"))
        self.lbl_num_mese.pack(side="left")
        self.lbl_txt_mese = tk.Label(p1, text="DDT", bg="#24302A", fg="#C3CEC8", font=(FONT, 10))
        self.lbl_txt_mese.pack(side="left", padx=(6, 0))
        p2 = tk.Frame(top, bg="#3A2E17", padx=12, pady=6, cursor="hand2")
        p2.pack(side="left", padx=8)
        tk.Label(p2, text="●", bg="#3A2E17", fg="#F2A93B", font=(FONT, 9)).pack(side="left")
        self.lbl_da_associare = tk.Label(p2, text="0", bg="#3A2E17", fg="#F7C46C", font=(FONT, 12, "bold"))
        self.lbl_da_associare.pack(side="left", padx=(6, 0))
        self.lbl_txt_da = tk.Label(p2, text="da completare", bg="#3A2E17", fg="#F1DDB5", font=(FONT, 10))
        self.lbl_txt_da.pack(side="left", padx=(6, 0))
        for w in (p2, *p2.winfo_children()):  # clic sul contatore = mostra solo i da associare
            w.bind("<Button-1>", lambda e: self.imposta_stato_filtro("da"))
        b = self._bottone(top, "⚙", self.apri_impostazioni)
        b.configure(font=(FONT, 12), padx=10)
        b.pack(side="right")
        self._bottone(top, "⤓  Esporta Excel del mese", self.esporta, "primario").pack(side="right", padx=8)
        self._bottone(top, "Fornitori e trasportatori", self.apri_elenchi).pack(side="right")
        self._bottone(top, "⟳  Controlla ora", self.ciclo_manuale).pack(side="right", padx=8)

        # ---- filtri su una riga (griglia: se la finestra è stretta i campi si restringono, non spariscono)
        filtri = tk.Frame(self, bg="white", padx=20, pady=11)
        filtri.pack(fill="x")
        tk.Frame(self, bg=BORDO, height=1).pack(fill="x")

        def etich(t, col):
            tk.Label(filtri, text=t, bg="white", fg=GRIGIO, font=(FONT, 10)).grid(row=0, column=col, padx=(0, 6))

        etich("Mese", 0)
        self.cb_mese = ttk.Combobox(filtri, state="readonly", width=13)
        self.cb_mese.grid(row=0, column=1, sticky="ew", padx=(0, 16))
        self.cb_mese.bind("<<ComboboxSelected>>", lambda e: self.ricarica())
        self._mesi: dict[str, str] = {"Tutti i mesi": ""}
        etich("Fornitore", 2)
        self.flt_forn = CampoCerca(filtri, al_cambio=self.ricarica, al_invio=self.ricarica, larghezza=12,
                                   segnaposto="Tutti · scrivi per cercare")
        self.flt_forn.grid(row=0, column=3, sticky="ew", padx=(0, 16))
        etich("Trasportatore", 4)
        self.flt_trasp = CampoCerca(filtri, al_cambio=self.ricarica, al_invio=self.ricarica, larghezza=8,
                                    segnaposto="Tutti")
        self.flt_trasp.grid(row=0, column=5, sticky="ew", padx=(0, 16))
        seg = tk.Frame(filtri, bg=BORDO_CAMPO, padx=1, pady=1)
        seg.grid(row=0, column=6, padx=(0, 16))
        self.filtro_stato = "tutti"
        self.seg_stato: dict[str, tk.Button] = {}
        for i, (chiave, testo) in enumerate([("tutti", "Tutti"), ("da", "Da completare"), ("assoc", "Completi")]):
            bt = tk.Button(seg, text=testo, relief="flat", bd=0, padx=12, pady=5, cursor="hand2", font=(FONT, 10),
                           command=lambda c=chiave: self.imposta_stato_filtro(c))
            bt.pack(side="left", padx=(0 if i == 0 else 1, 0))
            self.seg_stato[chiave] = bt
        self._colora_segmenti()
        self.var_cerca = tk.StringVar()
        self.e_cerca = ttk.Entry(filtri, textvariable=self.var_cerca, width=12)
        self.e_cerca.grid(row=0, column=7, sticky="ew")
        self._bottone(filtri, "Azzera filtri", self.azzera_filtri, "link").grid(row=0, column=8, padx=(8, 0))
        for col, peso in ((3, 3), (5, 2), (7, 3)):
            filtri.columnconfigure(col, weight=peso)
        aiuto = tk.Label(self.e_cerca, text="Cerca ID, N. DDT, note…  (Ctrl+F)", fg="#8A958E", bg="white",
                         font=(FONT, 10), cursor="xterm")
        aiuto.bind("<Button-1>", lambda e: self.e_cerca.focus_set())

        def aiuto_cerca(*a):
            if self.var_cerca.get() or self.focus_get() == self.e_cerca:
                aiuto.place_forget()
            else:
                aiuto.place(x=6, rely=0.5, anchor="w")

        self.e_cerca.bind("<FocusIn>", aiuto_cerca)
        self.e_cerca.bind("<FocusOut>", aiuto_cerca)
        self.var_cerca.trace_add("write", aiuto_cerca)
        self.after(50, aiuto_cerca)
        self.var_cerca.trace_add("write", lambda *a: self.ricarica())
        self.bind_all("<Control-f>", lambda e: (self.e_cerca.focus_set(), self.e_cerca.select_range(0, "end")))

        # ---- barra di stato (prima del corpo, così resta sempre visibile)
        self.barra = tk.Frame(self, bg="white", padx=20, pady=6)
        self.barra.pack(fill="x", side="bottom")
        tk.Frame(self, bg=BORDO, height=1).pack(fill="x", side="bottom")
        self.lbl_pallino = tk.Label(self.barra, text="●", bg="white", fg=VERDE_OK, font=(FONT, 9))
        self.lbl_pallino.pack(side="left")
        self.lbl_stato = tk.Label(self.barra, text="", bg="white", fg=GRIGIO, font=(FONT, 9), anchor="w")
        self.lbl_stato.pack(side="left", padx=(4, 18))
        self.lbl_percorsi = tk.Label(self.barra, text="", bg="white", fg=GRIGIO, font=(FONT, 9), anchor="w")
        self.lbl_percorsi.pack(side="left", fill="x", expand=True)
        agg = self._bottone(self.barra, "Verifica aggiornamenti", lambda: self.controlla_aggiornamento(True), "link")
        agg.configure(font=(FONT, 9, "bold"), pady=0, padx=4)
        agg.pack(side="right")
        tk.Label(self.barra, text=f"Versione {VERSIONE}", bg="white", fg=GRIGIO, font=(FONT, 9)).pack(side="right", padx=8)
        self.btn_dettagli = ttk.Button(self.barra, text="Dettagli errori", style="Piccolo.TButton",
                                       command=self.mostra_errori)
        self.btn_nuova = tk.Button(self.barra, text="", bg=ACCENTO, fg="white", relief="flat", padx=10, bd=0,
                                   activebackground=ACCENTO_SCURO, activeforeground="white",
                                   font=(FONT, 9, "bold"), cursor="hand2", command=lambda: self.controlla_aggiornamento(True))

        # ---- corpo: a sinistra elenco + scheda, a destra anteprima
        self.corpo = ttk.PanedWindow(self, orient="horizontal")
        self.corpo.pack(fill="both", expand=True, padx=20, pady=14)

        def carta(padre):
            return tk.Frame(padre, bg="white", highlightthickness=1, highlightbackground=BORDO)

        sx = tk.Frame(self.corpo, bg=FONDO)

        # scheda del DDT (in basso, impacchettata prima così l'elenco prende lo spazio che resta)
        scheda = carta(sx)
        scheda.pack(side="bottom", fill="x", pady=(14, 0))
        sc = tk.Frame(scheda, bg="white", padx=18, pady=14)
        sc.pack(fill="both", expand=True)
        testa = tk.Frame(sc, bg="white")
        testa.pack(fill="x")
        self.badge_stato = tk.Label(testa, text="", bg="white", font=(FONT, 9, "bold"), padx=8, pady=2)
        self.badge_stato.pack(side="right")
        self.badge_invio = tk.Label(testa, text="", bg="white", font=(FONT, 9, "bold"), padx=8, pady=2)
        self.badge_invio.pack(side="right", padx=6)
        self.lbl_nome = tk.Label(testa, text="Seleziona un DDT", bg="white", fg=INCHIOSTRO, font=(FONT, 13, "bold"))
        self.lbl_nome.pack(side="left")
        self.lbl_info = tk.Label(sc, text="", bg="white", fg=GRIGIO, font=(FONT, 9), anchor="w")
        self.lbl_info.pack(fill="x")

        self.var_id, self.var_data, self.var_netto, self.var_numddt, self.var_note = (tk.StringVar() for _ in range(5))
        g1 = tk.Frame(sc, bg="white")
        g1.pack(fill="x", pady=(12, 0))

        def campo(padre, col, testo, var, giustifica="left"):
            padre.columnconfigure(col, weight=1, uniform="c")
            tk.Label(padre, text=testo, bg="white", fg=GRIGIO, font=(FONT, 9)).grid(
                row=0, column=col, sticky="w", padx=(0 if col == 0 else 12, 0))
            e = ttk.Entry(padre, textvariable=var, justify=giustifica)
            e.grid(row=1, column=col, sticky="ew", padx=(0 if col == 0 else 12, 0), pady=(4, 0))
            e.bind("<Return>", lambda ev: self.salva(prossimo=True))
            return e

        self.e_id = campo(g1, 0, "ID ticket", self.var_id)
        campo(g1, 1, "Data ticket", self.var_data)
        campo(g1, 2, "Peso netto (kg)", self.var_netto, "right")
        campo(g1, 3, "N. DDT", self.var_numddt)

        g2 = tk.Frame(sc, bg="white")
        g2.pack(fill="x", pady=(12, 0))
        for col, testo in ((0, "Fornitore (ID – nome – biomassa)"), (1, "Trasportatore")):
            g2.columnconfigure(col, weight=1, uniform="c")
            tk.Label(g2, text=testo, bg="white", fg=GRIGIO, font=(FONT, 9)).grid(
                row=0, column=col, sticky="w", padx=(0 if col == 0 else 12, 0))
        self.cb_forn = CampoCerca(g2, al_invio=lambda: self.salva(prossimo=True), larghezza=10,
                                  segnaposto="Scrivi ID o nome…")
        self.cb_forn.grid(row=1, column=0, sticky="ew", pady=(4, 0))
        self.cb_trasp = CampoCerca(g2, al_invio=lambda: self.salva(prossimo=True), larghezza=10,
                                   segnaposto="Scrivi ID o nome…")
        self.cb_trasp.grid(row=1, column=1, sticky="ew", padx=(12, 0), pady=(4, 0))

        rn = tk.Frame(sc, bg="white")
        rn.pack(fill="x", pady=(12, 0))
        tk.Label(rn, text="Note", bg="white", fg=GRIGIO, font=(FONT, 9)).pack(side="left")
        self.lbl_suggerimento = tk.Label(rn, text="Invio = salva e passa al prossimo", bg="white", fg=GRIGIO,
                                         font=(FONT, 9))
        self.lbl_suggerimento.pack(side="right")
        e = ttk.Entry(sc, textvariable=self.var_note)
        e.pack(fill="x", pady=(4, 0))
        e.bind("<Return>", lambda ev: self.salva(prossimo=True))

        bott = tk.Frame(sc, bg="white")
        bott.pack(fill="x", pady=(14, 0))
        ttk.Button(bott, text="Salva e vai al prossimo da completare", style="Primario.TButton",
                   command=lambda: self.salva(prossimo=True)).pack(side="right")
        ttk.Button(bott, text="Salva", command=self.salva).pack(side="right", padx=8)
        self.lbl_errore = tk.Label(bott, text="", bg="white", fg=ROSSO, font=(FONT, 9, "bold"), anchor="w")
        self.lbl_errore.pack(side="left", fill="x", expand=True)

        # elenco dei DDT, raggruppato per giorno
        elenco = carta(sx)
        elenco.pack(fill="both", expand=True)
        self.lbl_conteggio = tk.Label(elenco, text="", bg="white", fg=GRIGIO, font=(FONT, 9), anchor="w",
                                      padx=12, pady=6)
        self.lbl_conteggio.pack(fill="x")
        colonne = ("id", "ddt", "fornitore", "netto", "stato")
        self.tree = ttk.Treeview(elenco, columns=colonne, show="tree headings", selectmode="browse")
        self.tree.heading("#0", text="Data", anchor="w")
        self.tree.column("#0", width=124, minwidth=110, stretch=False)
        for c, t, w, al in [("id", "ID ticket", 72, "w"), ("ddt", "N. DDT", 66, "w"),
                            ("fornitore", "Fornitore", 160, "w"), ("netto", "Netto kg", 74, "e"),
                            ("stato", "Stato", 128, "w")]:
            self.tree.heading(c, text=t, anchor=al)
            self.tree.column(c, width=w, minwidth=50, anchor=al, stretch=(c == "fornitore"))
        self.tree.tag_configure("gruppo", background=FONDO, foreground="#3B4640", font=(FONT, 9, "bold"))
        self.tree.tag_configure("riepilogo", foreground=GRIGIO)
        self.tree.tag_configure("pari", background="white")
        sb = ttk.Scrollbar(elenco, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.seleziona())
        self.tree.bind("<Double-1>", lambda e: self.apri_pdf())

        # ---- anteprima a destra
        dx = carta(self.corpo)
        barra_pv = tk.Frame(dx, bg="white", padx=14, pady=9)
        barra_pv.pack(fill="x")
        tk.Frame(dx, bg=BORDO, height=1).pack(fill="x")
        ttk.Button(barra_pv, text="Apri PDF", command=self.apri_pdf).pack(side="right")
        ttk.Button(barra_pv, text="+", width=3, style="Piccolo.TButton",
                   command=lambda: self.zoom_di(1.25)).pack(side="right", padx=(2, 12))
        self.lbl_zoom = tk.Label(barra_pv, text="", bg="white", fg=INCHIOSTRO, width=6, font=(FONT, 10))
        self.lbl_zoom.pack(side="right")
        ttk.Button(barra_pv, text="−", width=3, style="Piccolo.TButton",
                   command=lambda: self.zoom_di(0.8)).pack(side="right", padx=2)
        segz = tk.Frame(barra_pv, bg=BORDO_CAMPO, padx=1, pady=1)
        segz.pack(side="right", padx=(0, 10))
        self.seg_zoom: dict[str, tk.Button] = {}
        for i, (modo, testo) in enumerate([("larghezza", "Larghezza"), ("pagina", "Intera")]):
            bt = tk.Button(segz, text=testo, relief="flat", bd=0, padx=10, pady=3, cursor="hand2", font=(FONT, 10),
                           command=lambda m=modo: self.imposta_zoom(m))
            bt.pack(side="left", padx=(0 if i == 0 else 1, 0))
            self.seg_zoom[modo] = bt
        tk.Label(barra_pv, text="Anteprima", bg="white", fg=INCHIOSTRO, font=(FONT, 10, "bold")).pack(side="left")
        self.lbl_pagina = tk.Label(barra_pv, text="", bg="white", fg=GRIGIO, font=(FONT, 10))
        self.lbl_pagina.pack(side="left", padx=(6, 0))

        pv = tk.Frame(dx, bg="white")
        pv.pack(fill="both", expand=True)
        # miniature delle pagine (1 · DDT, 2 · Ticket…)
        self.miniature = tk.Canvas(pv, bg=TESTA_TAB, width=108, highlightthickness=0)
        self.miniature.pack(side="left", fill="y")
        tk.Frame(pv, bg=BORDO, width=1).pack(side="left", fill="y")
        self.miniature.bind("<MouseWheel>", lambda e: self.miniature.yview_scroll(int(-e.delta / 120), "units"))
        self._img_mini: list = []
        area = tk.Frame(pv, bg="white")
        area.pack(side="left", fill="both", expand=True)
        area.rowconfigure(0, weight=1)
        area.columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(area, bg="#E4E7E1", highlightthickness=0)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        vs = ttk.Scrollbar(area, orient="vertical", command=self.canvas.yview)
        vs.grid(row=0, column=1, sticky="ns")
        hs = ttk.Scrollbar(area, orient="horizontal", command=self.canvas.xview)
        hs.grid(row=1, column=0, sticky="ew")
        self.canvas.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        self.canvas.bind("<Configure>", lambda e: self._ridisegna_presto())
        self.canvas.bind("<MouseWheel>", self._rotellina)                       # Windows
        self.canvas.bind("<Button-4>", lambda e: self.canvas.yview_scroll(-3, "units"))
        self.canvas.bind("<Button-5>", lambda e: self.canvas.yview_scroll(3, "units"))
        self.canvas.bind("<ButtonPress-1>", lambda e: (self.canvas.focus_set(), self.canvas.scan_mark(e.x, e.y)))
        self.canvas.bind("<B1-Motion>", lambda e: self.canvas.scan_dragto(e.x, e.y, gain=1))
        self.canvas.bind("<Prior>", lambda e: self.cambia_pagina(-1))   # Pag ↑
        self.canvas.bind("<Next>", lambda e: self.cambia_pagina(1))     # Pag ↓
        self._colora_zoom()

        self.corpo.add(sx, weight=2)
        self.corpo.add(dx, weight=3)

    def _colora_segmenti(self):
        for chiave, bt in self.seg_stato.items():
            attivo = chiave == self.filtro_stato
            bt.configure(bg=ACCENTO_CHIARO if attivo else "white", fg=ACCENTO_SCURO if attivo else "#3B4640",
                         activebackground=ACCENTO_CHIARO if attivo else TESTA_TAB,
                         font=(FONT, 10, "bold" if attivo else "normal"))

    def _colora_zoom(self):
        for modo, bt in self.seg_zoom.items():
            attivo = modo == self.zoom_modo
            bt.configure(bg=ACCENTO_CHIARO if attivo else "white", fg=ACCENTO_SCURO if attivo else "#3B4640",
                         activebackground=ACCENTO_CHIARO if attivo else TESTA_TAB,
                         font=(FONT, 10, "bold" if attivo else "normal"))

    def imposta_stato_filtro(self, chiave: str):
        self.filtro_stato = chiave
        self._colora_segmenti()
        self.ricarica()

    # ------------------------------------------------------------ avvio
    def _avvio(self):
        try:  # all'apertura l'anteprima (a destra) occupa circa il 58% della larghezza
            self.corpo.sashpos(0, int(self.corpo.winfo_width() * 0.45))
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
        self.aggiorna_percorsi()

    def aggiorna_mesi(self):
        if not self.archivio:
            return
        corrente = self.cb_mese.get()
        self._mesi = {"Tutti i mesi": ""}
        for m in self.archivio.mesi():
            anno, mese = m.split("-")
            self._mesi[f"{MESI_IT[int(mese) - 1].capitalize()} {anno}"] = m
        self.cb_mese["values"] = list(self._mesi)
        if not corrente or corrente not in self._mesi:
            self.cb_mese.set("Tutti i mesi")  # così un DDT appena arrivato con data di un altro mese si vede sempre

    def aggiorna_elenchi(self):
        if not self.archivio:
            return
        for tabella, cb in (("fornitori", self.cb_forn), ("trasportatori", self.cb_trasp)):
            righe = self.archivio.elenco(tabella)
            self.voci[tabella] = {etichetta(r): r["id"] for r in righe}
            cb.imposta_valori(list(self.voci[tabella]))
        self.flt_forn.imposta_valori(list(self.voci["fornitori"]))
        self.flt_trasp.imposta_valori(list(self.voci["trasportatori"]))

    def azzera_filtri(self):
        self.flt_forn.set("")
        self.flt_trasp.set("")
        self.filtro_stato = "tutti"
        self._colora_segmenti()
        self.cb_mese.set("Tutti i mesi")
        self.var_cerca.set("")
        self.ricarica()

    def _ids_filtro(self, tabella: str, campo: CampoCerca):
        """None = nessun filtro; altrimenti gli id delle voci che corrispondono a quanto scritto
        (scegliendo una voce dalla tendina si filtra esattamente quella)."""
        t = campo.get().strip()
        if not t:
            return None
        voci = self.voci.get(tabella, {})
        if t in voci:
            return [voci[t]]
        return [i for etich, i in voci.items() if corrisponde(t, etich)]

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
        mese = self._mesi.get(self.cb_mese.get(), "")
        self.righe = self.archivio.ddt(mese=mese, solo_da_associare=self.filtro_stato == "da",
                                       cerca=self.var_cerca.get().strip(),
                                       fornitori_ids=self._ids_filtro("fornitori", self.flt_forn),
                                       trasportatori_ids=self._ids_filtro("trasportatori", self.flt_trasp))
        if self.filtro_stato == "assoc":
            self.righe = [r for r in self.righe if r["stato"] == "Completo"]
        self.tree.delete(*self.tree.get_children())
        # un gruppo per giorno, con il riepilogo della giornata
        giorni: dict[str, list[dict]] = {}
        for r in self.righe:
            giorni.setdefault(r["data_doc"], []).append(r)
        for giorno, righe in giorni.items():
            d = dt.date.fromisoformat(giorno)
            n_da = sum(1 for r in righe if r["stato"] != "Completo")
            g = self.tree.insert("", "end", iid=f"g{giorno}", open=True, tags=("gruppo",),
                                 text=f"{GIORNI_BREVI[d.weekday()]} {d.day} {MESI_IT[d.month - 1][:3]}",
                                 values=(f"{len(righe)} DDT", "", "", "",
                                         f"{n_da} da completare" if n_da else "tutti completi"))
            for r in righe:
                forn = f"{r['codice_fornitore']} – {r['fornitore']}" if r["codice_fornitore"] else (r["fornitore"] or "—")
                self.tree.insert(g, "end", iid=str(r["id"]), image=self.img_stato[r["stato"]],
                                 text=" " + d.strftime("%d/%m/%Y"),
                                 values=(r["progressivo"], r["numero_ddt"], forn, migliaia(r["netto_kg"]), r["stato"]))
        n_da = self.archivio.conta_da_associare()
        self.lbl_conteggio.config(text=f"{len(self.righe)} DDT in elenco · ordinati per data e ID")
        self.lbl_da_associare.config(text=str(n_da))
        self.lbl_txt_da.config(text="da completare")
        etich_mese = self.cb_mese.get()
        n_mese = len(self.archivio.ddt(mese=mese)) if mese else len(self.archivio.ddt())
        self.lbl_num_mese.config(text=str(n_mese))
        self.lbl_txt_mese.config(text=f"DDT a {etich_mese.split()[0].lower()}" if mese else "DDT in archivio")
        if mantieni_id and self.tree.exists(str(mantieni_id)):
            self.tree.selection_set(str(mantieni_id))
            self.tree.see(str(mantieni_id))

    # --------------------------------------------------------- selezione
    def seleziona(self):
        s = self.tree.selection()
        if not s:
            return
        nuovo = next((r for r in self.righe if str(r["id"]) == s[0]), None)
        if not nuovo:  # riga di un giorno: apre il primo DDT del giorno
            figli = self.tree.get_children(s[0])
            if figli:
                self.tree.selection_set(figli[0])
            return
        cambiato = not self.sel or self.sel["id"] != nuovo["id"]
        if not cambiato and self.modificato():
            # stesso DDT ricaricato (es. un controllo di Drive): non toccare quello che si sta scrivendo
            self.sel = nuovo
            return
        if cambiato and self.sel and self.modificato():
            risposta = messagebox.askyesnocancel(
                "Modifiche non salvate",
                f"Hai modificato il DDT ID {self.sel['progressivo']} senza salvare.\n\n"
                "Sì = salva e passa all'altro DDT\nNo = lascia perdere le modifiche\nAnnulla = resta qui")
            if risposta is None or (risposta and not self._salva_dati()):
                self.tree.selection_set(str(self.sel["id"]))   # torna al DDT che si stava compilando
                self.tree.see(str(self.sel["id"]))
                return
            if risposta:
                self.aggiorna_mesi()
                self.ricarica(mantieni_id=nuovo["id"])  # riseleziona il nuovo DDT con i dati aggiornati
                return
        self.sel = r = nuovo
        self.lbl_nome.config(text=f"ID {r['progressivo']}")
        self.lbl_info.config(text=f"{r['nome_file']} · scansionato il "
                                  f"{dt.date.fromisoformat(r['data']).strftime('%d/%m/%Y')} alle {r['ora']}")
        if r["inviato"]:
            self.badge_invio.config(text="Inviato", bg=ACCENTO_CHIARO, fg=ACCENTO_SCURO)
        else:
            self.badge_invio.config(text="In attesa di invio", bg="#EEF0EC", fg=GRIGIO)
        if r["stato"] == "Completo":
            self.badge_stato.config(text="Completo", bg=ACCENTO_CHIARO, fg=ACCENTO_SCURO)
        elif r["stato"] == "Incompleto":
            self.badge_stato.config(text="Incompleto · manca " + ", ".join(r["mancanti"]), bg=GIALLO_CHIARO,
                                    fg=GIALLO_TESTO)
        else:
            self.badge_stato.config(text="Da associare", bg=AMBRA_CHIARO, fg=AMBRA_TESTO)
        self.var_id.set(r["progressivo"] or "")
        self.var_data.set(dt.date.fromisoformat(r["data_ticket"]).strftime("%d/%m/%Y") if r["data_ticket"] else "")
        self.var_netto.set("" if r["netto_kg"] is None else str(r["netto_kg"]))
        self.var_numddt.set(r["numero_ddt"] or "")
        self.var_note.set(r["note"] or "")
        self.cb_forn.set(self._etichetta_di("fornitori", r["fornitore_id"]))
        self.cb_trasp.set(self._etichetta_di("trasportatori", r["trasportatore_id"]))
        self._caricato = self._valori_form()
        self.lbl_errore.config(text="")
        if cambiato:
            self.pagina = 0
            self.disegna_anteprima(in_cima=True)
            self.disegna_miniature()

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
            self.lbl_pagina.config(text=f"· pag. {self.pagina + 1} di {doc.page_count}")
            self._evidenzia_miniatura()
            self.lbl_zoom.config(text=f"{round(self.zoom * 100)}%")
        except Exception as e:
            self.canvas.create_text(cw // 2, ch // 2, text=f"Anteprima non disponibile\n{e}", fill=ROSSO, width=cw - 40)
            self.lbl_pagina.config(text="")

    def imposta_zoom(self, modo: str):
        self.zoom_modo = modo
        self._colora_zoom()
        self.disegna_anteprima()

    def zoom_di(self, fattore: float):
        self.zoom_modo = "libero"
        self._colora_zoom()
        self.zoom *= fattore
        self.disegna_anteprima()

    def disegna_miniature(self):
        """Colonna di miniature a sinistra dell'anteprima: un clic porta a quella pagina."""
        c = self.miniature
        c.delete("all")
        self._img_mini = []
        if not self.sel or not self.archivio:
            return
        try:
            import pymupdf
            doc = self._apri_doc()
        except Exception:
            return
        n = doc.page_count
        y = 14
        for i in range(n):
            pg = doc[i]
            z = 72 / pg.rect.width
            pix = pg.get_pixmap(matrix=pymupdf.Matrix(z, z))
            img = tk.PhotoImage(data=base64.b64encode(pix.tobytes("png")))
            self._img_mini.append(img)
            x0 = (108 - pix.width) // 2
            c.create_rectangle(x0 - 3, y - 3, x0 + pix.width + 2, y + pix.height + 2, outline=BORDO_CAMPO,
                               width=1, tags=(f"p{i}", f"bordo{i}"))
            c.create_image(x0, y, image=img, anchor="nw", tags=(f"p{i}",))
            nome = ("DDT" if i == 0 else "Ticket") if n == 2 else ("Documento" if n == 1 else f"Pagina {i + 1}")
            c.create_text(54, y + pix.height + 14, text=f"{i + 1} · {nome}", fill=GRIGIO, font=(FONT, 9),
                          tags=(f"p{i}", f"testo{i}"))
            c.tag_bind(f"p{i}", "<Button-1>", lambda e, i=i: self.vai_pagina(i))
            y += pix.height + 36
        c.configure(scrollregion=(0, 0, 108, y))
        c.yview_moveto(0)
        self._evidenzia_miniatura()

    def _evidenzia_miniatura(self):
        for i in range(len(self._img_mini)):
            attiva = i == self.pagina
            self.miniature.itemconfigure(f"bordo{i}", outline=ACCENTO if attiva else BORDO_CAMPO, width=2 if attiva else 1)
            self.miniature.itemconfigure(f"testo{i}", fill=ACCENTO_SCURO if attiva else GRIGIO,
                                         font=(FONT, 9, "bold" if attiva else "normal"))

    def vai_pagina(self, i: int):
        self.pagina = i
        self.disegna_anteprima(in_cima=True)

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
        trovate = [e for e in self.voci[tabella] if corrisponde(testo, e)]
        if len(trovate) == 1:
            return self.voci[tabella][trovate[0]]
        if len(trovate) > 1:
            self._errore(f"«{testo}» corrisponde a {len(trovate)} {etichetta_tabella}: sceglilo dalla tendina")
            return False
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

    def _valori_form(self) -> tuple:
        return tuple(v.strip() for v in (self.var_id.get(), self.var_data.get(), self.var_netto.get(),
                                          self.var_numddt.get(), self.var_note.get(), self.cb_forn.get(),
                                          self.cb_trasp.get()))

    def modificato(self) -> bool:
        """True se nella scheda c'è qualcosa di scritto e non ancora salvato."""
        return bool(self.sel) and self._valori_form() != getattr(self, "_caricato", None)

    def _salva_dati(self) -> bool:
        """Controlla e scrive la scheda nel database. False se manca qualcosa (l'errore è già mostrato)."""
        if not self.sel or not self.archivio:
            return False
        id_ticket = self.var_id.get().strip().upper()
        if not id_ticket:
            self._errore("Manca l'ID del ticket")
            self.e_id.focus_set()
            return False
        data_testo = self.var_data.get().strip()
        data_ticket = core.data_iso(data_testo)
        if data_testo and not data_ticket:
            self._errore("Data non valida: usa gg/mm/aaaa")
            return False
        netto_testo = self.var_netto.get().strip()
        netto = core.peso_kg(netto_testo)
        if netto_testo and netto is None:
            self._errore("Peso netto non valido")
            return False
        f = self._id_voce("fornitori", self.cb_forn.get(), "fornitori")
        if f is False:
            return False
        t = self._id_voce("trasportatori", self.cb_trasp.get(), "trasportatori")
        if t is False:
            return False
        self.archivio.aggiorna_ddt(self.sel["id"], progressivo=id_ticket, data_ticket=data_ticket, netto_kg=netto,
                                   numero_ddt=self.var_numddt.get().strip(), fornitore_id=f, trasportatore_id=t,
                                   note=self.var_note.get().strip())
        self._caricato = self._valori_form()
        self.lbl_errore.config(text="")
        return True

    def salva(self, prossimo: bool = False):
        if not self._salva_dati():
            return
        id_corrente = self.sel["id"]
        salvato = next((r for r in self.archivio.ddt() if r["id"] == id_corrente), None)
        if salvato and salvato["mancanti"]:
            self.stato(f"DDT ID {salvato['progressivo']} salvato, ma è incompleto: manca "
                       f"{', '.join(salvato['mancanti'])}", AMBRA_TESTO)
        elif salvato:
            self.stato(f"DDT ID {salvato['progressivo']} salvato: completo.", VERDE)
        self.aggiorna_mesi()
        self.ricarica(mantieni_id=id_corrente)
        if prossimo:
            ids = [r["id"] for r in self.righe]
            pos = ids.index(id_corrente) if id_corrente in ids else -1
            dopo = [r for r in self.righe[pos + 1:] + self.righe[:pos + 1] if r["stato"] != "Completo"]
            if dopo:
                self.tree.selection_set(str(dopo[0]["id"]))
                self.tree.see(str(dopo[0]["id"]))
            else:
                self.stato("Tutti i DDT in elenco sono completi.", VERDE)

    def chiudi_programma(self):
        if self.modificato():
            risposta = messagebox.askyesnocancel(
                "Modifiche non salvate", f"Hai modificato il DDT ID {self.sel['progressivo']} senza salvare.\n\n"
                                         "Vuoi salvarlo prima di chiudere?")
            if risposta is None or (risposta and not self._salva_dati()):
                return
        try:
            if self.archivio:
                self.archivio.chiudi()
        except Exception:
            pass
        self.destroy()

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
        """Barra in basso: il pallino dice com'è andata (verde ok, ambra in corso, rosso errore)."""
        pallino = {ROSSO: ROSSO, BLU: AMBRA, AMBRA_TESTO: AMBRA}.get(colore, VERDE_OK)
        self.lbl_pallino.config(fg=pallino)
        self.lbl_stato.config(text=testo, fg=colore if colore in (ROSSO, AMBRA_TESTO) else GRIGIO)

    def _errore(self, testo: str):
        self.lbl_errore.config(text=testo)

    def aggiorna_percorsi(self):
        testo = f"Archivio: {self.imp.cartella_archivio}" if self.imp.cartella_archivio else ""
        if self.imp.cartella_backup:
            testo += f"   ·   Backup: {self.imp.cartella_backup}"
        self.lbl_percorsi.config(text=testo)
        sigle = sorted({r["sigla"] for r in self.archivio.ddt() if r.get("sigla")}) if self.archivio else []
        self.lbl_sotto.config(text="Scanner DDT" + (f" · sigla {', '.join(sigle)}" if sigle else ""))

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
            rc = tk.Frame(f, bg="white")
            rc.pack(fill="x", pady=(4, 0))
            tk.Label(rc, text="Cerca", bg="white", fg=GRIGIO).pack(side="left")
            var_cerca = tk.StringVar()
            ttk.Entry(rc, textvariable=var_cerca).pack(side="left", fill="x", expand=True, padx=(6, 0))
            lb = tk.Listbox(f, width=48, height=18, font=(FONT, 10), activestyle="none", selectbackground=BLU)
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

            def carica(lb=lb, tabella=tabella, ids=ids, var_cerca=var_cerca):
                lb.delete(0, "end")
                ids.clear()
                t = var_cerca.get().strip()
                for r in self.archivio.elenco(tabella):
                    if t and not corrisponde(t, etichetta(r)):
                        continue
                    lb.insert("end", etichetta(r))
                    ids.append(r["id"])

            var_cerca.trace_add("write", lambda *a, carica=carica: carica())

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
        scelto = self._mesi.get(self.cb_mese.get(), "")
        cb.set(scelto if scelto in mesi else mesi[0])
        cb.pack(anchor="w", pady=8)
        tk.Label(win, text="Il file DDT_AAAA-MM.xlsx va nella cartella «Export» dell'archivio.\n"
                           "Nel gestionale resta da compilare solo la colonna «Vasca / Trincea».",
                 bg="white", fg=GRIGIO, justify="left").pack(anchor="w")

        def vai():
            mese = cb.get()
            da = len(self.archivio.ddt(mese=mese, solo_da_associare=True))
            if da and not messagebox.askyesno("Esporta", f"Nel mese {mese} ci sono {da} DDT non completi "
                                              "(da associare o con campi mancanti).\n"
                                              "Nell'Excel la colonna «Stato» dice cosa manca.\n\n"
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
    installato = aggiorna.copia_fuori_posto()
    if installato:  # aperta una copia vecchia (es. dai Download): parte quella installata, sempre aggiornata
        aggiorna.avvia(installato)
        return
    App().mainloop()


if __name__ == "__main__":
    main()
