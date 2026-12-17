#CREATION D'UN FICHIER XML EXPLOITABLE PAR KOLLMORGEN, APERCU DES COURBES

import xml.etree.ElementTree as ET
import re

import numpy as np
from matplotlib.figure import Figure

FIELDS = [("Name", "Nom", 10, ""),
          ("Position", "Position (mm)", 12, "0.000"),
          ("Velocity", "Vitesse (mm/s)", 12, "10.000"),
          ("Acceleration", "Accél. (mm/s²)", 12, "666.678"),
          ("Deccleration", "Décél. (mm/s²)", 12, "666.678")]
NUMERIC = ("Position", "Velocity", "Acceleration", "Deccleration")
PREGONFLEMENT = ("pre", "Prégonflement", "-160.000", "10.000", "666.678")
PLATEAU_PRE = ("plat_pre", "Plateau", "4.0")
CYCLE_BLOCKS = [("montee",  "Montée",         "50.000",  "10.000", "666.678"),
                ("plat_h",  "Plateau haut",   "4.0"),
                ("descente", "Descente",      "-50.000", "10.000", "666.678"),
                ("plat_b",  "Plateau bas",    "4.0")]
REDESCENTE = ("redesc", "Redescente", "160.000", "10.000", "666.678")

# Limite de MT.TNEXT d'après la doc Kollmorgen : 0 à 65 535 ms
PAUSE_MAX_MS = 65535

#préfixes de noms de tasks ASCII - reconnaissable par Kollmorgen
NAME_PREFIX = {"pre": "Pregonflement", "plat_pre": "PlateauPregonflement",
               "montee": "Montee", "plat_h": "PlateauHaut",
               "descente": "Descente", "plat_b": "PlateauBas", "redesc": "Redescente"}


COULEURS = {"Pregonflement": "#e377c2",
            "Montee": "#2ca02c",
            "Descente": "#1f77b4",
            "Redescente": "#9467bd"}


def est_plateau(spec):
    """True si le bloc est un plateau (3 éléments) et non un mouvement (5 éléments)."""
    return len(spec) == 3


#lecture/validation
def lire_bloc(valeurs, key, title):
    """valeurs[key] = {"pos": "12,5", "vel": "...", "acc": "..."} (chaînes)."""
    v = valeurs[key]
    try:
        pos = float(v["pos"].replace(",", "."))
        vel = float(v["vel"].replace(",", "."))
        acc = float(v["acc"].replace(",", "."))
    except ValueError:
        raise ValueError(f"« {title} » : valeur numérique invalide.")
    if vel <= 0 or acc <= 0:
        raise ValueError(f"« {title} » : vitesse et accélération doivent être > 0.")
    return pos, vel, acc


def lire_duree(valeurs, key, title):
    """valeurs[key] = {"duree": "3,5"} (secondes). Retourne la durée en ms."""
    try:
        d = float(valeurs[key]["duree"].replace(",", "."))
    except ValueError:
        raise ValueError(f"« {title} » : durée invalide.")
    if d < 0:
        raise ValueError(f"« {title} » : la durée doit être ≥ 0.")
    ms = int(round(d * 1000))
    if ms > PAUSE_MAX_MS:
        raise ValueError(f"« {title} » : durée maximale {PAUSE_MAX_MS / 1000:.1f} s "
                         "(limite de MT.TNEXT).")
    return ms


def control_word(i, total, pause_ms):
    """
    Mot de contrôle MT.CNTL de la task i (même règle pour le XML et pour l'envoi à l'AKD) :
      7  = dernière task (pas d'enchaînement)
      21 = première task (relatif à la position de départ) + enchaînement
      23 = autre task (relatif à la position réelle) + enchaînement
      +32 si une pause est demandée avant la task suivante (bits 5-9 = 00001)
    """
    if i == total - 1:
        return 7
    cw = 21 if i == 0 else 23
    if pause_ms > 0:
        cw += 32
    return cw


def construire_sequence(valeurs, nb_cycles):
    """
    Retourne la liste des tasks, chacune sous forme de dict :
      nom, pos, vel, acc, dec, pause_ms (pause APRÈS la task), plateau (nom du plateau), cntl
    """
    try:
        n = int(nb_cycles)
    except ValueError:
        raise ValueError("Le nombre de cycles doit être un entier.")
    if n < 1:
        raise ValueError("Le nombre de cycles doit être ≥ 1.")

    seq = []

    def mouvement(nom, bloc):
        pos, vel, acc = bloc
        seq.append({"nom": nom, "pos": pos, "vel": vel, "acc": acc, "dec": acc,
                    "pause_ms": 0, "plateau": None})

    def plateau(key, ms):
        """Ajoute une pause à la dernière task créée."""
        if ms > 0:
            seq[-1]["pause_ms"] = ms
            seq[-1]["plateau"] = NAME_PREFIX[key]

    mouvement(NAME_PREFIX["pre"], lire_bloc(valeurs, "pre", "Prégonflement"))
    plateau("plat_pre", lire_duree(valeurs, "plat_pre", "Plateau (prégonflement)"))

    cycle = []
    for spec in CYCLE_BLOCKS:
        k, t = spec[0], spec[1]
        if est_plateau(spec):
            cycle.append((k, True, lire_duree(valeurs, k, t)))
        else:
            cycle.append((k, False, lire_bloc(valeurs, k, t)))

    for i in range(1, n + 1):
        for k, is_plateau, val in cycle:
            if is_plateau:
                plateau(k, val)
            else:
                mouvement(f"{NAME_PREFIX[k]}_{i}", val)

    mouvement(NAME_PREFIX["redesc"], lire_bloc(valeurs, "redesc", "Redescente"))

    for i, t in enumerate(seq):
        t["cntl"] = control_word(i, len(seq), t["pause_ms"])
    return seq


