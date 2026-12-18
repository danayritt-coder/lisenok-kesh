ALTER TABLE navigation_nodes ADD COLUMN floor TEXT NOT NULL DEFAULT '';
ALTER TABLE navigation_nodes ADD COLUMN kind TEXT NOT NULL DEFAULT 'checkpoint';
ALTER TABLE navigation_nodes ADD COLUMN is_test INTEGER NOT NULL DEFAULT 0 CHECK(is_test IN (0,1));
ALTER TABLE qr_codes ADD COLUMN active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1));
ALTER TABLE users ADD COLUMN last_scanned_at REAL;
ALTER TABLE users ADD COLUMN last_qr_code TEXT REFERENCES qr_codes(code);
UPDATE navigation_nodes SET is_test=1 WHERE id LIKE 'test-%' AND label LIKE 'ТЕСТ%';
INSERT OR IGNORE INTO schema_migrations VALUES(6);
