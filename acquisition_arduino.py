"""Acquisition 3 voies avec l'Arduino Uno (A0 = flow, A1 = pression 1, A2 = pression 2).

Le sketch acquisition_3voies.ino garde les mesures dans un tampon en RAM, puis les envoie
par le port serie ; ce script les recupere et les ecrit dans un fichier CSV.

En ligne de commande :
    python acquisition_arduino.py --port COM3 --freq 200 --duree 10 --sortie mesure.csv

Depuis l'interface (la frequence vient de l'utilisateur) :
    from acquisition_arduino import enregistrer
    enregistrer("COM3", freq_hz, duree_s, "mesure.csv", on_echantillon=ma_fonction)
"""
import argparse
import csv
import time
import threading
import queue
import os
from datetime import datetime
import serial  # pyserial

BAUD = 250000        #réglage Arduino
VCC = 5.0            #tension reelle de la broche 5V de l'Uno
FREQ_MAX_HZ = 500    #limite de frequence

VOIES = ["flow", "pression1", "pression2"]   # ordre = A0, A1, A2

# Pont de resistances (R1, R2, R3) en ohms, ou None si la voie va directement sur l'entree 0-5 V
PONTS = {
    "flow": (9766.0, 8204.0, 39470.0),
    "pression1": None,   # a completer apres verification de la plage du capteur
    "pression2": None,
}

#Tension a la sortie du capteur, retrouvee a partir de la lecture de l'ADC (0-1023)
def adc_vers_volts(adc, pont):
    if pont is None:
        return adc / 1023 * VCC
    r1, r2, r3 = pont
    g1, g2, g3 = 1 / r1, 1 / r2, 1 / r3
    return VCC * (adc / 1023 * (g1 + g2 + g3) - g2) / g1


class Arduino:
    def __init__(self, port):
        self.ser = serial.Serial(port, BAUD, timeout=0.2)
        time.sleep(2)  #l'Uno redemarre a l'ouverture du port serie
        self.ser.reset_input_buffer()

    def _envoyer(self, texte):
        self.ser.write((texte + "\n").encode())

    def configurer(self, freq_hz):
        """Envoie la frequence et retourne celle que l'Arduino applique reellement."""
        self._envoyer(f"F{int(freq_hz)}")
        limite = time.time() + 2
        while time.time() < limite:
            ligne = self.ser.readline().decode(errors="ignore").strip()
            if ligne.startswith("#OK,F="):
                return int(ligne.split("=")[1])
            if ligne.startswith("#ERR"):
                raise RuntimeError(ligne)
        raise TimeoutError("Pas de reponse de l'Arduino : verifier le port et le sketch")

    def demarrer(self):
        self._envoyer("g")

    def arreter(self):
        self._envoyer("X")

    def lire(self):
        """Retourne ("message", texte), ("donnee", (t_us, [adc...])) ou None si rien a lire."""
        ligne = self.ser.readline().decode(errors="ignore").strip()
        if not ligne:
            return None
        if ligne.startswith("#"):
            return ("message", ligne)
        try:
            valeurs = [int(x) for x in ligne.split(",")]
        except ValueError:
            return None
        if len(valeurs) != 4:
            return None
        return ("donnee", (valeurs[0], valeurs[1:]))

    def fermer(self):
        self.ser.close()


