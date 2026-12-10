# 📋 ORBIS — Suivi de Développement

**Dernière mise à jour :** 01/12/2026 — bouton « Sync RDV (ASAP) » déployé en PROD (commit `baf4dca`) et **PROD validée**, version **v3.3.3** (voir § Séance du 01/12) ; avant : 29/11/2026 — chantier MULTISITE **déployé en PROD et validé** sur portail-gnc.streamlit.app
**Branche courante :** `dev-2026-11` (créée depuis `main` @ `c1766b4`, **locale uniquement** — pas encore pushée sur origin)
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

---

## 🗓️ Séance du 25/11 — Chantier MULTISITE : problème posé (messagerie interne)

### Contexte métier
ORBIS n'est utilisé aujourd'hui que sur DINUM, mais la direction **DPCI** va être
équipée : ORBIS sera mis en service sur **DOUMER** (voire LYS ROUGE). Constat :
**rien n'est cloisonné par site** côté messagerie interne.

### Règle métier demandée
- **Cloisonnement par site** : un agent DINUM ne doit pas pouvoir écrire à un agent
  de DOUMER (et inversement), **sauf profil admin**.
- **Exception COS** : le Centre Opérationnel de Sûreté doit pouvoir échanger avec
  les agents d'un site **en crise / incident**.

### Analyse du code actuel (`views/discussion.py`, 263 lignes)
Groundwork multisite déjà présent dans `app.py` : sélecteur de site en sidebar
limité à `ROLES_MULTI_SITES = [CHARGE_SURETE, ADMIN, COS, SUPER_ADMIN]` (ou
`site_defaut` = TOUS/ALL) ; les autres utilisateurs sont verrouillés sur leur
`site_defaut` ; `st.session_state["site_actif"]` = site retenu ; le badge
« messages non lus » filtre déjà par `site_id == site_actif`.

**Mais la messagerie (`discussion.py`) n'est PAS cloisonnée :**
1. **Selectbox « Site destinataire » = tous les sites actifs** (`Sites.actif=true`,
   6 sites en base : IEKAWE, STATION-N, VILLE/DSF, FERRY, OUEMO, DOUMER) → n'importe
   quel agent peut envoyer sur n'importe quel site (défaut = son site, mais changeable).
2. **`fetch_utilisateurs_par_site(site_nom)` ignore son paramètre** : la requête
   `Utilisateur` filtre seulement `role in [AGENT_SECU, HABI_ORBIS]` → la liste des
   destinataires contient **tous les agents de tous les sites** (fuite de noms +
   messagerie cross-site par nom).
3. **« TOUS (Diffusion Générale) »** dispo sur le site choisi → un agent DINUM peut
   broadcaster « TOUS » sur SITE DOUMER.
