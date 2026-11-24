# =========================================================================
# MODULE : REGISTRE D'ÉVACUATION & RASSEMBLEMENT (views/evacuation_incendie.py)
# Inclus : Consolidation AEOS + Visiteurs ORBIS V3, Tri hiérarchisé,
#          Pointage séparé (Employés / Prestataires / Visiteurs),
#          et Règle Anti-Doublon stricte pour Prestataires Habilités & Agents GNC.
# =========================================================================
import datetime
from pathlib import Path
import re
import sys
import zoneinfo
import pandas as pd
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.append(str(ROOT_DIR))

from utils.db_client import supabase
from utils.site_tools import normaliser_site

TZ_NC = zoneinfo.ZoneInfo("Pacific/Noumea")

# Alias legacy : le flux AEOS externe (hors dépôt) écrit encore site_id='DINUM',
# qui désigne le site physique OUEMO (décision 25/11).
ALIAS_SITE_LEGACY = {"SITE OUEMO": ["SITE OUEMO", "DINUM"]}


def get_now_nc() -> datetime.datetime:
    return datetime.datetime.now(TZ_NC)


def fetch_aeos_presents(site_id: str) -> list[dict]:
    """Récupère les permanents présents remontés automatiquement par AEOS.

    25/11 multisite : STRICTEMENT le site demandé (fail-closed). L'ancien
    « repli de sécurité » qui remontait TOUS les sites quand le site strict
    était vide a été supprimé (c'était la fuite cross-site de « Présences
    sur site »). Alias legacy géré : 'DINUM' = 'SITE OUEMO' (flux AEOS
    externe). Dédoublonnage par nom (le flux externe réécrit des lignes).
    """
    try:
        site_target = normaliser_site(site_id) or "DINUM"
        valeurs = ALIAS_SITE_LEGACY.get(site_target, [site_target])
        if len(valeurs) > 1:
            res = (
                supabase.table("aeos_presence")
                .select("*")
                .in_("site_id", valeurs)
                .execute()
            )
        else:
            res = (
                supabase.table("aeos_presence")
                .select("*")
                .eq("site_id", site_target)
                .execute()
            )
        # Dédoublonnage par nom (garde la ligne la plus récente)
        dedup: dict[str, dict] = {}
        for row in res.data or []:
            nom = (
                f"{row.get('nom', '')} {row.get('prenom', '')}".strip().upper()
                or str(row.get("nom_complet", "")).strip().upper()
            )
            if not nom:
                continue
            courant = dedup.get(nom)
            if not courant or str(row.get("updated_at") or "") >= str(
                courant.get("updated_at") or ""
            ):
                dedup[nom] = row
        return list(dedup.values())
    except Exception as e:
        st.error(f"⚠️ Erreur chargement AEOS : {e}")
        return []


