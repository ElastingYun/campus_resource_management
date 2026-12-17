-- Apply the classroom naming convention to the original demo fixtures.
-- Match the original display name so edits made in the admin portal are preserved.
UPDATE rooms AS room
SET name = naming.new_name,
    location = CASE
        WHEN room.location = naming.old_location THEN naming.new_location
        ELSE room.location
    END
FROM (VALUES
    ('LIB-101', '图书馆一楼自习室', 'A101', '图书馆 1F', 'A教学楼 1F'),
    ('A-201', '第一教学楼 A201', 'A201', '第一教学楼 2F', 'A教学楼 2F'),
    ('A-203', '第一教学楼 A203', 'A203', '第一教学楼 2F', 'A教学楼 2F'),
    ('B-102', '第二教学楼 B102', 'B102', '第二教学楼 1F', 'B教学楼 1F'),
    ('CS-305', '计算机学院 305 自习室', 'CS305', NULL, NULL),
    ('CS-307', '计算机学院 307 自习室', 'CS307', NULL, NULL),
    ('PHYS-201', '物理学院 201 自习室', 'PHYS201', NULL, NULL),
    ('PHYS-203', '物理学院 203 自习室', 'PHYS203', NULL, NULL),
    ('LAW-201', '法学院 201 自习室', 'LAW201', NULL, NULL),
    ('LAW-203', '法学院 203 自习室', 'LAW203', NULL, NULL),
    ('LIT-201', '文学院 201 自习室', 'LIT201', NULL, NULL),
    ('LIT-203', '文学院 203 自习室', 'LIT203', NULL, NULL),
    ('MATH-201', '数学学院 201 自习室', 'MATH201', NULL, NULL),
    ('CHEM-201', '化学学院 201 自习室', 'CHEM201', NULL, NULL)
) AS naming(code, old_name, new_name, old_location, new_location)
WHERE room.code = naming.code AND room.name = naming.old_name
  AND NOT EXISTS (SELECT 1 FROM rooms other WHERE other.name = naming.new_name);
