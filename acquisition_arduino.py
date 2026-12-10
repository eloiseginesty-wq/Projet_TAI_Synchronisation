"""Acquisition 3 voies avec l'Arduino Uno (A0 = flow, A1 = pression 1, A2 = pression 2).

Le sketch acquisition_3voies.ino garde les mesures dans un tampon en RAM, puis les envoie
par le port serie ; ce script les recupere et les ecrit dans un fichier CSV.

En ligne de commande :
    python acquisition_arduino.py --port COM3 --freq 200 --duree 10 --sortie mesure.csv

Depuis l'interface (la frequence vient de l'utilisateur) :
    from acquisition_arduino import enregistrer
    enregistrer("COM3", freq_hz, duree_s, "mesure.csv", on_echantillon=ma_fonction)

Installation : pip install pyserial
"""
import argparse
import csv
import time

import serial  # pyserial

BAUD = 250000        # identique a Serial.begin() dans le sketch
VCC = 5.0            # tension reelle de la broche 5V de l'Uno (a mesurer au multimetre)
FREQ_MAX_HZ = 500    # limite du sketch

VOIES = ["flow", "pression1", "pression2"]   # ordre = A0, A1, A2

# Pont de resistances (R1, R2, R3) en ohms, ou None si la voie va directement sur l'entree 0-5 V
PONTS = {
    "flow": (9766.0, 8204.0, 39470.0),
    "pression1": None,   # a completer apres verification de la plage du capteur
    "pression2": None,
}


def adc_vers_volts(adc, pont):
    """Tension a la sortie du capteur, retrouvee a partir de la lecture de l'ADC (0-1023)."""
    if pont is None:
        return adc / 1023 * VCC
    r1, r2, r3 = pont
    g1, g2, g3 = 1 / r1, 1 / r2, 1 / r3
    return VCC * (adc / 1023 * (g1 + g2 + g3) - g2) / g1


class Arduino:
    def __init__(self, port):
        self.ser = serial.Serial(port, BAUD, timeout=0.2)
        time.sleep(2)  # l'Uno redemarre a l'ouverture du port serie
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
        self._envoyer("S")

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


def enregistrer(port, freq_hz, duree_s, fichier, on_echantillon=None):
    """Lance une acquisition de duree_s secondes a freq_hz et ecrit le CSV.

    on_echantillon(t_s, volts) est appele a chaque mesure (volts = dict voie -> tension),
    par exemple pour tracer en direct. Retourne (nombre d'echantillons, frequence appliquee).
    """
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
                        break  # securite : #STOP jamais recu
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
            arduino.arreter()  # sans effet si l'acquisition est deja arretee
        except Exception:
            pass
        arduino.fermer()
    return n, freq_reelle


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Acquisition 3 voies avec l'Arduino Uno")
    parser.add_argument("--port", required=True, help="COM3, /dev/ttyACM0, ...")
    parser.add_argument("--freq", type=float, default=100, help="frequence en Hz (1 a 500)")
    parser.add_argument("--duree", type=float, default=10, help="duree en secondes")
    parser.add_argument("--sortie", default="mesure.csv", help="fichier CSV de sortie")
    args = parser.parse_args()

    nb, f_reelle = enregistrer(args.port, args.freq, args.duree, args.sortie)
    print(f"{nb} echantillons a {f_reelle} Hz enregistres dans {args.sortie}")
