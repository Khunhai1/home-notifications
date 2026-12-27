-- When a listing disappeared from its site. Only for sites whose full list we see on every check (Flatfox).
ALTER TABLE listings
    ADD COLUMN missing_since timestamptz,   -- first check that didn't find it, NULL while it is online
    ADD COLUMN offline_since timestamptz;   -- set when a later check didn't find it either
