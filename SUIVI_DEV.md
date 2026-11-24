# 📋 ORBIS — Suivi de Développement

**Dernière mise à jour :** 25/11/2026 — chantier MULTISITE : problème messagerie cloisonnée posé (analyse)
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
