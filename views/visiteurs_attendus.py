# =========================================================================
# MODULE : SUIVI GÉNÉRAL ET VISITEURS ATTENDUS (views/visiteurs_attendus.py)
# Inclus : Synchronisation BDD, Importation CSV réservée ADMIN (Persistance Supabase),
#          Gestion des imprévus, Planning 100% BDD (orbis_visiteurs_importes, cloisonné
#          par site — 25/11 : la source Google Sheet ASAP a été retirée),
#          Modes Livraison / Dépôt-Récup / AGENT-GNC / PRESTATAIRE HABILITÉ,
#          et Contrôle conditionnel du champ niveau_habilitation (Niveau 2 & 3).
# =========================================================================
import datetime
import io
from pathlib import Path
import re
import sys
import uuid
import zoneinfo
import pandas as pd
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.append(str(ROOT_DIR))

from utils.db_client import supabase
from utils.site_tools import fetch_badges_site
from utils.rdv_sync import sync_rdv_depuis_sheet

# Définition du fuseau horaire Nouvelle-Calédonie (UTC+11)
TZ_NC = zoneinfo.ZoneInfo("Pacific/Noumea")


@st.cache_data(ttl=180)
@st.cache_data(ttl=300)
def fetch_prestataires_map() -> dict[str, str]:
    """
    Récupère la liste des prestataires depuis Supabase et filtre sur niveau_habilitation (Niveau 2 et 3 uniquement).
    Retourne un dictionnaire {NOM_CLEAN: "Niveau 2" | "Niveau 3"}.
    """
    presta_map = {}
    try:
        res = (
            supabase.table("Prestataires")
            .select("nom, prenom, niveau_habilitation")
            .execute()
        )
        for row in res.data or []:
            nom = str(row.get("nom") or "").strip().upper()
            prenom = str(row.get("prenom") or "").strip().upper()
            niveau_raw = str(row.get("niveau_habilitation") or "").strip()

            # Seuls le Niveau 2 et le Niveau 3 sont pris en compte
            if nom and ("2" in niveau_raw or "3" in niveau_raw):
                niveau_val = "Niveau 2" if "2" in niveau_raw else "Niveau 3"
                if prenom:
                    presta_map[f"{nom} {prenom}"] = niveau_val
                    presta_map[f"{prenom} {nom}"] = niveau_val
                presta_map[nom] = niveau_val
    except Exception as e:
        print(f"Note lecture table Prestataires Supabase : {e}")
    return presta_map


def fetch_visiteurs_importes_bdd(
    site_id: str, target_date: datetime.date
) -> pd.DataFrame:
    """Récupère les visiteurs importés par CSV stockés en BDD dans orbis_visiteurs_importes."""
    try:
        res = (
            supabase.table("orbis_visiteurs_importes")
            .select("*")
            .eq("site_id", str(site_id))
            .eq("date_visite", target_date.strftime("%Y-%m-%d"))
            .execute()
        )
        if res.data:
            df = pd.DataFrame(res.data)
            df_renamed = df.rename(
                columns={
                    "date_visite": "date",
                    "heure_arrivee": "Heure Arrivée",
                    "heure_depart": "Heure Départ",
                    "organisateur": "organisateur(s)",
                }
            )
            df_renamed["date"] = target_date.strftime("%d/%m/%Y")
            return df_renamed
    except Exception as e:
        print(f"Note lecture orbis_visiteurs_importes BDD : {e}")
    return pd.DataFrame()


def clean_organisateur(val: str) -> str:
    if not val or pd.isna(val):
        return "Non précisé"
    return str(val).replace("(undefined)", "").strip()


def extraire_nom_visiteur(desc: str) -> str:
    """Extrait proprement le nom de famille et prénom du visiteur depuis la description."""
    if not desc:
        return ""
    if ":" in desc:
        apres_col = desc.split(":", 1)[1]
        nom_brut = re.split(r"\s+(?:pour|\(|avec|\.)", apres_col, flags=re.IGNORECASE)[
            0
        ]
        return nom_brut.strip().upper()
    return desc.strip().upper()


