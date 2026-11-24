# =========================================================================
# MODULE : MESSAGERIE INTERNE & ÉCHANGES (views/discussion.py)
# Description : Canal de communication asynchrone sécurisé inter-sites
#               avec ciblage précis par site et par destinataire.
# =========================================================================
import datetime
from pathlib import Path
import sys
import zoneinfo
import streamlit as st

# --- FIX DES CHEMINS ---
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.append(str(ROOT_DIR))

from utils.db_client import supabase

TZ_NC = zoneinfo.ZoneInfo("Pacific/Noumea")


def get_now_nc() -> datetime.datetime:
    """Retourne la date et l'heure actuelles en Nouvelle-Calédonie."""
    return datetime.datetime.now(TZ_NC)


def formatter_horodatage_nc(iso_str: str) -> str:
    """Formate une date ISO BDD en format francophone lisible (DD/MM/YYYY à HH:MM)."""
    if not iso_str:
        return "--/--/---- --:--"
    try:
        dt = datetime.datetime.fromisoformat(str(iso_str))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        dt_nc = dt.astimezone(TZ_NC)
        return dt_nc.strftime("%d/%m/%Y à %H:%M")
    except Exception:
        return str(iso_str)


def fetch_sites_liste() -> list[str]:
    """Récupère la liste des sites actifs depuis Supabase."""
    try:
        res = (
            supabase.table("Sites")
            .select("nom_site")
            .eq("actif", True)
            .order("nom_site")
            .execute()
        )
        sites = [row["nom_site"] for row in (res.data or []) if row.get("nom_site")]
        return sites if sites else ["DINUM", "SITE DOUMER", "SITE OUEMO"]
    except Exception:
        return ["DINUM", "SITE DOUMER", "SITE OUEMO"]


# Cloisonnement multisite : seuls ces rôles peuvent voir/envoyer hors de leur site
ROLES_MULTI_SITES = ["CHARGE_SURETE", "ADMIN", "COS", "SUPER_ADMIN"]
# Rôles pouvant être destinataires d'un message privé
ROLES_DESTINATAIRES = ["AGENT_SECU", "HABI_ORBIS"]


def fetch_site_code(site_nom: str) -> str:
    """Retourne le code_site (ex: DOUMER) d'un site à partir de son nom_site."""
    try:
        res = (
            supabase.table("Sites")
            .select("code_site")
            .eq("nom_site", site_nom)
            .execute()
        )
        if res.data:
            return str(res.data[0].get("code_site") or site_nom).strip().upper()
    except Exception as err:
        print(f"⚠️ Erreur chargement code site {site_nom} : {err}")
    return str(site_nom).strip().upper()


def fetch_site_uuid(site_nom: str):
    """Retourne l'UUID (Sites.id) d'un site à partir de son nom_site."""
    try:
        res = (
            supabase.table("Sites").select("id").eq("nom_site", site_nom).execute()
        )
        if res.data:
            return res.data[0].get("id")
    except Exception:
        pass
    return None


def fetch_utilisateurs_par_site(site_nom: str) -> list[dict]:
    """Utilisateurs (AGENT_SECU & HABI_ORBIS) rattachés à UN seul site.

    Cloisonnement multisite (25/11) : filtre sur site_defaut == nom du site
    OU service commençant par le code_site (ex: DPCI-*, DOUMER-*).
    Retourne une liste de dicts {id, nom, login} (id pour l'adressage par id).
    """
    code_site = fetch_site_code(site_nom)
    site_nom_u = str(site_nom).strip().upper()
    agents: list[dict] = []
    try:
        res_users = (
            supabase.table("Utilisateur")
            .select("id, nom, login, role, service, site_defaut")
            .in_("role", ROLES_DESTINATAIRES)
            .order("nom")
            .execute()
        )
        for u in res_users.data or []:
            u_site = str(u.get("site_defaut") or "").strip().upper()
            u_serv = str(u.get("service") or "").strip().upper()
            match_site = u_site == site_nom_u
            match_service = bool(code_site) and u_serv.startswith(code_site)
            if not (match_site or match_service):
                continue
            nom_agent = str(u.get("nom") or u.get("login") or "").strip().upper()
            if nom_agent and all(a["nom"] != nom_agent for a in agents):
                agents.append(
                    {
                        "id": u.get("id"),
                        "nom": nom_agent,
                        "login": str(u.get("login") or "").strip().lower(),
                    }
                )
    except Exception as err:
        print(f"⚠️ Erreur chargement Utilisateur : {err}")
    return agents


