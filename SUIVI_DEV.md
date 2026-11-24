# 📋 ORBIS — Suivi de Développement

**Dernière mise à jour :** 23/11/2026 — création du suivi + branche `dev-2026-11`
**Branche courante :** `dev-2026-11` (créée depuis `main` @ `c1766b4`, **locale uniquement** — pas encore pushée sur origin)
**Branche prod :** `main` = `origin/main` (à jour)
**Ancienne branche `dev`** : obsolète (0 commit unique vs main, laissée telle quelle)

---

## 🗓️ Séance du 23/11 — Reprise : état des lieux + outillage

### Objectif
Reprendre le DEV sur ORBIS avec un suivi de développement propre et une branche dédiée.

### Travaux déjà livrés (sur `main`, commités et pushés)
- `c1766b4` **fix(permis)** : recherche par prénom/matricule corrigée (haystack
  normalisé en majuscules : nom + prénom + id_ident + service), filtre statut
  élargi `.neq("statut", "CLOTURE")` (les agents en statut badge A_IMPRIMER/IMPRIME…
  n'étaient plus masqués), pastille « Statut fiche » si ≠ ACTIF.
  **Testé contre la BDD réelle** : 132/132 agents trouvables par prénom et par
  matricule (avant : 0), ex. EYRIN Joy (A_IMPRIMER) à nouveau visible.
- `498973d` **fix(ci)** : migration workflows GitHub Actions vers node24
  (`actions/checkout@v7`, `actions/setup-python@v7` — node20 retiré des runners
  le 23/09/2026) dans `cron_permis.yml` + `rapport_rondes.yml` ; python 3.10→3.11
  dans `cron_permis.yml` (3.10 EOL). YAML parsé OK.
  **Restant à faire** : vérifier les 2 workflows dans l'onglet GitHub Actions
  (lancement manuel « Run workflow »).

### Audit sécurité du 23/11 (PARKÉ, à faire un week-end)
- Doc **local uniquement** : `docs/AUDIT_SECURITE_RLS_2026-11-23.md`
  (non commité car le dépôt GitHub `EKU687/ORBIS` est **public**).
- Constat : **RLS non protectrice** — la clé publishable `sbp_…` a un accès complet
  lecture/écriture/suppression sur toutes les tables `public` (19 tables ORBIS +
  tables d'autres projets sur le même Supabase `icjcseqyhlymfqcchlyl`) ;
  `Utilisateur.mdp` (bcrypt) et jetons `Sessions_Portail` (145, sans expiration)
  lisibles via l'API.
- Plan prêt dans le doc : service_role côté serveur + `ENABLE ROW LEVEL SECURITY`
  + REVOKE anon + rotation des clés + rollback documenté. **Impact** : apps en prod
  (ORBIS + portail `cadre-entreprise`) → à faire un week-end.

### Écart documentation ↔ code (signalé)
- `CONTEXT.md` affirme « Supabase avec RLS » — en réalité la RLS n'est pas
  activée/protectrice (audit 23/11). À corriger dans CONTEXT.md lors du chantier
  sécurité (CONTEXT.md = doc durable, modifié seulement si l'architecture change).

### Fichiers créés cette séance
- `SUIVI_DEV.md` (ce fichier)
- Branche `dev-2026-11` depuis `main`

### Tests exécutés
- (voir commits ci-dessus) — aucun nouveau test cette séance (création de doc/branche).

### Problèmes connus
- Workflows cron à re-vérifier dans l'onglet Actions (node24).
- `AGENTS.md` / `CONTEXT.md` présents mais **non suivis** (non commités).
- Sécurité RLS en attente (voir doc d'audit local).

### Prochaine action
- À définir avec l'utilisateur : prochain chantier DEV sur ORBIS main courante
  (CONTEXT.md §4 : MCE, ergonomie, alertes Brevo) ou chantier sécurité RLS.
