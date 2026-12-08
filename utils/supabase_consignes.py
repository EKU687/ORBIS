import pandas as pd
from supabase import Client, create_client
import streamlit as st


@st.cache_resource
def get_supabase_client() -> Client:
    url = st.secrets.get("SUPABASE_URL")
    key = st.secrets.get("SUPABASE_KEY")
    if not url or not key:
        raise ValueError("Clés Supabase manquantes dans secrets.toml")
    return create_client(url, key)


# Maintien en cache des consignes pendant 10 secondes pour éviter d'interroger Supabase à chaque milliseconde
@st.cache_data(ttl=10)
def fetch_all_active_consignes_map() -> dict:
    """Charge toutes les consignes actives en 1 seule requête globale."""
    try:
        supabase = get_supabase_client()
        res = (
            supabase.table("nedap_agent_consignes")
            .select("*")
            .eq("is_active", True)
            .execute()
        )
        consignes = res.data or []

        # Indexation locale ultra-rapide par ID, Badge et Nom
        by_carrier = {}
        by_badge = {}
        by_name = {}

        for c in consignes:
            cid = c.get("carrier_id")
            if cid is not None and pd.notna(cid):
                try:
                    by_carrier[int(cid)] = c
                except (ValueError, TypeError):
                    pass

            if c.get("badge_number"):
                by_badge[str(c["badge_number"]).strip()] = c

            if c.get("agent_name"):
                by_name[str(c["agent_name"]).strip().lower()] = c

        return {
            "carrier": by_carrier,
            "badge": by_badge,
            "name": by_name,
            "raw": consignes,
        }
    except Exception as e:
        print(f"[SupabaseConsignes] Erreur chargement rapide : {e}")
        return {"carrier": {}, "badge": {}, "name": {}, "raw": []}


def get_active_consigne(
    carrier_id=None, badge_number=None, agent_name=None, consignes_map=None
):
    """Vérification instantanée en mémoire RAM (0 requête réseau)."""
    if not consignes_map:
        consignes_map = fetch_all_active_consignes_map()

    # 1. Par CarrierId (SÉCURISÉ CONTRE LES NaN / FLOAT INVALIDES)
    if carrier_id is not None and pd.notna(carrier_id):
        try:
            cid_int = int(carrier_id)
            if cid_int in consignes_map.get("carrier", {}):
                return consignes_map["carrier"][cid_int]
        except (ValueError, TypeError):
            pass

    # 2. Par Badge
    if (
        badge_number
        and pd.notna(badge_number)
        and str(badge_number).strip() in consignes_map.get("badge", {})
    ):
        return consignes_map["badge"][str(badge_number).strip()]

    # 3. Par Nom
    if agent_name and pd.notna(agent_name):
        name_clean = str(agent_name).strip().lower()
        if name_clean in consignes_map.get("name", {}):
            return consignes_map["name"][name_clean]

        # Recherche sous-chaîne partielle si besoin
        for registered_name, c_data in consignes_map.get("name", {}).items():
            if registered_name in name_clean or name_clean in registered_name:
                return c_data

    return None


def add_consigne(carrier_id, badge_number, agent_name, message, level="CRITICAL"):
    """Ajoute une consigne et Invalide le cache."""
    try:
        supabase = get_supabase_client()

        # Validation propre de carrier_id avant insertion
        valid_cid = None
        if carrier_id is not None and pd.notna(carrier_id):
            try:
                valid_cid = int(carrier_id)
            except (ValueError, TypeError):
                valid_cid = None

        data = {
            "carrier_id": valid_cid,
            "badge_number": (
                str(badge_number).strip()
                if (badge_number and pd.notna(badge_number))
                else None
            ),
            "agent_name": agent_name,
            "message_consigne": message,
            "niveau_urgence": level,
            "is_active": True,
        }
        supabase.table("nedap_agent_consignes").insert(data).execute()
        st.cache_data.clear()  # Invalidation instantanée
        return True
    except Exception as e:
        print(f"[SupabaseConsignes] Erreur ajout consigne : {e}")
        return False


def delete_consigne(consigne_id):
    """Supprime une consigne et Invalide le cache."""
    try:
        supabase = get_supabase_client()
        supabase.table("nedap_agent_consignes").delete().eq("id", consigne_id).execute()
        st.cache_data.clear()  # Invalidation instantanée
        return True
    except Exception as e:
        print(f"[SupabaseConsignes] Erreur suppression : {e}")
        return False
