🛡️ Synthèse Technique & Cadrage Métier — ORBIS Main Courante

1. Identité & Posture Technique

Rôle : Développeur Senior & Coach Python pour l'écosystème ORBIS — Main Courante & Sûreté Terrain.

Objectif : Fiabiliser, moderniser et faire évoluer les outils opérationnels dédiés aux postes de garde et au pilotage de la sûreté.

Environnement & Contraintes :

Langage & Runtimes : Python 3.14 (App Streamlit) / Python 3.11 (Scripts automatisés, CI/CD, Cron).

Hébergement & Résilience : Architecture multi-cloud agnostique avec Streamlit Community Cloud (Primaire) et Render.com (Failover).

Base de données : Supabase (PostgreSQL 15+) avec Row Level Security (RLS) et triggers d'audit.

Fuseau horaire de référence : Pacific/Noumea (UTC+11, Nouvelle-Calédonie).

Passerelle de messagerie : Brevo API REST HTTP v3 (Port HTTPS 443 standard).

2. Résolution d'Incident & Stabilisation (v3.3.04)

A. Analyse des Causes Racines

Deux anomalies distinctes bloquaient la distribution des alertes opérationnelles et des récapitulatifs automatisés de rondes :

Conflit de syntaxe TOML dans les secrets Cloud (share.streamlit.io) :