class Acquisition3Voies:

    def __init__(self, port, freq_hz, fichier, on_statut=None, on_echantillon=None):
        self.port = port
        self.freq_hz = int(round(freq_hz))
        self.fichier = fichier
        self.on_statut = on_statut
        self.on_echantillon = on_echantillon
        self._arduino = None
        self._thread = None
        self._stop_requested = False
        self._stop_deadline = None
        self.running = False
        self.count = 0

    def _statut(self, texte):
        if self.on_statut:
            self.on_statut(texte)

    #démarrer l'acquisition
    def start(self):
        if not 1 <= self.freq_hz <= FREQ_MAX_HZ:
            raise ValueError(f"Frequence hors limites (1 a {FREQ_MAX_HZ} Hz)")
        self._stop_requested = False
        self._stop_deadline = None
        self.running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    #stopper l'acquisition
    def stop(self):
        self._stop_requested = True
        self._stop_deadline = time.time() + 5
        if self.running and self._arduino:
            try:
                self._arduino.arreter()
            except Exception as exc:
                self._statut(f"Erreur d'arret : {exc}")

    def is_alive(self):
        return self.running

    #acquisition des données et enregistrement du fichier CSV
    def _run(self):
        try:
            self._arduino = Arduino(self.port)
            freq_reelle = self._arduino.configurer(self.freq_hz)
            if freq_reelle != self.freq_hz:
                self._statut(f"Attention : demande {self.freq_hz} Hz, appliquee {freq_reelle} Hz")

            with open(self.fichier, "w", newline="", encoding="utf-8") as fichier:
                writer = csv.writer(fichier, delimiter=";")
                writer.writerow(["temps_s"] + [f"adc_{v}" for v in VOIES] + [f"{v}_V" for v in VOIES])
                self._arduino.demarrer()
                self._statut(f"Acquisition 3 voies demarree a {freq_reelle} Hz")

                while self.running:
                    if self._stop_deadline and time.time() >= self._stop_deadline:
                        self._statut("Delai d'arret depasse : Arduino sans reponse")
                        break
                    resultat = self._arduino.lire()
                    if resultat is None:
                        continue
                    genre, contenu = resultat
                    if genre == "message":
                        if contenu.startswith("#ERR"):
                            self._statut(f"Arduino : {contenu}")
                            break
                        if contenu.startswith("#STOP"):
                            self._statut(contenu)
                            break
                        continue

                    t_us, adcs = contenu
                    volts = [adc_vers_volts(adc, PONTS[voie])
                             for adc, voie in zip(adcs, VOIES)]
                    t_s = t_us / 1e6
                    writer.writerow([f"{t_s:.6f}"] + adcs + [f"{v:.4f}" for v in volts])
                    self.count += 1
                    if self.count % 200 == 0:
                        fichier.flush()
                    if self.on_echantillon:
                        self.on_echantillon(t_s, dict(zip(VOIES, volts)))
        except Exception as exc:
            self._statut(f"Erreur acquisition 3 voies : {exc}")
        finally:
            if self._arduino:
                try:
                    self._arduino.fermer()
                except Exception:
                    pass
            self.running = False
            self._statut(f"CSV enregistre : {self.fichier} ({self.count} lignes)")
            self._statut("FIN")

