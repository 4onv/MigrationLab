-- stage expand-create-profile-and-user-mirror (expand)
CREATE TABLE account_customerprofile (user_id integer PRIMARY KEY REFERENCES account_user (id), note text, language_code character varying(35) NOT NULL);
ALTER TABLE account_user ALTER COLUMN language_code SET DEFAULT 'en';
CREATE OR REPLACE FUNCTION mig_cp_user_to_profile() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF (SELECT current_setting('app.mig_cp_sync', true)) = 'profile_to_user' THEN RETURN NULL; END IF; PERFORM set_config('app.mig_cp_sync', 'user_to_profile', true); IF TG_OP = 'DELETE' THEN DELETE FROM account_customerprofile WHERE user_id = OLD.id; ELSIF TG_OP = 'INSERT' THEN INSERT INTO account_customerprofile (user_id, note, language_code) VALUES (NEW.id, NEW.note, NEW.language_code) ON CONFLICT (user_id) DO UPDATE SET note = EXCLUDED.note, language_code = EXCLUDED.language_code; ELSE UPDATE account_customerprofile SET note = NEW.note, language_code = NEW.language_code WHERE user_id = NEW.id; IF NOT FOUND THEN INSERT INTO account_customerprofile (user_id, note, language_code) VALUES (NEW.id, NEW.note, NEW.language_code) ON CONFLICT (user_id) DO UPDATE SET note = EXCLUDED.note, language_code = EXCLUDED.language_code; END IF; END IF; PERFORM set_config('app.mig_cp_sync', '', true); RETURN NULL; END $$;
CREATE TRIGGER mig_cp_user_to_profile_trigger AFTER INSERT OR UPDATE OR DELETE ON account_user FOR EACH ROW EXECUTE FUNCTION mig_cp_user_to_profile();
-- stage backfill-missing-profile-rows (backfill) [repeat until 0 rows]
WITH batch AS (SELECT u.id FROM account_user u WHERE NOT EXISTS (SELECT 1 FROM account_customerprofile cp WHERE cp.user_id = u.id) ORDER BY u.id LIMIT 200 FOR UPDATE) INSERT INTO account_customerprofile (user_id, note, language_code) SELECT b.id, u.note, u.language_code FROM batch b JOIN account_user u ON u.id = b.id ON CONFLICT (user_id) DO NOTHING;
-- stage expand-enable-profile-to-user-mirror (expand)
CREATE OR REPLACE FUNCTION mig_cp_profile_to_user() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF (SELECT current_setting('app.mig_cp_sync', true)) = 'user_to_profile' THEN RETURN NULL; END IF; PERFORM set_config('app.mig_cp_sync', 'profile_to_user', true); UPDATE account_user SET note = NEW.note, language_code = NEW.language_code WHERE id = NEW.user_id; IF NOT FOUND THEN DELETE FROM account_customerprofile WHERE user_id = NEW.user_id; END IF; PERFORM set_config('app.mig_cp_sync', '', true); RETURN NULL; END $$;
CREATE TRIGGER mig_cp_profile_to_user_trigger AFTER INSERT OR UPDATE ON account_customerprofile FOR EACH ROW EXECUTE FUNCTION mig_cp_profile_to_user();
-- stage contract-drop-old-columns-and-triggers (contract)
DROP TRIGGER IF EXISTS mig_cp_profile_to_user_trigger ON account_customerprofile;
DROP TRIGGER IF EXISTS mig_cp_user_to_profile_trigger ON account_user;
DROP FUNCTION IF EXISTS mig_cp_profile_to_user();
DROP FUNCTION IF EXISTS mig_cp_user_to_profile();
ALTER TABLE account_user ALTER COLUMN language_code DROP DEFAULT;
ALTER TABLE account_user DROP COLUMN IF EXISTS note;
ALTER TABLE account_user DROP COLUMN IF EXISTS language_code;
