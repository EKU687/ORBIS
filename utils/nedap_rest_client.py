import base64

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


class NedapRestClient:
    """Client REST AEOS v2.0 (/aeosrs) — commandes d'ouverture de portes
    (provide-access), non disponibles en SOAP.

    Authentification (testée OK le 2026-12-08 contre srv-ctrlacces) :
    le serveur répond `WWW-Authenticate: Custom-Basic realm="AeosWebApp"`.
    Il faut donc l'en-tête `Authorization: Custom-Basic base64(user:pass)`
    (le schéma `Basic` classique est refusé : 401 ERR_LOGIN_FAILED).

    Une première requête GET authentifiée établit la session REST
    (cookies JSESSIONID path=/aeosrs + XSRF-TOKEN). Le PUT d'action exige
    ensuite l'en-tête `x-xsrf-token` égal au cookie XSRF-TOKEN.
    """

    def __init__(
        self,
        host=None,
        port=8443,
        username=None,
        password=None,
    ):
        if not username or not password:
            raise ValueError(
                "Identifiants REST AEOS requis (secrets AEOS_REST_USER / AEOS_REST_PASS)"
            )
        self.base_url = f"https://{host}:{port}/aeosrs"
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.session = requests.Session()
        self.session.verify = False
        token = base64.b64encode(
            f"{username}:{password}".encode("utf-8")
        ).decode("utf-8")
        self.session.headers.update(
            {
                "Authorization": f"Custom-Basic {token}",
                "Accept": "application/json, text/plain, */*",
                "X-Requested-With": "XMLHttpRequest",
            }
        )
        self._authed = False

    def authenticate(self) -> bool:
        """Établit la session REST (cookies JSESSIONID + XSRF-TOKEN)."""
        try:
            r = self.session.get(f"{self.base_url}/2.0/entrances", timeout=8)
            if r.status_code == 200:
                self._authed = True
                return True
            print(
                f"⚠️ [REST] auth Custom-Basic rejetée (HTTP {r.status_code}) :"
                f" {r.text[:120]}"
            )
            self._authed = False
            return False
        except Exception as e:
            print(f"❌ [REST] erreur de connexion : {e}")
            self._authed = False
            return False

    def unlock_entrance(self, entrance_id: int = 104) -> bool:
        """Déclenche le déverrouillage à distance de l'entrée (ex: 105 = DINUM D3)."""
        url = f"{self.base_url}/2.0/entrances/actions/provide-access"
        payload = {"content": {"entrances": [entrance_id]}, "type": None}

        for tentative in range(2):
            if not self._authed and not self.authenticate():
                return False
            headers = {"Content-Type": "application/json"}
            xsrf = self.session.cookies.get("XSRF-TOKEN")
            if xsrf:
                headers["x-xsrf-token"] = xsrf
            try:
                response = self.session.put(
                    url, json=payload, headers=headers, timeout=8
                )
            except Exception as e:
                print(f"❌ [REST] Erreur lors de l'envoi de la commande : {e}")
                return False

            if response.status_code == 401:
                body = response.text[:160]
                print(f"🔒 [REST] 401 sur provide-access : {body}")
                # session expirée / max logins : on ré-authentifie une fois
                self._authed = False
                if tentative == 0:
                    continue
                return False

            if response.status_code in [200, 204]:
                try:
                    data = response.json()
                except Exception:
                    return True
                if data.get("content", {}).get("nrSuccessful", 0) > 0:
                    return True
                print(
                    f"⚠️ [REST] provide-access sans succès : {response.text[:200]}"
                )
                return False

            print(
                f"⚠️ [REST] Erreur de déverrouillage (HTTP {response.status_code})"
                f" : {response.text[:200]}"
            )
            return False
        return False