#Gère toute la communication Arduino et tous les fichiers CSV
class GestionnaireAcquisition :
    def __init__(self, csv_dir, port_fixe=None, baud=BAUD):
        self.csv_dir = csv_dir
        self.port_fixe = port_fixe
        self.baud = baud
        self.events = queue.Queue()
        self.ser = None
        self.running_reader = False
        self.legacy_acquiring = False
        self.acq3 = False
        self.acq3_controller = None
        self.legacy_rows = []
        self.legacy_t0 = 0.0
        self.legacy_started = False      ##START recu de l'Arduino
        self.legacy_deadline = None      #echeance d'attente du #STOP apres un X

    def event(self, kind, *values):
        self.events.put((kind,) + values)

    def poll_event(self):
        try:
            return self.events.get_nowait()
        except queue.Empty:
            return None

    def connecter(self):
        port = self.port_fixe
        if not port:
            self.event("status", "Port série Arduino non configuré.")
            return False
        try:
            self.ser = serial.Serial(port, self.baud, timeout=0.5)
            time.sleep(2)
            self.running_reader = True
            threading.Thread(target=self._lire_legacy, daemon=True).start()
            self.event("status", f"Arduino connecté sur {port}")
            return True
        except Exception as exc:
            self.event("status", f"Erreur de connexion Arduino : {exc}")
            return False

    def deconnecter(self):
        self.running_reader = False
        if self.ser is not None:
            try:
                if self.ser.is_open:
                    self.ser.close()
            except Exception:
                pass
        self.ser = None

    def envoyer(self, command):
        if self.ser is None or not self.ser.is_open:
            self.event("status", "Arduino non connecté.")
            return False
        try:
            self.ser.write((command + "\n").encode("utf-8"))
            self.event("status", f"[diag] envoyé : {command!r}")
            return True
        except Exception as exc:
            self.event("status", f"Erreur d'envoi : {exc}")
            return False

    def declencher(self):
        """Envoie exactement la lettre g, sans saut de ligne."""
        if self.ser is None or not self.ser.is_open:
            self.event("status", "Arduino non connecté.")
            return False
        try:
            n = self.ser.write(b"g")
            self.ser.flush()
            self.event("status", f"[diag] 'g' envoyé sur {self.ser.port} @ {self.ser.baudrate} bauds ({n} octet)")
            return True
        except Exception as exc:
            self.event("status", f"Erreur d'envoi du trigger g : {exc}")
            return False

    def _lire_legacy(self):
        while self.running_reader and self.ser is not None:
            ser = self.ser
            if ser is None:
                break
            try:
                now = time.time()
                if self.legacy_acquiring:
                    if self.legacy_deadline is not None and now >= self.legacy_deadline:
                        self.event("status", "Pas de #STOP recu de l'Arduino : enregistrement cloture.")
                        self._finir_legacy("delai d'arret depasse")
                    elif self.legacy_deadline is None and now - self.legacy_t0 > 300:
                        self.stop_legacy("duree maximale atteinte")

                line = ser.readline().decode("utf-8", errors="ignore").strip()
                if not line:
                    continue
                if line.startswith("#"):
                    self.event("status", line)
                    self._traiter_message(line)
                    continue

                parts = line.split(",")
                if len(parts) != 4:
                    self.event("status", f"[diag] ligne ignorée : {line!r}")
                    continue
                t_us, *adcs = (int(x) for x in parts)      #format : temps_us,adc_a0,adc_a1,adc_a2
                if not self.legacy_acquiring:
                    continue
                volts = [adc_vers_volts(adc, PONTS[voie]) for adc, voie in zip(adcs, VOIES)]
                t_s = t_us / 1e6
                self.legacy_rows.append([f"{t_s:.6f}"] + adcs + [f"{v:.4f}" for v in volts])
                self.event("legacy", t_s, dict(zip(VOIES, volts)))
            except (ValueError, UnicodeDecodeError) as exc:
                self.event("status", f"[diag] ligne illisible : {exc}")
                continue
            except Exception as exc:
                self.event("error", str(exc))
                break

    def _traiter_message(self, ligne):
        """Messages '#...' envoyes par l'Arduino pendant un TRIGGER."""
        if not self.legacy_acquiring:
            return
        if ligne.startswith("#START"):
            self.legacy_started = True
        elif ligne.startswith("#STOP"):
            self._finir_legacy("acquisition terminee")
        elif ligne.startswith("#ERR") and not self.legacy_started:
            #trigger refuse (ex. 'deja en cours') : on annule et on remet l'Arduino au repos
            self.legacy_acquiring = False
            self.legacy_deadline = None
            self.event("legacy_state", False)
            self.event("status", "Trigger refuse par l'Arduino, arret de l'acquisition en cours. Recliquez.")
            self.envoyer("X")

    def start_legacy(self, freq_hz=None):
        if self.acq3:
            self.event("warning", "Arrêtez d'abord l'acquisition 3 voies.")
            return False
        if self.ser is None or not self.ser.is_open:
            self.event("status", "Arduino non connecté.")
            return False
        self.legacy_rows = []
        self.legacy_started = False
        self.legacy_deadline = None
        self.legacy_t0 = time.time()
        self.legacy_acquiring = True          #avant l'envoi : la reponse peut arriver tres vite
        ok = True
        if freq_hz:
            ok = self.envoyer(f"F{int(freq_hz)}")     #frequence d'echantillonnage
        if ok:
            ok = self.declencher()                    #'g' : trigger 5 V + acquisition
        if not ok:
            self.legacy_acquiring = False
            return False
        self.event("legacy_state", True)
        self.event("status", "Trigger envoyé. Enregistrement en cours...")
        return True

    def stop_legacy(self, reason="arrêt manuel"):
        if not self.legacy_acquiring or self.legacy_deadline is not None:
            return
        self.envoyer("X")                                   #arrete l'acquisition
        self.legacy_deadline = time.time() + 5              #on attend #STOP (fin du tampon)
        self.event("status", f"Arrêt demandé ({reason})...")

    def _finir_legacy(self, reason):
        if not self.legacy_acquiring:
            return
        self.legacy_acquiring = False
        self.legacy_deadline = None
        self.event("legacy_state", False)
        self.event("status", f"Procédure terminée ({reason}).")
        self._save_legacy_csv()

    #enregistrer fichier csv
    def _save_legacy_csv(self):
        if not self.legacy_rows:
            self.event("status", "Aucune donnée à enregistrer.")
            return
        name = f"trigger_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.csv"
        path = os.path.join(self.csv_dir, name)
        try:
            os.makedirs(self.csv_dir, exist_ok=True)
            with open(path, "w", newline="", encoding="utf-8") as fichier:
                writer = csv.writer(fichier, delimiter=";")
                writer.writerow(["temps_s"] + [f"adc_{v}" for v in VOIES] + [f"{v}_V" for v in VOIES])
                writer.writerows(self.legacy_rows)
            self.event("status", f"CSV enregistré : {path} ({len(self.legacy_rows)} lignes)")
        except Exception as exc:
            self.event("status", f"Erreur d'enregistrement CSV : {exc}")

    #acquisition 3 voies
    def start_acq3(self, freq_hz):
        if self.acq3:
            return False
        if self.legacy_acquiring:
            self.event("warning", "Arrêtez d'abord la procédure TRIGGER en cours.")
            return False
        port = self.port_fixe
        if not port:
            self.event("status", "Port série Arduino non configuré.")
            return False

        base = f"acq3voies_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}"
        path = os.path.join(self.csv_dir, base + ".csv")
        k = 2
        while os.path.exists(path):
            path = os.path.join(self.csv_dir, f"{base}_{k}.csv")
            k += 1

        self.deconnecter()
        self.acq3 = True
        self.acq3_controller = Acquisition3Voies(
            port,
            freq_hz,
            path,
            on_statut=lambda texte: self.event("acq3_status", texte),
            on_echantillon=lambda t, volts: self.event("acq3_sample", t, volts),
        )
        try:
            self.acq3_controller.start()
        except Exception as exc:
            self.acq3 = False
            self.acq3_controller = None
            self.event("status", f"Impossible de démarrer l'acquisition : {exc}")
            self.connecter()
            return False
        self.event("acq3_state", True)
        self.event("status", f"Acquisition 3 voies demandée à {freq_hz} Hz -> {path}")
        return True

    def stop_acq3(self, reason="arrêt manuel"):
        if self.acq3 and self.acq3_controller:
            self.acq3_controller.stop()
            self.event("status", f"Arrêt de l'acquisition 3 voies demandé ({reason}).")

    def finish_acq3(self):
        if not self.acq3:
            return
        self.acq3 = False
        self.acq3_controller = None
        self.event("acq3_state", False)
        self.connecter()

    def fermer(self):
        if self.legacy_acquiring:
            self.envoyer("X")
            self._finir_legacy("fermeture de la fenêtre")
        if self.acq3:
            self.stop_acq3("fermeture de la fenêtre")
            self.finish_acq3()
        self.running_reader = False
        self.deconnecter()


