-- Additional study locations for the local demo. Existing room settings are preserved.
INSERT INTO rooms (code, name, location, access_scope, department_id, open_time, close_time, enabled)
VALUES
    ('A-203', '第一教学楼 A203', '第一教学楼 2F', 'campus', NULL, '08:00', '22:00', true),
    ('B-102', '第二教学楼 B102', '第二教学楼 1F', 'campus', NULL, '08:00', '22:00', true),
    ('CS-307', '计算机学院 307 自习室', '计算楼 3F', 'department', 'cs', '08:00', '22:00', true),
    ('PHYS-203', '物理学院 203 自习室', '物理楼 2F', 'department', 'physics', '08:00', '22:00', true),
    ('LAW-203', '法学院 203 自习室', '法学楼 2F', 'department', 'law', '08:00', '22:00', true),
    ('LIT-203', '文学院 203 自习室', '文学楼 2F', 'department', 'literature', '08:00', '22:00', true)
ON CONFLICT (code) DO NOTHING;

-- Add seats 13–20 to the original rooms and populate the new rooms.
WITH room_seat_ranges (code, first_seat, last_seat) AS (
    VALUES
        ('LIB-101', 13, 20), ('A-201', 13, 20), ('CS-305', 13, 20),
        ('PHYS-201', 13, 20), ('LAW-201', 13, 20), ('LIT-201', 13, 20),
        ('A-203', 1, 16), ('B-102', 1, 16),
        ('CS-307', 1, 12), ('PHYS-203', 1, 12), ('LAW-203', 1, 12), ('LIT-203', 1, 12)
)
INSERT INTO seats (room_id, code, outlet_type, enabled)
SELECT r.id, r.code || '-' || lpad(n::text, 2, '0'),
       CASE
           WHEN n BETWEEN 1 AND 4 OR n BETWEEN 13 AND 16 THEN 'fixed'
           WHEN n BETWEEN 5 AND 6 OR n BETWEEN 17 AND 18 THEN 'rail'
           ELSE 'none'
       END,
       true
FROM room_seat_ranges ranges
JOIN rooms r ON r.code = ranges.code
CROSS JOIN LATERAL generate_series(ranges.first_seat, ranges.last_seat) AS n
ON CONFLICT (room_id, code) DO NOTHING;
