import os
import csv
import time
import queue
import threading
import subprocess
import tkinter as tk
from tkinter import messagebox
from datetime import datetime
import tkinter as tk
from tkinter import messagebox, filedialog
import xml.etree.ElementTree as ET

import serial
import serial.tools.list_ports

import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import xml.etree.ElementTree as ET

import numpy as np
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk

BG = "#2b2b3b"
FIELDS = [("Name", "Nom", 10, ""),
          ("Position", "Position (mm)", 12, "0.000"),
          ("Velocity", "Vitesse (mm/s)", 12, "10.000"),
          ("Acceleration", "Accél. (mm/s²)", 12, "666.678"),
          ("Deccleration", "Décél. (mm/s²)", 12, "666.678")]
NUMERIC = ("Position", "Velocity", "Acceleration", "Deccleration")


BG = "#2b2b3b"
BG_BLOCK = "#363650"

# (clé, titre, position, vitesse, accélération) par défaut
PREGONFLEMENT = ("pre", "Prégonflement", "-160.000", "10.000", "666.678")
PLATEAU_PRE = ("plat_pre", "Plateau", "0.000", "4.000", "666.678")
CYCLE_BLOCKS = [("montee",  "Montée",         "50.000",  "10.000", "666.678"),
                ("plat_h",  "Plateau haut",   "0.000",   "4.000",  "666.678"),
                ("descente", "Descente",      "-50.000", "10.000", "666.678"),
                ("plat_b",  "Plateau bas",    "0.000",   "4.000",  "666.678")]
REDESCENTE = ("redesc", "Redescente", "160.000", "10.000", "666.678")

# préfixes de noms de tasks (ASCII pour éviter tout souci d'encodage)
NAME_PREFIX = {"pre": "Pregonflement", "plat_pre": "PlateauPregonflement",
               "montee": "Montee", "plat_h": "PlateauHaut",
               "descente": "Descente", "plat_b": "PlateauBas", "redesc": "Redescente"}