@st.cache_data(ttl=300)
def fetch_superviseurs() -> tuple[set, set, list]:
    """Profils à droits étendus (ROLES_MULTI_SITES) : (ids, noms MAJ, liste {id, nom, role})."""
    ids: set = set()
    noms: set = set()
    liste: list = []
    try:
        res = (
            supabase.table("Utilisateur")
            .select("id, nom, role")
            .in_("role", ROLES_MULTI_SITES)
            .execute()
        )
        for u in res.data or []:
            if u.get("id") is not None:
                ids.add(u["id"])
            n = str(u.get("nom") or "").strip().upper()
            if n:
                noms.add(n)
                liste.append(
                    {"id": u.get("id"), "nom": n, "role": str(u.get("role") or "").upper()}
                )
    except Exception as err:
        print(f"⚠️ Erreur chargement superviseurs : {err}")
    return ids, noms, liste


def build_recipient_options(user_nom: str, agents: list, superviseurs: list):
    """Options du select 'Destinataire' + map label -> objet.

    Cloisonnement multisite (25/11) : un agent ne voit que les agents de SON site,
    + les superviseurs (COS / ADMIN / CHARGE_SURETE / SUPER_ADMIN) qui sont
    l'exception cross-site (ils peuvent interagir avec tout le monde),
    + les pseudo-destinataires TOUS et ADMIN_SURETE.
    Retourne (options: list[str], dest_map: dict label -> dict|str).
    """
    dest_map = {
        "TOUS (Diffusion Générale)": "TOUS",
        "🛡️ ADMIN / SURETE (Direction)": "ADMIN_SURETE",
    }
    for s in superviseurs:
        if s["nom"] != user_nom:
            label = f"🛡️ {s['nom']} ({s['role']})"
            dest_map[label] = {"id": s["id"], "nom": s["nom"]}
    for a in agents:
        if a["nom"] != user_nom:
            dest_map[a["nom"]] = a
    return list(dest_map.keys()), dest_map


def mc_discussion_has_id_columns() -> bool:
    """True si la migration multisite (site_uuid/expediteur_id/destinataire_id) est appliquée."""
    if "mc_disc_has_ids" in st.session_state:
        return st.session_state["mc_disc_has_ids"]
    try:
        supabase.table("mc_discussion").select(
            "site_uuid, expediteur_id, destinataire_id"
        ).limit(0).execute()
        ok = True
    except Exception:
        ok = False
    st.session_state["mc_disc_has_ids"] = ok
    return ok


def build_message_payload(site_nom, expediteur, destinataire, message, has_ids):
    """Payload d'insertion mc_discussion : champs legacy (noms) + ids si migration OK.

    expediteur: dict {id, nom} ; destinataire: dict {id, nom} OU 'TOUS'/'ADMIN_SURETE'.
    """
    if isinstance(destinataire, dict):
        dest_nom = str(destinataire.get("nom", "")).strip().upper()
        dest_id = destinataire.get("id")
    else:
        dest_nom = str(destinataire).strip().upper()
        dest_id = None
    if dest_nom in ("TOUS", "ADMIN_SURETE"):
        dest_id = None

    payload = {
        "site_id": site_nom,
        "expediteur_nom": str(expediteur.get("nom", "")).strip().upper(),
        "destinataire_nom": dest_nom,
        "message": message,
        "lu": False,
    }
    if has_ids:
        payload["site_uuid"] = fetch_site_uuid(site_nom)
        payload["expediteur_id"] = expediteur.get("id")
        payload["destinataire_id"] = dest_id
    return payload