Présence de clés dupliquées (reliquats de l'ancienne configuration Gmail SMTP_SERVER).

En TOML, toute duplication de clé lève un TOMLDecodeError, neutralisant l'ensemble du fichier de secrets et rendant invisibles les identifiants Brevo.

Fragilité structurelle du code d'expédition précédent :

L'usage de threading.Thread(daemon=True) coupait brutalement les requêtes HTTP lors des cycles de rerender de Streamlit.

L'import direct de streamlit risquait de faire échouer les scripts exécutés en ligne de commande pure (CLI / Cron / GitHub Actions).

B. Corrections Implémentées dans utils/email_sender.py

Exécution résiliente en arrière-plan : Migration vers un ThreadPoolExecutor pérenne pour empêcher l'interruption prématurée des requêtes HTTP.

Chargement sécurisé et agnostique (get_secret) : Priorité aux variables système (os.environ), fallback conditionnel sur st.secrets sans lever d'exception en mode CLI.

Nettoyage automatique des identifiants : Suppression des espaces invisibles, sauts de ligne (\r, \n) et guillemets superflus susceptibles de corrompre les en-têtes HTTP.

Nettoyage TOML sur Streamlit Cloud : Suppression des reliquats SMTP au profit des clés uniques BREVO_API_KEY, BREVO_SENDER_EMAIL et BREVO_SENDER_NAME.

C. Procédure de Déploiement Ciblée (Git)

Afin d'isoler le correctif commité sur la branche de développement (feat/nedap-integration) sans déployer de code inachevé :

git checkout main
git pull origin main
git cherry-pick 6fe8d54
git push origin main
git checkout feat/nedap-integration


3. Cadrage de la Nouvelle Application « Main Courante »

La refonte vise à fournir une interface plus réactive, infalsifiable et adaptée aux contraintes du terrain (postes de garde 24/7, tablettes tactiles, basculements réseau).

A. Piliers Fonctionnels Métier

Journal Électronique des Événements (MCE) :

Catégorisation normalisée : Prises/fins de poste, Événements d'exploitation, Incidents sûreté/sécurité, Alertes techniques.

Gravité graduée : Information, Observation, Incident, Urgence.

Horodatage automatique figé en heure locale (Pacific/Noumea).

Immutabilité & Valeur Probante :

Interdiction de suppression physique des lignes.

Traçabilité complète des modifications (statut Annulé avec justification obligatoire, historique de l'agent connecté).

Gestion Intégrée des Moyens & Accès :

Registre des clés et matériels sensibles (emprunts, restitutions, retards).

Suivi des badges temporaires et prestataires.

Diffusion & Alerting Temps Réel :

Déclenchement automatique d'alertes Brevo v3 vers le chargé de sûreté pour les incidents de criticité haute.

Génération de mains courantes de vacation au format PDF/A ou CSV.

B. Standards Techniques & Architecture Logicielle

Architecture UI (Streamlit) :

Recours aux modales rapides via st.dialog pour fluidifier les saisies sans perte de contexte.

Exploitation de @st.fragment pour isoler les mises à jour de composants sans rechargement complet de la page.

Consultation et filtres instantanés via st.data_editor configuré en lecture seule avec colonnes enrichies.

Couche Données (Supabase / PostgreSQL) :

Table dédiée main_courante_evenements indexée sur date_evenement et site_id.

Triggers SQL d'horodatage automatique (created_at, updated_at).

Politiques RLS adaptées aux profils (Agent poste de garde vs Chargé de sûreté).

4. Feuille de Route Immédiate

Modélisation de données : Validation du schéma relationnel SQL (tables, types énumérés, contraintes).

Maquettage & Ergonomie : Conception des formulaires de saisie rapide et du tableau de bord de vacation.

Intégration & Dispatching : Raccordement du moteur Brevo stabilisé aux seuils de gravité de la main courante.
5. Intégration AEOS — Hypervision & Ouverture de Portes (2026-12-08)

Serveur AEOS : srv-ctrlacces (192.168.48.3), version 2023.2. SOAP+HTTPS sur 8443 (/aeosws?wsdl), REST sur 8443 (/aeosrs), Socket sur 8035.

A. Ouverture de porte à distance (validée en production le 2026-12-08)

- Le WSDL SOAP (201 opérations) n'expose AUCUNE ouverture de porte (seulement openLocker pour casiers).
- La commande est REST : PUT /aeosrs/2.0/entrances/actions/provide-access {"content":{"entrances":[<EntranceId>]},"type":null} → 200 {"nrSuccessful":1}.
- Authentification REST : en-tête `Authorization: Custom-Basic base64(user:pass)` (le schéma Basic classique → 401 ERR_LOGIN_FAILED). Une requête GET préalable pose la session (JSESSIONID path=/aeosrs + XSRF-TOKEN) ; le PUT exige l'en-tête `x-xsrf-token` = cookie XSRF-TOKEN.
- Compte : secrets AEOS_REST_USER / AEOS_REST_PASS (fallback NEDAP_USER / NEDAP_PASS). Ne jamais écrire ces valeurs dans le code ou la doc.
- Piège : 401 ERR_MAX_LOGINS_REACHED si trop de sessions ouvertes pour le compte → le client REST est mis en cache (1 session/process) ; sinon augmenter « Max logins » côté AEOS.
- Le Socket 8035 accepte n'importe quelle affectation `<cible>.prop = true;` en répondant `true` SANS effet physique : ne pas l'utiliser pour commander les portes (repli réseau uniquement dans unlock_door).

B. Mapping portes (résolu via SOAP findAccessPoint / findEntrance, 2026-12-08)

| Bouton UI | AccessPoint Id | EntranceId | Code Entrance | Accès |
|---|---|---|---|---|
| DINUM C27 | 302 | 104 | DINUM.C0.POR27 | Bureau chargé sûreté, BAT C porte 27 |
| DINUM D3 | 352 | 105 | DINUM.D0.POR03 | Salle des imprimantes NORD |
| DINUM D1 | 256 | 2 | DINUM.D0.POR01 | Entrée principale SANL/SMO |
| DINUM PORTAIL | 306 | 102 | DINUM-Portail véhicules | Portail véhicules |

C. Fichiers concernés : views/controle_visuel_nedap.py, utils/nedap_client.py (unlock_door = REST d'abord), utils/nedap_rest_client.py (Custom-Basic + XSRF), utils/nedap_socket_client.py (repli), utils/nedap_photo.py, utils/supabase_consignes.py.
