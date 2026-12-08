import streamlit as st
import sys
import os
import time
from datetime import datetime

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.append(ROOT_DIR)

from utils.nedap_client import NedapClient
from utils.nedap_photo import NedapPhotoService
from utils.supabase_consignes import (
    fetch_all_active_consignes_map,
    get_active_consigne,
    add_consigne,
    delete_consigne,
)

st.set_page_config(
    page_title="ORBIS - Hypervision",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# --- CSS THÈME SOMBRE PRO HYPERVISION ---
st.markdown(
    """
    <style>
        .stApp {
            background-color: #0b0d12 !important;
            color: #c9d1d9 !important;
        }
        
        .block-container {
            padding-top: 2.2rem !important;
            padding-bottom: 0rem !important;
            padding-left: 1.2rem !important;
            padding-right: 1.2rem !important;
        }

        .stExpander, div[data-testid="stForm"] {
            background-color: #161b22 !important;
            border: 1px solid #30363d !important;
            border-radius: 8px !important;
        }

        input, textarea, div[data-baseweb="select"] > div {
            background-color: #0d1117 !important;
            color: #f0f6fc !important;
            border: 1px solid #30363d !important;
            border-radius: 6px !important;
        }

        input::placeholder, textarea::placeholder {
            color: #8b949e !important;
        }

        [data-testid="stImage"] img {
            max-height: 175px !important;
            object-fit: contain !important;
            border-radius: 6px;
            border: 1px solid #30363d;
            box-shadow: 0 4px 12px rgba(0,0,0,0.5);
        }

        h1 { color: #f0f6fc !important; font-size: 1.6rem !important; margin-top: 0px !important; margin-bottom: 0.6rem !important; }
        h3 { color: #f0f6fc !important; font-size: 1.1rem !important; margin-top: 0px !important; margin-bottom: 0.2rem !important; }

        .log-box-side {
            background-color: #05070a;
            color: #00ff66;
            font-family: 'Courier New', Courier, monospace;
            padding: 10px;
            border-radius: 8px;
            height: 180px;
            overflow-y: auto;
            font-size: 0.81rem;
            line-height: 1.45;
            border: 1px solid #21262d;
            box-shadow: inset 0 0 10px rgba(0,0,0,0.8);
        }

        div[data-testid="stVerticalBlock"] div[data-testid="stButton"] button {
            background-color: #161b22 !important;
            color: #c9d1d9 !important;
            border: 1px solid #30363d !important;
            border-radius: 6px !important;
            text-align: left !important;
            font-size: 0.82rem !important;
        }

        div[data-testid="stVerticalBlock"] div[data-testid="stButton"] button:hover {
            border-color: #58a6ff !important;
            color: #58a6ff !important;
        }

        @keyframes instructionFlashDark {
            0% { background-color: #d9534f; color: #ffffff; box-shadow: 0 0 12px #d9534f; }
            50% { background-color: #800000; color: #ffffff; box-shadow: 0 0 25px #ff0000; }
            100% { background-color: #d9534f; color: #ffffff; box-shadow: 0 0 12px #d9534f; }
        }

        .instruction-banner-critical {
            animation: instructionFlashDark 0.9s infinite !important;
            padding: 10px 12px !important;
            border-radius: 6px !important;
            font-weight: bold !important;
            font-size: 0.95rem !important;
            text-align: center !important;
            margin-bottom: 12px !important;
        }

        .instruction-banner-ack {
            background-color: #481a1a !important;
            color: #f0f6fc !important;
            border: 1px solid #8e3333 !important;
            padding: 10px 12px !important;
            border-radius: 6px !important;
            font-weight: bold !important;
            font-size: 0.95rem !important;
            text-align: center !important;
            margin-bottom: 12px !important;
        }

        @keyframes alertRefusFlash {
            0% { background-color: #ff4b4b; color: #ffffff; box-shadow: 0 0 12px #ff4b4b; }
            50% { background-color: #7a0000; color: #ffffff; box-shadow: 0 0 25px #ff0000; }
            100% { background-color: #ff4b4b; color: #ffffff; box-shadow: 0 0 12px #ff4b4b; }
        }

        .banner-denied-critical {
            animation: alertRefusFlash 0.8s infinite !important;
            padding: 10px 12px !important;
            border-radius: 6px !important;
            font-weight: bold !important;
            font-size: 1rem !important;
            text-align: center !important;
            margin-bottom: 12px !important;
        }
    </style>
""",
    unsafe_allow_html=True,
)

st.title("🪪 Poste de Contrôle Hypervision — Temps Réel")

# --- INITIALISATION SESSION STATE ---
if "user_selected_idx" not in st.session_state:
    st.session_state.user_selected_idx = 0

if "acknowledged_events" not in st.session_state:
    st.session_state.acknowledged_events = set()

if "last_top_event_id" not in st.session_state:
    st.session_state.last_top_event_id = None


@st.cache_resource
def get_services():
    client = NedapClient()
    photo_srv = NedapPhotoService(client)
    return client, photo_srv


client_events, photo_service = get_services()
consignes_map = fetch_all_active_consignes_map()

DENIED_KEYWORDS = [
    "noaccess",
    "no_access",
    "denied",
    "refused",
    "refus",
    "interdit",
    "denial",
]

# LISTE DES PORTES DE COMMANDE À DISTANCE (ID & NOM AEOS)
# id = AccessPoint Id (SOAP), entrance_id = EntranceId (REST provide-access),
# code = Name de l'Entrance (SOAP findEntrance) — résolu le 2026-12-08 :
# C27 = AP 302 / entrance 104 / DINUM.C0.POR27 (bureau chargé sûreté, BAT C porte 27)
# D3  = AP 352 / entrance 105 / DINUM.D0.POR03 (salle des imprimantes NORD)
# D1  = AP 256 / entrance 2   / DINUM.D0.POR01 (entrée principale SANL/SMO)
# PORTAIL = AP 306 / entrance 102 / DINUM-Portail véhicules
COMMANDABLE_DOORS = [
    {"id": 302, "name": "DINUM C27 (Bureau Chargé Sûreté)", "code": "DINUM.C0.POR27", "ap_name": "DINUM C27", "entrance_id": 104},
    {"id": 352, "name": "DINUM D3 (Salle des imprimantes NORD)", "code": "DINUM.D0.POR03", "ap_name": "DINUM D3", "entrance_id": 105},
    {"id": 256, "name": "DINUM D1 (Entrée Principale SANL/SMO)", "code": "DINUM.D0.POR01", "ap_name": "DINUM D1", "entrance_id": 2},
    {"id": 306, "name": "DINUM PORTAIL (Accès Véhicules)", "code": "DINUM-Portail véhicules", "ap_name": "DINUM PORTAIL", "entrance_id": 102},
]

# --- SITES ---
available_sites = client_events.get_available_sites()
site_options = ["Tous"] + available_sites

if "selected_site" not in st.session_state:
    default_idx = site_options.index("DTSI") if "DTSI" in site_options else 0
    st.session_state.selected_site = site_options[default_idx]

# --- BARRE SUPÉRIEURE ---
col_site, col_status, col_toggle, col_manual = st.columns([2.5, 3, 2, 1.5])

with col_site:
    chosen_site = st.selectbox(
        "📍 Périmètre / Site :",
        options=site_options,
        index=(
            site_options.index(st.session_state.selected_site)
            if st.session_state.selected_site in site_options
            else 0
        ),
        key="site_selector",
        label_visibility="collapsed",
    )
    if chosen_site != st.session_state.selected_site:
        st.session_state.selected_site = chosen_site
        st.session_state.user_selected_idx = 0
        st.rerun()

with col_status:
    st.markdown(f"🔴 **FLUX DIRECT : {st.session_state.selected_site}** (Cadence 2s)")

with col_toggle:
    pause_live = st.toggle("⏸️ Geler le flux", value=False)

with col_manual:
    if st.button("🔄 Actualiser", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

# Récupération des événements
filter_arg = (
    None if st.session_state.selected_site == "Tous" else st.session_state.selected_site
)
df_events = client_events.get_events_dataframe(site_prefix=filter_arg)

if df_events.empty:
    st.warning(
        f"Aucun franchissement de badge récent détecté sur le site '{st.session_state.selected_site}'."
    )
else:
    top_event_id = (
        f"{df_events.iloc[0].get('Timestamp')}_{df_events.iloc[0].get('BadgeNumber')}"
    )

    if st.session_state.last_top_event_id != top_event_id:
        st.session_state.last_top_event_id = top_event_id
        st.session_state.user_selected_idx = 0

    active_idx = (
        st.session_state.user_selected_idx
        if st.session_state.user_selected_idx is not None
        else 0
    )
    active_idx = min(active_idx, len(df_events) - 1)

    event_focus = df_events.iloc[active_idx]

    evt_name = str(
        event_focus.get("EventName", "") or event_focus.get("EventTypeName", "")
    )
    is_denied = any(k in evt_name.lower() for k in DENIED_KEYWORDS)

    agent_name = str(
        event_focus.get("PersonName")
        or event_focus.get("CarrierFullName", "Non renseigné")
    )
    badge_num = str(
        event_focus.get("BadgeNumber") or event_focus.get("Identifier", "Inconnu")
    )
    carrier_id = event_focus.get("CarrierId")

    consigne_db = get_active_consigne(
        carrier_id=carrier_id,
        badge_number=badge_num,
        agent_name=agent_name,
        consignes_map=consignes_map,
    )

    event_id = f"{event_focus.get('Timestamp')}_{badge_num}"
    requires_action = is_denied or (consigne_db is not None)
    is_acknowledged = event_id in st.session_state.acknowledged_events

    # =========================================================================
    # DISPOSITION : FOCUS IDENTITÉ (GAUCHE) & HISTORIQUE + CONSOLE (DROITE)
    # =========================================================================
    col_focus, col_side = st.columns([5.5, 4.5])

    # 1. BLOC GAUCHE : FICHE D'IDENTITÉ & COMMANDES DE PORTES
    with col_focus:
        if requires_action and not is_acknowledged:
            if is_denied:
                st.markdown("### 🚨 **ALERTE SÛRETÉ : ACCÈS REFUSÉ**")
            else:
                st.markdown("### ⚠️ **ALERTE SÛRETÉ : CONSIGNE AGENT**")
        elif consigne_db:
            st.markdown("### ⚠️ **CONSIGNE AGENT (Acquittée / Historique)**")
        elif is_denied:
            st.markdown("### ⛔ **ACCÈS NON AUTORISÉ (Acquitté / Historique)**")
        else:
            st.subheader("📌 Dernier Badgage en Direct")

        with st.form(key=f"card_form_{event_id}"):
            if consigne_db:
                banner_class = (
                    "instruction-banner-critical"
                    if not is_acknowledged
                    else "instruction-banner-ack"
                )
                st.markdown(
                    f'<div class="{banner_class}">💬 CONSIGNE SÛRETÉ : {consigne_db["message_consigne"]}</div>',
                    unsafe_allow_html=True,
                )

            img_col, info_col = st.columns([1.1, 2])

            photo = photo_service.get_person_photo(
                carrier_id=carrier_id, badge_number=badge_num
            )

            with img_col:
                if photo:
                    st.image(photo, caption="Registre AEOS", use_container_width=True)
                else:
                    st.info("🖼️ Photo N/A")

            with info_col:
                if is_denied:
                    if not is_acknowledged:
                        st.markdown(
                            f'<div class="banner-denied-critical">⛔ ACCÈS NON AUTORISÉ ({evt_name})</div>',
                            unsafe_allow_html=True,
                        )
                    else:
                        st.error(f"⛔ **ACCÈS NON AUTORISÉ (Acquitté)** ({evt_name})")
                else:
                    st.success(f"✅ **ACCÈS AUTORISÉ** ({evt_name})")

                porte = event_focus.get("DoorName") or event_focus.get(
                    "AccesspointName", "N/A"
                )
                centrale = event_focus.get("HostName", "N/A")
                horodatage = event_focus.get("Timestamp") or event_focus.get(
                    "DateTime", "N/A"
                )

                st.markdown(f"### **{agent_name}**")
                st.markdown(f"**N° Badge :** `{badge_num}` | **Porte :** {porte}")
                st.markdown(f"**AEPU :** `{centrale}` | **Heure :** {horodatage}")

            # BOUTON D'ACQUITTEMENT DANS LE FORMULAIRE
            if requires_action and not is_acknowledged:
                btn_ack = st.form_submit_button(
                    "🔕 Acquitter l'Alerte", type="primary", use_container_width=True
                )
                if btn_ack:
                    st.session_state.acknowledged_events.add(event_id)
                    st.rerun()
            elif requires_action and is_acknowledged:
                st.form_submit_button(
                    "✅ Alerte Acquittée", disabled=True, use_container_width=True
                )
            else:
                st.form_submit_button(
                    "📌 Fiche d'Accès Valide", disabled=True, use_container_width=True
                )

        # ---------------------------------------------------------------------
        # BLOC : COMMANDES D'OUVERTURE DE PORTES À DISTANCE
        # ---------------------------------------------------------------------
        st.subheader("🚪 Commandes d'Ouverture à Distance (Accès Rapide)")
        with st.container(border=True):
            for door in COMMANDABLE_DOORS:
                col_d_name, col_d_btn = st.columns([2.2, 1])
                with col_d_name:
                    st.markdown(f"**{door['name']}**\n`{door['code']}`")
                with col_d_btn:
                    with st.popover("🔓 Ouvrir (5s)", use_container_width=True):
                        st.warning(
                            f"Confirmer l'ouverture impulsionnelle (5s) de **{door['name']}** ?"
                        )
                        if st.button(
                            "✅ Valider l'ouverture",
                            type="primary",
                            key=f"cmd_open_{door['id']}",
                        ):
                            ok_unlock = client_events.unlock_door(
                                door_id=door["id"],
                                door_code=door["code"],
                                door_name=door.get("ap_name"),
                                duration_seconds=5,
                            )

                            if ok_unlock:
                                st.toast(
                                    f"Commande envoyée : {door['name']} déverrouillée"
                                    f" (entrance {door.get('entrance_id')}) !",
                                    icon="🔓",
                                )
                            else:
                                st.error(
                                    f"Échec de l'ouverture de {door['name']}"
                                    f" (entrance {door.get('entrance_id')}). Voir logs console :"
                                    " 401 ERR_LOGIN_FAILED = mauvais compte/mdp REST"
                                    " (secrets AEOS_REST_USER / AEOS_REST_PASS),"
                                    " 401 ERR_MAX_LOGINS_REACHED = trop de sessions AEOS"
                                    " ouvertes pour ce compte (attendre l'expiration ou"
                                    " augmenter 'Max logins' dans AEOS)."
                                )

    # 2. BLOC DROITE : HISTORIQUE 5 PASSAGES + CONSOLE FIL DE L'EAU
    with col_side:
        st.subheader("🕒 Historique des 5 derniers passages")
        df_historique = df_events.head(5)

        for idx, row in df_historique.iterrows():
            evt_type_h = str(row.get("EventName", "") or row.get("EventTypeName", ""))
            is_denied_h = any(k in evt_type_h.lower() for k in DENIED_KEYWORDS)

            h_nom = str(row.get("PersonName") or row.get("CarrierFullName", "Agent"))
            h_badge = str(row.get("BadgeNumber") or row.get("Identifier", ""))
            h_cid = row.get("CarrierId")

            h_consigne = get_active_consigne(
                carrier_id=h_cid,
                badge_number=h_badge,
                agent_name=h_nom,
                consignes_map=consignes_map,
            )

            badge_icon = "❌" if is_denied_h else ("⚠️" if h_consigne else "✅")

            heure_full = str(row.get("Timestamp") or row.get("DateTime", ""))
            heure_short = heure_full[11:19] if len(heure_full) >= 19 else heure_full
            porte_short = str(
                row.get("DoorName") or row.get("AccesspointName", "Porte")
            )

            is_current = idx == active_idx
            prefix = "👉 " if is_current else ""

            button_label = (
                f"{prefix}{badge_icon} {heure_short} — {h_nom} [{porte_short}]"
            )

            if st.button(
                button_label,
                key=f"hist_click_{idx}",
                use_container_width=True,
            ):
                st.session_state.user_selected_idx = idx
                st.rerun()

        st.markdown("#### 📄 Fil de l'eau (Console Brut)")
        log_lines = []
        for idx, r in df_events.head(8).iterrows():
            t_str = (
                str(r.get("Timestamp", ""))[11:19]
                if len(str(r.get("Timestamp", ""))) >= 19
                else r.get("Timestamp", "")
            )
            p_str = r.get("PersonName", "Inconnu")
            d_str = r.get("DoorName", "Porte")
            e_str = r.get("EventName", "Badgage")
            h_str = r.get("HostName", "AEPU")

            is_d = any(k in str(e_str).lower() for k in DENIED_KEYWORDS)
            c_inst = get_active_consigne(
                carrier_id=r.get("CarrierId"),
                badge_number=r.get("BadgeNumber"),
                agent_name=p_str,
                consignes_map=consignes_map,
            )

            if is_d:
                color_style = "color: #ff4b4b; font-weight: bold;"
                prefix_icon = "❌ "
            elif c_inst:
                color_style = "color: #ffcc00; font-weight: bold;"
                prefix_icon = "⚠️ "
            else:
                color_style = "color: #00ff66;"
                prefix_icon = "✅ "

            log_lines.append(
                f'<span style="{color_style}">{prefix_icon}[{t_str}] {h_str.upper()} | {p_str} -> {d_str}</span>'
            )

        log_html = "<br>".join(log_lines)
        st.markdown(
            f'<div class="log-box-side">{log_html}</div>', unsafe_allow_html=True
        )

    # =========================================================================
    # PARTIE INFERIEURE : VOLET DÉROULANT DE GESTION DES CONSIGNES
    # =========================================================================
    st.divider()
    with st.expander(
        "➕ **Gérer / Affecter une Consigne Sûreté à un Agent (Annuaire Nedap & Supabase)**",
        expanded=False,
    ):
        col_c_form, col_c_list = st.columns([1.3, 1])

        with col_c_form:
            st.markdown("#### **Rechercher un Agent dans Nedap AEOS**")

            search_query = st.text_input(
                "🔍 Saisir le nom ou prénom de l'agent :",
                placeholder="Ex: KUTER, DE LAITRE...",
                key="search_agent_input",
            )

            agents_found = client_events.search_agents(query=search_query)

            if agents_found:
                agent_map = {
                    f"{a['agent_name']} (Badge: {a['badge_number']})": a
                    for a in agents_found
                }

                selected_agent_label = st.selectbox(
                    "Sélectionner l'agent concerné :",
                    options=list(agent_map.keys()),
                    key="select_agent_dropdown",
                )

                target_agent_data = agent_map[selected_agent_label]

                with st.form("form_quick_consigne"):
                    st.caption(
                        f"**Agent sélectionné :** `{target_agent_data['agent_name']}` | **Badge :** `{target_agent_data['badge_number']}`"
                    )

                    msg_target = st.text_area(
                        "Message de consigne sûreté :",
                        value="⚠️ CONCORDANCE IDENTITÉ : AGENT À BLOQUER DANS LE SAS",
                        height=80,
                    )

                    level_target = st.selectbox(
                        "Niveau de priorité :", options=["CRITICAL", "WARNING"], index=0
                    )

                    sub_c = st.form_submit_button(
                        "💾 Enregistrer la Consigne dans Supabase",
                        type="primary",
                        use_container_width=True,
                    )

                    if sub_c:
                        ok = add_consigne(
                            carrier_id=target_agent_data.get("carrier_id"),
                            badge_number=target_agent_data.get("badge_number"),
                            agent_name=target_agent_data.get("agent_name"),
                            message=msg_target,
                            level=level_target,
                        )
                        if ok:
                            st.toast(
                                f"Consigne enregistrée pour {target_agent_data['agent_name']} !",
                                icon="✅",
                            )
                            st.rerun()
            else:
                st.info(
                    "Saisissez un nom dans la barre de recherche pour trouver un agent dans Nedap AEOS."
                )

        with col_c_list:
            st.markdown("#### **Consignes Actives (Supabase)**")
            raw_consignes = consignes_map.get("raw", [])
            if not raw_consignes:
                st.info("Aucune consigne enregistrée.")
            else:
                for c in raw_consignes:
                    col_txt, col_del = st.columns([3.5, 1])
                    with col_txt:
                        st.markdown(
                            f"**{c['agent_name']}** (`{c.get('badge_number', 'N/A')}`)"
                        )
                        st.caption(f"💬 {c['message_consigne']}")
                    with col_del:
                        if st.button(
                            "🗑️",
                            key=f"del_c_{c['id']}",
                            help="Supprimer cette consigne",
                        ):
                            delete_consigne(c["id"])
                            st.toast(
                                f"Consigne de {c['agent_name']} supprimée.",
                                icon="🗑️",
                            )
                            st.rerun()

# =========================================================================
# RAFRAÎCHISSEMENT TEMPS RÉEL (2 SECONDES)
# =========================================================================
if not pause_live:
    time.sleep(2)
    st.rerun()