def fetch_orbis_visiteurs_presents(site_id: str) -> list[dict]:
    """Récupère tous les visiteurs et livreurs actuellement sur site depuis BDD (mc_evenements + badges_temporaires)."""
    clean_visiteurs = []
    site_target = str(site_id).upper().strip() if site_id else "DINUM"
    now_nc = get_now_nc()
    dt_start = datetime.datetime.combine(
        now_nc.date(), datetime.time.min, tzinfo=TZ_NC
    ).isoformat()
    dt_end = datetime.datetime.combine(
        now_nc.date(), datetime.time.max, tzinfo=TZ_NC
    ).isoformat()

    try:
        # 1. Source A : badges_temporaires
        res_bdg = (
            supabase.table("badges_temporaires")
            .select("*")
            .eq("site_id", site_target)
            .eq("statut", "EN_COURS")
            .execute()
        )
        for vis in res_bdg.data or []:
            # 25/11 : colonnes réelles de badges_temporaires (beneficiaire_nom,
            # numero_badge, type_beneficiaire, societe_organisme, observations)
            nom_test = (
                vis.get("beneficiaire_nom")
                or vis.get("nom_porteur")
                or vis.get("nom_agent")
                or vis.get("nom_complet")
                or vis.get("nom")
                or ""
            )
            if str(nom_test).strip() and str(nom_test).strip().upper() != "INCONNU":
                clean_visiteurs.append(
                    {
                        "nom_porteur": str(nom_test).strip().upper(),
                        "num_badge": vis.get("numero_badge")
                        or vis.get("num_badge", "Sans Badge"),
                        "type_badge": vis.get("type_beneficiaire")
                        or vis.get("type_porteur", "VISITEUR"),
                        "organisme": vis.get("societe_organisme")
                        or vis.get("organisme", "Extérieur"),
                        "hote_referent": vis.get("observations", "Non précisé"),
                    }
                )

        # 2. Source B : Recherche des entrées sans sortie du jour dans mc_evenements (ASAP, CSV, Imprévus)
        res_mc = (
            supabase.table("mc_evenements")
            .select("*")
            .eq("site_id", site_target)
            .eq("type_evenement", "VISITEUR")
            .gte("horodatage", dt_start)
            .lte("horodatage", dt_end)
            .order("horodatage", desc=False)
            .execute()
        )

        presents_mc = {}
        for ev in res_mc.data or []:
            ref = str(ev.get("reference", ""))
            desc = str(ev.get("description", ""))

            # Extraction propre du nom du visiteur depuis la description
            if ":" in desc:
                apres_col = desc.split(":", 1)[1]
                nom_key = (
                    re.split(r"\s+(?:pour|\(|avec|\.)", apres_col, flags=re.IGNORECASE)[
                        0
                    ]
                    .strip()
                    .upper()
                )
            else:
                nom_key = desc.strip().upper()

            if "-IN" in ref:
                bdg_val = "Sans Badge"
                if "LIVRAISON" in desc.upper():
                    bdg_val = "LIVRAISON"
                elif "DEPOT" in desc.upper() or "MATERIEL" in desc.upper():
                    bdg_val = "DEPOT_MATERIEL"
                elif "GNC" in desc.upper():
                    bdg_val = "AGENT_GNC"
                elif "PRESTA" in desc.upper():
                    bdg_val = "PRESTATAIRE_HABILITE"
                elif "BADGE" in desc.upper():
                    match = re.search(
                        r"Badge\s+([VTL]\.?[0-9A-Z_]+)", desc, re.IGNORECASE
                    )
                    if match:
                        bdg_val = match.group(1).upper()

                presents_mc[nom_key] = {
                    "nom_porteur": nom_key,
                    "num_badge": bdg_val,
                    "type_badge": "VISITEUR",
                    "organisme": "Extérieur",
                    "hote_referent": "Accueilli sur site",
                }
            elif "-OUT" in ref or "-ABS" in ref:
                presents_mc.pop(nom_key, None)

        # 3. Déduplication par nom entre les deux sources ORBIS
        noms_existants = {v["nom_porteur"] for v in clean_visiteurs}
        for nom_mc, info_mc in presents_mc.items():
            if nom_mc not in noms_existants:
                clean_visiteurs.append(info_mc)

        return clean_visiteurs

    except Exception as e:
        st.error(f"⚠️ Erreur chargement Visiteurs ORBIS : {e}")
        return clean_visiteurs


