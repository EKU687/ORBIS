# =========================================================================
# utils/site_tools.py — Outillage MULTISITE (chantier 25/11)
# - Résolution nom_site -> UUID Sites.id
# - Liste des badges physiques configurés PAR SITE (table sites_badges)
# - Liste des hôtes référents filtrée PAR SITE (Agents_Publics.id_site,
#   Prestataires.id_sites)
# Principe : "fail-closed" — si le site est inconnu, on renvoie une liste
# VIDE (jamais les données d'un autre site).
# =========================================================================
from utils.db_client import supabase

CATEGORIES_BADGES = ["VISITEUR", "TEMPORAIRE"]

# Valeurs historiques (fallback si la table sites_badges n'existe pas encore :
# migration non appliquée). Ne s'applique que si AUCUN site n'est configuré.
BADGES_FALLBACK = {
    "VISITEUR": [f"V.{i:03d}" for i in range(1, 31)],
    "TEMPORAIRE": [f"T.{i:03d}" for i in range(1, 21)],
}


def normaliser_site(site_id) -> str:
    """Normalise un identifiant de site : str, upper, strip (ex: 'SITE OUEMO')."""
    return str(site_id or "").strip().upper()


def site_uuid_from_nom(nom_site: str):
    """Retourne l'UUID (Sites.id) correspondant au nom_site, ou None."""
    nom = normaliser_site(nom_site)
    if not nom:
        return None
    try:
        res = (
            supabase.table("Sites")
            .select("id")
            .eq("nom_site", nom)
            .limit(1)
            .execute()
        )
        if res.data:
            return res.data[0]["id"]
    except Exception as e:
        print(f"site_uuid_from_nom({nom_site}) : {e}")
    return None


def fetch_badges_site(site_nom: str, categorie: str):
    """
    Liste des numéros de badges physiques configurés pour UN site et UNE
    catégorie ('VISITEUR' -> V.001..., 'TEMPORAIRE' -> T.001...).

    Retourne (liste_numeros, source) avec source :
      - 'bdd'      : lignes trouvées dans sites_badges pour ce site
      - 'vide'     : la table existe et est peuplée, mais PAS ce site
                     -> liste vide (cloisonnement strict)
      - 'fallback' : table absente/non peuplée (migration non appliquée)
                     -> valeurs historiques (rétro-compatibilité)
    """
    categorie = str(categorie or "").strip().upper()
    site = normaliser_site(site_nom)
    fallback = list(BADGES_FALLBACK.get(categorie, []))
    if not site or categorie not in CATEGORIES_BADGES:
        return fallback, "fallback"
    try:
        res = (
            supabase.table("sites_badges")
            .select("numero")
            .eq("site_id", site)
            .eq("categorie", categorie)
            .eq("actif", True)
            .order("numero")
            .execute()
        )
        rows = [str(r.get("numero", "")).strip().upper() for r in (res.data or [])]
        rows = [r for r in rows if r]
        if rows:
            return rows, "bdd"
        # Table présente mais site non configuré : fail-closed SAUF si la table
        # est totalement vide (migration pas encore exécutée -> fallback).
        res_all = (
            supabase.table("sites_badges")
            .select("id", count="exact")
            .limit(1)
            .execute()
        )
        total = getattr(res_all, "count", 0) or 0
        if total > 0:
            return [], "vide"
        return fallback, "fallback"
    except Exception as e:
        print(f"fetch_badges_site({site}, {categorie}) : {e}")
        return fallback, "fallback"


def fetch_hotes_site(site_nom: str) -> list[str]:
    """
    Liste des hôtes référents (Agents Publics + Prestataires) UNIQUEMENT du
    site demandé. Fail-closed : site inconnu -> liste vide.
    """
    uuid_site = site_uuid_from_nom(site_nom)
    if not uuid_site:
        return []
    hotes = []
    try:
        res_agents = (
            supabase.table("Agents_Publics")
            .select("nom, prenom")
            .eq("id_site", uuid_site)
            .neq("statut", "CLOTURE")
            .order("nom")
            .execute()
        )
        for ag in res_agents.data or []:
            nom = str(ag.get("nom") or "").strip().upper()
            prenom = str(ag.get("prenom") or "").strip().capitalize()
            if nom:
                hotes.append(f"{nom} {prenom} (Agent Public)")
    except Exception as e:
        print(f"fetch_hotes_site agents ({site_nom}) : {e}")
    try:
        res_presta = (
            supabase.table("Prestataires")
            .select("nom, prenom")
            .contains("id_sites", [uuid_site])
            .neq("statut", "CLOTURE")
            .order("nom")
            .execute()
        )
        for pr in res_presta.data or []:
            nom = str(pr.get("nom") or "").strip().upper()
            prenom = str(pr.get("prenom") or "").strip().capitalize()
            if nom:
                hotes.append(f"{nom} {prenom} (Prestataire)")
    except Exception as e:
        print(f"fetch_hotes_site prestataires ({site_nom}) : {e}")
    return sorted(set(hotes))
