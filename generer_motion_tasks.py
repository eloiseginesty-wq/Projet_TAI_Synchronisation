"""
Génère un fichier XML de Motion Tasks pour Kollmorgen WorkBench (AKD),
au même format que poumon_test_1.xml.

Usage :  python generer_motion_tasks.py
Le fichier est écrit à côté du script.
"""

# ======================= PARAMÈTRES À MODIFIER =======================

FICHIER_SORTIE = "poumon_test_pauses.xml"

# Cycle de mouvements : positions relatives en mm, dans l'ordre.
# (Ce sont celles de ton fichier : tâches 0 à 11.)
POSITIONS = [-160, 50, -50, 50, -50, 50, -50, 50, -50, 50, -50, 160]

VITESSE = 10.0          # mm/s
ACCELERATION = 666.678  # mm/s^2
DECELERATION = 666.678  # mm/s^2

# --- Pauses ---
PAUSE_MS = 3000         # durée de la pause entre deux tâches, en ms (0 = aucune)

# Valeur de <NextMotionTask> utilisée pour les tâches qui enchaînent.
# Ton fichier d'origine n'utilise que "StopNoDelay". Je ne connais PAS le nom
# de la valeur qui active le délai : réexporte une tâche avec délai depuis
# WorkBench, regarde la ligne <NextMotionTask>, et colle ici sa valeur.
NEXT_TASK_MODE = "StopNoDelay"

# Tâches supplémentaires de ton fichier (profils personnalisés, numéros 13 et 14).
# Mets False pour ne pas les inclure.
INCLURE_TACHES_PROFIL = True

# ====================================================================

NOMS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def bloc_tache(numero, nom, position, suivante, delai_ms, mode_suivante,
               control_word=23, profil="Trapezoidal"):
    return f"""  <MotionTask>
    <Number>{numero}</Number>
    <FromComparer>false</FromComparer>
    <Name>{nom}</Name>
    <Position>{position:.3f}</Position>
    <PositioUnits>mm</PositioUnits>
    <Velocity>{VITESSE:.3f}</Velocity>
    <VelocityUnits>(mm)/s</VelocityUnits>
    <Acceleration>{ACCELERATION:.3f}</Acceleration>
    <AccelerationUnits>(mm)/s^2</AccelerationUnits>
    <Deccleration>{DECELERATION:.3f}</Deccleration>
    <DecclerationUnits>(mm)/s^2</DecclerationUnits>
    <ControlWord>{control_word}</ControlWord>
    <CustomerProfileTableNumber>0</CustomerProfileTableNumber>
    <NextMotionTaskNumber>{suivante}</NextMotionTaskNumber>
    <NextMotionTaskDelay>{delai_ms}</NextMotionTaskDelay>
    <NextMotionTaskDelayUnits>ms</NextMotionTaskDelayUnits>
    <OverrideFunctionality>false</OverrideFunctionality>
    <IsInterruptFunctionality>false</IsInterruptFunctionality>
    <Type>RelativeActualPos</Type>
    <NextMotionTask>{mode_suivante}</NextMotionTask>
    <Profile>{profil}</Profile>
    <Constraints>None</Constraints>
    <MTaskVelocityTargetSource>User</MTaskVelocityTargetSource>
    <UnitsInformation>
      <MotorType>PermanentMagnetRotary</MotorType>
      <PostionUnit>3</PostionUnit>
      <VelocityUnit>3</VelocityUnit>
      <AccelerationUnit>3</AccelerationUnit>
      <PGearI>4</PGearI>
      <PGearO>1</PGearO>
      <LinearVelocityUnit>0</LinearVelocityUnit>
      <LinearAccelerationUnit>0</LinearAccelerationUnit>
    </UnitsInformation>
  </MotionTask>
"""


def generer():
    blocs = []
    n = len(POSITIONS)

    for i, pos in enumerate(POSITIONS):
        derniere = (i == n - 1)
        blocs.append(bloc_tache(
            numero=i,
            nom=NOMS[i],
            position=pos,
            suivante=-1 if derniere else i + 1,
            delai_ms=0 if derniere else PAUSE_MS,
            mode_suivante="None" if derniere else NEXT_TASK_MODE,
            control_word=7 if derniere else 23,   # comme dans ton fichier
        ))

    if INCLURE_TACHES_PROFIL:
        # Tâches 13 et 14 de ton fichier (le numéro 12 est sauté dans l'original)
        for numero, nom, pos in [(13, "N", -100), (14, "O", 100)]:
            blocs.append(bloc_tache(
                numero=numero, nom=nom, position=pos,
                suivante=-1, delai_ms=0, mode_suivante="None",
                control_word=3079, profil="CustomerProfileAccDec",
            ))

    contenu = ('<?xml version="1.0"?>\n<ArrayOfMotionTask>\n'
               + "".join(blocs) + "</ArrayOfMotionTask>")

    # Fins de ligne Windows (CRLF), comme le fichier d'origine
    with open(FICHIER_SORTIE, "w", encoding="utf-8", newline="") as f:
        f.write(contenu.replace("\n", "\r\n"))

    print(f"Fichier écrit : {FICHIER_SORTIE}")
    print(f"{len(blocs)} tâches, pause de {PAUSE_MS} ms entre chaque mouvement.")
    if PAUSE_MS > 0 and NEXT_TASK_MODE == "StopNoDelay":
        print("ATTENTION : NEXT_TASK_MODE est encore 'StopNoDelay'. "
              "Le délai risque d'être ignoré par WorkBench (voir commentaire "
              "dans le script).")


if __name__ == "__main__":
    generer()