def afficher_tableau_pointage(df_data: pd.DataFrame, key_suffix: str):
    """Affiche un tableau interactif Streamlit avec case de pointage et progression."""
    if df_data.empty:
        st.info("ℹ️ Personne recensée dans cette catégorie.")
        return

    df_display = df_data.copy()
    if "Présent au Rassemblement" not in df_display.columns:
        df_display.insert(0, "Présent au Rassemblement", False)

    cols_to_show = [
        "Présent au Rassemblement",
        "Source",
        "Nom & Prénom",
        "Service / Société",
        "Catégorie",
        "Badge / Mode",
        "Zone",
    ]
    df_display = df_display[cols_to_show]

    edited_df = st.data_editor(
        df_display,
        column_config={
            "Présent au Rassemblement": st.column_config.CheckboxColumn(
                "Pointage 🟢",
                help="Cocher au point de rassemblement",
                default=False,
            ),
            "Source": st.column_config.TextColumn("Origine", width="small"),
            "Nom & Prénom": st.column_config.TextColumn("Nom & Prénom", width="medium"),
            "Service / Société": st.column_config.TextColumn(
                "Service / Société", width="medium"
            ),
            "Catégorie": st.column_config.TextColumn("Type", width="small"),
            "Badge / Mode": st.column_config.TextColumn("Badge", width="small"),
        },
        disabled=[
            "Source",
            "Nom & Prénom",
            "Service / Société",
            "Catégorie",
            "Badge / Mode",
            "Zone",
        ],
        hide_index=True,
        use_container_width=True,
        key=f"editor_{key_suffix}",
    )

    nb_pointes = edited_df["Présent au Rassemblement"].sum()
    total_cat = len(edited_df)
    ratio = nb_pointes / total_cat if total_cat > 0 else 0
    st.progress(ratio)
    st.caption(
        f"Status Pointage : **{nb_pointes} / {total_cat}** personnes localisées."
    )