def enregistrer(port, freq_hz, duree_s, fichier, on_echantillon=None):
    """Lance une acquisition de duree_s secondes a freq_hz et ecrit le CSV."""
    freq = int(round(freq_hz))
    if not 1 <= freq <= FREQ_MAX_HZ:
        raise ValueError(f"Frequence hors limites (1 a {FREQ_MAX_HZ} Hz)")

    arduino = Arduino(port)
    n = 0
    try:
        freq_reelle = arduino.configurer(freq)
        if freq_reelle != freq:
            print(f"Attention : frequence demandee {freq} Hz, appliquee {freq_reelle} Hz")

        with open(fichier, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["t_s"] + [f"adc_{v}" for v in VOIES] + [f"{v}_V" for v in VOIES])

            arduino.demarrer()
            t_debut = time.time()
            arret_envoye = False
            while True:
                if not arret_envoye and time.time() - t_debut >= duree_s:
                    arduino.arreter()
                    arret_envoye = True
                msg = arduino.lire()
                if msg is None:
                    if arret_envoye and time.time() - t_debut > duree_s + 5:
                        break  # securite si #STOP jamais recu
                    continue
                genre, contenu = msg
                if genre == "message":
                    if contenu.startswith("#ERR"):
                        raise RuntimeError(contenu)
                    if contenu.startswith("#STOP"):
                        if "perdus=0" not in contenu:
                            print(f"Attention : {contenu}")
                        break
                    continue
                t_us, adcs = contenu
                volts = [adc_vers_volts(a, PONTS[v]) for a, v in zip(adcs, VOIES)]
                writer.writerow([round(t_us / 1e6, 6)] + adcs + [round(x, 4) for x in volts])
                n += 1
                if on_echantillon:
                    on_echantillon(t_us / 1e6, dict(zip(VOIES, volts)))
    finally:
        try:
            arduino.arreter()  #sans effet si l'acquisition est deja arretee
        except Exception:
            pass
        arduino.fermer()
    return n, freq_reelle


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Acquisition 3 voies avec l'Arduino Uno")
    parser.add_argument("--port", required=True, help="COM14, /dev/ttyACM0, ...")
    parser.add_argument("--freq", type=float, default=100, help="frequence en Hz (1 a 500)")
    parser.add_argument("--duree", type=float, default=10, help="duree en secondes")
    parser.add_argument("--sortie", default="mesure.csv", help="fichier CSV de sortie")
    args = parser.parse_args()

    nb, f_reelle = enregistrer(args.port, args.freq, args.duree, args.sortie)
    print(f"{nb} echantillons a {f_reelle} Hz enregistres dans {args.sortie}")