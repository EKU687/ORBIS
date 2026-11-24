# =========================================================================
# MODULE : GESTION DES BADGES PHYSIQUES PAR SITE (views/badges_sites_admin.py)
# Chantier multisite 25/11 : chaque site actif possède sa PROPRE liste de
# badges Visiteurs (V.xxx) et Temporaires (T.xxx), stockée dans sites_badges.
# Réservé aux administrateurs (ADMIN / SUPER_ADMIN / CHARGE_SURETE) — le COS
# n'y a pas accès (séparation des rôles du 25/11).
# =========================================================================
from pathlib import Path
import sys

import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.append(str(ROOT_DIR))

from utils.db_client import supabase
from utils.site_tools import CATEGORIES_BADGES, normaliser_site

ROLES_AUTORISES = ["ADMIN", "SUPER_ADMIN", "CHARGE_SURETE"]


def _fetch_rows(site: str, categorie: str) -> list[dict]:
    res = (
        supabase.table("sites_badges")
        .select("id, numero, actif, created_at")
        .eq("site_id", site)
        .eq("categorie", categorie)
        .order("numero")
        .execute()
    )
    return res.data or []


def show():
    st.title("🏷️ Badges par Site (Admin)")
    st.caption(
        "Définit la liste des badges physiques (Visiteurs V.xxx / Temporaires"
        " T.xxx) propres à chaque site. Les postes de garde ne proposeront que"
        " la liste du site actif."
    )

    # --- 1. CONTRÔLE D'ACCÈS ---
    user_profile = st.session_state.get("user_profile", {})
    role = str(user_profile.get("role", "")).upper().strip()
    if role not in ROLES_AUTORISES:
        st.error(
            "⛔ Accès restreint : seuls les administrateurs et responsables de"
            " sûreté peuvent gérer les badges par site."
        )
        st.stop()

    site_actuel = normaliser_site(st.session_state.get("site_actif", "DINUM"))
    st.info(f"📍 Site concerné : **{site_actuel}** (sélecteur de site en sidebar)")

    try:
        supabase.table("sites_badges").select("id").limit(1).execute()
    except Exception as e:
        st.error(
            "❌ Table `sites_badges` introuvable : exécutez d'abord la migration"
            f" `sql/migration_sites_badges.sql` dans Supabase. ({e})"
        )
        st.stop()

    for categorie in CATEGORIES_BADGES:
        prefixe = "V" if categorie == "VISITEUR" else "T"
        st.markdown(f"### {categorie} — badges du site {site_actuel}")
        rows = _fetch_rows(site_actuel, categorie)
        actifs = [r for r in rows if r.get("actif")]
        inactifs = [r for r in rows if not r.get("actif")]

        if actifs:
            st.write("Numéros actifs : " + ", ".join(f"`{r['numero']}`" for r in actifs))
        else:
            st.warning(f"Aucun badge {categorie} actif pour ce site.")

        # --- Ajout ---
        with st.form(f"form_add_{categorie}", clear_on_submit=True):
            c1, c2 = st.columns([1, 2])
            with c1:
                numero = st.text_input(
                    "Numéro de badge *",
                    placeholder=f"Ex: {prefixe}.031",
                    max_chars=12,
                )
            with c2:
                st.write("")
                st.write("")
                ajout = st.form_submit_button("➕ Ajouter ce badge au site", type="primary")
            if ajout:
                num = normaliser_site(numero)
                if not num:
                    st.error("⚠️ Numéro obligatoire.")
                elif not num.startswith(f"{prefixe}."):
                    st.error(f"⚠️ Un badge {categorie} doit commencer par « {prefixe}. » (ex: {prefixe}.001).")
                else:
                    try:
                        supabase.table("sites_badges").upsert(
                            {
                                "site_id": site_actuel,
                                "categorie": categorie,
                                "numero": num,
                                "actif": True,
                            },
                            on_conflict="site_id,categorie,numero",
                        ).execute()
                        st.toast(f"✅ Badge {num} ajouté pour {site_actuel}.", icon="✅")
                        st.rerun()
                    except Exception as e:
                        st.error(f"❌ Erreur ajout : {e}")

        # --- Suppression (désactivation) ---
        if actifs:
            with st.expander(f"🗑️ Retirer un badge {categorie} du site"):
                for r in actifs:
                    c1, c2 = st.columns([3, 1])
                    with c1:
                        st.write(f"`{r['numero']}`")
                    with c2:
                        if st.button(
                            "🗑️ Retirer",
                            key=f"del_{categorie}_{r['id']}",
                            use_container_width=True,
                        ):
                            try:
                                supabase.table("sites_badges").update(
                                    {"actif": False}
                                ).eq("id", r["id"]).execute()
                                st.toast(f"Badge {r['numero']} retiré du site.", icon="🗑️")
                                st.rerun()
                            except Exception as e:
                                st.error(f"❌ Erreur suppression : {e}")

        if inactifs:
            st.caption(
                "Retirés du site : " + ", ".join(f"`{r['numero']}`" for r in inactifs)
            )
        st.markdown("---")


if __name__ == "__main__":
    show()
