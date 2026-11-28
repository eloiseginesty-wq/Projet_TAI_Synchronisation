const int PIN_A = 7;      // vers le module relais n°1
const int PIN_B = 8;      // vers le module relais n°2
const int DUREE_MS = 5000;

void setup() {
  pinMode(PIN_A, OUTPUT);
  pinMode(PIN_B, OUTPUT);
  digitalWrite(PIN_A, LOW);   // repos à 0 V
  digitalWrite(PIN_B, LOW);
  Serial.begin(9600);
}

void loop() {
  if (Serial.available() && Serial.read() == 'g') {
    digitalWrite(PIN_A, HIGH);
    digitalWrite(PIN_B, HIGH);
    delay(DUREE_MS);
    digitalWrite(PIN_A, LOW);
    digitalWrite(PIN_B, LOW);
  }
}