#calcul du profil
def calculer_segment(x0, d, v, a, t0, n=60):
    """Profil trapézoïdal (ou triangulaire) d'un déplacement d."""
    dist = abs(d)
    if dist == 0:
        return np.array([t0]), np.array([x0]), 0.0
    s = 1 if d > 0 else -1
    if dist >= v * v / a:            #trapèze : vitesse v atteinte
        vpk = v
        ta = v / a
        tc = (dist - v * v / a) / v
    else:                            #triangle : vitesse v non atteinte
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


#courbe
def creer_figure(seq):
    """Retourne une Figure matplotlib (sans l'afficher)."""
    fig = Figure(figsize=(11, 5), dpi=100)
    ax = fig.add_subplot(111)

    t, x = 0.0, 0.0
    seen = set()
    for tache in seq:
        tt, xx, T = calculer_segment(x, tache["pos"], tache["vel"], tache["acc"], t)
        base = tache["nom"].split("_")[0]

        ax.plot(tt, xx, color=COULEURS.get(base, "black"), lw=2,
                label=base if base not in seen else None)
        seen.add(base)
        t += T
        x = xx[-1]

        # plateau = pause à la position atteinte (délai MT.TNEXT du variateur)
        if tache["pause_ms"] > 0:
            d = tache["pause_ms"] / 1000
            print(f"{tache['plateau']} : {d:.2f} s")          # contrôle de la durée
            ax.plot([t, t + d], [x, x], color="black", lw=3)
            ax.axvspan(t, t + d, color="#7f7f7f", alpha=0.3,
                       label="Plateaux" if "Plateaux" not in seen else None)
            seen.add("Plateaux")
            t += d

    ax.set_xlabel("Temps (s)")
    ax.set_ylabel("Position (mm)")
    ax.set_title(f"Séquence : {len(seq)} tasks, durée estimée {t:.1f} s")
    ax.grid(True, alpha=0.3)
    ax.legend(loc="upper right", fontsize=9)
    return fig


#fichier XML
def _ajouter_task(root, i, total, tache):
    first, last = (i == 0), (i == total - 1)

    # (à vérifier avec le variateur)
    control_word_ = control_word(i, total, tache["pause_ms"])
    type_ = "RelativeStartPos" if first else "RelativeActualPos"
    next_num = -1 if last else i + 1
    next_task = "None" if last else "StopNoDelay"
    delai = 0 if last else tache["pause_ms"]

    t = ET.SubElement(root, "MotionTask")

    def add(tag, text):
        ET.SubElement(t, tag).text = str(text)

    add("Number", i)
    add("FromComparer", "false")
    add("Name", tache["nom"])
    add("Position", f"{tache['pos']:.3f}")
    add("PositioUnits", "mm")
    add("Velocity", f"{tache['vel']:.3f}")
    add("VelocityUnits", "(mm)/s")
    add("Acceleration", f"{tache['acc']:.3f}")
    add("AccelerationUnits", "(mm)/s^2")
    add("Deccleration", f"{tache['dec']:.3f}")
    add("DecclerationUnits", "(mm)/s^2")
    add("ControlWord", control_word_)
    add("CustomerProfileTableNumber", 0)
    add("NextMotionTaskNumber", next_num)
    add("NextMotionTaskDelay", delai)
    add("NextMotionTaskDelayUnits", "ms")
    add("OverrideFunctionality", "false")
    add("IsInterruptFunctionality", "false")
    add("Type", type_)
    add("NextMotionTask", next_task)
    add("Profile", "Trapezoidal")
    add("Constraints", "None")
    add("MTaskVelocityTargetSource", "User")

    u = ET.SubElement(t, "UnitsInformation")
    # "PostionUnit" (sans le « i ») : c'est l'orthographe de l'export WorkBench
    for tag, val in [("MotorType", "PermanentMagnetRotary"),
                     ("PostionUnit", 3), ("VelocityUnit", 3), ("AccelerationUnit", 3),
                     ("PGearI", 4), ("PGearO", 1),
                     ("LinearVelocityUnit", 0), ("LinearAccelerationUnit", 0)]:
        ET.SubElement(u, tag).text = str(val)


