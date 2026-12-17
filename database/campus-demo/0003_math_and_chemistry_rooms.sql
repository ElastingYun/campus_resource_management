-- Additional department rooms for the local classroom demonstration.
INSERT INTO rooms (code, name, location, access_scope, department_id, open_time, close_time, enabled)
VALUES
    ('MATH-201', '数学学院 201 自习室', '数学楼 2F', 'department', 'math', '08:00', '22:00', true),
    ('CHEM-201', '化学学院 201 自习室', '化学楼 2F', 'department', 'chemistry', '08:00', '22:00', true)
ON CONFLICT (code) DO NOTHING;

INSERT INTO seats (room_id, code, outlet_type, enabled)
SELECT r.id, r.code || '-' || lpad(n::text, 2, '0'),
       CASE WHEN n <= 4 THEN 'fixed' WHEN n <= 6 THEN 'rail' ELSE 'none' END, true
FROM rooms r
CROSS JOIN generate_series(1, 12) AS n
WHERE r.code IN ('MATH-201', 'CHEM-201')
ON CONFLICT (room_id, code) DO NOTHING;
