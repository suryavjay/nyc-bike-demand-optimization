-- Station identity comes from the public source ID, including its fractional digits.
CREATE TEMP TABLE endpoints AS
SELECT start_station_id AS id, start_station_name AS label, start_lat AS lat, start_lng AS lng,
       is_valid FROM audited WHERE start_station_id IS NOT NULL
UNION ALL
SELECT end_station_id,end_station_name,end_lat,end_lng,is_valid
FROM audited WHERE end_station_id IS NOT NULL;

CREATE TEMP TABLE raw_stations AS
WITH names AS (
    SELECT id,label,count(*) AS n, count(*) FILTER (WHERE is_valid) AS good
    FROM endpoints WHERE label IS NOT NULL GROUP BY id,label
    QUALIFY row_number() OVER (PARTITION BY id ORDER BY good DESC,n DESC,label)=1
), locations AS (
    SELECT id,round(median(lat) FILTER (WHERE is_valid),7) AS latitude,
              round(median(lng) FILTER (WHERE is_valid),7) AS longitude FROM endpoints GROUP BY id
)
SELECT l.*,coalesce(n.label,'Unlabeled '||l.id) AS label
FROM locations l LEFT JOIN names n USING(id);

-- Some decimal-style IDs lose a terminal zero on arrivals. Match only corroborated pairs.
CREATE TABLE station_aliases AS
SELECT a.id AS source_id,b.id AS station_id,b.label AS station_name,b.latitude,b.longitude
FROM raw_stations a JOIN raw_stations b ON b.id=a.id||'0'
WHERE regexp_full_match(a.id,'[0-9]+[.][0-9]') AND a.label=b.label
  AND a.latitude=b.latitude AND a.longitude=b.longitude;

CREATE TABLE dim_station AS
WITH labeled AS (
    SELECT * FROM raw_stations WHERE id NOT IN (SELECT source_id FROM station_aliases)
)
SELECT row_number() OVER (ORDER BY id)::INTEGER AS station_key,id AS station_id,
    CASE WHEN count(*) OVER (PARTITION BY lower(label))>1 THEN label||' ['||id||']' ELSE label END AS station_name,
    latitude,longitude FROM labeled
UNION ALL SELECT 0,'__MISSING__','Missing station',NULL,NULL;
DROP TABLE endpoints;
DROP TABLE raw_stations;

CREATE TEMP TABLE station_lookup AS
SELECT station_id AS source_id,station_key FROM dim_station WHERE station_key<>0
UNION ALL
SELECT source_id,station_key FROM station_aliases JOIN dim_station USING(station_id);

CREATE TABLE dim_time AS SELECT h::INTEGER AS time_key,h::INTEGER AS hour,
    CASE WHEN h BETWEEN 7 AND 9 THEN 'Morning Peak' WHEN h BETWEEN 10 AND 15 THEN 'Midday'
         WHEN h BETWEEN 16 AND 19 THEN 'Evening Peak' ELSE 'Night' END AS day_part FROM range(24) AS hours(h);
CREATE TABLE dim_rider_type AS SELECT * FROM (VALUES (1,'member'),(2,'casual')) v(rider_type_key,rider_type)
    UNION ALL SELECT 0,'unknown' WHERE EXISTS (SELECT 1 FROM audited WHERE rider_type_key=0);
CREATE TABLE dim_bike_type AS SELECT * FROM (VALUES (1,'classic'),(2,'electric')) v(bike_type_key,bike_type)
    UNION ALL SELECT 0,'unknown' WHERE EXISTS (SELECT 1 FROM audited WHERE bike_type_key=0);

CREATE TABLE trips AS
SELECT ride_id, started_at, ended_at,
    coalesce(strftime(started_at,'%Y%m%d')::INTEGER,archive_month::INTEGER*100+1) AS start_date_key,
    coalesce(hour(started_at),0)::INTEGER AS start_time_key,
    coalesce(a.station_key,0) AS start_station_key,coalesce(b.station_key,0) AS end_station_key,
    rider_type_key,bike_type_key,round(seconds/60,4) AS duration_min,
    CASE WHEN start_lat IS NOT NULL AND end_lat IS NOT NULL AND start_lng IS NOT NULL AND end_lng IS NOT NULL THEN
        round(12742.0176*asin(sqrt(least(1.0, greatest(0.0,
        sin(radians(end_lat-start_lat)/2)^2+cos(radians(start_lat))*cos(radians(end_lat))*
        sin(radians(end_lng-start_lng)/2)^2)))),3) END AS distance_km,
    coalesce(a.station_key=b.station_key,false)::INTEGER AS is_round_trip,
    is_valid,reason_code,source_part,source_row
FROM audited t LEFT JOIN station_lookup a ON t.start_station_id=a.source_id
               LEFT JOIN station_lookup b ON t.end_station_id=b.source_id;
DROP TABLE audited;

-- Arrivals are assigned to the ride's start date so both station roles respond to one date filter.
CREATE TABLE agg_station_daily AS
SELECT station_key,date_key,sum(dep)::INTEGER AS departures,sum(arr)::INTEGER AS arrivals,
       (sum(dep)-sum(arr))::INTEGER AS net_flow
FROM (
    SELECT start_station_key AS station_key,start_date_key AS date_key,count(*) AS dep,0 AS arr
    FROM trips WHERE is_valid GROUP BY 1,2
    UNION ALL
    SELECT end_station_key,start_date_key,0,count(*) FROM trips WHERE is_valid GROUP BY 1,2
) movements GROUP BY 1,2;

CREATE VIEW dashboard_trips AS SELECT start_date_key,start_time_key,start_station_key,end_station_key,
    rider_type_key,bike_type_key,duration_min,distance_km,is_round_trip FROM trips WHERE is_valid;