def show():
    st.title("🚨 Registre de Présence & Évacuation Incendie")
    st.caption(
        "Console de crise et d'appel au point de rassemblement (Consolidation AEOS + ORBIS V3)."
    )

    site_actuel = st.session_state.get("site_actif", "DINUM")

    # Bouton de rafraîchissement
    c_title1, c_title2 = st.columns([3, 1])
    with c_title2:
        if st.button("🔄 Actualiser la liste", use_container_width=True):
            st.rerun()

    # 1. Chargement des données Supabase
    data_aeos = fetch_aeos_presents(site_actuel)
    data_visiteurs = fetch_orbis_visiteurs_presents(site_actuel)

    liste_globale = []
    noms_presents_aeos = set()

    # 2. Formatage et comptage des permanents AEOS (Source prioritaire pour les cartes permanentes)
    for item in data_aeos:
        nom_aff = f"{item.get('nom', '')} {item.get('prenom', '')}".strip().upper()
        if not nom_aff:
            nom_aff = str(item.get("nom_complet", "INCONNU")).strip().upper()

        if nom_aff:
            noms_presents_aeos.add(nom_aff)

        raw_type = str(item.get("type_personne", "Employé")).strip()
        is_presta = "PRESTA" in raw_type.upper()

        ordre_tri = 2 if is_presta else 1
        cat_lib = "Prestataire" if is_presta else "Employé"

        liste_globale.append(
            {
                "Source": "🏢 AEOS",
                "Nom & Prénom": nom_aff,
                "Service / Société": item.get("service", "DINUM"),
                "Catégorie": cat_lib,
                "Badge / Mode": "Carte Permanente",
                "Zone": item.get("zone_acces", "Zone sur site"),
                "Ordre_Tri": ordre_tri,
            }
        )

    # 3. Formatage des visiteurs ORBIS avec règles d'exclusion anti-doublon strictes
    for vis in data_visiteurs:
        bdg = str(vis.get("num_badge", "Sans Badge")).strip().upper()
        type_badge = str(vis.get("type_badge", "")).strip().upper()
        nom_aff = (
            (
                vis.get("nom_porteur")
                or vis.get("nom_agent")
                or vis.get("nom_complet")
                or vis.get("nom")
                or "Visiteur"
            )
            .strip()
            .upper()
        )

        # 🚫 RÈGLE DE SÛRETÉ ANTI-DOUBLON :
        # - Les badges T (agents permanents avec oubli)
        # - Les modes AGENT_GNC et PRESTATAIRE_HABILITE
        # - Les personnes déjà recensées par le serveur AEOS
        is_badge_agent_ou_presta = (
            bdg.startswith("T")
            or bdg in ["AGENT_GNC", "PRESTATAIRE_HABILITE"]
            or "AGENT" in type_badge
            or "TEMPORAIRE" in type_badge
        )
        est_deja_comptabilise_aeos = nom_aff in noms_presents_aeos

        if is_badge_agent_ou_presta or est_deja_comptabilise_aeos:
            continue  # On ignore pour éviter le double comptage avec AEOS

        cat = (
            "📦 LIVRAISON"
            if bdg == "LIVRAISON"
            else ("📦 DÉPÔT MATÉRIEL" if bdg == "DEPOT_MATERIEL" else "✍️ VISITEUR")
        )

        liste_globale.append(
            {
                "Source": "✍️ ORBIS V3",
                "Nom & Prénom": nom_aff,
                "Service / Société": vis.get("organisme", "Extérieur"),
                "Catégorie": cat,
                "Badge / Mode": bdg,
                "Zone": f"Hôte: {vis.get('hote_referent', 'Non précisé')}",
                "Ordre_Tri": 3,  # 3=Visiteurs / Livreurs
            }
        )

    if not liste_globale:
        st.info("ℹ️ Aucune personne recensée actuellement sur le site.")
        return

    df_presents = pd.DataFrame(liste_globale)

    # 🎯 TRI HIERARCHIQUE : PAR TYPE (Employés -> Prestataires -> Visiteurs) PUIS PAR NOM
    df_presents.sort_values(
        by=["Ordre_Tri", "Nom & Prénom"], ascending=[True, True], inplace=True
    )

    # Décompte par sous-groupes
    df_employes = df_presents[df_presents["Ordre_Tri"] == 1]
    df_prestataires = df_presents[df_presents["Ordre_Tri"] == 2]
    df_visiteurs = df_presents[df_presents["Ordre_Tri"] == 3]

    cnt_emp = len(df_employes)
    cnt_presta = len(df_prestataires)
    cnt_vis = len(df_visiteurs)
    total_general = len(df_presents)

    # 4. Métriques synthétiques
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("🚨 Total sur Site", f"{total_general} pers.")
    m2.metric("👔 Employés (Public)", f"{cnt_emp} pers.")
    m3.metric("🛠️ Prestataires", f"{cnt_presta} pers.")
    m4.metric("✍️ Visiteurs / Livreurs", f"{cnt_vis} pers.")

    st.markdown("---")

    # 5. Filtre de recherche universel
    recherche_nom = st.text_input(
        "🔍 Rechercher une personne ou un service :", placeholder="Ex: KUTER ou SIN"
    )

    if recherche_nom.strip():
        term = recherche_nom.strip().upper()
        df_presents = df_presents[
            df_presents["Nom & Prénom"].str.upper().str.contains(term)
            | df_presents["Service / Société"].str.upper().str.contains(term)
        ]
        # Re-calcul des sous-groupes filtrés
        df_employes = df_presents[df_presents["Ordre_Tri"] == 1]
        df_prestataires = df_presents[df_presents["Ordre_Tri"] == 2]
        df_visiteurs = df_presents[df_presents["Ordre_Tri"] == 3]

    # 6. RUPTURE PAR ONGLETS DÉDIÉS + VUE CONSOLIDÉE
    tab_globale, tab_emp, tab_presta, tab_vis = st.tabs(
        [
            f"📊 Liste Consolidée ({len(df_presents)})",
            f"👔 Employés ({len(df_employes)})",
            f"🛠️ Prestataires ({len(df_prestataires)})",
            f"✍️ Visiteurs / Livreurs ({len(df_visiteurs)})",
        ]
    )

    with tab_globale:
        st.markdown("### 📋 Liste Générale Triée (Employés ➔ Prestataires ➔ Visiteurs)")
        afficher_tableau_pointage(df_presents, "globale")

    with tab_emp:
        st.markdown("### 👔 Liste des Employés / Agents Publics")
        afficher_tableau_pointage(df_employes, "employes")

    with tab_presta:
        st.markdown("### 🛠️ Liste des Prestataires")
        afficher_tableau_pointage(df_prestataires, "prestataires")

    with tab_vis:
        st.markdown("### ✍️ Liste des Visiteurs & Livreurs")
        afficher_tableau_pointage(df_visiteurs, "visiteurs")


if __name__ == "__main__":
    show()
