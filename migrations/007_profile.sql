CREATE TABLE student_profiles(user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, full_name TEXT NOT NULL DEFAULT '', student_number TEXT NOT NULL DEFAULT '', course TEXT NOT NULL DEFAULT '', specialty TEXT NOT NULL DEFAULT '', curator TEXT NOT NULL DEFAULT '', updated_at REAL NOT NULL);
ALTER TABLE access_invites ADD COLUMN profile_data TEXT NOT NULL DEFAULT '{}';
ALTER TABLE users ADD COLUMN last_location_method TEXT NOT NULL DEFAULT 'qr';
CREATE TABLE app_settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
INSERT OR IGNORE INTO schema_migrations VALUES(7);
