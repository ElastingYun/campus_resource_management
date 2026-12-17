-- Give disabled rooms created by the old local acceptance script distinct demo names.
WITH acceptance AS (
    SELECT id, row_number() OVER (ORDER BY id) AS rank
    FROM rooms
    WHERE NOT enabled AND code ~ '^acceptance-[a-f0-9]{12}$' AND name = '验收用临时教室'
), available_names AS (
    SELECT name, row_number() OVER (ORDER BY name) AS rank
    FROM (SELECT 'A' || n::text AS name FROM generate_series(900, 999) n) names
    WHERE NOT EXISTS (SELECT 1 FROM rooms WHERE rooms.name = names.name)
)
UPDATE rooms
SET name = available_names.name
FROM acceptance JOIN available_names USING (rank)
WHERE rooms.id = acceptance.id;
