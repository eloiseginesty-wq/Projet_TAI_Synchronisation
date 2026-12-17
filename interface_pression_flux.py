import os
import subprocess
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from datetime import datetime
import gerener_fichier_xml1 as logique
from gerener_fichier_xml1 import PREGONFLEMENT, PLATEAU_PRE, CYCLE_BLOCKS, REDESCENTE
import xml.etree.ElementTree as ET    #fichier XML
import acquisition_arduino
from matplotlib.figure import Figure  #pour l'aperçu du trajet du verin
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
import threading
from akd_com import AKD, AKDError

#Fonctions partie haute de l'interface
class TaskForm(tk.Frame):
    def __init__(self, parent):
        super().__init__(parent, bg=BG)
        self.vars = {}

        cols = tk.Frame(self, bg=BG)
        cols.pack(side="top", anchor="n")

        # Colonne 1 : prégonflement + plateau
        c1 = tk.Frame(cols, bg=BG); c1.grid(row=0, column=0, padx=8, sticky="n")
        self._column_title(c1, "1 · Prégonflement")
        self._build(c1, PREGONFLEMENT).pack()
        self._build(c1, PLATEAU_PRE).pack(pady=(8, 0))

        # Colonne 2 : cycle
        c2 = tk.Frame(cols, bg=BG); c2.grid(row=0, column=1, padx=8, sticky="n")
        head = tk.Frame(c2, bg=BG); head.pack(anchor="w")
        tk.Label(head, text="2 · Cycle", bg=BG, fg="#aaaaff",
                 font=("Arial", 12, "bold")).pack(side="left")
        tk.Label(head, text="   Nombre :", bg=BG, fg="white",
                 font=("Arial", 11)).pack(side="left")
        self.nb_cycles = tk.StringVar(value="5")
        tk.Entry(head, textvariable=self.nb_cycles, width=5, justify="center",
                 font=("Arial", 11)).pack(side="left", padx=4)

        grid = tk.Frame(c2, bg=BG); grid.pack(pady=(4, 0))
        for i, b in enumerate(CYCLE_BLOCKS):
            self._build(grid, b).grid(row=i // 2, column=i % 2, padx=4, pady=4)

        # Colonne 3 : redescente
        c3 = tk.Frame(cols, bg=BG); c3.grid(row=0, column=2, padx=8, sticky="n")
        self._column_title(c3, "3 · Redescente")
        self._build(c3, REDESCENTE).pack()

        # Boutons (une seule barre)
        btns = tk.Frame(self, bg=BG); btns.pack(side="bottom", fill="x", pady=(8, 0))
        tk.Button(btns, text="Envoyer à l'AKD", command=self.send_to_akd, bg="#D85A30",
                  fg="white", font=("Arial", 12, "bold")).pack(side="right", padx=5)
        tk.Button(btns, text="Générer le XML", command=self.generate, bg="#1D9E75",
                  fg="white", font=("Arial", 12, "bold")).pack(side="right", padx=5)
        tk.Button(btns, text="Aperçu de la courbe", command=self.preview, bg="#534AB7",
                  fg="white", font=("Arial", 12, "bold")).pack(side="right", padx=5)
        tk.Button(btns, text="Importer XML", command=self.import_xml, bg="#7A3E9D",
                  fg="white", font=("Arial", 12, "bold")).pack(side="right", padx=5)

    #construction de l'interface
    def _column_title(self, parent, text):
        tk.Label(parent, text=text, bg=BG, fg="#aaaaff",
                 font=("Arial", 12, "bold")).pack(anchor="w", pady=(0, 4))

    def _build(self, parent, spec):
        """Plateau (3 éléments) -> champ durée ; mouvement (5 éléments) -> pos/vit/acc."""
        if len(spec) == 3:
            return self._plateau_block(parent, spec)
        return self._block(parent, spec)

    def _block(self, parent, spec):
        key, title, pos, vel, acc = spec
        f = tk.LabelFrame(parent, text=title, bg=BG_BLOCK, fg="white",
                          font=("Arial", 11, "bold"), padx=6, pady=4)
        self.vars[key] = {}
        for c, (field, label, default) in enumerate([("pos", "Pos. (mm)", pos),
                                                     ("vel", "Vit. (mm/s)", vel),
                                                     ("acc", "Acc. (mm/s²)", acc)]):
            tk.Label(f, text=label, bg=BG_BLOCK, fg="#cccccc",
                     font=("Arial", 9)).grid(row=0, column=c)
            var = tk.StringVar(value=default)
            tk.Entry(f, textvariable=var, width=9, justify="center",
                     font=("Arial", 11)).grid(row=1, column=c, padx=3, pady=(0, 2))
            self.vars[key][field] = var
        return f

    def _plateau_block(self, parent, spec):
        key, title, duree = spec
        f = tk.LabelFrame(parent, text=title, bg=BG_BLOCK, fg="white",
                          font=("Arial", 11, "bold"), padx=6, pady=4)
        tk.Label(f, text="Durée (s)", bg=BG_BLOCK, fg="#cccccc",
                 font=("Arial", 9)).grid(row=0, column=0)
        var = tk.StringVar(value=duree)
        tk.Entry(f, textvariable=var, width=9, justify="center",
                 font=("Arial", 11)).grid(row=1, column=0, padx=3, pady=(0, 2))
        self.vars[key] = {"duree": var}
        return f

    #lien interface avec programme gerenerer_fichier_xml1.py
    def _sequence(self):
        """Lit les champs (en texte brut) et demande la séquence à la logique.
        Affiche l'erreur et retourne None si les valeurs sont invalides."""
        valeurs = {key: {f: var.get() for f, var in champs.items()}
                   for key, champs in self.vars.items()}
        try:
            return logique.construire_sequence(valeurs, self.nb_cycles.get())
        except ValueError as e:
            messagebox.showerror("Erreur", str(e))
            return None

    #actions des boutons
    def import_xml(self):
        """Charge une séquence XML dans tous les champs de l'interface."""
        path = filedialog.askopenfilename(
            defaultextension=".xml", filetypes=[("Fichier XML", "*.xml")],
            title="Importer une séquence XML")
        if not path:
            return
        try:
            valeurs, nb_cycles = logique.importer_xml(path)
        except ValueError as exc:
            messagebox.showerror("Import XML", str(exc))
            return

        for key, champs in valeurs.items():
            for field, value in champs.items():
                self.vars[key][field].set(value)
        self.nb_cycles.set(str(nb_cycles))
        messagebox.showinfo(
            "Import XML",
            f"Séquence importée : {nb_cycles} cycle(s)\n{path}")

    def preview(self):
        seq = self._sequence()
        if seq is None:
            return
        fig = logique.creer_figure(seq)

        win = tk.Toplevel(self)
        win.title("Aperçu de la séquence")
        canvas = FigureCanvasTkAgg(fig, master=win)
        canvas.draw()
        NavigationToolbar2Tk(canvas, win)      # zoom, déplacement, export image
        canvas.get_tk_widget().pack(fill="both", expand=True)

    def generate(self):
        seq = self._sequence()
        if seq is None:
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".xml", filetypes=[("Fichier XML", "*.xml")],
            title="Enregistrer les tasks")
        if not path:
            return
        n = logique.generer_xml(seq, path)
        messagebox.showinfo("OK", f"{n} tasks enregistrées :\n{path}")

    def send_to_akd(self):
        """Écrit la séquence (pauses comprises) directement dans le variateur."""
        seq = self._sequence()
        if seq is None:
            return
        if not messagebox.askyesno(
                "Envoyer à l'AKD",
                f"Écrire {len(seq)} tasks dans le variateur ({AKD_IP}) ?\n\n"
                "L'axe doit être à l'arrêt. Les tasks de même numéro seront remplacées."):
            return

        def travail():
            try:
                with AKD(AKD_IP) as drv:
                    drv.envoyer_sequence(seq)
                msg = f"{len(seq)} tasks envoyées à l'AKD ({AKD_IP})"
            except (AKDError, OSError, ValueError) as e:
                msg = f"Erreur AKD : {e}"
            self.after(0, lambda: log(msg))
        threading.Thread(target=travail, daemon=True).start()

