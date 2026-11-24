-- =========================================================================
-- ORBIS — Chantier multisite (25/11) : badges physiques PAR SITE
-- Table sites_badges : chaque site actif possède sa propre liste de badges
-- Visiteurs (V.xxx) et Temporaires (T.xxx).
-- site_id = nom_site (ex: 'SITE OUEMO'), cohérent avec badges_temporaires.site_id
-- =========================================================================

CREATE TABLE IF NOT EXISTS public.sites_badges (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    site_id     text NOT NULL,                 -- nom_site (ex: 'SITE OUEMO', 'SITE DOUMER')
    categorie   text NOT NULL,                 -- 'VISITEUR' | 'TEMPORAIRE'
    numero      text NOT NULL,                 -- 'V.001', 'T.003', ...
    actif       boolean NOT NULL DEFAULT true, -- false = retiré du site (historisé)
    created_at  timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT sites_badges_unique UNIQUE (site_id, categorie, numero),
    CONSTRAINT sites_badges_categorie_check CHECK (categorie IN ('VISITEUR', 'TEMPORAIRE'))
);

CREATE INDEX IF NOT EXISTS idx_sites_badges_site_cat
    ON public.sites_badges (site_id, categorie);

-- Seed du site historique (DINUM = site physique OUEMO) avec les valeurs
-- historiques de l'application : V.001..V.030 et T.001..T.020.
INSERT INTO public.sites_badges (site_id, categorie, numero)
SELECT 'SITE OUEMO', 'VISITEUR', 'V.' || lpad(g::text, 3, '0')
FROM generate_series(1, 30) AS g
ON CONFLICT (site_id, categorie, numero) DO NOTHING;

INSERT INTO public.sites_badges (site_id, categorie, numero)
SELECT 'SITE OUEMO', 'TEMPORAIRE', 'T.' || lpad(g::text, 3, '0')
FROM generate_series(1, 20) AS g
ON CONFLICT (site_id, categorie, numero) DO NOTHING;

-- Les badges des autres sites (ex: SITE DOUMER) se définissent ensuite via
-- le module ORBIS « 🏷️ Badges par Site (Admin) » (rôles ADMIN/SUPER_ADMIN/CHARGE_SURETE).

-- Vérification :
SELECT site_id, categorie, count(*) AS nb, min(numero), max(numero)
FROM public.sites_badges
GROUP BY site_id, categorie
ORDER BY site_id, categorie;
