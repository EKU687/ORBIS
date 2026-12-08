import time

import requests
from requests.auth import HTTPBasicAuth
import urllib3
from zeep import Client
from zeep.transports import Transport
from zeep.helpers import serialize_object
from datetime import datetime, timedelta

import pandas as pd
import streamlit as st

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


class NedapClient:
    """Client d'intégration SOAP pour le système de contrôle d'accès Nedap AEOS."""

    def __init__(
        self,
        host: str = None,
        port: str = None,
        username: str = None,
        password: str = None,
    ):
        self.host = host or st.secrets.get("NEDAP_HOST", "srv-ctrlacces")
        self.port = port or st.secrets.get("NEDAP_PORT", "8443")
        self.username = username or st.secrets.get("NEDAP_USER")
        self.password = password or st.secrets.get("NEDAP_PASS")

        if not self.username or not self.password:
            raise ValueError("Identifiants Nedap introuvables dans secrets.toml")

        self.wsdl_url = f"https://{self.host}:{self.port}/aeosws?wsdl"

        self.session = requests.Session()
        self.session.verify = False
        self.session.auth = HTTPBasicAuth(self.username, self.password)
        self.transport = Transport(session=self.session, timeout=10)

        self.client = Client(wsdl=self.wsdl_url, transport=self.transport)

        # Caches internes (5 min) pour éviter de solliciter AEOS à chaque rerun
        self._persons_cache = None  # (timestamp, liste Person)
        self._ap_cache = None       # (timestamp, liste AccessPoint)
        self._rest_client = None    # client REST réutilisé (évite ERR_MAX_LOGINS_REACHED)

    def _get_rest_client(self):
        """Client REST AEOS mis en cache : une seule session par process."""
        if self._rest_client is None:
            from utils.nedap_rest_client import NedapRestClient

            rest_user = st.secrets.get("AEOS_REST_USER", self.username)
            rest_pass = st.secrets.get("AEOS_REST_PASS", self.password)
            self._rest_client = NedapRestClient(
                host=self.host,
                port=int(self.port),
                username=rest_user,
                password=rest_pass,
            )
        return self._rest_client

        # Inspection automatique au démarrage dans la console
        self.inspect_wsdl_methods()

    def inspect_wsdl_methods(self):
        """Affiche dans la console toutes les méthodes exposées par ce serveur Nedap AEOS."""
        print("\n=== 🔍 MÉTHODES WSDL DISPONIBLES SUR CETTE INSTANCE AEOS ===")
        try:
            for service in self.client.wsdl.services.values():
                for port in service.ports.values():
                    for op_name in port.binding._operations.keys():
                        print(f" -> {op_name}")
            print("=========================================================\n")
        except Exception as e:
            print(f"Erreur lors de l'inspection WSDL : {e}")

    def get_version(self) -> dict:
        """Récupère la version d'AEOS."""
        return serialize_object(self.client.service.getVersion(""))

    def get_recent_events(self, days: int = 1, max_results: int = 150) -> list:
        """Récupère les événements récents sous forme de liste de dictionnaires."""
        from_date = (datetime.now() - timedelta(days=days)).replace(microsecond=0)

        event_search = {"FromDateTime": from_date}
        search_range = {"startRecordNo": 0, "nrOfRecords": max_results}

        response = self.client.service.findEvent(
            EventSearch=event_search, SearchRange=search_range
        )

        data = serialize_object(response)
        return data.get("Event", []) if data else []

    def get_available_sites(self, days: int = 2) -> list:
        """Extrait tous les préfixes de sites disponibles."""
        known_sites = {"DSF", "DTSI", "GBVILLE", "STN"}

        try:
            raw_events = self.get_recent_events(days=days, max_results=300)
            ignored_hosts = ["srv-ctrlacces", "srv", "localhost"]

            for ev in raw_events:
                host_name = str(ev.get("HostName", "")).strip().lower()

                if host_name and host_name not in ignored_hosts:
                    if "-" in host_name:
                        site_prefix = host_name.split("-")[0].strip()
                        if site_prefix:
                            known_sites.add(site_prefix.upper())

        except Exception as e:
            print(f"[NedapClient] Info détection sites : {e}")

        return sorted(list(known_sites))

    def get_events_dataframe(
        self, site_prefix: str = None, days: int = 1, max_results: int = 150
    ) -> pd.DataFrame:
        """Retourne tous les franchissements de badge sur le site sélectionné."""
        raw_events = self.get_recent_events(days=days, max_results=max_results)
        if not raw_events:
            return pd.DataFrame()

        badge_keywords = [
            "badge",
            "access",
            "denied",
            "noaccess",
            "refused",
            "refus",
            "carrier",
            "entry",
            "exit",
        ]

        filtered_events = []
        target_site = (
            site_prefix.strip().lower()
            if site_prefix and site_prefix != "Tous"
            else None
        )

        for ev in raw_events:
            event_type = str(
                ev.get("EventTypeName", "") or ev.get("EventName", "")
            ).lower()
            host_name = str(ev.get("HostName", "")).strip().lower()

            is_badge_event = any(kw in event_type for kw in badge_keywords)
            ev_site = host_name.split("-")[0].strip() if "-" in host_name else host_name

            matches_site = True
            if target_site:
                matches_site = ev_site == target_site

            if is_badge_event and matches_site:
                filtered_events.append(ev)

        if not filtered_events:
            return pd.DataFrame()

        df = pd.DataFrame(filtered_events)

        df["Timestamp"] = df.get("DateTime", "N/A")
        df["EventName"] = df.get("EventTypeName", "Badgage")
        df["HostName"] = df.get("HostName", "N/A")
        df["DoorName"] = df.get("AccesspointName", "N/A")
        df["PersonName"] = df.get("CarrierFullName", "Inconnu")
        df["BadgeNumber"] = df.get("Identifier", "Non renseigné")

        if "CarrierId" not in df.columns:
            df["CarrierId"] = df.get("CarrierID", None)

        if "DateTime" in df.columns:
            df["DateTime_dt"] = pd.to_datetime(df["DateTime"], errors="coerce")
            df = df.sort_values(by="DateTime_dt", ascending=False).reset_index(
                drop=True
            )
            df = df.drop(columns=["DateTime_dt"])

        return df

    def _list_all_persons(self, force: bool = False) -> list:
        """Liste paginée de TOUTES les personnes AEOS via findPerson(PersonInfo={}).

        findPerson exige un élément PersonInfo (un appel sans PersonInfo lève
        une ValidationError) ; on pagine par SearchRange jusqu'à épuisement.
        """
        if (
            not force
            and self._persons_cache
            and time.time() - self._persons_cache[0] < 300
        ):
            return self._persons_cache[1]

        persons = []
        try:
            start, page = 0, 200
            while True:
                response = self.client.service.findPerson(
                    PersonInfo={},
                    SearchRange={"startRecordNo": start, "nrOfRecords": page},
                )
                if not response:
                    break
                data = serialize_object(response)
                batch = (
                    data.get("Person", []) if isinstance(data, dict) else (data or [])
                )
                if not isinstance(batch, list):
                    batch = [batch]
                if not batch:
                    break
                persons.extend(batch)
                if len(batch) < page:
                    break
                start += page
        except Exception as e:
            print(f"[NedapClient] Erreur findPerson paginé : {e}")

        self._persons_cache = (time.time(), persons)
        print(f"[NedapClient] Annuaire AEOS : {len(persons)} personne(s)")
        return persons

    def _list_access_points(self, force: bool = False) -> list:
        """Liste paginée de tous les AccessPoints (portes) avec leur EntranceId."""
        if not force and self._ap_cache and time.time() - self._ap_cache[0] < 300:
            return self._ap_cache[1]

        aps = []
        try:
            response = self.client.service.findAccessPoint(
                AccessPointInfo={},
                SearchRange={"startRecordNo": 0, "nrOfRecords": 500},
            )
            if response:
                data = serialize_object(response)
                items = (
                    data.get("AccessPoint", [])
                    if isinstance(data, dict)
                    else (data or [])
                )
                if not isinstance(items, list):
                    items = [items]
                aps = items
        except Exception as e:
            print(f"[NedapClient] Erreur findAccessPoint : {e}")

        self._ap_cache = (time.time(), aps)
        return aps

    def resolve_entrance_id(
        self,
        door_name: str = None,
        access_point_id: int = None,
        door_code: str = None,
    ):
        """Résout l'EntranceId REST d'une porte via SOAP findAccessPoint.

        Matching par Id d'AccessPoint, puis par nom exact, puis par nom partiel.
        """
        aps = self._list_access_points()
        if access_point_id is not None:
            for ap in aps:
                if ap.get("Id") == access_point_id:
                    return ap.get("EntranceId")
        if door_name:
            cible = door_name.strip().lower()
            for ap in aps:
                if str(ap.get("Name", "")).strip().lower() == cible:
                    return ap.get("EntranceId")
            for ap in aps:
                if cible in str(ap.get("Name", "")).lower():
                    return ap.get("EntranceId")
        return None

    def search_agents(self, query: str = "") -> list:
        """Recherche d'agents dans l'annuaire AEOS (paginé, tous les effectifs)
        ou, en repli, depuis le flux d'événements."""

        results = []
        for p in self._list_all_persons():
            last_name = p.get("LastName", "") or ""
            first_name = p.get("FirstName", "") or ""
            full_name = f"{last_name}, {first_name}".strip(", ")
            if not full_name:
                continue
            cid = p.get("Id")
            badge = p.get("PersonnelNo") or p.get("UnitId") or ""

            if not query or query.lower() in full_name.lower():
                results.append(
                    {
                        "carrier_id": cid,
                        "agent_name": full_name,
                        "badge_number": str(badge) if badge else "N/A",
                    }
                )

        if not results:
            df = self.get_events_dataframe(max_results=300)
            if not df.empty and "PersonName" in df.columns:
                unique_agents = df[
                    ["PersonName", "BadgeNumber", "CarrierId"]
                ].drop_duplicates(subset=["PersonName"])
                for _, row in unique_agents.iterrows():
                    p_name = str(row.get("PersonName", "Inconnu"))
                    if not query or query.lower() in p_name.lower():
                        results.append(
                            {
                                "carrier_id": row.get("CarrierId"),
                                "agent_name": p_name,
                                "badge_number": str(row.get("BadgeNumber", "N/A")),
                            }
                        )

        # Dédoublonnage par carrier_id (ou nom)
        seen = set()
        dedup = []
        for r in results:
            key = r["carrier_id"] or r["agent_name"]
            if key not in seen:
                seen.add(key)
                dedup.append(r)

        return sorted(dedup, key=lambda x: x["agent_name"])

    def resolve_socket_target(
        self, door_name: str = None, access_point_id: int = None
    ):
        """Cible Socket AEOS d'une porte : '<HostName>:<Nom AP>' (ex: 'dtsi-aepu-4-0:DINUM D3')."""
        for ap in self._list_access_points():
            if access_point_id is not None and ap.get("Id") == access_point_id:
                return f"{ap.get('HostName')}:{ap.get('Name')}"
        if door_name:
            cible = door_name.strip().lower()
            for ap in self._list_access_points():
                nom = str(ap.get("Name", "")).strip().lower()
                if nom == cible or cible in nom:
                    return f"{ap.get('HostName')}:{ap.get('Name')}"
        return None

    def unlock_door(
        self,
        door_id: int = None,
        door_code: str = None,
        door_name: str = None,
        duration_seconds: int = 5,
    ) -> bool:
        """Ouvre une porte à distance.

        Le WSDL SOAP n'expose AUCUNE opération d'ouverture de porte (vérifié :
        201 opérations, seule openLocker existe pour les casiers). La commande
        passe par l'API REST v2.0 :
            PUT /aeosrs/2.0/entrances/actions/provide-access
            {"content": {"entrances": [<EntranceId>]}, "type": null}
        L'EntranceId est résolu via SOAP findAccessPoint (par nom ou Id d'AP).

        Credentials REST : secrets AEOS_REST_USER / AEOS_REST_PASS
        (fallback NEDAP_USER / NEDAP_PASS). Si AEOS renvoie 401
        (ERR_LOGIN_FAILED), le compte n'a pas le droit REST "provide-access".

        Repli : Socket AEOS (port 8035). Attention : sur ce serveur (AEOS
        2023.2), une affectation `<HostName>:<NomAP>.unlock = true;` répond
        `true` quel que soit le contenu (le socket accepte n'importe quelle
        propriété, sans effet physique) — le socket n'est donc utilisé que
        si la voie REST est injoignable (erreur réseau), jamais après un 401.
        """
        # --- 1. Voie principale : REST provide-access ---
        entrance_id = self.resolve_entrance_id(
            door_name=door_name, access_point_id=door_id, door_code=door_code
        )
        if entrance_id is None:
            print(
                f"🔑 [unlock] EntranceId introuvable pour door_id={door_id}"
                f" code={door_code} name={door_name}"
            )
            return False

        print(
            f"🔑 [unlock] provide-access entrance_id={entrance_id}"
            f" (porte {door_name or door_code or door_id})"
        )
        try:
            rest = self._get_rest_client()
            ok = rest.unlock_entrance(int(entrance_id))
            print(f"🔑 [unlock] résultat REST entrance={entrance_id} : {ok}")
            return bool(ok)
        except Exception as e:
            print(f"⚠️ [unlock] REST injoignable ({e}) -> repli socket")

        # --- 2. Repli socket (uniquement si REST injoignable) ---
        target = self.resolve_socket_target(
            door_name=door_name, access_point_id=door_id
        )
        if target:
            try:
                from utils.nedap_socket_client import NedapSocketClient

                sock_client = NedapSocketClient(
                    host=self.host,
                    port=int(st.secrets.get("AEOS_SOCKET_PORT", 8035)),
                    username=self.username,
                    password=self.password,
                )
                if sock_client.unlock_access_point(
                    target, duration_seconds=duration_seconds
                ):
                    print(
                        f"🔓 [unlock] {target} déverrouillée"
                        f" {duration_seconds}s (socket)"
                    )
                    return True
                print(f"⚠️ [unlock] socket a répondu échec pour {target}")
            except Exception as e:
                print(f"⚠️ [unlock] socket KO pour {target} : {e}")
        return False