def generer_xml(seq, chemin):
    """Écrit le fichier XML des tasks. Retourne le nombre de tasks."""
    root = ET.Element("ArrayOfMotionTask")
    for i, tache in enumerate(seq):
        _ajouter_task(root, i, len(seq), tache)

    tree = ET.ElementTree(root)
    ET.indent(tree)   # Python 3.9+
    tree.write(chemin, encoding="utf-8")
    return len(seq)


def _valeur_task(task, tag):
    element = task.find(tag)
    if element is None:
        element = next(
            (child for child in task.iter()
             if child.tag.rsplit("}", 1)[-1] == tag),
            None,
        )
    if element is None or element.text is None:
        raise ValueError(f"Balise XML manquante : {tag}.")
    return element.text.strip()


def importer_xml(chemin):
    """Lit un XML produit par cette interface et retourne valeurs, nombre de cycles.

    Les valeurs utilisent le même format que construire_sequence().
    """
    try:
        root = ET.parse(chemin).getroot()
    except ET.ParseError as exc:
        raise ValueError(f"Fichier XML invalide : {exc}")
    except OSError as exc:
        raise ValueError(f"Impossible de lire le fichier XML : {exc}")

    tasks = [
        task for task in root.iter()
        if task.tag.rsplit("}", 1)[-1] == "MotionTask"
    ]
    if not tasks:
        raise ValueError("Aucune MotionTask trouvée dans le fichier XML.")

    tasks_triees = []
    for task in tasks:
        try:
            numero = int(_valeur_task(task, "Number"))
        except (ValueError, TypeError):
            numero = 0
        tasks_triees.append((numero, task))
    tasks_triees.sort(key=lambda item: item[0])

    def lire_task(prefixe):
        correspondantes = [
            task for _, task in tasks_triees
            if (_valeur_task(task, "Name") or "").startswith(prefixe)
        ]
        if not correspondantes:
            return None
        return correspondantes[0]

    def lire_numeriques(task, pos_tag, vel_tag, acc_tag):
        try:
            pos = float(_valeur_task(task, pos_tag).replace(",", "."))
            vel = float(_valeur_task(task, vel_tag).replace(",", "."))
            acc = float(_valeur_task(task, acc_tag).replace(",", "."))
        except ValueError:
            raise ValueError("Le fichier contient une position, vitesse ou accélération invalide.")
        if vel <= 0 or acc <= 0:
            raise ValueError("La vitesse et l'accélération doivent être strictement positives.")
        return {
            "pos": f"{pos:.3f}",
            "vel": f"{vel:.3f}",
            "acc": f"{acc:.3f}",
        }

    def duree_pause(task):
        if task is None:
            return "0"
        try:
            delai = float(_valeur_task(task, "NextMotionTaskDelay").replace(",", "."))
        except (ValueError, AttributeError):
            delai = 0.0
        units = ""
        try:
            units = _valeur_task(task, "NextMotionTaskDelayUnits").lower()
        except ValueError:
            pass
        if "s" in units and "ms" not in units:
            delai *= 1000
        return f"{delai / 1000:.3f}".rstrip("0").rstrip(".")

    def nombre_cycles():
        numeros = []
        for _, task in tasks_triees:
            name = _valeur_task(task, "Name")
            match = re.search(r"_([0-9]+)$", name)
            if match:
                numeros.append(int(match.group(1)))
        return max(numeros) if numeros else 1

    pre = lire_task(NAME_PREFIX["pre"])
    plateau_pre = lire_task(NAME_PREFIX["plat_pre"])
    montee = lire_task(NAME_PREFIX["montee"])
    descente = lire_task(NAME_PREFIX["descente"])
    redescente = lire_task(NAME_PREFIX["redesc"])

    if pre is None or montee is None or descente is None or redescente is None:
        raise ValueError(
            "Format non reconnu : les noms Pregonflement, Montee, Descente "
            "et Redescente doivent être présents."
        )

    # Les plateaux sont stockés comme délai sur la task précédente.
    duree_plateau_pre = duree_pause(pre)
    duree_plateau_h = duree_pause(montee)
    duree_plateau_b = duree_pause(descente)

    valeurs = {
        "pre": lire_numeriques(pre, "Position", "Velocity", "Acceleration"),
        "plat_pre": {"duree": duree_plateau_pre},
        "montee": lire_numeriques(montee, "Position", "Velocity", "Acceleration"),
        "plat_h": {"duree": duree_plateau_h},
        "descente": lire_numeriques(descente, "Position", "Velocity", "Acceleration"),
        "plat_b": {"duree": duree_plateau_b},
        "redesc": lire_numeriques(redescente, "Position", "Velocity", "Acceleration"),
    }
    return valeurs, nombre_cycles()