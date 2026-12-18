CREATE TABLE dialog_states(user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, stage TEXT NOT NULL CHECK(stage IN ('role','group','ready','settings')), page INTEGER NOT NULL DEFAULT 0 CHECK(page>=0));
INSERT OR IGNORE INTO schema_migrations VALUES(3);
