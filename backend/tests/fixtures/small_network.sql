-- Same ten nodes and thirteen edges as small_network.py; coordinates are lon, lat.
TRUNCATE places, edges, nodes RESTART IDENTITY CASCADE;
INSERT INTO nodes (id, geom, kerb) VALUES
 (1, ST_SetSRID(ST_MakePoint(-89.4000,43.0700),4326), NULL),
 (2, ST_SetSRID(ST_MakePoint(-89.3990,43.0700),4326), 'raised'),
 (3, ST_SetSRID(ST_MakePoint(-89.3980,43.0700),4326), NULL),
 (4, ST_SetSRID(ST_MakePoint(-89.4000,43.0710),4326), 'lowered'),
 (5, ST_SetSRID(ST_MakePoint(-89.3990,43.0710),4326), 'lowered'),
 (6, ST_SetSRID(ST_MakePoint(-89.3980,43.0710),4326), NULL),
 (7, ST_SetSRID(ST_MakePoint(-89.4000,43.0720),4326), NULL),
 (8, ST_SetSRID(ST_MakePoint(-89.3990,43.0720),4326), NULL),
 (9, ST_SetSRID(ST_MakePoint(-89.4000,43.0730),4326), NULL),
 (10, ST_SetSRID(ST_MakePoint(-89.3990,43.0730),4326), NULL);
INSERT INTO edges (id, source, target, geom, length_m, highway, footway, surface, crossing) VALUES
 (1,1,2,ST_GeomFromText('LINESTRING(-89.4000 43.0700,-89.3990 43.0700)',4326),81.5,'footway',NULL,NULL,NULL),
 (2,2,3,ST_GeomFromText('LINESTRING(-89.3990 43.0700,-89.3980 43.0700)',4326),81.5,'footway',NULL,NULL,NULL),
 (3,1,4,ST_GeomFromText('LINESTRING(-89.4000 43.0700,-89.4000 43.0710)',4326),111.2,'footway',NULL,NULL,NULL),
 (4,4,5,ST_GeomFromText('LINESTRING(-89.4000 43.0710,-89.3990 43.0710)',4326),81.5,'footway','crossing',NULL,'marked'),
 (5,5,6,ST_GeomFromText('LINESTRING(-89.3990 43.0710,-89.3980 43.0710)',4326),81.5,'footway',NULL,NULL,NULL),
 (6,3,6,ST_GeomFromText('LINESTRING(-89.3980 43.0700,-89.3980 43.0710)',4326),111.2,'footway',NULL,NULL,NULL),
 (7,1,6,ST_GeomFromText('LINESTRING(-89.4000 43.0700,-89.3980 43.0710)',4326),222.4,'steps',NULL,NULL,NULL),
 (8,2,5,ST_GeomFromText('LINESTRING(-89.3990 43.0700,-89.3990 43.0710)',4326),111.2,'footway','crossing',NULL,'marked'),
 (9,4,7,ST_GeomFromText('LINESTRING(-89.4000 43.0710,-89.4000 43.0720)',4326),111.2,'path',NULL,'gravel',NULL),
 (10,5,8,ST_GeomFromText('LINESTRING(-89.3990 43.0710,-89.3990 43.0720)',4326),111.2,'footway',NULL,NULL,NULL),
 (11,7,8,ST_GeomFromText('LINESTRING(-89.4000 43.0720,-89.3990 43.0720)',4326),81.5,'footway',NULL,NULL,NULL),
 (12,8,10,ST_GeomFromText('LINESTRING(-89.3990 43.0720,-89.3990 43.0730)',4326),111.2,'steps',NULL,NULL,NULL),
 (13,9,10,ST_GeomFromText('LINESTRING(-89.4000 43.0730,-89.3990 43.0730)',4326),81.5,'footway',NULL,NULL,NULL);
INSERT INTO places (id, osm_id, name, aliases, geom) VALUES
 (1,1001,'Helen C. White Hall',ARRAY['College Library'],ST_SetSRID(ST_MakePoint(-89.4000,43.0700),4326)),
 (2,1002,'Memorial Union',ARRAY['union'],ST_SetSRID(ST_MakePoint(-89.3980,43.0710),4326)),
 (3,1003,'Union South',ARRAY['union'],ST_SetSRID(ST_MakePoint(-89.4000,43.0720),4326)),
 (4,1004,'Bascom Hall',ARRAY['Bascom'],ST_SetSRID(ST_MakePoint(-89.3990,43.0730),4326));
UPDATE edges SET length_m = ST_Length(geom::geography);
SELECT setval(pg_get_serial_sequence('edges','id'), (SELECT max(id) FROM edges));
SELECT setval(pg_get_serial_sequence('places','id'), (SELECT max(id) FROM places));
