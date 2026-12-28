-- PROPOSED teaching smoke, written by hand. Run it with compose.quickstart.yaml beside this file.
-- It renames customer.note to customer_note while "old" SQL (note) and "new" SQL (customer_note)
-- take turns on one table. No application, runner, agent or model is involved.
\set ON_ERROR_STOP on
\encoding UTF8

CREATE TABLE customer (id integer PRIMARY KEY, note text);
INSERT INTO customer VALUES
    (1, 'call first'), (2, 'leave at door'), (3, NULL), (4, ''), (5, 'naïve café ☕');
CREATE TABLE original AS SELECT id, note FROM customer;

-- 1. Breakage: an immediate rename breaks the old version's query.
DO $$
BEGIN
    BEGIN
        ALTER TABLE customer RENAME COLUMN note TO customer_note;
        PERFORM note FROM customer;
        RAISE EXCEPTION 'smoke: the old query should have failed after the rename';
    EXCEPTION WHEN undefined_column THEN
        -- Entering this handler also rolls the rename back.
        RAISE NOTICE 'ok 1: immediate rename breaks the old query (%)', SQLERRM;
    END;
    PERFORM note FROM customer;
END $$;

-- 2. Expand: add the new column and keep both columns equal, whichever one is written.
BEGIN;
ALTER TABLE customer ADD COLUMN customer_note text;
CREATE FUNCTION customer_note_sync() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.customer_note IS NULL THEN
            NEW.customer_note := NEW.note;
        ELSIF NEW.note IS NULL THEN
            NEW.note := NEW.customer_note;
        END IF;
    ELSIF NEW.customer_note IS DISTINCT FROM OLD.customer_note THEN
        NEW.note := NEW.customer_note;
    ELSIF NEW.note IS DISTINCT FROM OLD.note THEN
        NEW.customer_note := NEW.note;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER customer_note_sync BEFORE INSERT OR UPDATE ON customer
    FOR EACH ROW EXECUTE FUNCTION customer_note_sync();
COMMIT;

-- 3. Backfill, then check that every original value is in both columns.
UPDATE customer SET customer_note = note WHERE customer_note IS DISTINCT FROM note;
DO $$
BEGIN
    IF EXISTS (SELECT FROM original o FULL JOIN customer c USING (id)
               WHERE o.id IS NULL OR c.id IS NULL
                  OR c.note IS DISTINCT FROM o.note
                  OR c.customer_note IS DISTINCT FROM o.note) THEN
        RAISE EXCEPTION 'smoke: the backfill changed or lost a value';
    END IF;
    RAISE NOTICE 'ok 2: backfill preserved every row, including NULL and empty text';
END $$;

-- 4. Writes in both directions: update, insert and clear.
UPDATE customer SET note = 'old update' WHERE id = 1;
INSERT INTO customer (id, note) VALUES (10, 'old insert');
DO $$
BEGIN
    IF (SELECT customer_note FROM customer WHERE id = 1) IS DISTINCT FROM 'old update'
       OR (SELECT customer_note FROM customer WHERE id = 10) IS DISTINCT FROM 'old insert' THEN
        RAISE EXCEPTION 'smoke: the new version cannot see an old write';
    END IF;
    RAISE NOTICE 'ok 3: old writes are visible to the new version';
END $$;

UPDATE customer SET customer_note = 'new update' WHERE id = 1;
UPDATE customer SET customer_note = NULL WHERE id = 2;
INSERT INTO customer (id, customer_note) VALUES (11, 'new insert');
DO $$
BEGIN
    IF (SELECT note FROM customer WHERE id = 1) IS DISTINCT FROM 'new update'
       OR (SELECT note FROM customer WHERE id = 2) IS NOT NULL
       OR (SELECT note FROM customer WHERE id = 11) IS DISTINCT FROM 'new insert' THEN
        RAISE EXCEPTION 'smoke: the old version cannot see a new write';
    END IF;
    RAISE NOTICE 'ok 4: new writes are visible to the old version';
END $$;

-- 5. Contract. A real rollout does this only after every old process has stopped.
BEGIN;
DROP TRIGGER customer_note_sync ON customer;
DROP FUNCTION customer_note_sync();
ALTER TABLE customer DROP COLUMN note;
COMMIT;
DO $$
BEGIN
    IF EXISTS (
        SELECT FROM (VALUES (1, 'new update'), (2, NULL), (3, NULL), (4, ''),
                            (5, 'naïve café ☕'), (10, 'old insert'), (11, 'new insert')
                    ) AS want (id, value)
        FULL JOIN customer c USING (id)
        WHERE want.id IS NULL OR c.id IS NULL OR c.customer_note IS DISTINCT FROM want.value
    ) THEN
        RAISE EXCEPTION 'smoke: the contract changed or lost a value';
    END IF;
    RAISE NOTICE 'ok 5: the final table holds exactly the expected rows';
END $$;

\echo 'SQL smoke finished: 5 checks passed. This is not a migration review.'
