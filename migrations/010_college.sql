-- Keep the shipped example and historical references in storage.
CREATE TABLE archived_example(kind TEXT NOT NULL, name TEXT NOT NULL, PRIMARY KEY(kind,name));
INSERT INTO archived_example
SELECT 'lesson',lesson_id FROM lessons
WHERE lesson_id='TEST-lesson-001' AND group_name='ТЕСТ-101' AND subject='ТЕСТ Информатика' LIMIT 1;
INSERT INTO archived_example SELECT 'group','ТЕСТ-101' WHERE EXISTS(SELECT 1 FROM archived_example WHERE kind='lesson')
AND NOT EXISTS(SELECT 1 FROM lessons WHERE group_name='ТЕСТ-101' AND lesson_id <> 'TEST-lesson-001');
INSERT INTO archived_example SELECT 'teacher','ТЕСТ Преподаватель А' WHERE EXISTS(SELECT 1 FROM archived_example WHERE kind='lesson')
AND NOT EXISTS(SELECT 1 FROM lessons WHERE teacher='ТЕСТ Преподаватель А' AND lesson_id <> 'TEST-lesson-001');
INSERT INTO archived_example SELECT 'teacher',t.name FROM teachers t JOIN classrooms r ON r.name=t.classroom
JOIN navigation_nodes n ON n.id=r.node_id WHERE n.is_test=1 AND t.name='ДЕМО Преподаватель' AND t.classroom='ДЕМО-205';
CREATE VIEW listed_groups AS SELECT * FROM groups WHERE name NOT IN (SELECT name FROM archived_example WHERE kind='group');
CREATE VIEW listed_teachers AS SELECT * FROM teachers WHERE name NOT IN (SELECT name FROM archived_example WHERE kind='teacher');
CREATE VIEW listed_lessons AS SELECT * FROM lessons WHERE NOT (group_name='ТЕСТ-101' AND lesson_id IN (SELECT name FROM archived_example WHERE kind='lesson'));
INSERT OR REPLACE INTO app_settings(key,value) VALUES('navigation_active_set','college');
INSERT INTO schema_migrations VALUES(10);
