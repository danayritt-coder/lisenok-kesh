CREATE TABLE access_invites(id TEXT PRIMARY KEY, code_hash TEXT UNIQUE NOT NULL, group_name TEXT NOT NULL REFERENCES groups(name), role TEXT NOT NULL CHECK(role IN ('student','teacher','parent')), target_vk_id INTEGER CHECK(target_vk_id>0), label TEXT NOT NULL DEFAULT '', expires_at REAL NOT NULL, created_at REAL NOT NULL, used_by INTEGER REFERENCES users(id), used_at REAL, revoked INTEGER NOT NULL DEFAULT 0 CHECK(revoked IN (0,1)));
CREATE INDEX access_invites_expiry ON access_invites(expires_at,revoked);
CREATE TABLE memberships(user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, group_name TEXT NOT NULL REFERENCES groups(name), role TEXT NOT NULL CHECK(role IN ('student','teacher','parent')), active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)), granted_at REAL NOT NULL, invite_id TEXT REFERENCES access_invites(id));
CREATE TABLE activation_attempts(user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, failures INTEGER NOT NULL DEFAULT 0, window_start REAL NOT NULL DEFAULT 0, locked_until REAL NOT NULL DEFAULT 0);
ALTER TABLE notifications ADD COLUMN access_group TEXT REFERENCES groups(name);
UPDATE users SET verified=0;
UPDATE notifications SET status='cancelled' WHERE status IN ('pending','sending') AND kind IN ('schedule','reply','announcement');
INSERT OR IGNORE INTO schema_migrations VALUES(5);
