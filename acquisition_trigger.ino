/*
  Acquisition 3 voies + trigger relais avec un Arduino Uno :
    A0 = FLOW OUT (debit), A1 = pression 1, A2 = pression 2.
    Sorties 7 et 8 = trigger 5 V vers les modules relais (variateur AKD).

  Le trigger et l'acquisition demarrent ENSEMBLE : au moment ou les sorties 7 et 8
  passent a 5 V, l'acquisition commence (temps 0 = front montant du trigger).
  Le trigger reste a 5 V pendant DUREE_TRIGGER_MS puis retombe a 0 V, sans bloquer
  l'acquisition (plus de delay()).

  L'Uno n'a pas de systeme de fichiers : les mesures sont gardees temporairement dans un
  tampon en RAM (64 echantillons), puis envoyees au PC par le port serie. C'est le script
  Python qui les ecrit dans le fichier CSV.

  Commandes recues du PC (une par ligne, terminee par \n) :
    F<hz>   regle la frequence d'echantillonnage (1 a 500 Hz), ex. "F200"
    g       TRIGGER a 5 V + demarre l'acquisition en meme temps
            (accepte aussi sans \n, comme l'ancien programme des relais)
    S       demarre l'acquisition SEULE, sans trigger
    X       arrete l'acquisition (le trigger en cours termine ses DUREE_TRIGGER_MS)
  Messages envoyes au PC : lignes commencant par '#'
    #OK,F=200   #START   #STOP,perdus=0   #ERR,...
  Donnees : "temps_us,adc_a0,adc_a1,adc_a2" (temps en microsecondes depuis le demarrage).

  ATTENTION : les entrees analogiques de l'Uno supportent 0 a 5 V uniquement.
  Ne branche une voie que si son signal reste dans cette plage (pont de resistances
  si le signal est bipolaire).
*/

const uint8_t PINS[3] = {A0, A1, A2};
const uint8_t PIN_TRIG_A = 7;            //brancher l'AKD
const uint8_t PIN_TRIG_B = 8;            //brancher une caméra
const unsigned long DUREE_TRIGGER_MS = 500;   //duree du trigger a 5 V
const uint8_t NB_MOYENNE = 2;            // lectures moyennees par voie (reduit le bruit)
const long FREQ_MIN = 1;
const long FREQ_MAX = 500;               //frequence d'échantillonage, temps de lecture des 3 voies + debit serie

struct Echantillon {
  uint32_t t_us;
  uint16_t v[3];
};

const uint8_t TAILLE_TAMPON = 64;
Echantillon tampon[TAILLE_TAMPON];
uint8_t ecriture = 0;
uint8_t lecture = 0;
uint8_t nombre = 0;
uint16_t perdus = 0;                     //echantillons perdus si le tampon est plein

unsigned long periode_us = 10000;        //100 Hz par defaut
unsigned long t0_us = 0;
unsigned long prochain_us = 0;
bool en_cours = false;
bool fin_a_signaler = false;

bool trigger_actif = false;              //sorties 7 et 8 a 5 V
unsigned long fin_trigger_ms = 0;

char commande[16];
uint8_t n_commande = 0;

uint16_t lire_voie(uint8_t pin) {
  analogRead(pin);                       //lecture a blanc : laisse le multiplexeur se stabiliser
  uint16_t somme = 0;
  for (uint8_t i = 0; i < NB_MOYENNE; i++) {
    somme += analogRead(pin);
  }
  return somme / NB_MOYENNE;
}

void echantillonner() {
  Echantillon e;
  e.t_us = micros() - t0_us;
  for (uint8_t i = 0; i < 3; i++) {
    e.v[i] = lire_voie(PINS[i]);
  }
  if (nombre >= TAILLE_TAMPON) {
    perdus++;
  } else {
    tampon[ecriture] = e;
    ecriture = (ecriture + 1) % TAILLE_TAMPON;
    nombre++;
  }
}

