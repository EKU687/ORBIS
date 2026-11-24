-- =========================================================================
-- ORBIS — Chantier multisite (25/11) : normalisation des identifiants de site
-- La valeur legacy 'DINUM' désigne le site PHYSIQUE OUEMO (la DINUM est la
-- direction, située sur le site OUEMO) -> on la ramène à 'SITE OUEMO'.
-- Le code 'DOUMER' (code_site) -> 'SITE DOUMER' (nom_site utilisé partout).
-- =========================================================================

-- 1. Comptes utilisateurs : site_defaut aligné sur Sites.nom_site
UPDATE public."Utilisateur"
   SET site_defaut = 'SITE OUEMO'
 WHERE upper(trim(site_defaut)) = 'DINUM';

UPDATE public."Utilisateur"
   SET site_defaut = 'SITE DOUMER'
 WHERE upper(trim(site_defaut)) = 'DOUMER';

-- 2. Données opérationnelles : site_id legacy 'DINUM' -> 'SITE OUEMO'
UPDATE public.aeos_presence
   SET site_id = 'SITE OUEMO'
 WHERE upper(trim(site_id)) = 'DINUM';

UPDATE public.mc_evenements
   SET site_id = 'SITE OUEMO'
 WHERE upper(trim(site_id)) = 'DINUM';

UPDATE public.badges_temporaires
   SET site_id = 'SITE OUEMO'
 WHERE upper(trim(site_id)) = 'DINUM';

UPDATE public.orbis_visiteurs_importes
   SET site_id = 'SITE OUEMO'
 WHERE upper(trim(site_id)) = 'DINUM';

UPDATE public.vacations
   SET site_id = 'SITE OUEMO'
 WHERE upper(trim(site_id)) = 'DINUM';

UPDATE public.mc_discussion
   SET site_id = 'SITE OUEMO'
 WHERE upper(trim(site_id)) = 'DINUM';

-- 3. Code 'DOUMER' éventuel dans les données -> 'SITE DOUMER'
UPDATE public.vacations
   SET site_id = 'SITE DOUMER'
 WHERE upper(trim(site_id)) = 'DOUMER';

UPDATE public.mc_evenements
   SET site_id = 'SITE DOUMER'
 WHERE upper(trim(site_id)) = 'DOUMER';

-- 4. Vérifications (résultats attendus : plus aucun 'DINUM' / 'DOUMER' brut)
SELECT 'Utilisateur' AS table, site_defaut AS valeur, count(*) FROM public."Utilisateur" GROUP BY site_defaut
UNION ALL SELECT 'aeos_presence', site_id, count(*) FROM public.aeos_presence GROUP BY site_id
UNION ALL SELECT 'mc_evenements', site_id, count(*) FROM public.mc_evenements GROUP BY site_id
UNION ALL SELECT 'badges_temporaires', site_id, count(*) FROM public.badges_temporaires GROUP BY site_id
UNION ALL SELECT 'orbis_visiteurs_importes', site_id, count(*) FROM public.orbis_visiteurs_importes GROUP BY site_id
UNION ALL SELECT 'vacations', site_id, count(*) FROM public.vacations GROUP BY site_id
UNION ALL SELECT 'mc_discussion', site_id, count(*) FROM public.mc_discussion GROUP BY site_id
ORDER BY 1, 2;