class TaskForm(tk.Frame):
    def __init__(self, parent):
        super().__init__(parent, bg=BG)
        self.vars = {}   # clé -> {"pos": StringVar, "vel": StringVar, "acc": StringVar}

        cols = tk.Frame(self, bg=BG)
        cols.pack(side="top", anchor="n")

        # Colonne 1 : prégonflement + plateau
        c1 = tk.Frame(cols, bg=BG); c1.grid(row=0, column=0, padx=8, sticky="n")
        self._column_title(c1, "1 · Prégonflement")
        self._block(c1, PREGONFLEMENT).pack()
        self._block(c1, PLATEAU_PRE).pack(pady=(8, 0))

        # Colonne 2 : cycle (grille 2x2)
        c2 = tk.Frame(cols, bg=BG); c2.grid(row=0, column=1, padx=8, sticky="n")
        head = tk.Frame(c2, bg=BG); head.pack(anchor="w")
        tk.Label(head, text="2 · Cycle", bg=BG, fg="#aaaaff",font=("Arial", 12, "bold")).pack(side="left")
        tk.Label(head, text="   Nombre :", bg=BG, fg="white",font=("Arial", 11)).pack(side="left")
        self.nb_cycles = tk.StringVar(value="5")
        tk.Entry(head, textvariable=self.nb_cycles, width=5, justify="center",font=("Arial", 11)).pack(side="left", padx=4)

        grid = tk.Frame(c2, bg=BG); grid.pack(pady=(4, 0))
        for i, b in enumerate(CYCLE_BLOCKS):
            self._block(grid, b).grid(row=i // 2, column=i % 2, padx=4, pady=4)

        # Colonne 3 : redescente
        c3 = tk.Frame(cols, bg=BG); c3.grid(row=0, column=2, padx=8, sticky="n")
        self._column_title(c3, "3 · Redescente")
        self._block(c3, REDESCENTE).pack()

        # Bouton
        btns = tk.Frame(self, bg=BG); btns.pack(side="bottom", fill="x", pady=(8, 0))
        tk.Button(btns, text="Générer le XML", command=self.generate, bg="#1D9E75",
                fg="white", font=("Arial", 12, "bold")).pack(side="right", padx=5)
        tk.Button(btns, text="Aperçu de la courbe", command=self.preview, bg="#534AB7",
          fg="white", font=("Arial", 12, "bold")).pack(side="right", padx=5)
        
        btns = tk.Frame(self, bg=BG); btns.pack(side="bottom", fill="x", pady=(8, 0))
        tk.Button(btns, text="Générer le XML", command=self.generate, bg="#1D9E75",
                  fg="white", font=("Arial", 12, "bold")).pack(side="right", padx=5)

    # ---------- construction de l'interface ----------
    def _column_title(self, parent, text):
        tk.Label(parent, text=text, bg=BG, fg="#aaaaff",
                 font=("Arial", 12, "bold")).pack(anchor="w", pady=(0, 4))

    def _block(self, parent, spec):
        key, title, pos, vel, acc = spec
        f = tk.LabelFrame(parent, text=title, bg=BG_BLOCK, fg="white",font=("Arial", 11, "bold"), padx=6, pady=4)
        self.vars[key] = {}
        for c, (field, label, default) in enumerate([("pos", "Pos. (mm)", pos),("vel", "Vit. (mm/s)", vel),("acc", "Acc. (mm/s²)", acc)]):
            tk.Label(f, text=label, bg=BG_BLOCK, fg="#cccccc",font=("Arial", 9)).grid(row=0, column=c)
            var = tk.StringVar(value=default)
            tk.Entry(f, textvariable=var, width=9, justify="center",font=("Arial", 11)).grid(row=1, column=c, padx=3, pady=(0, 2))
            self.vars[key][field] = var
        return f

    # ---------- lecture / validation ----------
    def _read(self, key, title):
        v = self.vars[key]
        try:
            pos = float(v["pos"].get().replace(",", "."))
            vel = float(v["vel"].get().replace(",", "."))
            acc = float(v["acc"].get().replace(",", "."))
        except ValueError:
            raise ValueError(f"« {title} » : valeur numérique invalide.")
        if vel <= 0 or acc <= 0:
            raise ValueError(f"« {title} » : vitesse et accélération doivent être > 0.")
        return pos, vel, acc

    def _build_sequence(self):
        """Retourne la liste de tuples (nom, pos, vel, acc)."""
        try:
            n = int(self.nb_cycles.get())
        except ValueError:
            raise ValueError("Le nombre de cycles doit être un entier.")
        if n < 1:
            raise ValueError("Le nombre de cycles doit être ≥ 1.")

        seq = []
        pos, vel, acc = self._read("pre", "Prégonflement")
        seq.append((NAME_PREFIX["pre"], pos, vel, acc))

        pos, vel, acc = self._read("plat_pre", "Plateau (prégonflement)")
        seq.append((NAME_PREFIX["plat_pre"], pos, vel, acc))

# ... la suite (cycles, redescente) ne change pas

        cycle = [(k, t, self._read(k, t)) for k, t, *_ in CYCLE_BLOCKS]
        for i in range(1, n + 1):
            for k, t, (pos, vel, acc) in cycle:
                seq.append((f"{NAME_PREFIX[k]}_{i}", pos, vel, acc))

        pos, vel, acc = self._read("redesc", "Redescente")
        seq.append((NAME_PREFIX["redesc"], pos, vel, acc))
        return seq

        # ---------- aperçu ----------
    @staticmethod
    def _segment(x0, d, v, a, t0, n=60):
        """Profil trapézoïdal (ou triangulaire) d'un déplacement d.
        Retourne (t, x, durée). Décélération = accélération."""
        dist = abs(d)
        if dist == 0:
            return np.array([t0]), np.array([x0]), 0.0
        s = 1 if d > 0 else -1
        if dist >= v * v / a:            # trapèze : vitesse v atteinte
            vpk = v
            ta = v / a
            tc = (dist - v * v / a) / v
        else:                            # triangle : vitesse v non atteinte
            vpk = (a * dist) ** 0.5
            ta = vpk / a
            tc = 0.0
        T = 2 * ta + tc
        tau = np.linspace(0, T, n)
        x = np.where(
            tau < ta, 0.5 * a * tau**2,
            np.where(tau < ta + tc,
                     0.5 * a * ta**2 + vpk * (tau - ta),
                     dist - 0.5 * a * (T - tau) ** 2))
        return t0 + tau, x0 + s * x, T

    def preview(self):
        try:
            seq = self._build_sequence()
        except ValueError as e:
            messagebox.showerror("Erreur", str(e))
            return

        colors = {"Pregonflement": "#e377c2", "PlateauPregonflement": "#7f7f7f",
                  "Montee": "#2ca02c", "PlateauHaut": "#ff7f0e",
                  "Descente": "#1f77b4", "PlateauBas": "#d62728",
                  "Redescente": "#9467bd"}

        fig = Figure(figsize=(11, 5), dpi=100)
        ax = fig.add_subplot(111)

        t, x = 0.0, 0.0
        seen = set()
        for name, pos, vel, acc in seq:
            tt, xx, T = self._segment(x, pos, vel, acc, t)
            base = name.split("_")[0]
            is_plateau = base.startswith("Plateau")

            ax.plot(tt, xx, color="black" if is_plateau else colors.get(base, "black"),
                    lw=3 if is_plateau else 2,
                    label=base if base not in seen else None)
            if is_plateau:
                print(f"{name} : {T:.2f} s")          # contrôle de la durée
                if T > 0:
                    ax.axvspan(t, t + T, color="#7f7f7f", alpha=0.3,
                               label="Plateaux" if "Plateaux" not in seen else None)
                    seen.add("Plateaux")
            seen.add(base)
            t += T
            x = xx[-1]

        ax.set_xlabel("Temps (s)")
        ax.set_ylabel("Position (mm)")
        ax.set_title(f"Séquence : {len(seq)} tasks, durée estimée {t:.1f} s")
        ax.grid(True, alpha=0.3)
        ax.legend(loc="upper right", fontsize=9)

        win = tk.Toplevel(self)
        win.title("Aperçu de la séquence")
        canvas = FigureCanvasTkAgg(fig, master=win)
        canvas.draw()
        NavigationToolbar2Tk(canvas, win)      # zoom, déplacement, export image
        canvas.get_tk_widget().pack(fill="both", expand=True)
        
    # ---------- génération XML ----------
    def _add_task(self, root, i, total, name, pos, vel, acc):
        first, last = (i == 0), (i == total - 1)

        # Règles déduites de ton exemple (à vérifier avec ton variateur)
        control_word = 7 if last else (21 if first else 23)
        type_ = "RelativeStartPos" if first else "RelativeActualPos"
        next_num = -1 if last else i + 1
        next_task = "None" if last else "StopNoDelay"

        t = ET.SubElement(root, "MotionTask")

        def add(tag, text):
            ET.SubElement(t, tag).text = str(text)

        add("Number", i)
        add("FromComparer", "false")
        add("Name", name)
        add("Position", f"{pos:.3f}")
        add("PositioUnits", "mm")
        add("Velocity", f"{vel:.3f}")
        add("VelocityUnits", "(mm)/s")
        add("Acceleration", f"{acc:.3f}")
        add("AccelerationUnits", "(mm)/s^2")
        add("Deccleration", f"{acc:.3f}")          # décélération = accélération
        add("DecclerationUnits", "(mm)/s^2")
        add("ControlWord", control_word)
        add("CustomerProfileTableNumber", 0)
        add("NextMotionTaskNumber", next_num)
        add("NextMotionTaskDelay", 0)
        add("NextMotionTaskDelayUnits", "ms")
        add("OverrideFunctionality", "false")
        add("IsInterruptFunctionality", "false")
        add("Type", type_)
        add("NextMotionTask", next_task)
        add("Profile", "Trapezoidal")
        add("Constraints", "None")
        add("MTaskVelocityTargetSource", "User")

        u = ET.SubElement(t, "UnitsInformation")
        for tag, val in [("MotorType", "PermanentMagnetRotary"),
                         ("PostionUnit", 3), ("VelocityUnit", 3), ("AccelerationUnit", 3),
                         ("PGearI", 4), ("PGearO", 1),
                         ("LinearVelocityUnit", 0), ("LinearAccelerationUnit", 0)]:
            ET.SubElement(u, tag).text = str(val)

    def generate(self):
        try:
            seq = self._build_sequence()
        except ValueError as e:
            messagebox.showerror("Erreur", str(e))
            return

        path = filedialog.asksaveasfilename(
            defaultextension=".xml", filetypes=[("Fichier XML", "*.xml")],
            title="Enregistrer les tasks")
        if not path:
            return

        root = ET.Element("ArrayOfMotionTask")
        for i, (name, pos, vel, acc) in enumerate(seq):
            self._add_task(root, i, len(seq), name, pos, vel, acc)

        tree = ET.ElementTree(root)
        ET.indent(tree)   # Python 3.9+
        tree.write(path, encoding="utf-8")
        messagebox.showinfo("OK", f"{len(seq)} tasks enregistrées :\n{path}")


# ouvrir kollmorgen -CHANGER LE CHEMIN
KOLLMORGEN_PATH = r"C:\Program Files\Kollmorgen\Workbench\Workbench.exe"

SERIAL_PORT = None      # ex: "COM3". None = détection automatique de l'Arduino
BAUDRATE = 115200
STOP_DELAY = 1.5        # s : piston immobile pendant ce temps => fin de procédure
MAX_DURATION = 300      # s : sécurité, arrêt forcé au-delà
MAX_CONSOLE_LINES = 2000


PARENT_DIR = os.path.dirname(os.getcwd())
LOG_DIR = os.path.join(PARENT_DIR, "log_history")
CSV_DIR = os.path.join(PARENT_DIR, "csv_history")
os.makedirs(LOG_DIR, exist_ok=True)
os.makedirs(CSV_DIR, exist_ok=True)
CURRENT_LOG_FILE = os.path.join(
    LOG_DIR, f"log_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.log")


child_processes = []
ser = None
data_queue = queue.Queue()
running_reader = True

acquiring = False
rows = []               # (temps_s, pression, flux, mouvement)
t0 = 0.0
has_moved = False
still_since = None


def log(message):
    console_log.insert(tk.END, message + "\n")
    console_log.see(tk.END)
    with open(CURRENT_LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {message}\n")


def open_program(path):
    try:
        p = subprocess.Popen([path])
        child_processes.append(p)
        log(f"Lancement de {os.path.basename(path)}")
    except Exception as e:
        log(f"Impossible d'ouvrir {path} : {e}")


def open_kollmorgen():
    open_program(KOLLMORGEN_PATH)


def find_arduino_port():
    if SERIAL_PORT:
        return SERIAL_PORT
    for p in serial.tools.list_ports.comports():
        desc = (p.description or "").lower()
        if "arduino" in desc or "ch340" in desc or "usb serial" in desc:
            return p.device
    return None


def connect_arduino():
    global ser
    port = find_arduino_port()
    if port is None:
        log("Aucune carte Arduino détectée. Branchez-la puis relancez.")
        return
    try:
        ser = serial.Serial(port, BAUDRATE, timeout=0.5)
        time.sleep(2)  # reset auto de l'Arduino à l'ouverture du port
        threading.Thread(target=serial_reader, daemon=True).start()
        log(f"Arduino connecté sur {port}")
    except Exception as e:
        log(f"Erreur de connexion Arduino : {e}")


def serial_reader():
    """Lit les lignes 'pression,flux,mouvement' envoyées par l'Arduino."""
    while running_reader and ser is not None:
        try:
            line = ser.readline().decode("utf-8", errors="ignore").strip()
            if not line:
                continue
            parts = line.split(",")
            if len(parts) == 3:
                data_queue.put((float(parts[0]), float(parts[1]), int(parts[2])))
        except (ValueError, UnicodeDecodeError):
            continue
        except Exception as e:
            data_queue.put(("ERR", str(e), 0))
            break


def send_to_arduino(cmd):
    if ser is None or not ser.is_open:
        log("Arduino non connecté.")
        return False
    try:
        ser.write((cmd + "\n").encode("utf-8"))
        return True
    except Exception as e:
        log(f"Erreur d'envoi : {e}")
        return False


def toggle_trigger():
    if acquiring:
        stop_acquisition("arrêt manuel")
    else:
        start_acquisition()


def start_acquisition():
    global acquiring, rows, t0, has_moved, still_since
    if not send_to_arduino("T1"):
        return
    rows = []
    has_moved = False
    still_since = None
    t0 = time.time()
    acquiring = True
    btn_trigger.config(text="TRIGGER ON\n(cliquer pour arrêter)", bg="#047913")
    log("Trigger envoyé. Enregistrement en cours...")


def stop_acquisition(reason):
    global acquiring
    if not acquiring:
        return
    acquiring = False
    send_to_arduino("T0")
    btn_trigger.config(text="TRIGGER OFF\n(cliquer pour démarrer)", bg="#F90303")
    log(f"Procédure terminée ({reason}).")
    save_csv()


def save_csv():
    if not rows:
        log("Aucune donnée à enregistrer.")
        return
    name = f"mesure_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.csv"
    path = os.path.join(CSV_DIR, name)
    try:
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["temps_s", "pression", "flux", "piston_en_mouvement"])
            w.writerows(rows)
        log(f"CSV enregistré : {path} ({len(rows)} lignes)")
    except Exception as e:
        log(f"Erreur d'enregistrement CSV : {e}")


def process_data():
    """Appelée périodiquement : vide la file, affiche, enregistre, détecte l'arrêt."""
    global has_moved, still_since
    try:
        while True:
            pression, flux, mouv = data_queue.get_nowait()
            if pression == "ERR":
                log(f"Erreur de lecture série : {flux}")
                continue

            now = time.time()
            console_data.insert(
                tk.END, f"P = {pression:9.2f}   |   F = {flux:9.2f}   |   piston : "
                        f"{'EN MOUVEMENT' if mouv else 'arrêté'}\n")
            console_data.see(tk.END)
            if int(console_data.index("end-1c").split(".")[0]) > MAX_CONSOLE_LINES:
                console_data.delete("1.0", "500.0")

            if acquiring:
                rows.append((round(now - t0, 4), pression, flux, mouv))
                if mouv:
                    has_moved = True
                    still_since = None
                elif has_moved:
                    if still_since is None:
                        still_since = now
                    elif now - still_since >= STOP_DELAY:
                        stop_acquisition("piston arrêté")
                if acquiring and now - t0 > MAX_DURATION:
                    stop_acquisition("durée maximale atteinte")
    except queue.Empty:
        pass
    root.after(20, process_data)


def on_close():
    global running_reader
    if acquiring:
        if not messagebox.askyesno("Confirmation",
                                   "Une procédure est en cours. Quitter et enregistrer le CSV ?"):
            return
        stop_acquisition("fermeture de la fenêtre")
    running_reader = False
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
    if ser is not None and ser.is_open:
        ser.close()
    root.destroy()

def action_3():
    print("Bouton 3")

sample_freq = 10

def apply_freq():
    global sample_freq
    try:
        f = float(freq_var.get().replace(",", "."))
    except ValueError:
        messagebox.showerror("Erreur", "La fréquence doit être un nombre.")
        return
    if f <= 0:
        messagebox.showerror("Erreur", "La fréquence doit être > 0.")
        return
    sample_freq = f
    print(f"Fréquence d'échantillonnage : {sample_freq} Hz")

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

# --- Haut : bouton à gauche, formulaire des tasks à droite ---
PANEL_W, PANEL_H = 1400, 320     # <-- à ajuster à ton écran

frame_top = tk.Frame(paned_v, bg="#2b2b3b", width=PANEL_W, height=PANEL_H)
frame_top.grid_propagate(False)   # le contenu ne modifie plus la taille du panneau
frame_top.columnconfigure(0, weight=1)
frame_top.rowconfigure(1, weight=1)

# --- Ligne du haut : bouton à gauche, titre centré ---
header = tk.Frame(frame_top, bg="#2b2b3b")
header.grid(row=0, column=0, sticky="ew", padx=10, pady=10)
header.columnconfigure(1, weight=1)

tk.Button(header, text="Ouvrir\nKollmorgen", command=open_kollmorgen, width=14,
          bg="#534AB7", fg="white", font=("Arial", 16)
          ).grid(row=0, column=0, sticky="nw")

tk.Label(header, text="Séquence de mouvement", bg="#2b2b3b", fg="white",
         font=("Arial", 16, "bold")).grid(row=0, column=1)

# colonne vide à droite, de même largeur que le bouton, pour que le titre soit vraiment centré
tk.Frame(header, bg="#2b2b3b", width=150).grid(row=0, column=2)

# --- Formulaire centré en dessous ---
task_form = TaskForm(frame_top)
task_form.grid(row=1, column=0, pady=(0, 10))   # sans sticky : centré

# --- Taille fixe dans le PanedWindow ---
paned_v.add(frame_top, height=PANEL_H, minsize=PANEL_H, stretch="never")

# --- Milieu : interrupteur + grande console capteurs ---
frame_mid = tk.Frame(paned_v, bg="#0f0f1a")

frame_switch = tk.Frame(frame_mid, bg="#0f0f1a")
frame_switch.pack(side="left", fill="y", padx=15, pady=15)

frame_switch = tk.Frame(frame_mid, bg="#0f0f1a")
frame_switch.pack(side="left", fill="y", padx=15, pady=15)

# 1er : réglage de la fréquence d'échantillonnage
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

# 2e : TRIGGER
btn_trigger = tk.Button(frame_switch, text="TRIGGER\n(cliquer pour démarrer)",
                        command=toggle_trigger, width=18, height=2,
                        bg="#F90303", fg="white", font=("Arial", 15, "bold"))
btn_trigger.pack(side="top", pady=(10, 0))

# 3e : bouton 3
btn_3 = tk.Button(frame_switch, text="BOUTON 3", command=action_3,
                  width=18, height=3,
                  bg="#1D9E75", fg="white", font=("Arial", 15, "bold"))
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

# --- Bas : journal ---
frame_bottom = tk.Frame(paned_v, bg="#0f0f1a")
console_log = tk.Text(frame_bottom, bg="#0f0f1a", fg="white", relief="flat", height=6)
console_log.pack(fill="both", expand=True)
paned_v.add(frame_bottom, height=150)

connect_arduino()
process_data()
root.mainloop()
