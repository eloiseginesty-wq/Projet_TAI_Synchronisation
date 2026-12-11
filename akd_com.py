"""
Communication avec un variateur Kollmorgen AKD par Ethernet (Telnet, port 23),
comme le Terminal de WorkBench.

Exemple :
    from akd_com import AKD
    with AKD("192.168.0.10") as drv:
        drv.configurer_pause(0, 1, 3000)   # pause de 3 s entre tâche 0 et 1
        drv.lancer_tache(0)
"""

import socket
import time

IAC, DONT, DO, WONT, WILL, SB, SE = 255, 254, 253, 252, 251, 250, 240
PROMPT = b"-->"


class AKDError(Exception):
    pass


class AKD:
    def __init__(self, ip, port=23, timeout=3.0):
        self.ip, self.port, self.timeout = ip, port, timeout
        self.sock = None

    # ---------- connexion ----------
    def connect(self):
        self.sock = socket.create_connection((self.ip, self.port), self.timeout)
        self.sock.settimeout(self.timeout)
        self._lire_jusqu_au_prompt()          # vide le message d'accueil

    def close(self):
        if self.sock:
            self.sock.close()
            self.sock = None

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, *exc):
        self.close()

    # ---------- bas niveau ----------
    def _filtrer_telnet(self, data):
        """Retire les séquences de négociation Telnet et y répond par un refus."""
        out = bytearray()
        i = 0
        while i < len(data):
            b = data[i]
            if b != IAC:
                out.append(b)
                i += 1
                continue
            cmd = data[i + 1] if i + 1 < len(data) else None
            if cmd in (DO, DONT, WILL, WONT) and i + 2 < len(data):
                opt = data[i + 2]
                if cmd == DO:
                    self.sock.sendall(bytes([IAC, WONT, opt]))
                elif cmd == WILL:
                    self.sock.sendall(bytes([IAC, DONT, opt]))
                i += 3
            elif cmd == SB:
                fin = data.find(bytes([IAC, SE]), i)
                i = len(data) if fin < 0 else fin + 2
            else:
                i += 2
        return bytes(out)

    def _lire_jusqu_au_prompt(self):
        buf = b""
        fin = time.time() + self.timeout
        while PROMPT not in buf:
            if time.time() > fin:
                raise AKDError("Pas de réponse du variateur (prompt '-->' non reçu).")
            try:
                morceau = self.sock.recv(4096)
            except socket.timeout:
                continue
            if not morceau:
                raise AKDError("Connexion fermée par le variateur.")
            buf += self._filtrer_telnet(morceau)
        return buf.decode("ascii", errors="replace")

    # ---------- commandes ----------
    def envoyer(self, commande):
        """Envoie une commande et renvoie la réponse (sans écho ni prompt)."""
        self.sock.sendall(commande.encode("ascii") + b"\r\n")
        brut = self._lire_jusqu_au_prompt()
        lignes = [l.strip() for l in brut.replace("\r", "\n").split("\n")]
        lignes = [l for l in lignes if l and l != commande and not l.startswith("-->")]
        reponse = "\n".join(lignes)
        if "error" in reponse.lower():
            raise AKDError(f"{commande} -> {reponse}")
        return reponse

    def lire_entier(self, commande):
        rep = self.envoyer(commande)
        for ligne in reversed(rep.split("\n")):
            try:
                return int(float(ligne.split()[-1]))
            except (ValueError, IndexError):
                continue
        raise AKDError(f"Réponse non numérique pour {commande} : {rep!r}")

    # ---------- motion tasks ----------
    def configurer_pause(self, tache, suivante, delai_ms):
        """
        Règle la tâche `tache` pour lancer `suivante` après `delai_ms` ms.
        Même séquence que dans le Terminal de WorkBench :
        MT.NUM / MT.LOAD / MT.CNTL / MT.MTNEXT / MT.TNEXT / MT.SET
        """
        if not 0 <= delai_ms <= 65535:
            raise ValueError("MT.TNEXT doit être entre 0 et 65535 ms")
        self.envoyer(f"MT.NUM {tache}")
        self.envoyer("MT.LOAD")
        cntl = self.lire_entier("MT.CNTL")
        # bits 5 à 9 = 00001 : "enchaîner après le délai MT.TNEXT"
        cntl = (cntl & ~0x3E0) | 0x20
        self.envoyer(f"MT.CNTL {cntl}")
        self.envoyer(f"MT.MTNEXT {suivante}")
        self.envoyer(f"MT.TNEXT {delai_ms}")
        self.envoyer("MT.SET")

    def configurer_cycle(self, premiere, derniere, delai_ms):
        """Pause entre chaque tâche de `premiere` à `derniere` (la dernière n'enchaîne pas)."""
        for n in range(premiere, derniere):
            self.configurer_pause(n, n + 1, delai_ms)

    def lancer_tache(self, numero):
        self.envoyer(f"MT.MOVE {numero}")

    def sauvegarder(self):
        """Enregistre en mémoire non volatile (DRV.NVSAVE 1)."""
        self.envoyer("DRV.NVSAVE 1")
