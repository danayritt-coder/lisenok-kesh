ALTER TABLE announcements ADD COLUMN cancelled INTEGER NOT NULL DEFAULT 0 CHECK(cancelled IN (0,1));
ALTER TABLE announcements ADD COLUMN revision INTEGER NOT NULL DEFAULT 1;
ALTER TABLE events ADD COLUMN cancelled INTEGER NOT NULL DEFAULT 0 CHECK(cancelled IN (0,1));
ALTER TABLE events ADD COLUMN revision INTEGER NOT NULL DEFAULT 1;
CREATE TABLE admin_operations(operation_id TEXT PRIMARY KEY,kind TEXT NOT NULL,request_hash TEXT NOT NULL,result_id INTEGER NOT NULL);
INSERT INTO schema_migrations(version) VALUES(9);
