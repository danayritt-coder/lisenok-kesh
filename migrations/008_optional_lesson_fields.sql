-- Absence in the source is NULL in foreign keys, not a made-up teacher/room.
CREATE TABLE lessons_optional(version_id INTEGER NOT NULL REFERENCES schedule_versions(id), lesson_id TEXT NOT NULL, group_name TEXT NOT NULL REFERENCES groups(name), date TEXT NOT NULL, subject TEXT NOT NULL REFERENCES subjects(name), teacher TEXT REFERENCES teachers(name), room TEXT REFERENCES classrooms(name), data TEXT NOT NULL, PRIMARY KEY(version_id,lesson_id));
INSERT INTO lessons_optional SELECT version_id,lesson_id,group_name,date,subject,teacher,room,data FROM lessons;
DROP TABLE lessons;
ALTER TABLE lessons_optional RENAME TO lessons;
CREATE INDEX lessons_lookup ON lessons(version_id,group_name,date);
INSERT INTO schema_migrations(version) VALUES(8);