def show():
    st.title("💬 Fil d'Échanges & Notes de Service")

    site_session = st.session_state.get("site_actif", "DINUM")
    user_info = st.session_state.get("user_profile", {"full_name": "Agent PC Security"})
    user_nom = str(user_info.get("full_name", "Agent PC")).strip().upper()
    role_user = str(user_info.get("role", "AGENT_SECU")).upper().strip()
    user_id = user_info.get("id")
    site_defaut_user = str(user_info.get("site_defaut", site_session)).upper().strip()

    # Droits étendus (vue cross-site) : PAR RÔLE UNIQUEMENT — plus de test sur le
    # nom (usurpation par homonymie supprimée, 25/11)
    est_multi_sites = (role_user in ROLES_MULTI_SITES) or (
        site_defaut_user in ["TOUS", "ALL"]
    )
    is_user_admin = est_multi_sites

    st.caption(
        f"Espace de communication sécurisé | Site actif : **{site_session}** | Connecté : **{user_nom}**"
    )

    liste_sites = fetch_sites_liste()

    # 1. FORMULAIRE D'ENVOI DE MESSAGE
    with st.container(border=True):
        st.markdown("**✍️ Transmettre une question ou un message ciblé :**")

        c_site, c_agent, c_msg = st.columns([1.5, 1.5, 3])

        idx_site = liste_sites.index(site_session) if site_session in liste_sites else 0

        with c_site:
            if est_multi_sites:
                # Profil à droits étendus (ADMIN / COS / CHARGE_SURETE...) : cross-site autorisé
                site_destinataire = st.selectbox(
                    "📍 Site destinataire :",
                    options=liste_sites,
                    index=idx_site,
                    key="select_site_dest",
                )
            else:
                # Cloisonnement multisite : un agent ne peut écrire QUE sur son site
                site_destinataire = st.selectbox(
                    "📍 Site destinataire :",
                    options=[site_session],
                    index=0,
                    disabled=True,
                    key="select_site_dest",
                    help="Profil standard : envoi limité à votre site de rattachement.",
                )

        liste_agents = fetch_utilisateurs_par_site(site_destinataire)
        sup_ids, sup_noms, sup_liste = fetch_superviseurs()
        options_destinataires, dest_map = build_recipient_options(
            user_nom, liste_agents, sup_liste
        )

        with c_agent:
            agent_destinataire = st.selectbox(
                "👤 Destinataire :",
                options=options_destinataires,
                key="select_agent_dest",
            )

        with c_msg:
            message_text = st.text_area(
                "Votre message :",
                placeholder="Ex: Concernant la ronde de 03:00...",
                height=80,
                key="input_text_msg",
            )

        if st.button("📤 Envoyer le message", type="primary", use_container_width=True):
            if message_text.strip():
                dest_obj = dest_map.get(agent_destinataire, agent_destinataire)
                if dest_obj == "TOUS":
                    dest_final = "TOUS"
                elif dest_obj == "ADMIN_SURETE":
                    dest_final = "ADMIN_SURETE"
                else:
                    dest_final = dest_obj["nom"]
                payload = build_message_payload(
                    site_destinataire,
                    {"id": user_id, "nom": user_nom},
                    dest_obj,
                    message_text.strip(),
                    mc_discussion_has_id_columns(),
                )
                try:
                    try:
                        supabase.table("mc_discussion").insert(payload).execute()
                    except Exception:
                        # Repli si la migration (colonnes *_id / site_uuid) n'est pas appliquée
                        legacy = {
                            k: payload[k]
                            for k in (
                                "site_id",
                                "expediteur_nom",
                                "destinataire_nom",
                                "message",
                                "lu",
                            )
                        }
                        supabase.table("mc_discussion").insert(legacy).execute()
                    st.toast(
                        f"Message transmis à **{dest_final}** sur **{site_destinataire}** !",
                        icon="✅",
                    )
                    st.rerun()
                except Exception as e:
                    st.error(f"❌ Erreur lors de l'envoi : {e}")
            else:
                st.warning("⚠️ Veuillez saisir un message avant d'envoyer.")

    st.markdown("---")

    # 2. FILTRES ET HISTORIQUE DES MESSAGES
    col_h_title, col_h_filter = st.columns([2, 1.5])
    with col_h_title:
        st.subheader(f"📜 Historique des messages — {site_session}")
    with col_h_filter:
        voir_tous_sites = st.checkbox(
            "🌐 Afficher tous les sites (Vue Supervision)",
            value=False,
            disabled=not is_user_admin,
            help="Réservé aux Administrateurs et Sûreté",
        )

    try:
        query = supabase.table("mc_discussion").select("*")
        if not voir_tous_sites:
            query = query.eq("site_id", site_session)

        res = query.order("created_at", desc=True).limit(50).execute()

        if res.data:
            nb_msg_affiches = 0
            ids_a_marquer_lus = []

            for msg in res.data:
                msg_id = msg.get("id")
                exp = str(msg.get("expediteur_nom", "INCONNU")).strip().upper()
                dest = str(msg.get("destinataire_nom", "TOUS")).strip().upper()
                est_lu = msg.get("lu", False)
                site_msg = msg.get("site_id", site_session)
                txt = msg.get("message", "")
                dt_str = formatter_horodatage_nc(msg.get("created_at"))

                # Règle de confidentialité (nom legacy + id si migration appliquée)
                est_pour_moi = (
                    (dest == user_nom)
                    or (dest == "TOUS")
                    or (dest == "ADMIN_SURETE" and est_multi_sites)
                    or (user_id is not None and msg.get("destinataire_id") == user_id)
                )
                est_de_moi = (exp == user_nom) or (
                    user_id is not None and msg.get("expediteur_id") == user_id
                )

                if is_user_admin or est_pour_moi or est_de_moi:
                    nb_msg_affiches += 1

                    if not est_lu and est_pour_moi and not est_de_moi and msg_id:
                        ids_a_marquer_lus.append(msg_id)

                    sup_ids, sup_noms, _sup_liste = fetch_superviseurs()
                    msg_from_admin = (exp in sup_noms) or (
                        msg.get("expediteur_id") in sup_ids
                    )
                    avatar_icon = "🛡️" if msg_from_admin else "👮‍♂️"

                    with st.chat_message(
                        "assistant" if msg_from_admin else "user", avatar=avatar_icon
                    ):
                        if dest == "TOUS":
                            badge_dest = "🌐 **Tous**"
                        elif dest == "ADMIN_SURETE":
                            badge_dest = "🔒 **@ADMIN / SÛRETÉ (Message Privé)**"
                        else:
                            badge_dest = (
                                f"🔒 **@{dest} (Message Privé)**"
                                if dest != user_nom
                                else f"➡️ **@{dest}**"
                            )

                        if is_user_admin and not est_pour_moi and not est_de_moi:
                            badge_dest += " *(👁️ Vue Supervision)*"

                        st.markdown(
                            f"**{exp}** ({site_msg}) {badge_dest}  \n"
                            f"<small style='color: #888;'>📅 {dt_str}</small>",
                            unsafe_allow_html=True,
                        )
                        st.write(txt)

            # Passage automatique en "lu = True"
            if ids_a_marquer_lus:
                try:
                    supabase.table("mc_discussion").update({"lu": True}).in_(
                        "id", ids_a_marquer_lus
                    ).execute()
                except Exception as err_lu:
                    print(f"Note mise à jour statut lu : {err_lu}")

            if nb_msg_affiches == 0:
                st.info("ℹ️ Aucun message vous concernant n'a été trouvé dans le fil.")
        else:
            st.info(
                f"ℹ️ Aucun message enregistré pour le moment pour le site {site_session}."
            )

    except Exception as e:
        st.error(f"❌ Erreur de chargement de la BDD : {e}")


if __name__ == "__main__":
    show()
