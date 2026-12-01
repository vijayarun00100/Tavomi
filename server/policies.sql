-- The schema owner runs migrations only. Service logins never own case tables or functions.
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO tavomi_api,tavomi_worker;
GRANT SELECT ON tavomi_schema TO tavomi_api,tavomi_worker;

-- All credentials are opaque, high-entropy, and supplied transaction-locally. Resolve
-- membership again on each statement so revoked and expired sessions lose their scope.
CREATE OR REPLACE FUNCTION tavomi_actor()
RETURNS TABLE(user_id uuid, case_id uuid, name text, demo integer, role text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
    SELECT s.user_id,s.case_id,u.name,u.demo,m.role FROM sessions s
    JOIN users u ON u.id=s.user_id LEFT JOIN members m ON (m.case_id,m.user_id)=(s.case_id,s.user_id)
    WHERE s.digest=current_setting('tavomi.session_digest',true)
      AND s.expires>extract(epoch FROM statement_timestamp())::bigint
      AND (s.case_id IS NULL OR m.role IS NOT NULL)
      AND NOT EXISTS(SELECT 1 FROM family_archive f WHERE f.case_id=s.case_id
          AND (f.owner_id<>s.user_id OR m.role<>'owner' OR s.archive_verified<>1))
$$;

CREATE OR REPLACE FUNCTION tavomi_is_family_archive() RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
    SELECT EXISTS(SELECT 1 FROM tavomi_actor() a JOIN family_archive f ON f.case_id=a.case_id)
$$;

-- Keep the actor signature used by existing RLS policies; only the active viewer gets a profile.
CREATE OR REPLACE FUNCTION tavomi_session_profile()
RETURNS TABLE(user_id uuid, case_id uuid, name text, demo integer, role text, picture text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
    SELECT a.*,u.picture FROM tavomi_actor() a JOIN users u ON u.id=a.user_id
$$;

-- The subject comes from verified Google claims. The session, never a supplied user ID,
-- chooses the only profile this entry point can update.
CREATE OR REPLACE FUNCTION tavomi_refresh_picture(subject_in text, picture_in text)
RETURNS TABLE(picture text)
LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
    UPDATE users u SET picture=COALESCE(picture_in,u.picture)
    FROM tavomi_actor() a JOIN identities i ON i.user_id=a.user_id
    WHERE u.id=a.user_id AND a.demo=0
        AND i.issuer='https://accounts.google.com' AND i.subject=subject_in
    RETURNING u.picture
$$;

DROP FUNCTION IF EXISTS tavomi_signin(text,text,text,text);
CREATE OR REPLACE FUNCTION tavomi_signin(subject_in text, name_in text, metadata_in text, digest_in text, picture_in text DEFAULT NULL)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE uid uuid; cid uuid; created boolean := false;
BEGIN
    IF subject_in IS NOT NULL THEN
        PERFORM pg_advisory_xact_lock(hashtextextended('google/' || subject_in,0));
        SELECT i.user_id INTO uid FROM identities i WHERE issuer='https://accounts.google.com' AND subject=subject_in;
    END IF;
    IF uid IS NULL THEN
        INSERT INTO users(name,demo,picture)
            VALUES(name_in,(subject_in IS NULL)::int,CASE WHEN subject_in IS NOT NULL THEN picture_in END)
            RETURNING id INTO uid;
        IF subject_in IS NOT NULL THEN
            INSERT INTO identities VALUES('https://accounts.google.com',subject_in,uid);
        ELSE
            INSERT INTO cases(data) VALUES(metadata_in) RETURNING id INTO cid;
            INSERT INTO members VALUES(cid,uid,'owner');
            created := true;
        END IF;
    ELSE
        SELECT m.case_id INTO cid FROM members m WHERE m.user_id=uid
        AND NOT EXISTS(SELECT 1 FROM family_archive f WHERE f.case_id=m.case_id)
        ORDER BY (m.role='owner') DESC,m.case_id LIMIT 1;
        UPDATE users SET name=name_in,picture=COALESCE(picture_in,picture) WHERE id=uid;
    END IF;
    INSERT INTO sessions(digest,user_id,case_id,expires)
        VALUES(digest_in,uid,cid,extract(epoch FROM now())::bigint+2592000);
    RETURN created;
END $$;

CREATE OR REPLACE FUNCTION tavomi_logout() RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
    DELETE FROM sessions WHERE digest=current_setting('tavomi.session_digest',true)
$$;

DROP FUNCTION IF EXISTS tavomi_case_list();
DROP FUNCTION IF EXISTS tavomi_case_list(text);
CREATE OR REPLACE FUNCTION tavomi_case_list(sample_statement text)
RETURNS TABLE(id uuid,name text,role text,"isSampleCase" boolean,"isFamilyArchive" boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
    SELECT c.id,c.data::jsonb->>'caseName',m.role,
        COALESCE((c.data::jsonb->>'isSampleCase')::boolean,
            c.data::jsonb->'documents' @> jsonb_build_array(jsonb_build_object('id',sample_statement)),false),
        f.case_id IS NOT NULL
    FROM tavomi_actor() a
    JOIN members m ON m.user_id=a.user_id JOIN cases c ON c.id=m.case_id
    JOIN sessions s ON s.digest=current_setting('tavomi.session_digest',true)
    LEFT JOIN family_archive f ON f.case_id=c.id
    WHERE f.case_id IS NULL OR (f.owner_id=a.user_id AND m.role='owner' AND s.archive_verified=1)
$$;

CREATE OR REPLACE FUNCTION tavomi_select(target uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
    UPDATE sessions s SET case_id=target FROM tavomi_actor() a
    WHERE s.digest=current_setting('tavomi.session_digest',true)
    AND ((target IS NULL AND a.demo=0) OR EXISTS(SELECT 1 FROM members m LEFT JOIN family_archive f ON f.case_id=m.case_id
        WHERE m.user_id=a.user_id AND m.case_id=target
        AND (f.case_id IS NULL OR (f.owner_id=a.user_id AND m.role='owner' AND s.archive_verified=1))));
    RETURN FOUND;
END $$;

-- A verified Google assertion is checked by the API. Bind that assertion to this
-- session's Google subject again here, including when refreshing an existing session.
CREATE OR REPLACE FUNCTION tavomi_archive_access(subject_in text, verified_in boolean)
RETURNS TABLE(new_case uuid, prior_case uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE uid uuid; owner uuid; archive_id uuid; active_id uuid; previous_grant integer;
BEGIN
    SELECT s.user_id,s.case_id,s.archive_verified INTO uid,active_id,previous_grant
    FROM sessions s JOIN identities i ON i.user_id=s.user_id
    WHERE s.digest=current_setting('tavomi.session_digest',true)
      AND s.expires>extract(epoch FROM statement_timestamp())::bigint
      AND i.issuer='https://accounts.google.com' AND i.subject=subject_in
    FOR UPDATE OF s;
    IF uid IS NULL THEN RETURN; END IF;
    IF verified_in THEN PERFORM pg_advisory_xact_lock(75821892); END IF;
    SELECT f.owner_id,f.case_id INTO owner,archive_id FROM family_archive f WHERE f.slot=1;
    IF NOT verified_in OR (owner IS NOT NULL AND owner<>uid) THEN
        IF previous_grant=1 THEN
            IF active_id=archive_id THEN
                SELECT m.case_id INTO active_id FROM members m WHERE m.user_id=uid AND m.case_id<>archive_id
                ORDER BY (m.role='owner') DESC,m.case_id LIMIT 1;
            END IF;
            UPDATE sessions SET archive_verified=0,case_id=active_id
                WHERE digest=current_setting('tavomi.session_digest',true);
        END IF;
        RETURN;
    END IF;
    UPDATE sessions SET archive_verified=1 WHERE digest=current_setting('tavomi.session_digest',true);
    IF archive_id IS NULL THEN
        INSERT INTO cases(data) VALUES('{}') RETURNING id INTO archive_id;
        INSERT INTO family_archive(slot,case_id,owner_id) VALUES(1,archive_id,uid);
        INSERT INTO members(case_id,user_id,role) VALUES(archive_id,uid,'owner');
        -- The API seeds the ledger under ordinary case RLS then restores the locked
        -- session before commit. Other requests never see an intermediate selection.
        UPDATE sessions SET case_id=archive_id WHERE digest=current_setting('tavomi.session_digest',true);
        RETURN QUERY SELECT archive_id,active_id;
    END IF;
END $$;

CREATE OR REPLACE FUNCTION tavomi_archive_member_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
    IF EXISTS(SELECT 1 FROM family_archive f WHERE f.case_id=NEW.case_id
        AND (f.owner_id<>NEW.user_id OR NEW.role<>'owner')) THEN
        RAISE EXCEPTION 'Private workspace';
    END IF;
    RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS family_member_guard ON members;
CREATE TRIGGER family_member_guard BEFORE INSERT OR UPDATE ON members
FOR EACH ROW EXECUTE FUNCTION tavomi_archive_member_guard();

-- A new workspace belongs to the current session's user. The service cannot
-- nominate an owner or list other users' cases through this entry point.
CREATE OR REPLACE FUNCTION tavomi_create_case(target uuid, metadata_in text) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE uid uuid;
BEGIN
    SELECT a.user_id INTO uid FROM tavomi_actor() a;
    IF uid IS NULL THEN RETURN false; END IF;
    INSERT INTO cases(id,data) VALUES(target,metadata_in) ON CONFLICT(id) DO NOTHING;
    IF FOUND THEN
        INSERT INTO members(case_id,user_id,role) VALUES(target,uid,'owner');
    ELSIF NOT EXISTS(SELECT 1 FROM members m WHERE m.case_id=target AND m.user_id=uid AND m.role='owner') THEN
        RETURN false;
    END IF;
    RETURN tavomi_select(target);
END $$;

CREATE OR REPLACE FUNCTION tavomi_redeem(invite_digest text) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE uid uuid; cid uuid;
BEGIN
    SELECT a.user_id INTO uid FROM tavomi_actor() a WHERE a.demo=0;
    IF uid IS NULL THEN RETURN false; END IF;
    DELETE FROM invites WHERE digest=invite_digest AND expires>extract(epoch FROM now())::bigint RETURNING case_id INTO cid;
    IF cid IS NULL OR EXISTS(SELECT 1 FROM family_archive f WHERE f.case_id=cid) THEN RETURN false; END IF;
    PERFORM id FROM cases WHERE id=cid FOR UPDATE;
    INSERT INTO members VALUES(cid,uid,'member') ON CONFLICT DO NOTHING;
    UPDATE sessions SET case_id=cid WHERE digest=current_setting('tavomi.session_digest',true);
    RETURN true;
END $$;

CREATE OR REPLACE FUNCTION tavomi_revoke(target uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE cid uuid;
BEGIN
    SELECT a.case_id INTO cid FROM tavomi_actor() a WHERE a.role='owner';
    PERFORM id FROM cases WHERE id=cid FOR UPDATE;
    DELETE FROM members WHERE case_id=cid AND user_id=target AND role='member';
    RETURN FOUND;
END $$;

-- A worker gets one leased case and file from the queue. No broad case listing
-- privilege is needed to claim the next job. A replaced claim ceases to work.
CREATE UNIQUE INDEX IF NOT EXISTS jobs_claim_unique ON jobs(claim) WHERE claim<>'';
CREATE OR REPLACE FUNCTION tavomi_claim(claim_in text)
RETURNS TABLE(file_id uuid,attempts int,case_id uuid,storage_key text,name text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE next_file uuid; ts bigint := extract(epoch FROM now())::bigint;
BEGIN
    SELECT j.file_id INTO next_file FROM jobs j
    WHERE j.status='queued' OR (j.status='processing' AND j.lease<=ts)
    ORDER BY j.attempts,j.file_id LIMIT 1 FOR UPDATE SKIP LOCKED;
    IF next_file IS NULL THEN RETURN; END IF;
    UPDATE jobs j SET status='processing',claim=claim_in,lease=ts+300,attempts=j.attempts+1
    WHERE j.file_id=next_file;
    RETURN QUERY SELECT f.id,j.attempts-1,f.case_id,f.storage_key,f.name FROM files f
    JOIN jobs j ON j.file_id=f.id WHERE f.id=next_file;
END $$;

CREATE OR REPLACE FUNCTION tavomi_job_case() RETURNS uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
    SELECT f.case_id FROM jobs j JOIN files f ON f.id=j.file_id
    WHERE j.claim=current_setting('tavomi.job_claim',true)
      AND j.status='processing' AND j.lease>extract(epoch FROM statement_timestamp())::bigint
$$;

-- Roles without explicit grants cannot execute privileged entry points. The
-- object owner retains access for provisioning, including migration of older data.
DO $$
DECLARE fn regprocedure; t text; scope_col text;
BEGIN
    FOR fn IN SELECT p.oid::regprocedure FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
              WHERE n.nspname='public' AND p.proname LIKE 'tavomi\_%' LOOP
        EXECUTE format('REVOKE ALL ON FUNCTION %s FROM PUBLIC,tavomi_api,tavomi_worker',fn);
    END LOOP;
    FOREACH t IN ARRAY ARRAY['users','identities','cases','members','sessions','history','requests','files','jobs','invites','case_transactions','transaction_sources','family_archive','evidence_units'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
    END LOOP;
    FOREACH t IN ARRAY ARRAY['cases','case_transactions','transaction_sources','files','evidence_units'] LOOP
        scope_col := CASE WHEN t='cases' THEN 'id' ELSE 'case_id' END;
        EXECUTE format('DROP POLICY IF EXISTS api_case ON %I',t);
        EXECUTE format('CREATE POLICY api_case ON %I TO tavomi_api USING (%I=(SELECT case_id FROM tavomi_actor())) WITH CHECK (%I=(SELECT case_id FROM tavomi_actor()))',t,scope_col,scope_col);
        IF t<>'files' THEN
            EXECUTE format('DROP POLICY IF EXISTS worker_case ON %I',t);
            EXECUTE format('CREATE POLICY worker_case ON %I TO tavomi_worker USING (%I=(SELECT tavomi_job_case())) WITH CHECK (%I=(SELECT tavomi_job_case()))',t,scope_col,scope_col);
        END IF;
    END LOOP;
    FOREACH t IN ARRAY ARRAY['history','requests'] LOOP
        EXECUTE format('DROP POLICY IF EXISTS private_history ON %I',t);
        EXECUTE format('CREATE POLICY private_history ON %I TO tavomi_api USING ((case_id,user_id) IN (SELECT case_id,user_id FROM tavomi_actor())) WITH CHECK ((case_id,user_id) IN (SELECT case_id,user_id FROM tavomi_actor()))',t);
    END LOOP;
END $$;
DROP POLICY IF EXISTS api_invite ON invites;
CREATE POLICY api_invite ON invites FOR INSERT TO tavomi_api
    WITH CHECK (case_id IN (SELECT case_id FROM tavomi_actor() WHERE role='owner' AND demo=0)
        AND NOT tavomi_is_family_archive());
DROP POLICY IF EXISTS enqueue ON jobs;
CREATE POLICY enqueue ON jobs FOR INSERT TO tavomi_api
    WITH CHECK (status='queued' AND EXISTS(SELECT 1 FROM files f WHERE f.id=file_id));
DROP POLICY IF EXISTS worker_lease ON jobs;
CREATE POLICY worker_lease ON jobs TO tavomi_worker
    USING (claim=current_setting('tavomi.job_claim',true) AND (status IN ('done','review')
      OR (status='processing' AND lease>extract(epoch FROM statement_timestamp())::bigint)))
    WITH CHECK (claim=current_setting('tavomi.job_claim',true) AND ((status IN ('done','review') AND lease=0)
      OR (status='processing' AND lease BETWEEN extract(epoch FROM statement_timestamp())::bigint AND extract(epoch FROM statement_timestamp())::bigint+300)));

GRANT EXECUTE ON FUNCTION tavomi_actor(),tavomi_session_profile(),tavomi_refresh_picture(text,text),tavomi_signin(text,text,text,text,text),tavomi_logout(),
    tavomi_case_list(text),tavomi_create_case(uuid,text),tavomi_select(uuid),tavomi_redeem(text),tavomi_revoke(uuid),
    tavomi_is_family_archive(),tavomi_archive_access(text,boolean) TO tavomi_api;
GRANT EXECUTE ON FUNCTION tavomi_job_case(),tavomi_claim(text) TO tavomi_worker;
GRANT SELECT,UPDATE ON cases TO tavomi_api,tavomi_worker;
GRANT SELECT,INSERT,DELETE ON case_transactions,transaction_sources TO tavomi_api,tavomi_worker;
GRANT SELECT ON evidence_units TO tavomi_api;
GRANT SELECT,INSERT,DELETE ON evidence_units TO tavomi_worker;
GRANT SELECT,INSERT ON files,requests TO tavomi_api;
GRANT UPDATE(claim,expires,answer_id,activity) ON requests TO tavomi_api;
GRANT INSERT ON invites,jobs TO tavomi_api;
GRANT SELECT,INSERT,UPDATE ON history TO tavomi_api;
REVOKE UPDATE ON jobs FROM tavomi_worker;
GRANT SELECT,UPDATE(status,lease) ON jobs TO tavomi_worker;

CREATE OR REPLACE FUNCTION tavomi_agent_grant(r agent_runs) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
    SELECT EXISTS(
        SELECT 1 FROM sessions s JOIN members m ON (m.user_id,m.case_id)=(r.user_id,r.case_id)
        LEFT JOIN family_archive f ON f.case_id=r.case_id
        WHERE s.digest=r.grant_digest AND s.user_id=r.user_id
          AND s.expires>extract(epoch FROM statement_timestamp())::bigint
          AND (f.case_id IS NULL OR (f.owner_id=r.user_id AND m.role='owner' AND s.archive_verified=1))
    )
$$;

CREATE OR REPLACE FUNCTION tavomi_agent_actor()
RETURNS TABLE(user_id uuid,case_id uuid,name text,demo integer,role text,picture text,is_family_archive boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
    SELECT r.user_id,r.case_id,u.name,u.demo,m.role,u.picture,f.case_id IS NOT NULL
    FROM agent_runs r JOIN users u ON u.id=r.user_id
    JOIN members m ON (m.user_id,m.case_id)=(r.user_id,r.case_id)
    LEFT JOIN family_archive f ON f.case_id=r.case_id
    WHERE r.id::text=current_setting('tavomi.agent_run',true)
      AND r.claim=current_setting('tavomi.agent_claim',true)
      AND r.claim<>'' AND r.status='running'
      AND r.lease>extract(epoch FROM statement_timestamp())::bigint
      AND tavomi_agent_grant(r)
$$;

CREATE OR REPLACE FUNCTION tavomi_claim_agent(owner text) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE claimed uuid;
BEGIN
    DELETE FROM agent_runs WHERE status IN ('succeeded','failed','stopped','support')
      AND updated<extract(epoch FROM now())::bigint-604800;
    UPDATE agent_runs r SET status='paused',claim='',lease=0,updated=extract(epoch FROM now())::bigint
    WHERE r.status IN ('queued','running','retry_scheduled','waiting_for_user','waiting_for_approval') AND NOT tavomi_agent_grant(r);
    WITH ready AS (
        SELECT id FROM agent_runs r WHERE (status='queued' OR (status='running' AND lease<=extract(epoch FROM now())::bigint)
            OR (status='retry_scheduled' AND wake<=extract(epoch FROM now())::bigint))
        AND tavomi_agent_grant(r) ORDER BY updated,id LIMIT 1 FOR UPDATE SKIP LOCKED
    ) UPDATE agent_runs r SET status='running',claim=owner,lease=extract(epoch FROM now())::bigint+90
        FROM ready WHERE r.id=ready.id RETURNING r.id INTO claimed;
    RETURN claimed;
END $$;

CREATE OR REPLACE FUNCTION tavomi_agent_meter(day_key text,visitor_limit integer,global_limit integer) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE visitor text; guest integer;
BEGIN
    SELECT a.user_id::text,a.demo INTO visitor,guest FROM tavomi_agent_actor() a;
    IF visitor IS NULL THEN RETURN FALSE; END IF;
    IF guest=0 THEN RETURN TRUE; END IF;
    INSERT INTO agent_usage(day,subject) VALUES(day_key,'guest'),(day_key,visitor) ON CONFLICT DO NOTHING;
    PERFORM 1 FROM agent_usage WHERE day=day_key AND subject IN ('guest',visitor) ORDER BY subject FOR UPDATE;
    IF EXISTS(SELECT 1 FROM agent_usage WHERE day=day_key AND
        ((subject='guest' AND calls>=global_limit) OR (subject=visitor AND calls>=visitor_limit))) THEN RETURN FALSE; END IF;
    UPDATE agent_usage SET calls=calls+1 WHERE day=day_key AND subject IN ('guest',visitor);
    RETURN TRUE;
END $$;

CREATE OR REPLACE FUNCTION tavomi_agent_lock_case() RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
    PERFORM 1 FROM cases WHERE id=(SELECT case_id FROM tavomi_agent_actor()) FOR UPDATE;
    RETURN FOUND;
END $$;

REVOKE ALL ON FUNCTION tavomi_agent_grant(agent_runs),tavomi_agent_actor(),tavomi_claim_agent(text),tavomi_agent_meter(text,integer,integer),tavomi_agent_lock_case() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tavomi_agent_actor(),tavomi_claim_agent(text),tavomi_agent_meter(text,integer,integer),tavomi_agent_lock_case() TO tavomi_worker;
ALTER TABLE agent_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_usage ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS api_run ON agent_runs;
CREATE POLICY api_run ON agent_runs TO tavomi_api USING ((case_id,user_id) IN (SELECT case_id,user_id FROM tavomi_actor()))
    WITH CHECK ((case_id,user_id) IN (SELECT case_id,user_id FROM tavomi_actor()));
DROP POLICY IF EXISTS worker_run ON agent_runs;
CREATE POLICY worker_run ON agent_runs TO tavomi_worker USING (id::text=current_setting('tavomi.agent_run',true)
    AND claim=current_setting('tavomi.agent_claim',true) AND (case_id,user_id) IN (SELECT case_id,user_id FROM tavomi_agent_actor()))
    WITH CHECK (id::text=current_setting('tavomi.agent_run',true) AND (case_id,user_id) IN (SELECT case_id,user_id FROM tavomi_agent_actor()));
DROP POLICY IF EXISTS api_run_event ON agent_events;
CREATE POLICY api_run_event ON agent_events TO tavomi_api USING (EXISTS(SELECT 1 FROM agent_runs WHERE id=run_id));
DROP POLICY IF EXISTS worker_run_event ON agent_events;
CREATE POLICY worker_run_event ON agent_events TO tavomi_worker USING (EXISTS(SELECT 1 FROM agent_runs WHERE id=run_id))
    WITH CHECK (EXISTS(SELECT 1 FROM agent_runs WHERE id=run_id));
DROP POLICY IF EXISTS agent_history ON history;
CREATE POLICY agent_history ON history TO tavomi_worker USING ((case_id,user_id) IN (SELECT case_id,user_id FROM tavomi_agent_actor()))
    WITH CHECK ((case_id,user_id) IN (SELECT case_id,user_id FROM tavomi_agent_actor()));
DO $$ DECLARE t text; key text;
BEGIN
    FOREACH t IN ARRAY ARRAY['cases','case_transactions','transaction_sources','evidence_units'] LOOP
        key := CASE WHEN t='cases' THEN 'id' ELSE 'case_id' END;
        EXECUTE format('DROP POLICY IF EXISTS agent_case_read ON %I',t);
        EXECUTE format('CREATE POLICY agent_case_read ON %I FOR SELECT TO tavomi_worker USING (%I=(SELECT case_id FROM tavomi_agent_actor()))',t,key);
    END LOOP;
END $$;
GRANT SELECT,INSERT,UPDATE ON agent_runs TO tavomi_api;
GRANT SELECT ON agent_events TO tavomi_api;
GRANT SELECT,UPDATE(status,lease,wake,retries,revision,checkpoint,interaction,reply,answer_id,detail,updated,payload) ON agent_runs TO tavomi_worker;
GRANT SELECT,INSERT ON agent_events TO tavomi_worker;
GRANT SELECT,INSERT,UPDATE ON history TO tavomi_worker;

CREATE OR REPLACE FUNCTION tavomi_case_members()
RETURNS TABLE(user_id uuid,name text,role text,uploads bigint)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
    SELECT m.user_id,u.name,m.role,(SELECT COUNT(*) FROM files f WHERE f.case_id=m.case_id AND f.uploader=m.user_id)
    FROM tavomi_actor() a JOIN members m ON m.case_id=a.case_id JOIN users u ON u.id=m.user_id
    WHERE a.demo=0 ORDER BY CASE WHEN m.role='owner' THEN 0 ELSE 1 END,u.name,m.user_id
$$;
REVOKE ALL ON FUNCTION tavomi_case_members() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tavomi_case_members() TO tavomi_api;

CREATE OR REPLACE FUNCTION tavomi_reindex_records() RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE count_rows integer;
BEGIN
    UPDATE jobs j SET index_only=1,status='queued',lease=0,claim='',attempts=0,allow_vision=0
    WHERE j.file_id IN (SELECT f.id FROM files f JOIN tavomi_actor() a ON a.case_id=f.case_id
                         WHERE a.role='owner' AND a.demo=0) AND j.status IN ('done','review');
    GET DIAGNOSTICS count_rows=ROW_COUNT;
    RETURN count_rows;
END $$;
REVOKE ALL ON FUNCTION tavomi_reindex_records() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tavomi_reindex_records() TO tavomi_api;
