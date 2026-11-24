-- =========================================================================
-- ORBIS — Migration MULTISITE : messagerie interne (mc_discussion)
-- Chantier 25/11/2026 (branche dev-2026-11) — Options A+C
--
-- Objectif : adressage par ID (et site par UUID) au lieu de chaînes de noms,
-- rétrocompatible : les colonnes *_nom / site_id (nom) sont conservées.
-- Idempotent : peut être rejoué sans erreur.
-- À appliquer dans le SQL Editor Supabase (projet icjcseqyhlymfqcchlyl).
-- =========================================================================

-- 1. Nouvelles colonnes (FK)
ALTER TABLE public.mc_discussion
    ADD COLUMN IF NOT EXISTS site_uuid uuid
        REFERENCES public."Sites"(id) ON DELETE SET NULL;

ALTER TABLE public.mc_discussion
    ADD COLUMN IF NOT EXISTS expediteur_id integer
        REFERENCES public."Utilisateur"(id) ON DELETE SET NULL;

ALTER TABLE public.mc_discussion
    ADD COLUMN IF NOT EXISTS destinataire_id integer
        REFERENCES public."Utilisateur"(id) ON DELETE SET NULL;

-- 2. Backfill depuis les données existantes (par nom de site / noms)
UPDATE public.mc_discussion m
SET site_uuid = s.id
FROM public."Sites" s
WHERE m.site_uuid IS NULL
  AND s.nom_site = m.site_id;

UPDATE public.mc_discussion m
SET expediteur_id = u.id
FROM public."Utilisateur" u
WHERE m.expediteur_id IS NULL
  AND upper(btrim(u.nom)) = upper(btrim(m.expediteur_nom));

UPDATE public.mc_discussion m
SET destinataire_id = u.id
FROM public."Utilisateur" u
WHERE m.destinataire_id IS NULL
  AND m.destinataire_nom NOT IN ('TOUS', 'ADMIN_SURETE')
  AND upper(btrim(u.nom)) = upper(btrim(m.destinataire_nom));

-- 3. Index
CREATE INDEX IF NOT EXISTS idx_mc_discussion_site_uuid
    ON public.mc_discussion(site_uuid);
CREATE INDEX IF NOT EXISTS idx_mc_discussion_destinataire_id
    ON public.mc_discussion(destinataire_id);
CREATE INDEX IF NOT EXISTS idx_mc_discussion_expediteur_id
    ON public.mc_discussion(expediteur_id);

-- 4. Diagnostic (à exécuter à la main si besoin)
-- SELECT count(*) AS total,
--        count(site_uuid) AS avec_site_uuid,
--        count(expediteur_id) AS avec_expediteur_id,
--        count(destinataire_id) AS avec_destinataire_id
-- FROM public.mc_discussion;
