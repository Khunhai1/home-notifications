-- What the sites state about a flat, and the tags worked out from that and the ad's text (homenotif/tags.py).
ALTER TABLE listings
    ADD COLUMN floor integer,                           -- as stated by the site, 0 = ground floor
    ADD COLUMN features text[] NOT NULL DEFAULT '{}',   -- as stated by the site
    ADD COLUMN homegate_id text NOT NULL DEFAULT '',    -- the same flat on Homegate, when the site says so
    ADD COLUMN tags jsonb NOT NULL DEFAULT '{}';        -- {"balcony": {"value": true, "why": "..."}, "floor": {"value": 2, ...}}
CREATE INDEX listings_homegate_id ON listings (homegate_id) WHERE homegate_id <> '';
