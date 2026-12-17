-- Department examples for the local campus demo.
INSERT INTO rooms (code, name, location, access_scope, department_id, open_time, close_time, enabled)
VALUES
    ('PHYS-201', '物理学院 201 自习室', '物理楼 2F', 'department', 'physics', '08:00', '22:00', true),
    ('LAW-201', '法学院 201 自习室', '法学楼 2F', 'department', 'law', '08:00', '22:00', true),
    ('LIT-201', '文学院 201 自习室', '文学楼 2F', 'department', 'literature', '08:00', '22:00', true)
ON CONFLICT (code) DO NOTHING;

INSERT INTO seats (room_id, code, outlet_type, enabled)
SELECT r.id, r.code || '-' || lpad(n::text, 2, '0'),
       CASE WHEN n <= 4 THEN 'fixed' WHEN n <= 6 THEN 'rail' ELSE 'none' END, true
FROM rooms r
CROSS JOIN generate_series(1, 12) AS n
WHERE r.code IN ('PHYS-201', 'LAW-201', 'LIT-201')
ON CONFLICT (room_id, code) DO NOTHING;
