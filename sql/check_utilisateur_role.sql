-- =========================================================================
-- ORBIS — Diagnostic rôle COS sur Utilisateur (chantier multisite, 25/11)
-- Rôles constatés en base : AGENT_SECU, USER, ADMIN, HABI_ORBIS, IMPRIMEUR.
-- Le code ORBIS référence déjà le rôle COS (ROLES_MULTI_SITES, hypervision...)
-- mais AUCUN utilisateur COS n'existe encore.
-- Si une contrainte CHECK fermée existe sur "role", l'insert de 'COS' échouera
-- avec SQLSTATE 23514 (vu déjà sur d'autres tables de ce projet).
-- =========================================================================

-- 1. Lister les contraintes CHECK de la table Utilisateur (diagnostic)
SELECT conname, pg_get_constraintdef(oid) AS definition
FROM pg_constraint
WHERE conrelid = 'public."Utilisateur"'::regclass
  AND contype = 'c';

-- 2. Lister les valeurs distinctes actuelles
SELECT DISTINCT role FROM public."Utilisateur" ORDER BY role;

-- 3. Si 23514 sur role='COS' : ouvrir le check (adapter le nom trouvé en 1.)
--    Exemple si la contrainte s'appelle chk_role_valid :
-- ALTER TABLE public."Utilisateur" DROP CONSTRAINT chk_role_valid;
-- ALTER TABLE public."Utilisateur" ADD CONSTRAINT chk_role_valid
--   CHECK (role IN ('AGENT_SECU','USER','ADMIN','SUPER_ADMIN','HABI_ORBIS',
--                  'IMPRIMEUR','CHARGE_SURETE','COS'));