def get_or_create_vacation_id(site_id: str, agent_nom: str) -> str:
    if st.session_state.get("vacation_id"):
        return st.session_state["vacation_id"]

    try:
        res = (
            supabase.table("vacations")
            .select("id")
            .eq("site_id", site_id)
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        )
        if res.data and len(res.data) > 0:
            vac_id = res.data[0]["id"]
            st.session_state["vacation_id"] = vac_id
            return vac_id
    except Exception:
        pass

    now_nc = datetime.datetime.now(TZ_NC)
    new_id = str(uuid.uuid4())
    payload_vacation = {
        "id": new_id,
        "site_id": site_id,
        "agent_nom": agent_nom,
        "statut": "OUVERTE",
        "created_at": now_nc.isoformat(),
    }
    try:
        supabase.table("vacations").insert(payload_vacation).execute()
        st.session_state["vacation_id"] = new_id
        return new_id
    except Exception:
        return new_id


def fetch_badges_temporaires_actifs(site_id: str) -> tuple[dict[str, str], set[str]]:
    """
    Récupère :
    1. Une table de correspondance Nom du porteur -> Numéro de badge.
    2. Le Set récapitulatif de tous les numéros de badges physiques actuellement occupés.
    """
    badge_map = {}
    badges_occupes = set()
    try:
        res = (
            supabase.table("badges_temporaires")
            .select("beneficiaire_nom, numero_badge")
            .eq("site_id", str(site_id))
            .eq("statut", "EN_COURS")
            .execute()
        )
        for row in res.data or []:
            nom = str(row.get("beneficiaire_nom", "")).strip().upper()
            bdg = str(row.get("numero_badge", "")).strip().upper()
            if nom and bdg:
                badge_map[nom] = bdg
            if bdg and bdg not in [
                "LIVRAISON",
                "DEPOT_MATERIEL",
                "AGENT_GNC",
                "PRESTATAIRE_HABILITE",
            ]:
                badges_occupes.add(bdg)
    except Exception as e:
        print(f"Note lecture badges_temporaires : {e}")
    return badge_map, badges_occupes


def get_visiteurs_presents_bdd(
    site_id: str, target_date: datetime.date
) -> tuple[dict, set, set, set]:
    """Interroge Supabase pour déterminer la présence réelle et les absences/annulations à une date cible."""
    dt_start = datetime.datetime.combine(
        target_date, datetime.time.min, tzinfo=TZ_NC
    ).isoformat()
    dt_end = datetime.datetime.combine(
        target_date, datetime.time.max, tzinfo=TZ_NC
    ).isoformat()

    presents_dict = {}
    sortis_set = set()
    absents_set = set()

    map_badges_bdd, badges_occupes = fetch_badges_temporaires_actifs(site_id)

    try:
        res = (
            supabase.table("mc_evenements")
            .select("*")
            .eq("site_id", site_id)
            .eq("type_evenement", "VISITEUR")
            .gte("horodatage", dt_start)
            .lte("horodatage", dt_end)
            .order("horodatage", desc=False)
            .execute()
        )

        for ev in res.data:
            ref = ev.get("reference", "")
            desc = ev.get("description", "")
            nom_key = extraire_nom_visiteur(desc)

            # Détection entrée
            if "-IN" in ref:
                badge = "Aucun"

                # EXTRACTION PAR REGEX
                match_badge = re.search(
                    r"Badge\s+([VTL]\.?[0-9A-Z_]+)", desc, re.IGNORECASE
                )
                if match_badge:
                    badge = match_badge.group(1).upper()
                elif (
                    "DEPOT" in desc.upper()
                    or "MATERIEL" in desc.upper()
                    or "REF-VIS-DEP-IN" in ref
                ):
                    badge = "DEPOT_MATERIEL"
                elif "LIVRAISON" in desc.upper() or "REF-VIS-LIV-IN" in ref:
                    badge = "LIVRAISON"
                elif "GNC" in desc.upper() or "REF-VIS-GNC-IN" in ref:
                    badge = "AGENT_GNC"
                elif "PRESTA" in desc.upper() or "REF-VIS-PRESTA-IN" in ref:
                    badge = "PRESTATAIRE_HABILITE"

                if badge in ["Aucun", "", "V"] and nom_key in map_badges_bdd:
                    badge = map_badges_bdd[nom_key]

                presents_dict[nom_key] = {
                    "badge": badge,
                    "description": desc,
                    "ref_in": ref,
                }
                if (badge.startswith("V.") or badge.startswith("T.")) and badge not in [
                    "LIVRAISON",
                    "DEPOT_MATERIEL",
                    "AGENT_GNC",
                    "PRESTATAIRE_HABILITE",
                ]:
                    badges_occupes.add(badge)

            # Détection sortie
            elif "-OUT" in ref:
                if nom_key in presents_dict:
                    badge_lib = presents_dict[nom_key]["badge"]
                    presents_dict.pop(nom_key, None)
                    if badge_lib in badges_occupes:
                        badges_occupes.remove(badge_lib)
                sortis_set.add(nom_key)

            # Détection absence / annulation
            elif "-ABS" in ref:
                absents_set.add(nom_key)

    except Exception as e:
        st.error(f"Erreur de lecture BDD présence : {e}")

    return presents_dict, sortis_set, absents_set, badges_occupes


