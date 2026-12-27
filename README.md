# home-notifications

Watches Swiss apartment listings and tells you about new ones that fit your criteria.

- **GitHub Actions** checks the listing sites at 07:00, 12:00, 16:00 and 20:00 Swiss time and sends a daily digest.
- **A Cloudflare Worker** (`timer/`) starts those checks, because GitHub's own schedule runs hours late.
- **Neon Postgres** stores the listings, your search criteria and your zones.
- **A SvelteKit dashboard on Cloudflare Pages** shows the matches on a list and a map. It also has a
  settings page for the criteria and zones. Cloudflare Access protects it, so only your email can log in.

Setting it up from scratch is described in [docs/DEPLOY.md](docs/DEPLOY.md).

## Sources

| Source | How | Notes |
|---|---|---|
| Flatfox | Public JSON API | Searches the area around your zones. |
| Anibis | Search pages (embedded JSON) | Uses the search URLs saved on the settings page. |
| ImmoScout24, Homegate, Comparis, Newhome, Anibis alerts | Their own alert emails, read over IMAP | These sites block scrapers. Create saved searches there and send the alerts to a dedicated mailbox. |

## How matching works

- **Location:** zones are lists of postcodes (NPA), in order of preference. A listing is tagged with
  its zone, and listings outside every zone don't match. One NPA often covers several villages;
  `python -m homenotif zones` shows which. The NPA list comes from swisstopo's official locality
  directory (`homenotif/data/npa.csv`).
- **Criteria:** a listing must also satisfy rent, rooms and area, and contain none of the
  excluded keywords. Values a source doesn't provide count as a pass, including a missing postcode.
- **Duplicates:** listings with the same postcode, room count and rent (to CHF 10) count as the same flat,
  unless their addresses differ. Without a full address the size decides; if that is missing too, only listings
  from two different sites are merged. After changing these rules, run `python -m homenotif remerge`.
  A flat is announced once. The dashboard shows the Flatfox ad if there is one, because it has the most details,
  and the others as "also on".
  Listings that share a Homegate id (Flatfox often gives it) are always the same flat.
- **Tags:** floor, balcony, garden, parking, garage, lift and pets come from the site's own feature list and from
  the text of the ad (French, German, Italian, English). A tag is yes, no or not mentioned; unclear sentences count
  as not mentioned, and hovering a tag shows where it comes from. The rules are in `homenotif/tags.py`, the sentences
  they must get right in `tests/test_tags.py`. Every check re-tags the stored listings. Tags only filter the
  dashboard, not the emails.
- **Offline flats:** every check compares the stored Flatfox listings with everything online in the area. A listing
  that two checks don't find is hidden from the dashboard, unless you marked it as favorite or applied; "show offline
  flats" brings the others back. The other sites can't be checked, so their ads are only labelled after 30 days.
- **No floods of old listings:**
  - The first check of a site, and the first check after the zones change, only fills the database.
    Notifications start with listings that appear after that.
  - Changing the criteria re-checks every stored listing; old listings that start to match are not emailed.

## Running the job locally

```bash
pip install -r requirements.txt
cp .env.example .env    # then fill in DATABASE_URL
python -m homenotif migrate
python -m homenotif fetch     # check all sources once, notify about new matches
python -m homenotif digest    # email everything matched in the last 24 hours
python -m homenotif test-email  # check the mail settings
python -m homenotif zones     # list your zones with the villages each NPA covers
```

Email is only sent when the SMTP user and password are set and a notification address is saved on
the settings page. Otherwise the job only logs how many new matches there are, and you see
them on the dashboard. Logs never show the search or the listings, because they are public on a public repo.

To move an old local setup (`config.toml` + `data/listings.db`) into the database:

```bash
python -m homenotif import-local --config config.toml --sqlite data/listings.db
```

## Tests

```bash
python -m pytest            # DB tests need TEST_DATABASE_URL (e.g. a Neon dev branch)
cd web && npm test
```
