# =========================================================================
# SYNC RDV : Google Sheet ASAP (onglet RendezVous) -> BDD orbis_visiteurs_importes
# =========================================================================
# Utilisable :
#   - depuis l'app Streamlit (bouton manuel agent dans views/visiteurs_attendus.py)
#   - depuis un cron GitHub Actions (services/cron_sync_rdv_asap.py, à venir)
#   - en CLI : python utils/rdv_sync.py [--dry-run] [--site "SITE OUEMO"] [--jours 14]
#
# Principe : le sheet reste la source de saisie (inchangé, pas de colonne site).
# La BDD orbis_visiteurs_importes reste la source d'affichage (cloisonnée par site).
# Les lignes synchronisées sont marquées cree_par='SYNC_ASAP' et rapprochées par
# clé naturelle (date_visite, nom, heure_arrivee) : insert / update / delete des
# lignes obsolètes. Aucun schéma modifié (pas de migration SQL requise).
# =========================================================================
import csv
import datetime
import io
import os
import sys
import unicodedata
import urllib.request
import zoneinfo
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT_DIR / ".env")
except Exception:
    pass

from utils.db_client import supabase

TZ_NC = zoneinfo.ZoneInfo("Pacific/Noumea")

# Sheet ASAP (onglet RendezVous) — URL publique gviz (lecture seule)
URL_ASAP_CSV = os.getenv(
    "ASAP_RDV_CSV_URL",
    "https://docs.google.com/spreadsheets/d/1cKIlYixzeFtJSO3hVQKjkSv_GRPPqEqkzA7zUbSNyKo/gviz/tq?tqx=out:csv&sheet=RendezVous",
)

CREE_PAR_SYNC = "SYNC_ASAP"
JOURS_FENET_DEFAUT = 14
SITE_DEFAUT = os.getenv("RDV_SITE_ID", "SITE OUEMO")


def _norm(s: str) -> str:
    """Normalise un nom de colonne : minuscules, sans accents (comparaison robuste)."""
    s = unicodedata.normalize("NFKD", str(s or ""))
    return "".join(c for c in s if not unicodedata.combining(c)).strip().lower()


def _col(row: dict, *noms: str) -> str:
    """Retourne la valeur d'une colonne du sheet en matchant son nom normalisé."""
    for k, v in row.items():
        if _norm(k) in noms:
            return str(v or "").strip()
    return ""


def _parse_date_iso(raw: str) -> str | None:
    raw = (raw or "").strip()
    if not raw:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def fetch_sheet_rdv() -> list[dict]:
    """Lit le CSV gviz du sheet ASAP et retourne les lignes brutes (dicts)."""
    req = urllib.request.Request(URL_ASAP_CSV, headers={"User-Agent": "Mozilla/5.0"})
    data = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")
    return list(csv.DictReader(io.StringIO(data)))


def sync_rdv_depuis_sheet(
    site_id: str,
    jours_fenetre: int = JOURS_FENET_DEFAUT,
    dry_run: bool = False,
) -> dict:
    """Synchronise le sheet ASAP (fenêtre aujourd'hui -> +jours_fenetre, heure NC)
    vers orbis_visiteurs_importes pour le site donné.

    Retourne un dict {fetched, inserted, updated, deleted, skipped, dry_run, error?}.
    En dry_run=True : aucune écriture BDD (lecture seule).
    """
    result = {
        "fetched": 0,
        "inserted": 0,
        "updated": 0,
        "deleted": 0,
        "skipped": 0,
        "dry_run": dry_run,
    }
    try:
        aujourdhui = datetime.datetime.now(TZ_NC).date()
        fenetre = [
            (aujourdhui + datetime.timedelta(days=i)).isoformat()
            for i in range(max(1, jours_fenetre) + 1)
        ]

        rows = fetch_sheet_rdv()
        result["fetched"] = len(rows)

        # Lignes du sheet dans la fenêtre, normalisées
        sheet_records: dict[tuple, dict] = {}
        for r in rows:
            date_iso = _parse_date_iso(_col(r, "date"))
            if not date_iso or date_iso not in fenetre:
                result["skipped"] += 1
                continue
            nom = _col(r, "nom").upper()
            if not nom or nom in ("NAN", "NONE"):
                result["skipped"] += 1
                continue
            h_arr = _col(r, "heure arrivee", "heure d'arrivee") or "--:--"
            h_dep = _col(r, "heure depart", "heure de depart") or "--:--"
            email = _col(r, "email")
            if email.upper() in ("", "NAN", "NONE"):
                email = "N/A"
            statut = _col(r, "statut").upper() or "CONFIRME"
            organisateur = _col(r, "organisateur", "organisateur(s)") or "Non précisé"
            key = (date_iso, nom, h_arr)
            sheet_records[key] = {
                "site_id": site_id,
                "date_visite": date_iso,
                "heure_arrivee": h_arr,
                "heure_depart": h_dep,
                "nom": nom,
                "email": email,
                "organisateur": organisateur,
                "statut": statut,
                "cree_par": CREE_PAR_SYNC,
            }

        # Lignes ASAP existantes en BDD pour le site et la fenêtre
        res_exist = (
            supabase.table("orbis_visiteurs_importes")
            .select("id, date_visite, heure_arrivee, nom, heure_depart, email, organisateur, statut")
            .eq("site_id", site_id)
            .eq("cree_par", CREE_PAR_SYNC)
            .in_("date_visite", fenetre)
            .execute()
        )
        existing: dict[tuple, dict] = {}
        for row in res_exist.data or []:
            key = (
                str(row.get("date_visite"))[:10],
                str(row.get("nom") or "").strip().upper(),
                str(row.get("heure_arrivee") or "").strip(),
            )
            existing[key] = row

        a_inserer = []
        a_updater = []
        for key, rec in sheet_records.items():
            old = existing.get(key)
            if old is None:
                a_inserer.append(rec)
            else:
                diff = any(
                    str(old.get(f) or "") != str(rec.get(f) or "")
                    for f in ("heure_depart", "email", "organisateur", "statut")
                )
                if diff:
                    upd = {f: rec[f] for f in ("heure_depart", "email", "organisateur", "statut")}
                    upd["id"] = old["id"]
                    a_updater.append(upd)

        cles_supprimees = [old["id"] for key, old in existing.items() if key not in sheet_records]

        result["inserted"] = len(a_inserer)
        result["updated"] = len(a_updater)
        result["deleted"] = len(cles_supprimees)

        if dry_run:
            return result

        if a_inserer:
            supabase.table("orbis_visiteurs_importes").insert(a_inserer).execute()
        for upd in a_updater:
            uid = upd.pop("id")
            supabase.table("orbis_visiteurs_importes").update(upd).eq("id", uid).execute()
        if cles_supprimees:
            supabase.table("orbis_visiteurs_importes").delete().in_("id", cles_supprimees).execute()

        return result
    except Exception as e:
        result["error"] = f"{type(e).__name__}: {e}"
        return result


if __name__ == "__main__":
    args = sys.argv[1:]
    dry = "--dry-run" in args
    site = SITE_DEFAUT
    jours = JOURS_FENET_DEFAUT
    if "--site" in args:
        site = args[args.index("--site") + 1]
    if "--jours" in args:
        jours = int(args[args.index("--jours") + 1])
    print(f"Sync RDV sheet ASAP -> BDD | site={site} | fenetre={jours} j | dry_run={dry}")
    res = sync_rdv_depuis_sheet(site, jours_fenetre=jours, dry_run=dry)
    print("RESULTAT:", res)
    sys.exit(0 if "error" not in res else 1)