def generer_modele_csv() -> bytes:
    """Génère un exemple de fichier CSV téléchargeable pour les imports en masse."""
    df_modele = pd.DataFrame(
        [
            {
                "date": datetime.date.today().strftime("%d/%m/%Y"),
                "Heure Arrivée": "08:30",
                "Heure Départ": "10:00",
                "nom": "DUPONT Jean",
                "email": "jean.dupont@entreprise.nc",
                "organisateur(s)": "Service Informatique",
                "statut": "CONFIRME",
            },
            {
                "date": datetime.date.today().strftime("%d/%m/%Y"),
                "Heure Arrivée": "14:00",
                "Heure Départ": "15:30",
                "nom": "MARTIN Sophie",
                "email": "sophie.martin@prestataire.nc",
                "organisateur(s)": "Direction DINUM",
                "statut": "CONFIRME",
            },
        ]
    )
    return df_modele.to_csv(index=False, sep=";").encode("utf-8")


def show():
    st.title("👥 Suivi Général des Visiteurs (Persistance BDD)")
    st.caption(
        "Registre d'accueil synchronisé en temps réel avec la base de données Supabase."
    )

    site_actuel = st.session_state.get("site_actif", "DINUM")

    # Récupération du profil utilisateur et contrôle du rôle
    user_info = st.session_state.get(
        "user_profile", {"full_name": "Éric KUTER", "role": "ADMIN"}
    )
    agent_connecte = user_info.get("full_name", "Éric KUTER")

    # Habilitation ADMIN
    is_admin = (
        user_info.get("role", "").upper() == "ADMIN"
        or st.session_state.get("is_admin", False)
        or user_info.get("is_admin", False)
    )

    # 1. Date courante en Nouvelle-Calédonie
    aujourdhui_nc = datetime.datetime.now(TZ_NC).date()

    # 2. En-tête avec Sélecteur de date, Bouton d'actualisation et Bouton de synchro ASAP
    c_head1, c_head2, c_head3, c_head4 = st.columns([2, 1.5, 1, 1.2])

    with c_head1:
        selected_date = st.date_input(
            "📅 Date de consultation :",
            value=aujourdhui_nc,
            format="DD/MM/YYYY",
        )

    with c_head2:
        st.write("")
        st.write("")
        if selected_date == aujourdhui_nc:
            st.caption("🟢 Temps réel (Aujourd'hui)")
        elif selected_date > aujourdhui_nc:
            st.caption("🔵 Planning prévisionnel")
        else:
            st.caption("🟠 Historique / Archives")

    with c_head3:
        st.write("")
        st.write("")
        if st.button("🔄 Actualiser", use_container_width=True):
            st.cache_data.clear()
            st.rerun()

    with c_head4:
        st.write("")
        st.write("")
        # 01/12 : bouton manuel pour TOUS les agents (pas seulement admin) — sync
        # immédiate du planning depuis le sheet ASAP vers la BDD (site courant)
        if st.button(
            "📥 Sync RDV (ASAP)",
            use_container_width=True,
            help="Synchronise maintenant le planning Rendez-vous depuis le Google Sheet ASAP vers la BDD (site courant).",
        ):
            with st.spinner("Synchronisation du sheet ASAP en cours..."):
                res_sync = sync_rdv_depuis_sheet(site_actuel)
            # 11/12 : le résultat est stocké en session puis ré-affiché après le
            # rerun (un toast/st.error émis juste avant st.rerun() est effacé)
            res_sync["_site"] = site_actuel
            res_sync["_horodatage"] = datetime.datetime.now(TZ_NC).strftime(
                "%d/%m/%Y %H:%M:%S"
            )
            st.session_state["sync_rdv_result"] = res_sync
            st.cache_data.clear()
            st.rerun()

    # Affichage persistant du résultat de la dernière synchro ASAP (survit au rerun)
    dernier_sync = st.session_state.get("sync_rdv_result")
    if dernier_sync:
        if dernier_sync.get("error"):
            st.error(
                f"❌ Sync ASAP en échec ({dernier_sync.get('_horodatage', '')}, "
                f"site {dernier_sync.get('_site', '?')}) : {dernier_sync['error']}"
            )
        else:
            st.success(
                f"✅ Sync ASAP du {dernier_sync.get('_horodatage', '')} "
                f"(site {dernier_sync.get('_site', '?')}) : "
                f"{dernier_sync['inserted']} ajouté(s), "
                f"{dernier_sync['updated']} mis à jour, "
                f"{dernier_sync['deleted']} supprimé(s) "
                f"({dernier_sync['fetched']} ligne(s) lue(s) dans le sheet)."
            )

    selected_str_fr = selected_date.strftime("%d/%m/%Y")
    selected_str_iso = selected_date.strftime("%Y-%m-%d")

    # --- 📥 MODULE IMPORTATION MANUELLE EN MASSE (PERSISTANCE SUPABASE) ---
    if is_admin:
        with st.expander(
            "🔐 [ADMIN] Importer des Rendez-vous / Visiteurs en Masse (Fichier CSV)",
            expanded=False,
        ):
            c_imp1, c_imp2 = st.columns([2, 1])
            with c_imp1:
                st.markdown(
                    "Importez un fichier CSV contenant la liste des visiteurs attendus pour un événement spécifique."
                )
            with c_imp2:
                st.download_button(
                    label="📄 Modèle CSV",
                    data=generer_modele_csv(),
                    file_name="modele_import_visiteurs.csv",
                    mime="text/csv",
                    use_container_width=True,
                )

            uploaded_file = st.file_uploader(
                "Sélectionner un fichier CSV",
                type=["csv"],
                key="csv_admin_uploader",
            )
            if uploaded_file is not None:
                try:
                    content = uploaded_file.getvalue().decode("utf-8")
                    sep = ";" if ";" in content else ","
                    df_custom = pd.read_csv(io.StringIO(content), sep=sep)
                    df_custom.columns = [str(col).strip() for col in df_custom.columns]

                    st.success(
                        f"📋 {len(df_custom)} ligne(s) détectée(s) dans le fichier CSV."
                    )
                    st.dataframe(df_custom.head(5), use_container_width=True)

                    if st.button(
                        "🚀 Valider et Enregistrer en Base de Données",
                        type="primary",
                        key="btn_valider_import_csv",
                    ):
                        records_to_insert = []
                        for _, r in df_custom.iterrows():
                            raw_date = str(r.get("date", "")).strip()

                            date_iso = None
                            try:
                                if "/" in raw_date:
                                    jj, mm, aaaa = raw_date.split("/")
                                    date_iso = f"{aaaa}-{mm.zfill(2)}-{jj.zfill(2)}"
                                else:
                                    date_iso = raw_date
                            except Exception:
                                date_iso = selected_str_iso

                            records_to_insert.append(
                                {
                                    "site_id": site_actuel,
                                    "date_visite": date_iso,
                                    "heure_arrivee": str(
                                        r.get("Heure Arrivée")
                                        or r.get("Heure Arrivee")
                                        or "--:--"
                                    ),
                                    "heure_depart": str(
                                        r.get("Heure Départ")
                                        or r.get("Heure Depart")
                                        or "--:--"
                                    ),
                                    "nom": str(r.get("nom", "INCONNU")).strip().upper(),
                                    "email": str(r.get("email", "N/A")),
                                    "organisateur": clean_organisateur(
                                        r.get("organisateur(s)")
                                    ),
                                    "statut": str(r.get("statut", "CONFIRME")).upper(),
                                    "cree_par": agent_connecte,
                                }
                            )

                        if records_to_insert:
                            supabase.table("orbis_visiteurs_importes").insert(
                                records_to_insert
                            ).execute()
                            st.toast(
                                f"✅ {len(records_to_insert)} visiteurs sauvegardés en BDD avec succès !",
                                icon="💾",
                            )
                            st.rerun()

                except Exception as err_file:
                    st.error(f"❌ Erreur lors de l'importation en BDD : {err_file}")

            df_existing_imports = fetch_visiteurs_importes_bdd(
                site_actuel, selected_date
            )
            if not df_existing_imports.empty:
                st.info(
                    f"💡 {len(df_existing_imports)} visiteur(s) de l'import CSV enregistrés en BDD pour le {selected_str_fr}."
                )
                if st.button(
                    f"🗑️ Purger les visiteurs CSV importés pour le {selected_str_fr}",
                    type="secondary",
                ):
                    try:
                        supabase.table("orbis_visiteurs_importes").delete().eq(
                            "site_id", site_actuel
                        ).eq("date_visite", selected_str_iso).execute()
                        st.toast("Imports CSV de la journée purgés.", icon="🗑")
                        st.rerun()
                    except Exception as err_del:
                        st.error(f"Erreur purge : {err_del}")

    # --- LECTURE BDD POUR LA DATE SÉLECTIONNÉE ---
    presents_bdd, sortis_bdd, absents_bdd, badges_occupes = get_visiteurs_presents_bdd(
        site_actuel, selected_date
    )

    # --- CHARGEMENT DU DICTIONNAIRE PRESTATAIRES (NIVEAU 2 ET 3 SEULEMENT) ---
    map_prestataires_niveaux = fetch_prestataires_map()

    # 25/11 multisite : liste des badges visiteurs PROPRE AU SITE (table sites_badges)
    tous_badges, source_badges = fetch_badges_site(site_actuel, "VISITEUR")
    if source_badges == "vide":
        st.warning(
            f"⚠️ Aucun badge Visiteur configuré pour le site **{site_actuel}**."
            " Passez par le module « 🏷️ Badges par Site (Admin) » pour les définir."
        )

    OPTIONS_SANS_BADGE = [
        "📦 LIVRAISON (Quai / Sans badge)",
        "📦 DÉPÔT/RÉCUP MATÉRIEL (Sans badge)",
        "🪪 AGENT GNC (Accès avec badge propre / Sans badge ORBIS)",
        "🛠️ PRESTATAIRE HABILITÉ (Badge permanent / Sans badge ORBIS)",
    ]

    badges_disponibles = (
        ["Sélectionner un badge..."]
        + OPTIONS_SANS_BADGE
        + [b for b in tous_badges if b not in badges_occupes]
    )

    vac_id = get_or_create_vacation_id(site_actuel, agent_connecte)

    # --- 1. VISITEURS IMPRÉVUS SUR SITE (BDD) ---
    st.markdown("### ✍️ Visiteurs Imprévus sur Site")
    imprevus_sur_site = {
        k: v for k, v in presents_bdd.items() if "REF-VIS-IMP-" in v.get("ref_in", "")
    }

    if imprevus_sur_site:
        with st.container(height=280):
            for nom_key, info in imprevus_sur_site.items():
                badge_imp = info["badge"]

                col_time, col_info, col_action = st.columns([1, 2.2, 1.8])

                with col_time:
                    st.success("✅ Sur site")

                with col_info:
                    st.markdown(f"👤 **{nom_key}** (Visiteur Imprévu)")

                with col_action:
                    if badge_imp == "LIVRAISON":
                        st.warning("📦 **Livraison en cours (Quai)**")
                    elif badge_imp == "DEPOT_MATERIEL":
                        st.warning("📦 **Dépôt / Récupération Matériel**")
                    elif badge_imp == "AGENT_GNC":
                        st.info("🪪 **Agent GNC (Badge propre)**")
                    elif badge_imp == "PRESTATAIRE_HABILITE":
                        st.info("🛠️ **Prestataire Habilité (Badge permanent)**")
                    else:
                        st.info(f"Badge affecté : **{badge_imp}**")

                    if st.button(
                        "🚪 Signaler Sortie",
                        key=f"btn_out_imp_{nom_key}",
                        use_container_width=True,
                        type="secondary",
                    ):
                        now_nc = datetime.datetime.now(TZ_NC)
                        ref_time = now_nc.strftime("%Y%m%d-%H%M%S")

                        try:
                            supabase.table("badges_temporaires").update(
                                {
                                    "statut": "RESTITUE",
                                    "restitue_at": now_nc.isoformat(),
                                }
                            ).eq("site_id", str(site_actuel)).eq(
                                "beneficiaire_nom", nom_key
                            ).eq(
                                "statut", "EN_COURS"
                            ).execute()
                        except Exception as err_rest:
                            print(f"Note libération badge_temporaire : {err_rest}")

                        payload_sortie = {
                            "reference": f"REF-VIS-IMP-OUT-{ref_time}",
                            "vacation_id": vac_id,
                            "site_id": site_actuel,
                            "agent_nom": agent_connecte,
                            "horodatage": now_nc.isoformat(),
                            "type_evenement": "VISITEUR",
                            "description": (
                                f"Sortie visiteur imprévu : {nom_key} (Mode/Badge : {badge_imp})."
                            ),
                            "actions_menees": ("Départ consigné et badge réintégré."),
                        }
                        try:
                            supabase.table("mc_evenements").insert(
                                payload_sortie
                            ).execute()
                            st.toast(f"Sortie de {nom_key} enregistrée !", icon="🚪")
                            st.rerun()
                        except Exception as e:
                            st.error(f"Erreur enregistrement MC : {e}")

                st.markdown("---")
    else:
        st.info("ℹ️ Aucun visiteur imprévu actuellement présent sur site.")

    # --- 2. VISITEURS ATTENDUS (BDD UNIQUEMENT, cloisonnés par site — 25/11) ---
    st.markdown(f"### 👥 Visiteurs Attendus (Planning du {selected_str_fr})")
    st.caption(
        "Planning BDD (source d'affichage, cloisonné par site) — synchronisable à la "
        "demande depuis le Google Sheet ASAP via le bouton « 📥 Sync RDV (ASAP) » en haut de page."
    )

    df_bdd_imports = fetch_visiteurs_importes_bdd(site_actuel, selected_date)
    df_raw = df_bdd_imports

    if not df_raw.empty:
        if "statut" in df_raw.columns:
            df_filtered = df_raw[
                ~df_raw["statut"].astype(str).str.upper().str.contains("REFUS")
            ].copy()
        else:
            df_filtered = df_raw.copy()

        if "date" in df_filtered.columns:
            df_filtered["date_str"] = df_filtered["date"].astype(str).str.strip()
            df_target_date = df_filtered[
                (df_filtered["date_str"] == selected_str_fr)
                | (df_filtered["date_str"] == selected_str_iso)
            ].copy()
        else:
            df_target_date = df_filtered.copy()

        if not df_target_date.empty:
            df_target_date["nom_clean"] = (
                df_target_date["nom"].astype(str).str.strip().str.upper()
            )
            df_target_date = df_target_date[
                (~df_target_date["nom_clean"].isin(sortis_bdd))
                & (~df_target_date["nom_clean"].isin(absents_bdd))
            ].copy()

        # Tri par heure de RDV croissante (heures non renseignées "--:--" en fin de liste)
        if not df_target_date.empty:
            col_heure = (
                "Heure Arrivée"
                if "Heure Arrivée" in df_target_date.columns
                else "Heure Arrivee"
            )
            df_target_date["_tri_heure"] = (
                df_target_date[col_heure]
                .astype(str)
                .str.strip()
                .apply(
                    lambda h: h.zfill(5)
                    if re.match(r"^\d{1,2}:\d{2}$", h)
                    else "99:99"
                )
            )
            df_target_date = df_target_date.sort_values(
                "_tri_heure", kind="stable"
            ).drop(columns=["_tri_heure"])

        if not df_target_date.empty:
            with st.container(height=450):
                for idx, row in df_target_date.iterrows():
                    h_arr = (
                        row.get("Heure Arrivée") or row.get("Heure Arrivee") or "--:--"
                    )
                    h_dep = (
                        row.get("Heure Départ") or row.get("Heure Depart") or "--:--"
                    )
                    nom_visiteur = str(row.get("nom") or "Inconnu").strip().upper()
                    email_visiteur = row.get("email") or "N/A"
                    organisateur = clean_organisateur(row.get("organisateur(s)"))

                    est_present = nom_visiteur in presents_bdd

                    # 🎯 CONTRÔLE CONDITIONNEL DE NIVEAU DE HABILITATION (Niveau 2 ou 3)
                    niveau_habilitation = map_prestataires_niveaux.get(nom_visiteur)

                    col_time, col_info, col_action = st.columns([1, 2.2, 1.8])

                    with col_time:
                        st.markdown(f"🕒 **{h_arr}** ➔ `{h_dep}`")
                        if est_present:
                            st.success("✅ Sur site")
                        else:
                            st.caption("⏳ Attendu")

                    with col_info:
                        st.markdown(f"👤 **{nom_visiteur}** (`{email_visiteur}`)")
                        st.write(f"🏢 **Hôte :** {organisateur}")

                        # 🏷️ BADGES D'INFORMATION D'HABILITATION HARMONISÉS
                        if niveau_habilitation == "Niveau 2":
                            st.info("🪪 **PRESTATAIRE ENREGISTRÉ — Badge de Niveau 2**")
                        elif niveau_habilitation == "Niveau 3":
                            st.warning(
                                "🛠️ **PRESTATAIRE HABILITÉ NIV.3 (Accès Datacenter / Zone Critique)**"
                            )

                    with col_action:
                        now_nc = datetime.datetime.now(TZ_NC)
                        ref_time = now_nc.strftime("%Y%m%d-%H%M%S")

                        if est_present:
                            badge_attribue = presents_bdd[nom_visiteur]["badge"]

                            if badge_attribue == "LIVRAISON":
                                st.warning("📦 **Livraison en cours (Quai)**")
                            elif badge_attribue == "DEPOT_MATERIEL":
                                st.warning("📦 **Dépôt / Récupération Matériel**")
                            elif badge_attribue == "AGENT_GNC":
                                st.info("🪪 **Agent GNC (Badge propre)**")
                            elif badge_attribue == "PRESTATAIRE_HABILITE":
                                st.info("🛠️ **Prestataire Habilité (Badge permanent)**")
                            else:
                                st.info(f"Badge affecté : **{badge_attribue}**")

                            if st.button(
                                "🚪 Signaler Sortie",
                                key=f"btn_srt_{idx}",
                                use_container_width=True,
                                type="secondary",
                            ):
                                try:
                                    supabase.table("badges_temporaires").update(
                                        {
                                            "statut": "RESTITUE",
                                            "restitue_at": now_nc.isoformat(),
                                        }
                                    ).eq("site_id", str(site_actuel)).eq(
                                        "beneficiaire_nom", nom_visiteur
                                    ).eq(
                                        "statut", "EN_COURS"
                                    ).execute()
                                except Exception as err_rest:
                                    print(
                                        f"Note libération badge_temporaire : {err_rest}"
                                    )

                                desc_sortie = (
                                    f"Départ Livraison / Camion : {nom_visiteur} (Quai déchargement libéré)."
                                    if badge_attribue in ["LIVRAISON", "DEPOT_MATERIEL"]
                                    else (
                                        f"Sortie Agent GNC : {nom_visiteur} (RDV avec {organisateur})."
                                        if badge_attribue == "AGENT_GNC"
                                        else (
                                            f"Sortie Prestataire Habilité : {nom_visiteur} (RDV avec {organisateur})."
                                            if badge_attribue == "PRESTATAIRE_HABILITE"
                                            else f"Sortie visiteur attendu : {nom_visiteur} (Badge {badge_attribue} restitué). Visite de {organisateur}."
                                        )
                                    )
                                )
                                payload_mc_sortie = {
                                    "reference": f"REF-VIS-OUT-{ref_time}",
                                    "vacation_id": vac_id,
                                    "site_id": site_actuel,
                                    "agent_nom": agent_connecte,
                                    "horodatage": now_nc.isoformat(),
                                    "type_evenement": "VISITEUR",
                                    "description": desc_sortie,
                                    "actions_menees": (
                                        "Fin de présence consignée en Main Courante."
                                    ),
                                }
                                try:
                                    supabase.table("mc_evenements").insert(
                                        payload_mc_sortie
                                    ).execute()
                                    st.toast(
                                        f"Départ de {nom_visiteur} enregistré !",
                                        icon="🚪",
                                    )
                                    st.rerun()
                                except Exception as e:
                                    st.error(f"Erreur enregistrement MC : {e}")

                        else:
                            # 🎯 SÉLECTION AUTOMATIQUE DE PRESTATAIRE HABILITÉ SI NIV 2 OU 3
                            index_defaut = 0
                            if niveau_habilitation in ["Niveau 2", "Niveau 3"]:
                                index_defaut = 4  # Positionne directement sur "🛠️ PRESTATAIRE HABILITÉ..."

                            badge_sel = st.selectbox(
                                "Badge Visiteur :",
                                badges_disponibles,
                                index=index_defaut,
                                key=f"sel_bdg_{idx}",
                            )

                            badge_valide = badge_sel != "Sélectionner un badge..."

                            c_btn_arr, c_btn_abs = st.columns([1.5, 1])

                            with c_btn_arr:
                                if st.button(
                                    "✅ Arrivé sur site",
                                    key=f"btn_arr_{idx}",
                                    use_container_width=True,
                                    type="primary",
                                    disabled=not badge_valide,
                                ):
                                    if "LIVRAISON" in badge_sel:
                                        valeur_badge = "LIVRAISON"
                                        ref_entree = "REF-VIS-LIV-IN"
                                    elif "DÉPÔT" in badge_sel:
                                        valeur_badge = "DEPOT_MATERIEL"
                                        ref_entree = "REF-VIS-DEP-IN"
                                    elif "AGENT GNC" in badge_sel:
                                        valeur_badge = "AGENT_GNC"
                                        ref_entree = "REF-VIS-GNC-IN"
                                    elif "PRESTATAIRE HABILITÉ" in badge_sel:
                                        valeur_badge = "PRESTATAIRE_HABILITE"
                                        ref_entree = "REF-VIS-PRESTA-IN"
                                    else:
                                        valeur_badge = badge_sel
                                        ref_entree = "REF-VIS-IN"

                                    # 25/11 : colonnes réelles de badges_temporaires
                                    payload_badge = {
                                        "site_id": site_actuel,
                                        "numero_badge": valeur_badge,
                                        "beneficiaire_nom": nom_visiteur,
                                        "type_beneficiaire": "VISITEUR_ATTENDU",
                                        "societe_organisme": organisateur,
                                        "observations": f"Hôte référent : {organisateur}",
                                        "statut": "EN_COURS",
                                        "remis_at": now_nc.isoformat(),
                                        "remis_par": agent_connecte,
                                    }
                                    try:
                                        supabase.table("badges_temporaires").upsert(
                                            payload_badge,
                                            on_conflict="site_id,numero_badge",
                                        ).execute()
                                    except Exception as err_b:
                                        print(
                                            f"Note enregistrement badge visiteur : {err_b}"
                                        )

                                    if valeur_badge in ["LIVRAISON", "DEPOT_MATERIEL"]:
                                        desc_entree = f"Arrivée Livraison / Dépôt : {nom_visiteur} pour {organisateur} (Mode : {valeur_badge})."
                                        action_entree = (
                                            "Accès quai/accueil enregistré sans badge."
                                        )
                                    elif valeur_badge == "AGENT_GNC":
                                        desc_entree = f"Arrivée Agent GNC : {nom_visiteur} pour RDV avec {organisateur} (Passage badge propre)."
                                        action_entree = (
                                            "Présence enregistrée (Badge GNC autonome)."
                                        )
                                    elif valeur_badge == "PRESTATAIRE_HABILITE":
                                        desc_entree = f"Arrivée Prestataire Habilité ({niveau_habilitation or 'N/A'}) : {nom_visiteur} pour RDV avec {organisateur}."
                                        action_entree = "Présence enregistrée (Badge permanent Prestataire AEOS)."
                                    else:
                                        desc_entree = f"Arrivée visiteur attendu : {nom_visiteur} (Badge {badge_sel}) pour {organisateur} ({email_visiteur})."
                                        action_entree = (
                                            "Accueil effectué et badge remis."
                                        )

                                    payload_mc = {
                                        "reference": f"{ref_entree}-{ref_time}",
                                        "vacation_id": vac_id,
                                        "site_id": site_actuel,
                                        "agent_nom": agent_connecte,
                                        "horodatage": now_nc.isoformat(),
                                        "type_evenement": "VISITEUR",
                                        "description": desc_entree,
                                        "actions_menees": action_entree,
                                    }
                                    try:
                                        supabase.table("mc_evenements").insert(
                                            payload_mc
                                        ).execute()
                                        st.toast(
                                            f"Arrivée de {nom_visiteur} enregistrée !",
                                            icon="✅",
                                        )
                                        st.rerun()
                                    except Exception as e:
                                        st.error(f"Erreur enregistrement MC : {e}")

                            with c_btn_abs:
                                if st.button(
                                    "❌ Absent / Annulé",
                                    key=f"btn_abs_{idx}",
                                    use_container_width=True,
                                    help="Consigner l'absence et retirer de la liste",
                                ):
                                    payload_mc_absent = {
                                        "reference": f"REF-VIS-ABS-{ref_time}",
                                        "vacation_id": vac_id,
                                        "site_id": site_actuel,
                                        "agent_nom": agent_connecte,
                                        "horodatage": now_nc.isoformat(),
                                        "type_evenement": "VISITEUR",
                                        "description": (
                                            f"Visiteur non présenté : {nom_visiteur} ({email_visiteur}) pour {organisateur}."
                                        ),
                                        "actions_menees": "Absence consignée en Main Courante.",
                                    }
                                    try:
                                        supabase.table("mc_evenements").insert(
                                            payload_mc_absent
                                        ).execute()
                                        st.toast(
                                            f"Absence de {nom_visiteur} consignée !",
                                            icon="🚫",
                                        )
                                        st.rerun()
                                    except Exception as e:
                                        st.error(f"Erreur enregistrement MC : {e}")

                    st.markdown("---")
        else:
            st.info(f"ℹ️ Aucun visiteur attendu le {selected_str_fr} dans le planning.")


if __name__ == "__main__":
    show()
