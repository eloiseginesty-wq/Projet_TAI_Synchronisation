import serial #penser à faire un "pip install pyserial" sur le terminal
import time

PORT = "COM7" #changez selon le port de l'ordi
VITESSE = 9600

with serial.Serial(PORT, VITESSE, timeout=1) as arduino:
    time.sleep(2)            # la Uno redémarre à l'ouverture du port : on attend
    arduino.write(b"g")      # envoie la lettre g
    print("Trigger envoyé")