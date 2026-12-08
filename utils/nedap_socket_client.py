import socket
import time

import streamlit as st


class NedapSocketClient:
    """Client Socket AEOS (AEOS Socket Interface, port 8035 par défaut).

    Utilisé pour les commandes matérielles (ouverture de porte), non
    disponibles en SOAP. Protocole : après `login(user, pass);`, on agit par
    affectation de propriété : `<HostName>:<NomAP>.unlock = true;` puis
    `= false;` après la durée voulue.
    """

    DEFAULT_PORT = 8035

    def __init__(
        self,
        host: str = None,
        port: int = None,
        username: str = None,
        password: str = None,
    ):
        self.host = host or st.secrets.get("NEDAP_HOST", "srv-ctrlacces")
        self.port = int(port or st.secrets.get("AEOS_SOCKET_PORT", self.DEFAULT_PORT))
        self.username = username or st.secrets.get("NEDAP_USER")
        self.password = password or st.secrets.get("NEDAP_PASS")

    def _send(self, sock, command: str) -> str:
        """Envoie une commande terminée par ';' et lit la réponse."""
        if not command.endswith(";"):
            command += ";"
        sock.sendall((command + "\r\n").encode("utf-8"))
        time.sleep(0.4)
        try:
            return sock.recv(4096).decode("utf-8", errors="replace").strip()
        except socket.timeout:
            return ""

    def _connect_login(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(6.0)
        sock.connect((self.host, self.port))
        resp = self._send(sock, f"login({self.username}, {self.password})")
        if "connected" not in resp.lower():
            sock.close()
            raise ConnectionError(f"Login socket AEOS refusé : {resp[:120]}")
        return sock

    def unlock_access_point(self, target: str, duration_seconds: int = 5) -> bool:
        """Déverrouille temporairement un AccessPoint.

        :param target: chaîne '<HostName>:<Nom AP>' (ex: 'dtsi-aepu-4-0:DINUM D3')
        :param duration_seconds: durée du déverrouillage (impulsion)
        """
        try:
            sock = self._connect_login()
        except Exception as e:
            print(f"❌ [NedapSocket] {e}")
            return False

        try:
            r1 = self._send(sock, f"{target}.unlock = true")
            print(f"📡 [NedapSocket] {target}.unlock = true -> {r1}")
            ok = r1.strip().lower().startswith("true")
            if duration_seconds and duration_seconds > 0:
                time.sleep(duration_seconds)
            r2 = self._send(sock, f"{target}.unlock = false")
            print(f"📡 [NedapSocket] {target}.unlock = false -> {r2}")
            self._send(sock, "logout")
            sock.close()
            return ok
        except Exception as e:
            print(f"❌ [NedapSocket] erreur unlock {target} : {e}")
            try:
                sock.close()
            except Exception:
                pass
            return False