#envoie de messages dans le terminal
def log(message):
    console_log.insert(tk.END, message + "\n")
    console_log.see(tk.END)
    with open(CURRENT_LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {message}\n")

#lancer le programme pour acquisition de données
def open_program(path):
    try:
        p = subprocess.Popen([path])
        child_processes.append(p)
        log(f"Lancement de {os.path.basename(path)}")
    except Exception as e:
        log(f"Impossible d'ouvrir {path} : {e}")

#ouvrir le logiciel kollmorgen depuis l'interface
def open_kollmorgen():
    try:
        process = subprocess.Popen(
            [KOLLMORGEN_PATH], cwd=os.path.dirname(KOLLMORGEN_PATH))
        child_processes.append(process)
        log("Lancement de Kollmorgen demandé.")
    except Exception as e:
        log(f"Impossible d'ouvrir Kollmorgen : {e}")
        messagebox.showerror("Erreur", str(e))

def toggle_trigger():
    if gestionnaire.legacy_acquiring:
        gestionnaire.stop_legacy("arrêt manuel")
    else:
        gestionnaire.start_legacy()


def process_data():
    while True:
        item = gestionnaire.poll_event()
        if item is None:
            break
        kind = item[0]

        if kind == "status":
            log(item[1])
        elif kind == "error":
            log(f"Erreur de lecture série : {item[1]}")
        elif kind == "warning":
            messagebox.showwarning("Acquisition en cours", item[1])
        elif kind == "legacy_state":
            if item[1]:
                btn_trigger.config(text="TRIGGER ON\n(cliquer pour arrêter)", bg="#047913")
            else:
                btn_trigger.config(text="TRIGGER OFF\n(cliquer pour démarrer)", bg="#F90303")
        elif kind == "legacy":
            _, pression, flux, mouv = item
            console_data.insert(
                tk.END, f"P = {pression:9.2f}   |   F = {flux:9.2f}   |   piston : "
                        f"{'EN MOUVEMENT' if mouv else 'arrêté'}\n")
            console_data.see(tk.END)
        elif kind == "acq3_status":
            log(item[1])
            if item[1] == "FIN":
                gestionnaire.finish_acq3()
        elif kind == "acq3_state":
            if item[1]:
                btn_3.config(text=BTN3_ON_TEXT, bg=BTN3_ON_BG)
            else:
                btn_3.config(text=BTN3_OFF_TEXT, bg=BTN3_OFF_BG)
        elif kind == "acq3_sample":
            _, t_s, volts = item
            console_data.insert(
                tk.END,
                f"t = {t_s:8.3f} s   |   flow = {volts['flow']:7.3f} V   |   "
                f"P1 = {volts['pression1']:6.3f} V   |   "
                f"P2 = {volts['pression2']:6.3f} V\n")
            console_data.see(tk.END)

        if int(console_data.index("end-1c").split(".")[0]) > MAX_CONSOLE_LINES:
            console_data.delete("1.0", "500.0")
    root.after(20, process_data)


def on_close():
    if gestionnaire.legacy_acquiring:
        if not messagebox.askyesno("Confirmation",
                                   "Une procédure est en cours. Quitter et enregistrer le CSV ?"):
            return
    if gestionnaire.acq3:
        if not messagebox.askyesno("Confirmation",
                                   "Une acquisition 3 voies est en cours. Quitter et enregistrer le CSV ?"):
            return
    gestionnaire.fermer()
    for p in child_processes:
        if p.poll() is None:
            try:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                else:
                    p.terminate()
            except Exception as e:
                print(f"Erreur à la fermeture du process {p.pid}: {e}")
    root.destroy()


def read_freq():
    """Lit la fréquence saisie. Retourne un entier entre FREQ_MIN et FREQ_MAX, ou None si invalide."""
    try:
        f = float(freq_var.get().replace(",", "."))
    except ValueError:
        messagebox.showerror("Erreur", "La fréquence doit être un nombre.")
        return None
    f = int(round(f))
    if not FREQ_MIN <= f <= FREQ_MAX:
        messagebox.showerror("Erreur",
                             f"La fréquence doit être comprise entre {FREQ_MIN} et {FREQ_MAX} Hz.")
        return None
    return f


def start_acq3():
    if gestionnaire.acq3:
        return
    f = read_freq()
    if f is None:
        return
    gestionnaire.start_acq3(f)


def stop_acq3(reason):
    gestionnaire.stop_acq3(reason)


def action_3():
    if gestionnaire.acq3:
        stop_acq3("arret manuel")
    else:
        start_acq3()


sample_freq = 10

def apply_freq():
    """MODIFIÉ : utilise read_freq() pour vérifier la plage 1-500 Hz."""
    global sample_freq
    f = read_freq()
    if f is None:
        return
    sample_freq = f
    freq_var.set(str(f))
    print(f"Fréquence d'échantillonnage : {sample_freq} Hz")


BG = "#2b2b3b"
BG_BLOCK = "#363650"

AKD_IP = "192.168.0.1"   #IP du variateur
KOLLMORGEN_PATH = r"C:\Program Files (x86)\Kollmorgen\Kollmorgen WorkBench 2.12.0.8547\WorkBench.exe"
MAX_CONSOLE_LINES = 2000

#Acquisition 3 voies
FREQ_MIN = 1              
FREQ_MAX = 500           # limites du sketch Arduino
BTN3_OFF_TEXT = "ACQUISITION\n3 VOIES\n(cliquer pour démarrer)"
BTN3_OFF_BG = "#1D9E75"
BTN3_ON_TEXT = "ACQUISITION EN COURS\n(cliquer pour arrêter)"
BTN3_ON_BG = "#E67E22"

PARENT_DIR = os.path.dirname(os.path.abspath(__file__))

LOG_DIR = os.path.join(PARENT_DIR, "log_history")
CSV_DIR = os.path.join(PARENT_DIR, "csv_history")

#Création automatique des dossiers
os.makedirs(LOG_DIR, exist_ok=True)
os.makedirs(CSV_DIR, exist_ok=True)

CURRENT_LOG_FILE = os.path.join(
    LOG_DIR,
    f"log_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.log"
)

child_processes = []
gestionnaire = acquisition_arduino.GestionnaireAcquisition(CSV_DIR)

#partie esthétique de l'interface
root = tk.Tk()
root.title("Contrôle piston et caméras - Kollmorgen / Streampix / Arduino")
root.geometry("1350x950")
root.option_add("*Font", ("Arial", 12))
root.protocol("WM_DELETE_WINDOW", on_close)

frame_header = tk.Frame(root, bg="#534AB7", height=56)
frame_header.pack(fill="x")
frame_header.pack_propagate(False)
tk.Label(frame_header, text="Procédure acquisition pression / flux",
         bg="#534AB7", fg="white", font=("Arial", 16, "bold")).pack(side="left", padx=12, pady=8)

paned_v = tk.PanedWindow(root, orient="vertical", bg="#333", sashwidth=6)
paned_v.pack(fill="both", expand=True)

#Haut : bouton à gauche, formulaire des tasks à droite
PANEL_W, PANEL_H = 1400, 320

frame_top = tk.Frame(paned_v, bg="#2b2b3b", width=PANEL_W, height=PANEL_H)
frame_top.grid_propagate(False)   # le contenu ne modifie plus la taille du panneau
frame_top.columnconfigure(0, weight=1)
frame_top.rowconfigure(1, weight=1)

#Ligne du haut : bouton à gauche, titre centré
header = tk.Frame(frame_top, bg="#2b2b3b")
header.grid(row=0, column=0, sticky="ew", padx=10, pady=10)
header.columnconfigure(1, weight=1)

tk.Button(header, text="Ouvrir\nKollmorgen", command=open_kollmorgen, width=14,
          bg="#534AB7", fg="white", font=("Arial", 16)
          ).grid(row=0, column=0, sticky="nw")

tk.Label(header, text="Séquence de mouvement", bg="#2b2b3b", fg="white",
         font=("Arial", 16, "bold")).grid(row=0, column=1)

#colonne vide à droite, de même largeur que le bouton, pour que le titre soit vraiment centré
tk.Frame(header, bg="#2b2b3b", width=150).grid(row=0, column=2)

# formulaire centré en dessous
task_form = TaskForm(frame_top)
task_form.grid(row=1, column=0, pady=(0, 10))

#taille fixe dans le PanedWindow
paned_v.add(frame_top, height=PANEL_H, minsize=PANEL_H, stretch="never")

# milieu : interrupteur + grande console capteurs
frame_mid = tk.Frame(paned_v, bg="#0f0f1a")

frame_switch = tk.Frame(frame_mid, bg="#0f0f1a")
frame_switch.pack(side="left", fill="y", padx=15, pady=15)

frame_switch = tk.Frame(frame_mid, bg="#0f0f1a")
frame_switch.pack(side="left", fill="y", padx=15, pady=15)

#fréquence d'échantillonnage
frame_freq = tk.LabelFrame(frame_switch, text="Fréquence d'échantillonnage",
                           bg="#0f0f1a", fg="white", font=("Arial", 12, "bold"),
                           padx=10, pady=8)
frame_freq.pack(side="top", fill="x")

freq_var = tk.StringVar(value="10")
tk.Entry(frame_freq, textvariable=freq_var, width=8, justify="center",
         font=("Arial", 16)).pack(side="left", padx=(0, 6), ipady=4)
tk.Label(frame_freq, text="Hz", bg="#0f0f1a", fg="white",
         font=("Arial", 14)).pack(side="left")
tk.Button(frame_freq, text="Appliquer", command=apply_freq,
          bg="#534AB7", fg="white", font=("Arial", 12, "bold")
          ).pack(side="left", padx=(10, 0))

#TRIGGER
btn_trigger = tk.Button(frame_switch, text="TRIGGER\n(cliquer pour démarrer)",
                        command=toggle_trigger, width=18, height=2,
                        bg="#F90303", fg="white", font=("Arial", 15, "bold"))
btn_trigger.pack(side="top", pady=(10, 0))

#acquisition 3 voies
btn_3 = tk.Button(frame_switch, text=BTN3_OFF_TEXT, command=action_3,
                  width=18, height=3,
                  bg=BTN3_OFF_BG, fg="white", font=("Arial", 15, "bold"))
btn_3.pack(side="top", pady=(10, 0))

frame_data = tk.Frame(frame_mid, bg="#0f0f1a")
frame_data.pack(side="left", fill="both", expand=True, padx=10, pady=15)
tk.Label(frame_data, text="Capteurs de pression et de flux", bg="#0f0f1a", fg="white",
         font=("Arial", 14, "bold")).pack(side="top", anchor="w")
console_data = tk.Text(frame_data, bg="#000000", fg="#00ff66", relief="flat",
                       font=("Courier", 14))
console_data.pack(side="left", fill="both", expand=True)
sb = tk.Scrollbar(frame_data, command=console_data.yview)
sb.pack(side="right", fill="y")
console_data.config(yscrollcommand=sb.set)
paned_v.add(frame_mid, height=520)

#journal (affichage)
frame_bottom = tk.Frame(paned_v, bg="#0f0f1a")
console_log = tk.Text(frame_bottom, bg="#0f0f1a", fg="white", relief="flat", height=6)
console_log.pack(fill="both", expand=True)
paned_v.add(frame_bottom, height=150)

gestionnaire.connecter()
process_data()
root.mainloop()