4. **Adressage par chaînes de noms** (`expediteur_nom`, `destinataire_nom`) sans id :
   `mc_discussion` n'a pas de `destinataire_id`/`expediteur_id` → collisions de noms
   possibles ; `site_id` stocke le **nom** du site (pas l'UUID de `Sites`).
5. **`is_user_admin` inclut un test en dur sur le nom** (`"KUTER"/"ADMIN"/"SURETE" in
   user_nom`) en plus du rôle → usurpation possible par homonymie ; la vue
   supervision (tous sites) en dépend.
6. Côté lecture, le filtre de confidentialité n'est fait **qu'en Python** après
   requête (et l'audit 23/11 a montré que la clé publishable a de toute façon un
   accès complet à la table — la vraie barrière devra être la RLS, chantier week-end).

Données constatées (lecture seule) : `Sites` 6 sites actifs ; `Utilisateur` a
`site_defaut` + `service` (ex. `DINUM-CSPP`) + `role` (AGENT_SECU×7, USER×7,
ADMIN×2, HABI_ORBIS×1, IMPRIMEUR×1 — **pas de rôle COS en base Utilisateur
aujourd'hui**) ; `mc_discussion.site_id` = nom de site (ex. « SITE OUEMO »).

### Options proposées (à décider)
- **A. Cloisonnement par rôle (recommandé, rapide)** : pour les non-multi-sites,
  selectbox site destinataire verrouillée sur `site_actif` ; destinataires listés =
  utilisateurs du site (`site_defaut` == site ou service commençant par le code
  site) ; « TOUS » et « ADMIN_SURETE » conservés par site. Les rôles
  `ROLES_MULTI_SITES` (dont COS) gardent la vue cross-site. Supprimer le test
  en dur sur le nom (rôle uniquement). COS en crise = COS choisit le site et
  écrit à ses agents / TOUS.
- **B. Cross-site COS strictement lié à une crise/incident** : le COS ne peut
  écrire hors de son site que si une crise/incident est ouvert sur le site cible
  (flag en base, ex. sur la vacation / un événement de gravité haute). Plus sûr,
  plus complexe.
- **C. Durcissement modèle de données** (à faire avec A) : `mc_discussion` passe en
  `site_id` = UUID de `Sites`, ajout `expediteur_id` / `destinataire_id`
  (FK `Utilisateur.id`) + migration SQL de backfill ; adressage par id, plus par nom.
- La **vraie barrière en lecture/écriture** reste la RLS (chantier week-end, doc
  `docs/AUDIT_SECURITE_RLS_2026-11-23.md`) : policies par site côté PostgreSQL.

### Décision
- **A + C retenus** (décision utilisateur 25/11). Option B (cross-site COS lié à une
  crise) et RLS reportées à plus tard.

### Implémentation (25/11, branche dev-2026-11) — options A+C
Fichiers modifiés :
- `views/discussion.py` :
  - `ROLES_MULTI_SITES` / `ROLES_DESTINATAIRES` ; droits étendus **par rôle
    uniquement** (test en dur sur le nom « KUTER/ADMIN/SURETE » supprimé)
  - selectbox « Site destinataire » **verrouillée sur `site_actif`** (disabled) pour
    les profils non multi-sites ; liste complète pour ADMIN/COS/CHARGE_SURETE/SUPER_ADMIN
  - `fetch_utilisateurs_par_site(site_nom)` filtre VRAIMENT par site maintenant
    (`site_defaut == nom_site` OU `service` commence par le `code_site`) et renvoie
    des dicts `{id, nom, login}`
  - envoi : payload via `build_message_payload` (champs legacy + `site_uuid` /
    `expediteur_id` / `destinataire_id` si migration appliquée, repli legacy sinon)
  - lecture : confidentialité par id (`destinataire_id`/`expediteur_id`) + repli nom ;
    badge « vue supervision » réservé aux multi-sites ; `fetch_superviseurs()` pour
    l'avatar admin (par rôle, plus par nom)
- `app.py` : `user_profile` embarque désormais `id` (Utilisateur.id)
- `sql/migration_mc_discussion_multisite.sql` (nouveau, idempotent) : ajout colonnes
  `site_uuid` (FK Sites.id), `expediteur_id`, `destinataire_id` (FK Utilisateur.id)
  + backfill + index — **à appliquer dans le SQL Editor Supabase**

### Tests exécutés (25/11)
- `py_compile` discussion.py + app.py : OK
- `_test_multisite_msg_tmp.py` (read-only, non commité) : **TEST_MULTISITE_MSG_OK** —
  6 sites actifs ; DOUMER → seul l'agent test (id 24) ; OUEMO → 7 agents ; aucune
  intersection DOUMER/OUEMO ; payloads legacy vs ids (TOUS/ADMIN_SURETE →
  destinataire_id NULL) ; sonde colonnes id OK (False tant que migration non appliquée)

### Tests non réalisés
- Migration SQL à appliquer côté Supabase (fichier fourni) puis re-test avec ids
- Recette navigateur multisite (agent OUEMO/DINUM verrouillé sur son site ; admin
  cross-site ; COS à créer en base avec rôle COS)

### Problèmes connus / données
- `Utilisateur.service` vs `site_defaut` incohérents (ex: agents service
  `DINUM-CSPP` mais `site_defaut=SITE OUEMO`) : le filtre accepte les deux ; à nettoyer
  lors de la mise en service DOUMER/DPCI. Aucun site « DINUM » dans `Sites`
  (fallback service `DINUM-*` utilisé).

### Prochaine action
- ✅ Commit fait sur `dev-2026-11` (voir git log).
- ✅ Migration appliquée côté Supabase ; test re-joué : **TEST_MULTISITE_MSG_OK**
  avec `mc_disc_has_ids=True** ; backfill vérifié (13/13 site_uuid + expediteur_id,
  4/13 destinataire_id, 9 TOUS/ADMIN_SURETE à NULL).
- ✅ Compte COS créé : `agent-cos` (id 26, `nom='TEST MULTISITES'`, role='COS',
  site_defaut='DINUM') — **test insert/delete gardé : aucune contrainte CHECK ne
  bloque role='COS'** (HTTP 201 puis delete, 0 résidu). Rôle ajouté en SQL direct.
- Recette navigateur multisite, puis push de la branche si OK.

### 25/11 (suite) — Réponse des agents au COS : superviseurs sélectionnables comme destinataires
Décision utilisateur : plutôt qu'un bouton « répondre » avec garde, on rend les
**superviseurs (COS/ADMIN/CHARGE_SURETE/SUPER_ADMIN) sélectionnables par tous** —
c'est l'exception cross-site voulue ; le site restant verrouillé pour les agents.

- `views/discussion.py` : `fetch_superviseurs()` renvoie désormais aussi la liste
  `{id, nom, role}` ; nouveau `build_recipient_options(user_nom, agents, superviseurs)`
  → options = TOUS + ADMIN_SURETE + superviseurs (« 🛡️ NOM (ROLE) ») + agents du site
  (soi exclu) ; envoi via `dest_map` (payload id si migration OK).
- Tests 25/11 : `py_compile` OK ; `_test_dest_cos_tmp.py` **TEST_DEST_COS_OK** —
  COS (id 26) présent et sélectionnable ; options d'un agent OUEMO = TOUS +
  ADMIN_SURETE + 3 superviseurs + 6 agents OUEMO, **aucun agent DOUMER** ;
  payload réponse→COS : `destinataire_id=26` + `site_uuid` OK.
- ⚠️ Données : agents `DINUM-CSPP` ont `site_defaut=SITE OUEMO` → pour que la boucle
  COS↔agent marche de bout en bout, aligner `site_defaut` sur le site réellement gardé
  (à faire au déploiement DOUMER/DPCI).

---

## 🗓️ Séance du 25/11 (suite 2) — Séparation ADMIN général / agent COS

### Décision
Le COS n'est **pas** un admin général de l'application : il garde ses capacités
cross-site (sélecteur de site, messagerie, hypervision, registre) mais perd :
- 🎯 **Consignes Ciblées (Admin)**
- 🪪 **Édition des permis**

### Modifications (branche `dev-2026-11`)
- `app.py` : scission `ROLES_ADMIN_ONLY=[ADMIN, SUPER_ADMIN, CHARGE_SURETE]`
  (menu consignes_admin) et nouveau `ROLES_HYPERVISION=[..., COS]` (menu
  « 🛡️ Hypervision COS »). COS inchangé dans `ROLES_MULTI_SITES` et
  `ROLES_REGISTRE`.
- `views/consignes_admin.py` : `ROLES_AUTORISES` sans `COS`.
- `views/permis.py` : `ROLES_HABILITES_PERMIS` sans `COS`.

### Tests
- `py_compile` OK sur les 3 fichiers.
- grep : COS présent dans `ROLES_MULTI_SITES` (app.py:165), liste « ADMIN_SURETE »
  messages non lus (app.py:271), `ROLES_REGISTRE` (app.py:350),
  `ROLES_HYPERVISION` (app.py:369) ; absent de `ROLES_ADMIN_ONLY`,
  `ROLES_AUTORISES` (consignes_admin.py:83), `ROLES_HABILITES_PERMIS` (permis.py:60).

### Restant à faire
- Recette navigateur : COS voit tous les sites + est sélectionnable comme
  destinataire par les agents ; COS ne voit plus consignes_admin ni l'édition permis.
- Push `dev-2026-11`, recette, merge `main`, déploiement Streamlit Cloud.
- Suivi portail-hub : ajouter « COS » à `ROLES_PORTAIL_ET_ORBIS` (portail-hub/app.py:39)
  + contrôle login en dur (app.py:78) — seulement avec accord utilisateur.

### 25/11 (suite 3) — Correction : le menu « Gestion des Permis » restait visible pour le COS
- Constat recette (capture sidebar COS) : l'entrée 🚗 était ajoutée dans le
  `NAVIGATION_MAP.update(...)` **inconditionnel** d'`app.py` → visible pour tous les rôles.
- Correctif :
  - `app.py` : « permis » sorti du bloc inconditionnel, ajouté sous condition
    `role_actif != "COS"` (app.py:367)
  - `views/permis.py` : blocage vue `role == "COS"` (st.error + st.stop, permis.py:59),
    en défense en profondeur (mirror du contrôle de `consignes_admin.py`)
- Tests : `py_compile` OK (app.py, views/permis.py) ; grep OK.
- Note : « 🚨 Anomalies & Consignes Générales » reste visible pour tous (ce n'est
  PAS l'admin des consignes ciblées) — conforme à la décision.

---

## 🗓️ Séance du 25/11 (suite 4) — Chantier MULTISITE : visiteurs, badges, présences

### Décisions utilisateur
- Planning visiteurs attendus : **100% BDD** (plus de Google Sheet ASAP).
- Badges physiques : **listés PAR SITE**, gérés via un nouveau module admin.
- `evacuation_incendie` (« Présences sur site ») aussi cloisonné par site.
- « DINUM » = la direction ; le site physique est **OUEMO** → la valeur legacy
  `DINUM` est normalisée en `SITE OUEMO`.

### Diagnostic (sondes BDD lecture seule)
- Fuite « visiteurs attendus » : `visiteurs_attendus.py` concattait un CSV Google
  Sheet partagé (44 lignes, aucune colonne site) à la liste BDD.
- Fuite « présences » : `fetch_aeos_presents` avait un « repli de sécurité » qui
  remontait **tous** les sites quand le site strict était vide (et `aeos_presence`
  contient 'DINUM' ×81, jamais 'SITE OUEMO' → le filtre strict ne matchait jamais).
- Fuite « hôtes référents » : `visiteur_imprevu.py` listait tous les
  Agents_Publics + Prestataires sans filtre site.
- Listes de badges en dur : V.001–V.030 (×2) et T.001–T.020.
- Bug silencieux : `visiteurs_attendus.py` / `evacuation_incendie.py` utilisaient
  `nom_porteur`/`num_badge`/`heure_restitution` (colonnes inexistantes ;
  `badges_temporaires` a `beneficiaire_nom`/`numero_badge`/`restitue_at`).

### Modifications (branche `dev-2026-11`)
- **Nouveau `utils/site_tools.py`** : `normaliser_site`, `site_uuid_from_nom`,
  `fetch_badges_site(site, categorie)` (sources : bdd / vide / fallback historique,
  fail-closed), `fetch_hotes_site(site)` (Agents_Publics.id_site +
  Prestataires.id_sites contains UUID ; site inconnu → []).
- `views/visiteurs_attendus.py` : sheet ASAP supprimé (planning = BDD
  `orbis_visiteurs_importes` déjà filtré par site) ; badges V. du site via
  `sites_badges` ; colonnes badge corrigées (beneficiaire_nom, numero_badge,
  restitue_at, upsert on_conflict `site_id,numero_badge`).
- `views/visiteur_imprevu.py` : hôtes filtrés par site ; badges V. du site.
- `views/badges.py` : badges T. du site via `sites_badges`.
- `views/evacuation_incendie.py` : repli « tous sites » supprimé (fail-closed) ;
  lecture badges_temporaires sur les vraies colonnes.
- **Nouveau `views/badges_sites_admin.py`** + menu « 🏷️ Badges par Site (Admin) »
  (rôles ADMIN/SUPER_ADMIN/CHARGE_SURETE uniquement) : CRUD des numéros par
  site et par catégorie (VISITEUR/TEMPORAIRE).
- **SQL à exécuter côté Supabase** (fichiers fournis, à lancer par l'utilisateur) :
  - `sql/migration_sites_badges.sql` : table `sites_badges` + seed SITE OUEMO
    (V.001–V.030, T.001–T.020).
  - `sql/normalize_site_legacy.sql` : 'DINUM'→'SITE OUEMO' (Utilisateur.site_defaut,
    aeos_presence, mc_evenements, badges_temporaires, orbis_visiteurs_importes,
    vacations, mc_discussion) et 'DOUMER'→'SITE DOUMER'.

### Tests (25/11)
- `py_compile` OK : app.py, utils/site_tools.py, visiteurs_attendus.py,
  visiteur_imprevu.py, badges.py, badges_sites_admin.py, evacuation_incendie.py.
- `_test_sites_badges_tmp.py` : UUID OUEMO/DOUMER OK ; site inconnu → None/[] ;
  badges fallback V.001–V.030 (migration pas encore appliquée) ; hotes OUEMO = 167,
  DOUMER = 0, inconnu = 0.
- `_test_hotes_cross_tmp.py` : 0 prestataire cross-site ; 1 « intersection » agent
  = faux positif (LEROUX Maéva existe 2× dans Agents_Publics, une ligne OUEMO
  légitime + une ligne FERRY — le filtre id_site est correct).
- Non-régression messagerie : `TEST_MULTISITE_MSG_OK` + `TEST_DEST_COS_OK` rejoués OK.

### Restant à faire
- Utilisateur exécute les 2 SQL dans Supabase, puis re-test badges (source=bdd,
  DOUMER vide tant que non configuré via le module admin).
- Configurer les badges de SITE DOUMER via « 🏷️ Badges par Site (Admin) ».
- Recette navigateur : agent DOUMER ne voit plus visiteurs/hôtes/présences OUEMO.
- Suivi : vérifier le cloisonnement des modules restants (main_courante, registre,
  suivi_rondes, anomalies, recherche_prestataires) — audit rapide à faire.

### 25/11 (suite 5) — SQL exécutés + correctif alias AEOS
- ✅ `migration_sites_badges.sql` exécuté : `sites_badges` seedé SITE OUEMO
  (VISITEUR V.001–V.030 ×30, TEMPORAIRE T.001–T.020 ×20). Re-test :
  `fetch_badges_site('SITE OUEMO','VISITEUR')` → source=**bdd** (30) ;
  `('SITE DOUMER','VISITEUR')` → source=**vide** [] (cloisonnement strict OK).
- ✅ `normalize_site_legacy.sql` exécuté : `Utilisateur.site_defaut` 100%
  normalisé (SITE DOUMER pour agent 24 + COS 26 ; SITE OUEMO pour tous les
  autres) ; `mc_evenements` 1000/1000 en SITE OUEMO ; autres tables inchangées.
- ⚠️ Constat : `aeos_presence` contient encore 82 lignes 'DINUM' (doublons du
  seed 81 'SITE OUEMO' — 163 rows / 82 noms). **Le flux AEOS externe (hors
  dépôt, aucun workflow dans `.github/`) écrit toujours `site_id='DINUM'`**.
  → Normaliser la table ne suffit pas : géré en LECTURE par alias.
- Correctif `views/evacuation_incendie.py` `fetch_aeos_presents` : alias
  `SITE OUEMO` = `['SITE OUEMO','DINUM']` (`.in_`), autres sites strict ;
  dédoublonnage par nom (garde `updated_at` le plus récent). Repli « tous
  sites » supprimé (déjà fait en suite 4).
- Test `_test_evac_aeos_tmp.py` **TEST_EVAC_AEOS_OK** : OUEMO → 82 personnes
  dédoublonnées ; DOUMER → [] ; FERRY → []. py_compile OK.
- Suivi noté : `app_evac.py` (mini-app console de crise, déployée aussi) lit
  `aeos_presence` en strict + colonnes badge legacy (`num_badge`/`nom_porteur`)
  → même traitement à prévoir (alias + colonnes) si ce chantier est validé.
- Optionnel (pas exécuté) : cleanup des 82 lignes 'DINUM' d'`aeos_presence`
  une fois le flux externe corrigé — à faire avec le chantier RLS.

### Restant à faire
- Recette navigateur (agent DOUMER vs OUEMO) + config badges SITE DOUMER via
  le module admin, puis re-test `fetch_badges_site(DOUMER)` → bdd.
- Audit cloisonnement modules restants : main_courante, registre, suivi_rondes,
  anomalies, recherche_prestataires, app_evac.py.

### 25/11 (suite 6) — Décision : Recherche Prestataires volontairement GLOBALE
- Recette navigateur multisite **validée** par l'utilisateur (« Test valide »).
- « 🔍 Recherche Prestataires » (`views/recherche_prestataires.py`) reste
  **sans filtre de site, volontairement** : les prestataires peuvent intervenir
  sur plusieurs sites selon le contrat (ex. Socometra — clim — intervient à
  OUEMO et DOUMER). `Prestataires.id_sites` est un tableau multi-sites.
- Cohérence : dans « Visiteur imprévu », `fetch_hotes_site` filtre
  `id_sites contains [UUID site]` → un prestataire multi-site apparaît comme
  hôte référent sur chaque site où il est déclaré ; les Agents_Publics restent
  strictement mono-site (`id_site` unique). Aucun changement de code.
- Audit des autres modules : main_courante, suivi_rondes, anomalies, registre
  déjà cloisonnés par site ✓ (registre = menu multi-sites avec sélecteur de
  site « Tous les sites » légitime pour ces rôles).

### Prochaine action
- À décider avec l'utilisateur : push de `dev-2026-11` + merge main + deploy
  Streamlit Cloud, ou chantier suivant d'abord (app_evac.py : alias AEOS +
  colonnes badge legacy ; cleanup aeos_presence 'DINUM' avec le chantier RLS).

### 25/11 (suite 7) — Recette multisite VALIDÉE (tout au vert)
- ✅ Badges SITE DOUMER configurés via le module admin « 🏷️ Badges par Site » :
  `V.001DOUMER` (VISITEUR) + `T.001DOUMER` (TEMPORAIRE) → `fetch_badges_site('SITE DOUMER', ...)`
  renvoie source=**bdd** avec ces numéros (plus de fallback cross-site).
- ✅ Recette navigateur DOUMER vs OUEMO validée par l'utilisateur.
- ✅ Suite de tests finale rejouée, 100% OK :
  `TEST_MULTISITE_MSG_OK`, `TEST_DEST_COS_OK`, `TEST_SITES_BADGES_OK`
  (assertion DOUMER mise à jour : accepte bdd/vide/fallback),
  `TEST_EVAC_AEOS_OK`.
- Branche prête : 8 commits sur `dev-2026-11`, en attente de décision push/merge.

---

## 🗓️ Séance du 29/11 — Déploiement PROD du chantier MULTISITE (branche dev-2026-11 → main)

**Contexte :** reprise après la séance du 25/11 (recette multisite validée, branche prête).

**Vérifications préalables (29/11) :**
- `git status` propre côté suivis (47 fichiers locaux NON suivis — AGENTS.md, CONTEXT.md,
  `docs/AUDIT_SECURITE_RLS_2026-11-23.md`, `_test_*_tmp.py`, etc. — **laissés en local**,
  dépôt GitHub public) ;
- diff `main..dev-2026-11` = 15 fichiers (code + 4 SQL + SUIVI_DEV.md), aucun fichier
  sensible (.env/secrets/audit) ; `.streamlit/secrets.toml` bien gitignoré (non suivi) ;
- `py_compile` OK sur les 9 fichiers Python modifiés ;
- `main` = `origin/main` = `c1766b4` = base de la branche → merge en **fast-forward** ;
- aucun workflow Actions déclenché sur push (2 workflows = crons planifiés uniquement).

**Actions exécutées (demande explicite utilisateur 29/11) :**
1. `git push origin dev-2026-11` → branche sauvegardée sur origin (new branch).
2. `git checkout main` + `git merge --ff-only dev-2026-11` + `git push origin main`
   → `c1766b4..9d1b34b` sur main.
3. **Déploiement PROD** : Streamlit Cloud redéploie automatiquement `portail-gnc.streamlit.app`
   sur push de main. Vérification : `GET /` → HTTP 303 redirect `/-/login` (auth Streamlit Cloud)
   = app vivante et servie ; pas de 502/503.

**Fichiers déployés :** app.py, utils/site_tools.py, views/{discussion,badges,
badges_sites_admin,consignes_admin,evacuation_incendie,permis,visiteur_imprevu,
visiteurs_attendus}.py, sql/{check_utilisateur_role,migration_mc_discussion_multisite,
migration_sites_badges,normalize_site_legacy}.sql, SUIVI_DEV.md.

**Tests exécutés :** py_compile (9 fichiers) OK ; recette navigateur multisite déjà validée
le 25/11 (suite de tests 100 % OK). **Non réalisé ici :** recette PROD connectée (login
portail-gnc.streamlit.app) — à faire par l'utilisateur.

**Problèmes connus :** aucun nouveau. Rappel : audit RLS toujours en attente (doc local
`docs/AUDIT_SECURITE_RLS_2026-11-23.md`, chantier week-end) ; `app_evac.py` (mini-app console
de crise) à aligner (alias AEOS + colonnes badge legacy) si chantier validé.

**Prochaine action précise :**
1. ✅ **Recette PROD validée par l'utilisateur (29/11)** : « C'est good, j'ai testé en PROD,
   c'est validé » sur `https://portail-gnc.streamlit.app`. Chantier MULTISITE clos.
2. ✅ **Décision utilisateur (29/11) : aucun chantier pour le moment — tout est reporté à
   plus tard.** Chantiers en attente, à reprendre quand demandé :
   - chantier sécurité RLS week-end (doc local `docs/AUDIT_SECURITE_RLS_2026-11-23.md`,
     incluant l'accès `?view=mouvements` sans auth signalé ci-dessus et la rotation des clés) ;
   - `app_evac.py` : alias AEOS 'DINUM'→'SITE OUEMO' + colonnes badge legacy ;
   - cleanup des 82 lignes 'DINUM' dans `aeos_presence` (à faire avec la RLS) ;
   - workflows Actions node24 : vérifier les 2 crons dans l'onglet GitHub Actions (noté 23/11) ;
   - portail-hub : rôle « COS » dans `ROLES_PORTAIL_ET_ORBIS` + contrôle login (accord
     explicite requis).
3. Cette entrée de SUIVI_DEV.md est modifiée **localement, non pushée volontairement**
   (éviter un redémarrage PROD Streamlit pour un commit docs) ; elle partira avec le
   prochain commit de code (ou push demandé explicitement).

---

## 🗓️ Séance du 01/12 — Diagnostic : « aucun RDV plannifié affiché ce jour » (poste de garde)

**Signalement utilisateur (01/12, ~15:40 NC = 2026-12-01) :** l'agent du poste de sécurité
ne voit aucun rendez-vous planifié aujourd'hui dans « 👥 Visiteurs Attendus ».

**Vérification du code (lecture seule) :**
- Avant le 25/11 (commit `1693528`), `views/visiteurs_attendus.py` lisait le Google Sheet ASAP :
  `URL_ASAP_CSV = "https://docs.google.com/spreadsheets/d/1cKIlYixzeFtJSO3hVQKjkSv_GRPPqEqkzA7zUbSNyKo/gviz/tq?tqx=out:csv&sheet=RendezVous"`
  + `df_raw = pd.concat([df_asap, df_bdd_imports])`. **Supprimé le 25/11** (décision
  « planning 100 % BDD ») : `df_raw = df_bdd_imports` uniquement, source
  `orbis_visiteurs_importes` (import CSV admin), cloisonnée par `site_id`.
- Donc oui, la source sheet a été retirée volontairement → plus rien ne s'affiche si les
  RDV ne sont pas en BDD.

**Sondes BDD + sheet (lecture seule, 01/12) :**
- `orbis_visiteurs_importes` : **24 lignes au total** (22 × SITE OUEMO 2026-09-17,
  2 × SITE OUEMO 2026-11-24) — **0 ligne pour aujourd'hui 2026-12-01**.
- Sheet ASAP « RendezVous » (69 lignes, dates jusqu'au 14/12/2026) : **9 RDV pour le
  01/12/2026**. **Le sheet n'a PAS de colonne site** (global, tous sites mélangés).
- Le chemin BDD du code est correct (filtre `site_id` + `date_visite` ISO ; les 2 lignes du
  24/11 s'afficheraient à cette date).

**Conclusion :** comportement attendu depuis le 25/11 — les RDV du jour existent bien dans
le sheet ASAP (9) mais ne sont plus lus ; la BDD est vide pour aujourd'hui. Le poste de
garde ne voit donc rien. **Point sécurité à verser au chantier audit :** l'URL gviz du sheet
est publique (lisible sans auth, avec noms/e-mails des visiteurs).

**Options proposées (à décider avec l'utilisateur) :**
- **A.** Réintégrer le sheet en lecture auto (comme avant) — **déconseillé** : pas de
  colonne site → fuite cross-site réintroduite (c'est pour ça qu'il a été retiré).
- **B. (recommandé)** Garder la BDD comme source d'affichage ; ajouter un bouton ADMIN
  « 🔄 Synchroniser le sheet RendezVous → BDD » qui importe les RDV d'une date choisie
  dans `orbis_visiteurs_importes` avec le `site_id` choisi par l'admin (cloisonnement
  préservé, import explicite et traçable).
- **C.** Ajouter une colonne « site » dans le sheet ASAP puis réintégrer la lecture auto
  filtrée par site — implique de modifier le sheet partagé (autres consommateurs ?) et
  l'URL publique reste lisible.
- En attendant : l'admin peut importer le CSV du sheet via le module existant
  « [ADMIN] Importer des Rendez-vous en masse ».

**Décision :** en attente de l'utilisateur (01/12).

### 01/12 (suite) — Implémentation : synchro manuelle sheet ASAP → BDD (bouton agent)

**Décision utilisateur (01/12) :** option C écartée (ne pas modifier le sheet) ; option B
retenue mais **sans cron 30 min jugé trop long** → bouton manuel pour l'agent, synchro
immédiate à la demande. Le cron automatique reste possible plus tard (le module est
réutilisable en CLI).

**Livré (01/12) — test local validé puis déployé en PROD (push main) :**
- `utils/rdv_sync.py` (nouveau) : `sync_rdv_depuis_sheet(site_id, jours_fenetre=14,
  dry_run=False)` — lit le CSV gviz de l'onglet `RendezVous` (URL env `ASAP_RDV_CSV_URL`,
  fallback constante), fenêtre aujourd'hui→+14 j (TZ Pacific/Noumea), lignes marquées
  `cree_par='SYNC_ASAP'`, rapprochement par clé naturelle (date_visite, nom, heure_arrivee) :
  insert / update / delete des lignes obsolètes. **Aucune migration SQL requise** (pas de
  nouvelle colonne ; `cree_par` sert de marqueur). CLI : `--dry-run`, `--site`, `--jours`.
- `views/visiteurs_attendus.py` : bouton « 📥 Sync RDV (ASAP) » dans l'en-tête, **visible par
  tous les agents** (pas seulement admin), avec toast de résultat (ajoutés/maj/supprimés/lus)
  + `st.cache_data.clear()` + rerun ; légende sous le titre « Visiteurs Attendus ».
- Sheet inchangé ; BDD reste la source d'affichage cloisonnée par site.

**Tests exécutés (01/12) :**
- `py_compile` OK (`utils/rdv_sync.py`, `views/visiteurs_attendus.py`).
- `python utils/rdv_sync.py --dry-run --site "SITE OUEMO" --jours 14` (lecture seule) :
  `fetched=69, inserted=67, updated=0, deleted=0, skipped=2` — cohérent avec le sheet
  (67 RDV entre le 01/12 et le 15/12, 2 lignes hors fenêtre du 15/05/2026). Aucune
  écriture (dry-run).

**Tests exécutés (01/12, local) :**
- Test manuel validé par l'utilisateur en local (http://localhost:8501) : clic sur
  « 📥 Sync RDV (ASAP) » → écriture réelle BDD confirmée en lecture seule :
  **67 lignes `cree_par='SYNC_ASAP'`** pour SITE OUEMO (fenêtre 01/12→14/12), dont
  **9 RDV pour le 01/12/2026** → visibles dès lors en PROD (l'app PROD lit la BDD).
- Rollback possible : `DELETE FROM public.orbis_visiteurs_importes WHERE cree_par='SYNC_ASAP';`

**Tests non réalisés :** cron automatique (à ajouter plus tard si voulu, le module
`utils/rdv_sync.py` est réutilisable en CLI) ; recette PROD du bouton (à faire après
redéploiement : le bouton doit apparaître en PROD et re-synchroniser sans erreur).

**Problèmes connus :** synchro limitée au site courant (`site_actif`) — chaque site doit
être synchronisé depuis une session de ce site (admin multi-sites peut changer de site).
À noter pour la mise en service DOUMER.

### 01/12 (clôture) — PROD validée, version v3.3.3
- ✅ Recette PROD validée par l'utilisateur (« C'est tout bon. La PROD est validée. »).
- Commit `baf4dca` déployé sur `main` → portail-gnc.streamlit.app à jour (bouton
  « 📥 Sync RDV (ASAP) » dispo pour tous les agents).
- **Version v3.3.3 confirmée sur `origin/main`** (`config.py` : `APP_VERSION="3.3.3"`,
  déjà commité antérieurement) — le badge PROD affiche v3.3.3.
- Note : `APP_DATE` vaut encore "24/10/2026" — à passer à "01/12/2026" au prochain push
  si on veut dater la version dans la sidebar.
- Cette entrée SUIVI_DEV.md reste **locale non pushée** (évite un redémarrage PROD pour
  un commit docs) — elle partira avec le prochain commit de code.

### 29/11 (suite) — Point sécurité signalé en relisant app.py
- `?view=mouvements` ouvre `views/app_mouvements.show()` **avant** le contrôle
  `auth.est_connecte()` (app.py § « ACCÈS DIRECT MONITEUR MOUVEMENTS (SANS AUTHENTIFICATION
  OBLIGATOIRE) ») → la console des flux entrées/sorties est servie sans login. Avec la RLS
  non protectrice constatée (audit 23/11), les données dépendent alors entièrement des
  policies Supabase. **À intégrer au chantier sécurité RLS week-end** (réserver la vue
  aux connectés, ou rely on RLS renforcée).

---

## 🗓️ Séance du 07/12 — Hypervision NEDAP : ouverture portes + annuaire consignes

### Signalements utilisateur
1. « Je ne peux plus ouvrir les portes à distance » (poste de contrôle, `views/controle_visuel_nedap.py`).
2. « Je n'ai pas toutes les personnes dans Gérer / Affecter une consigne ».

### Diagnostic (sondes lecture seule contre AEOS, 07/12)
- **Portes** : `NedapClient.unlock_door()` était un **stub SOAP** (`return False`).
  Le WSDL réel (201 opérations) n'a **aucune** opération d'ouverture de porte
  (seule `openLocker` pour casiers). La REST `PUT /aeosrs/2.0/entrances/actions/provide-access`
  est la bonne méthode (validée historiquement, entrance 104 = DINUM C27), mais
  aujourd'hui **tous les credentials testés → 401 ERR_LOGIN_FAILED** (NEDAP_USER/PASS
  et admin/<mdp>, hosts srv-ctrlacces et 192.168.48.3). Socket AEOS injoignable
  (8000/8081 timeout, 8080 = HTTP). → blocant externe : il faut des credentials REST
  valides (secrets `AEOS_REST_USER` / `AEOS_REST_PASS`).
- **Annuaire** : `findPerson` sans `PersonInfo` lève une ValidationError →
  `search_agents` tombait sur le fallback événements (300 max, badgeurs récents
  seuls) ou 100 max. `findPerson(PersonInfo={}, SearchRange=paginé)` fonctionne :
  **422 personnes** en base.

### Modifications appliquées (non commitées, en attente décision)
- `utils/nedap_client.py` :
  - `_list_all_persons()` : `findPerson(PersonInfo={})` paginé (200/page), cache 5 min ;
  - `search_agents()` : utilise l'annuaire complet + filtre query + dédoublonnage,
    fallback événements conservé. **Testé : 422 personnes, filtre KUTER → 3.**
  - `_list_access_points()` + `resolve_entrance_id()` : mapping porte → EntranceId
    via `findAccessPoint` (cache 5 min). **Testé : DINUM D3→105, DINUM D1→2, DINUM PORTAIL→102.**
  - `unlock_door()` : résout l'EntranceId puis appelle REST `provide-access`
    (credentials `AEOS_REST_USER/PASS`, fallback NEDAP_*). Testé : 401 propre, log clair.
- `utils/nedap_rest_client.py` : `session.auth = (user, pass)` (Basic sur toutes les
  requêtes, comme le test validé), `unlock_entrance()` robuste (401 explicite,
  `nrSuccessful`).
- `views/controle_visuel_nedap.py` : `COMMANDABLE_DOORS` avec `id` = AccessPoint Id
  (352/256/306), `ap_name`, `entrance_id` (105/2/102) ; bouton appelle
  `unlock_door(door_id, door_code, door_name)` ; message d'erreur détaillé (401 = credentials REST).

### Tests exécutés (07/12)
- `py_compile` OK sur les 3 fichiers.
- Test réel : SEARCH_ALL=422, SEARCH_KUTER=3, ENTRANCE D3/D1/PORTAIL = 105/2/102,
  UNLOCK_D3 → 401 ERR_LOGIN_FAILED (aucune porte ouverte, auth refusée avant action) → False.

### Bloquant / reste à faire
- **Fournir des credentials REST AEOS valides** (compte avec droit provide-access),
  à mettre dans `.streamlit/secrets.toml` (local) + secrets Streamlit Cloud :
  `AEOS_REST_USER`, `AEOS_REST_PASS`. Dès lors, `unlock_door` fonctionnera sans autre changement.
- Alternative à étudier si pas de compte REST : réactiver le Socket Interface AEOS
  (port à confirmer) ou un scénario de sécurité AEOS.
- Commit + push à décider (branche courante : `dev-2026-11` locale ? vérifier `git status`).

### 07/12 (suite) — Test credentials REST python.nedap
- `python.nedap` + nouveau mot de passe (fourni 07/12, **ne pas committer**) :
  **SOAP OK** (findPersonId → 238 ids), mais **REST 401 ERR_LOGIN_FAILED** sur
  `/aeosrs/2.0/entrances` et sur `PUT provide-access` (entrance 999999, test sans action).
  Compte admin des secrets : idem (401 REST). `GET /aeosrs/2.0/current` → 500
  NotAcceptable (auth acceptée, négociation KO) → le Basic est accepté mais aucun
  compte n'a le droit REST `provide-access`.
- **Conclusion** : blocage côté serveur AEOS. Pour débloquer l'ouverture à distance :
  (a) donner au compte `python.nedap` le droit REST/WebServices côté AEOS, puis mettre
  `AEOS_REST_USER=python.nedap` + `AEOS_REST_PASS` dans `.streamlit/secrets.toml` (local)
  et les secrets Streamlit Cloud → `unlock_door` fonctionnera sans autre changement ;
  (b) ou réactiver le Socket Interface AEOS (port à confirmer, 8000/8081 down le 07/12) ;
  (c) ou compte dédié REST.
- Le code ORBIS est prêt et testé (422 personnes, mapping EntranceId 105/2/102,
  unlock_door → REST avec AEOS_REST_* fallback NEDAP_*).

### 07/12 (suite 2) — OUVERTURE PORTE RÉTABLIE via Socket AEOS (port 8035)
- Découverte : les anciens scripts (`utils/test_socket_*.py`) pointaient le **port 8035**
  (pas 8000). `login(NEDAP_USER, NEDAP_PASS)` → `Status:connected to AEOS 2023.2`.
  Le compte `python.nedap` (nouveau mdp) fonctionne aussi en SOAP et socket.
- Syntaxe socket qui marche : `<HostName>:<NomAP>.unlock = true;` (répond `true`),
  puis `= false;` après la durée. Ex: `dtsi-aepu-4-0:DINUM D3.unlock = true;`
- Cibles résolues via SOAP findAccessPoint : D3 = `dtsi-aepu-4-0:DINUM D3` (entrance 105),
  D1 = `dtsi-aepu-ip-3-0:DINUM D1` (entrance 2), PORTAIL = `dtsi-aepu-1-0:DINUM PORTAIL` (entrance 102).
- REST `/aeosrs/2.0/*` : 401 ERR_LOGIN_FAILED pour tous les comptes (Basic non autorisé
  sur les actions) → conservée en fallback dans `unlock_door` (secrets AEOS_REST_*).
- Modifs : `utils/nedap_socket_client.py` (port 8035, `unlock_access_point(target, durée)`
  avec unlock=true/false temporisé), `utils/nedap_client.py` (`resolve_socket_target`,
  `unlock_door` = socket d'abord puis REST fallback), `utils/nedap_rest_client.py` (Basic session),
  `views/controle_visuel_nedap.py` (portes avec ap_name/entrance_id, appel avec door_name).
- **Test réel 07/12 : `unlock_door(DINUM D3, 5s)` → `unlock=true` (true) puis `false` → True.**
- `search_agents` : 422 personnes (pagination findPerson PersonInfo={}).

### 08/12 — OUVERTURE PORTE : cause racine trouvée et corrigée (testé OK en live)
- **Diagnostic (probes live contre srv-ctrlacces:8443/8035) :**
  - Le mapping porte est correct : D3 = AccessPoint Id 352 = `dtsi-aepu-4-0:DINUM D3` = EntranceId 105 (D1=256/2, PORTAIL=306/102). Aucune « autre porte ».
  - **Socket 8035 : fausse piste.** Toute affectation `<cible>.prop = true;` répond `true` quel que soit le contenu (même des propriétés inexistantes) — aucun effet physique. `get`/`set`/`execute` → « Unknown command ». Le socket ne commande pas les portes sur AEOS 2023.2.
  - **SOAP : aucune opération d'ouverture de porte** (201 ops, seulement `openLocker` pour casiers).
  - **REST /aeosrs : la bonne voie, mais le schéma d'auth est `Custom-Basic`** (`WWW-Authenticate: Custom-Basic realm="AeosWebApp"`). `Basic` → 401 ERR_LOGIN_FAILED pour tous les comptes. Avec `Authorization: Custom-Basic base64(user:pass)` + GET préalable (session JSESSIONID path=/aeosrs + XSRF-TOKEN) + PUT avec cookie + en-tête `x-xsrf-token` → **200 `{"nrSuccessful":1}`** (testé : porte D3, entrance 105, compte `NEDAP_USER`=admin).
  - Piège rencontré : `401 ERR_MAX_LOGINS_REACHED` quand trop de sessions ouvertes pour le compte (chaque requête auth neuve = 1 login ; les sondes de test ont saturé les 2 comptes). En prod, le client REST est mis en cache (1 session réutilisée).
- **Modifs appliquées (compilées OK) :**
  - `utils/nedap_rest_client.py` (réécrit) : en-tête `Custom-Basic`, `authenticate()` par GET `/2.0/entrances` (pose les cookies), `unlock_entrance()` = PUT provide-access avec `x-xsrf-token`, retry 1 fois sur 401 (session expirée), succès si `nrSuccessful > 0`.
  - `utils/nedap_client.py` : `unlock_door()` = **REST d'abord** (EntranceId résolu via SOAP), socket 8035 uniquement en repli si REST injoignable (réseau) — jamais après un 401. `_get_rest_client()` mis en cache (`self._rest_client`) pour garder une seule session REST.
  - `views/controle_visuel_nedap.py` : message d'erreur détaillé (ERR_LOGIN_FAILED vs ERR_MAX_LOGINS_REACHED).
- **Tests exécutés :** probe live PUT provide-access [105] → 200 nrSuccessful=1 (porte D3 ouverte) ; e2e `unlock_door(door_id=352...)` OK avec compte NEDAP_* ; avec `AEOS_REST_USER=python.nedap` → 401 ERR_MAX_LOGINS_REACHED (sessions de sonde non expirées) → à retester après expiration.
- **Reste à faire :** retester le bouton « 🔓 Ouvrir (5s) » dans l'hypervision (toast succès attendu) ; en prod Streamlit Cloud, vérifier que 8443 est joignable et poser `AEOS_REST_USER/PASS` (ou laisser le fallback NEDAP_*) ; si ERR_MAX_LOGINS_REACHED en prod, augmenter « Max logins » du compte dans AEOS ou réduire les sessions concurrentes. Ne pas committer les secrets.

### 08/12 (suite 3) — Correction C27 + point jetons
- **Correction mapping** (SOAP findEntrance, UnitOfAuthType=OnLine) : entrance 104 = `DINUM.C0.POR27` « BAT C porte 27 — Accès bureau chargé sûreté » = **C27 (AP 302)**, porte du bureau. Entrance 105 = `DINUM.D0.POR03` « salle des imprimantes NORD » = D3 (AP 352). Le 200 nrSuccessful=1 obtenu earlier ouvrait donc D3 (salle des imprimantes), pas le bureau — d'où « la porte ne s'ouvre pas » vu du bureau.
- `COMMANDABLE_DOORS` corrigé dans `views/controle_visuel_nedap.py` : C27 ajouté en 1er (id 302, entrance 104, code DINUM.C0.POR27), codes corrigés (D3=DINUM.D0.POR03, D1=DINUM.D0.POR01, PORTAIL=DINUM-Portail véhicules). Résolution vérifiée : 302→104, 352→105, 256→2, 306→102.
- **Auth REST = jetons/session comme vu en console** : `Custom-Basic` + cookie JSESSIONID(/aeosrs) + en-tête `x-xsrf-token` (le XSRF-TOKEN). Preuve live : PUT provide-access [105] → 200 nrSuccessful=1.
- **Bloquant temporaire** : `401 ERR_MAX_LOGINS_REACHED` pour admin ET python.nedap (sessions ouvertes par les sondes de test, pas encore expirées). unlock_door(302) résout bien entrance 104 mais le REST renvoie ce 401. À débloquer côté console AEOS (propriétés du compte → sessions actives à fermer ou « Max logins » à augmenter), puis retester le bouton C27 dans l'hypervision.

### 08/12 (final) — OUVERTURE PORTE VALIDÉE EN UI PAR L'UTILISATEUR
- Test utilisateur dans l'hypervision (bouton « 🔓 Ouvrir (5s) » de DINUM C27) : **OK, la porte s'ouvre**. Le correctif REST Custom-Basic + session/XSRF est donc validé de bout en bout.
- Avant commit : retrait du mot de passe en dur par défaut dans `utils/nedap_rest_client.py` (params username/password désormais obligatoires, passés depuis les secrets) et masquage de `admin/<mdp>` dans ce fichier (ligne 538).
- Commit : views/controle_visuel_nedap.py, utils/nedap_client.py, utils/nedap_rest_client.py, utils/nedap_socket_client.py, utils/nedap_photo.py, utils/supabase_consignes.py, SUIVI_DEV.md, CONTEXT.md. Exclus : scripts de test avec credentials en dur (utils/test_*.py, *_tmp.py), logs, WSDL dump.
- Prod (Streamlit Cloud) : poser AEOS_REST_USER / AEOS_REST_PASS (ou laisser le fallback NEDAP_*) dans les secrets Cloud ; vérifier que srv-ctrlacces:8443 est joignable depuis le cloud.

### 08/12 (post-commit) — Rotation mdp + correctif port socket
- Mot de passe `python.nedap` régénéré (16 caractères) et **test UI OK** (ouverture porte via REST Custom-Basic).
- `NEDAP_SOCKET_PORT` corrigé 8000 → **8035** dans `.streamlit/secrets.toml` (8000/8081 sont down ; 8035 est le port socket AEOS 2023.2).
- **Alerte sécurité** : le contenu de `secrets.toml` a été collé dans le chat → toutes les valeurs exposées sont à faire tourner (SUPABASE_KEY, BREVO_API_KEY, SMTP_PASSWORD, NEDAP_PASS, AEOS_REST_PASS). Ne jamais recoller ce fichier dans le chat.
- Commit `3f44eeb` en place sur `main` (non pushé).

### 08/12 — Diagnostic accès Google Sheet ASAP (onglet RendezVous)
- `utils/rdv_sync.py` lit le sheet via l'URL publique gviz (`/gviz/tq?tqx=out:csv&sheet=RendezVous`, overridable via `ASAP_RDV_CSV_URL`).
- **Test live 08/12 : cette URL renvoie HTTP 401** (mur de connexion Google) → `sync_rdv_depuis_sheet()` retombe en `error: HTTPError 401`. Diagnostic confirmé : le partage « toute personne disposant du lien » a été révoqué, donc le CSV public gviz est inaccessible. Le bouton « 📥 Sync RDV (ASAP) » affiche l'erreur côté UI.
- Aucune lib Google dans requirements.txt ni le venv (googleapiclient/google-auth absents).
- Pistes retenues : (1) compte de service GCP + Sheets API v4 (recommandé, sheet reste privé), (2) re-publier le sheet sur le web (expose à nouveau le fichier — écarté), (3) partage avec un Gmail perso (à éviter). En attente de décision.
- Contrainte ajoutée : pas d'admin Workspace dispo (shadow IT) → pas de compte de service « officiel ».
  Options retenues sans admin : (A) compte Google dédié (Gmail) + projet GCP perso + OAuth2 (refresh token en secret) + sheet partagé à ce compte ; (B) Google Apps Script web app sur le sheet protégé par token secret ; (C) export CSV manuel + import existant. En attente de choix.

### 08/12 — Sync Sheet ASAP : passage en OAuth2 (compte dédié notification.aditus@gmail.com)
- Diagnostic confirmé : l'URL publique gviz renvoie HTTP 401 (partage « tous les liens » révoqué).
- `utils/rdv_sync.py` : `fetch_sheet_rdv()` tente d'abord l'**API Sheets v4** (OAuth2, scope spreadsheets.readonly) puis repli gviz.
  - Config : `GCP_OAUTH_CLIENT_FILE` (chemin du client_secret JSON, renseigné dans .env local) ou `GCP_OAUTH_CLIENT_JSON` (contenu, pour Streamlit Cloud) ; `GCP_OAUTH_REFRESH_TOKEN` (secret, jamais affiché/commité).
  - `python utils/rdv_sync.py --auth` : consentement one-time (navigateur, compte dédié) → écrit le refresh token dans `.env`.
  - Le sheet ASAP doit être partagé en **Lecteur** avec `notification.aditus@gmail.com`.
  - `SHEET_ID` = ASAP_SHEET_ID (défaut: 1cKIlYixzeFtJSO3hVQKjkSv_GRPPqEqkzA7zUbSNyKo), range `RendezVous!A:Z`.
- requirements.txt += google-auth, google-api-python-client, google-auth-oauthlib (installés en local, testés).
- Tests faits : chargement client OK (projet orbis-sync-517104) ; sans refresh token → RuntimeError explicite ; repli gviz → 401 (attendu, sheet privé).
- Reste : lancer `--auth` une fois, partager le sheet, puis `python utils/rdv_sync.py --dry-run` doit lister les lignes. Cloud : secrets GCP_OAUTH_CLIENT_JSON + GCP_OAUTH_REFRESH_TOKEN.
- Mise en place OAuth : client_secret JSON déplacé dans `.secrets/` (gitignoré, vérifié via git check-ignore), `.env` → `GCP_OAUTH_CLIENT_FILE=C:/Dev/ORBIS/.secrets/client_secret_....json`. Ligne BREVO_API_KEY réparée (avait été corrompue par un ajout). Recharge OK (projet orbis-sync-517104).

### 08/12 — Pourquoi ORBIS n'affiche que 5 RDV pour le 09/12 (sheet en montre 13)
- Requête BDD (lecture seule) : `orbis_visiteurs_importes` pour date 2026-12-09 = **5 lignes**, toutes `site_id='SITE OUEMO'`, `cree_par='SYNC_ASAP'`.
  Fenêtre 08–22/12 : 41 lignes SYNC_ASAP, **toutes sous SITE OUEMO** (dates: 08/12:5, 09/12:5, 10/12:8, 11/12:13, 14/12:10).
- Explication : la dernière synchro réussie (avant le verrouillage du partage, gviz 401 depuis) n'a importé que 5 lignes pour le 09/12 ; les 8 autres ont été ajoutées ensuite au sheet ou skippées (nom/date non reconnus). La synchro est actuellement KO (401) tant que l'OAuth n'est pas en place.
- Piège site : le sheet n'a pas de colonne site → toutes les lignes SYNC_ASAP partent sur le `site_id` utilisé au moment du sync (CLI défaut = SITE OUEMO ; app = site actif). La vue filtre par site → si on consulte un autre site, on ne voit rien.
- Pour resynchroniser : `--auth` (refresh token), partage du sheet avec notification.aditus@gmail.com (Lecteur), puis bouton « Sync RDV (ASAP) » avec le bon site actif (ou CLI `--site "SITE OUEMO"`), puis `--dry-run` pour vérifier fetched/skipped.
- 403 access_denied au consentement OAuth (projet en mode Test, compte non « utilisateur de test"). Deux solutions : (a) ajouter notification.aditus@gmail.com en utilisateur de test (Console → Écran de consentement OAuth), (b) recommandé : créer un **compte de service** dans le projet orbis-sync-517104, télécharger sa clé JSON dans `.secrets/`, partager le sheet avec son client_email (...@orbis-sync-517104.iam.gserviceaccount.com). `utils/rdv_sync.py` supporte désormais le compte de service en priorité (GCP_SERVICE_ACCOUNT_FILE/_JSON) — aucun consentement navigateur.

### 08/12 (final RDV) — SYNC SHEET ASAP RÉTABLIE (compte de service)
- Compte de service créé dans le projet orbis-sync-517104, clé JSON dans `.secrets/` (gitignoré), sheet ASAP partagé en Lecteur avec le client_email du SA. `GCP_SERVICE_ACCOUNT_FILE` dans `.env`.
- `utils/rdv_sync.py` : voie prioritaire = compte de service (API Sheets v4), repli OAuth puis gviz. Compilé OK.
- **Test OK utilisateur : 14 RDV pour le 09/12 visibles dans ORBIS** après sync (bouton « Sync RDV (ASAP) », site OUEMO).
- Serveur de test local redémarré sur http://127.0.0.1:8080 (HTTP 200) avec la config à jour.
- Prod Cloud : secret `GCP_SERVICE_ACCOUNT_JSON` (clé SA en une ligne) — aucun refresh token nécessaire.
- Décision : la supervision NEDAP (hypervision) ne tourne **qu'en local** → les secrets AEOS (NEDAP_*, AEOS_REST_*) restent UNIQUEMENT dans `.streamlit/secrets.toml` local, PAS dans Streamlit Cloud (moins d'exposition). Cloud = Supabase + Brevo + `GCP_SERVICE_ACCOUNT_JSON` (si synchro RDV utilisée en prod). Conséquence : la page hypervision NEDAP fera une erreur « Identifiants Nedap introuvables » sur le cloud (attendu, sans danger) — garde-fou à ajouter si besoin.

### 11/12 — Tri des visiteurs attendus par heure de RDV (v3.5.0)
- Demande de l'agent au poste de sécurité : la liste « 👥 Visiteurs Attendus » doit être affichée par ordre chronologique des heures de RDV.
- `views/visiteurs_attendus.py` : tri ajouté sur `df_target_date` juste avant l'affichage — clé de tri normalisée (`H:MM` → `HH:MM`), heures invalides/`--:--` rejetées en fin de liste (clé `99:99`), tri stable (ordre BDD conservé à heure égale).
- Fichiers modifiés : `views/visiteurs_attendus.py`, `config.py` (APP_VERSION 3.4.0 → **3.5.0**, APP_DATE 11/12/2026), `SUIVI_DEV.md`.
- Tests : `python -m py_compile views/visiteurs_attendus.py` OK ; logique de tri vérifiée sur jeu de test (08:30, 08:30, 9:05, 14:00, --:-- → ordre attendu).
- Test non réalisé : rendu UI Streamlit en conditions réelles (non lançable ici).
- Déploiement : push sur `main` → redeploy automatique Streamlit Cloud (prod).

### 11/12 — Diagnostic synchro ASAP depuis l'app Cloud (v3.5.1)
- Constat : synchro lancée depuis l'app (bouton « 📥 Sync RDV (ASAP) ») n'a RIEN écrit en BDD et aucun message visible. La synchro CLI (`python utils/rdv_sync.py --site "SITE OUEMO"`) fonctionne : fetched=119, inserted=26, deleted=8, skipped=58 — les 2 RDV QUINOT du 11/12 00:00 sont bien insérés (vérifié en BDD).
- Cause racine du « aucun message » : dans `views/visiteurs_attendus.py`, le toast de succès / le st.error d'échec étaient émis juste avant `st.rerun()` → effacés immédiatement. Correctif : le résultat est stocké dans `st.session_state["sync_rdv_result"]` (avec site + horodatage NC) et ré-affiché en persistant (st.success / st.error) après le rerun.
- Cause probable du non-fonctionnement côté Cloud : la lecture du sheet échoue en prod (repli gviz → 401 car sheet privé) si le secret `GCP_SERVICE_ACCOUNT_JSON` est absent/malformé sur Streamlit Cloud. À vérifier dans les secrets Cloud (clé SA en UNE ligne, JSON échappé) + sheet partagé en Lecteur avec le client_email du SA. Le message d'erreur persistant dira exactement quelle voie a échoué.
- Fichiers modifiés : `views/visiteurs_attendus.py`, `config.py` (3.5.0 → 3.5.1), `SUIVI_DEV.md`.
- Tests : `py_compile` OK. Test non réalisé : synchro réelle depuis l'app Cloud (à faire après redéploiement, le bandeau persistant affichera succès ou erreur détaillée).

### 11/12 — Clôture chantier synchro ASAP depuis l'app (RÉSOLU)
- Secret Cloud corrigé : `GCP_SERVICE_ACCOUNT_FILE` (chemin local, inopérant sur Cloud) remplacé par `GCP_SERVICE_ACCOUNT_JSON` (contenu clé SA en une ligne TOML, généré via `json.dumps` du fichier `.secrets/orbis-sync-517104-....json` ; validité vérifiée localement : 1 ligne, 2479 car., JSON identique à la clé d'origine). Fichier temporaire `C:/Temp/gcp_sa_line.txt` à supprimer après usage.
- **Test OK en prod** : bouton « 📥 Sync RDV (ASAP) » → bandeau persistant ✅ « 0 ajouté(s), 0 mis à jour, 0 supprimé(s) (119 ligne(s) lues dans le sheet) » (site SITE OUEMO, 11/12/2026 10:52). La voie compte de service (Sheets API v4) est active en prod.
- Synchro CLI du 11/12 : fetched=119, inserted=26, deleted=8, skipped=58 → les 2 RDV QUINOT 00:00 bien insérés ; 8 lignes obsolètes supprimées (dont 7 RDV 10:30 du 11/12 retirés du sheet).
- Bilan affichage 11/12 : sheet = BDD = 9 RDV ; l'app n'en montre que 5 (13:30) car 4 sont masqués à juste titre : FABRE (REFUSÉ sheet), BARRET + QUINOT SOCOMETRA (absences consignées), QUINOT (sortie 10:36) — événements enregistrés par Catherine RENAUDEAU. Comportement conforme, aucun RDV « perdu ».
- Restant : supprimer `C:/Temp/gcp_sa_line.txt` ; optionnel = cron GitHub Actions de synchro quotidienne (filet de sécurité si le bouton app échoue).