void envoyer_si_possible() {
  if (nombre > 0 && Serial.availableForWrite() >= 32) {
    const Echantillon &e = tampon[lecture];
    char ligne[32];
    int n = snprintf(ligne, sizeof(ligne), "%lu,%u,%u,%u\n",
                     (unsigned long)e.t_us, e.v[0], e.v[1], e.v[2]);
    Serial.write((const uint8_t *)ligne, n);
    lecture = (lecture + 1) % TAILLE_TAMPON;
    nombre--;
  }
}

void signaler_fin() {
  if (fin_a_signaler && nombre == 0 && Serial.availableForWrite() >= 40) {
    Serial.print(F("#STOP,perdus="));
    Serial.println(perdus);
    fin_a_signaler = false;
  }
}

//declencher = true  : trigger 5 V + acquisition au meme instant
//declencher = false : acquisition seule
void demarrer(bool declencher) {
  if (en_cours || (declencher && trigger_actif)) {
    Serial.println(F("#ERR,deja en cours"));
    return;
  }
  nombre = 0;
  ecriture = 0;
  lecture = 0;
  perdus = 0;
  Serial.println(F("#START"));
  if (declencher) {
    digitalWrite(PIN_TRIG_A, HIGH);      //front montant du trigger
    digitalWrite(PIN_TRIG_B, HIGH);
    trigger_actif = true;
    fin_trigger_ms = millis() + DUREE_TRIGGER_MS;
  }
  t0_us = micros();                      //temps 0 = front montant du trigger
  prochain_us = t0_us;
  en_cours = true;
}

void arreter() {
  if (!en_cours) {
    return;
  }
  en_cours = false;
  fin_a_signaler = true;                 //#STOP est envoye quand le tampon est vide
}

// Coupe le trigger a la fin de DUREE_TRIGGER_MS, sans bloquer l'acquisition
void gerer_trigger() {
  if (trigger_actif && (long)(millis() - fin_trigger_ms) >= 0) {
    digitalWrite(PIN_TRIG_A, LOW);
    digitalWrite(PIN_TRIG_B, LOW);
    trigger_actif = false;
  }
}

void traiter_commande(const char *s) {
  switch (s[0]) {
    case 'F': {
      if (en_cours) {
        Serial.println(F("#ERR,arreter avant de changer la frequence"));
        return;
      }
      long f = constrain(atol(s + 1), FREQ_MIN, FREQ_MAX);
      periode_us = 1000000UL / f;
      Serial.print(F("#OK,F="));
      Serial.println(f);                 //frequence reellement appliquee
      break;
    }
    case 'g':
      demarrer(true);
      break;
    case 'S':
      demarrer(false);
      break;
    case 'X':
      arreter();
      break;
    default:
      Serial.println(F("#ERR,commande inconnue"));
  }
}

void lire_commandes() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == 'g' && n_commande == 0) {
      demarrer(true);                    //'g' seul : declenchement immediat, sans attendre \n
    } else if (c == '\n' || c == '\r') {
      if (n_commande > 0) {
        commande[n_commande] = '\0';
        traiter_commande(commande);
        n_commande = 0;
      }
    } else if (n_commande < sizeof(commande) - 1) {
      commande[n_commande++] = c;
    }
  }
}

void setup() {
  Serial.begin(250000);                  //identique a BAUD dans le script Python
  pinMode(PIN_TRIG_A, OUTPUT);
  pinMode(PIN_TRIG_B, OUTPUT);
  digitalWrite(PIN_TRIG_A, LOW);         //repos a 0 V
  digitalWrite(PIN_TRIG_B, LOW);
}

void loop() {
  lire_commandes();
  gerer_trigger();
  //comparaison signee : reste correcte quand micros() repasse a zero
  if (en_cours && (long)(micros() - prochain_us) >= 0) {
    echantillonner();
    prochain_us += periode_us;
  }
  envoyer_si_possible();
  signaler_fin();
}
