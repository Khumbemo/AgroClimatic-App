# AgroClimatic

Nursery research app for forest-seedling production: greenhouse climate, seed lots, sowing
batches, germination, growth, treatments, mortality, provenance, instrument calibration, and
randomised trials with analysis of variance. Written entirely in Python with
[Streamlit](https://streamlit.io).

## Run it

Python 3.11 or newer.

```bash
pip install -r requirements.txt
streamlit run app.py
```

The app opens at http://localhost:8501 and asks you to create the administrator account the
first time (see *Sign-in and accounts*). It adapts to phones, tablets and laptops: six destinations sit in a left rail on laptops and tablets and in a bar at the bottom on phones, and rows of figures and form fields wrap instead of shrinking. On first start it creates `data/agroclimatic.db`
(SQLite) with three reference species and a set of example records (batches, climate
readings, germination counts, growth measurements and an RCBD substrate trial) so every tool
can be explored. Examples are labelled in the app and can be removed in **Settings**;
ones you have edited, or that your own records belong to, are kept. Set
`AGROCLIMATIC_EXAMPLES=0` to start empty.

### On Windows: start and update with a double-click

- **start.bat** starts the app (Python in `C:\ac`, or the path in `AGROCLIMATIC_PYTHON`).
- **update.bat** updates the app from the GitHub ZIP. It uses an AgroClimatic ZIP downloaded in the
  last 24 hours, or opens the download in the browser and waits for it. This works on networks where
  Git and PowerShell cannot reach GitHub but the browser can. It then:
  - backs up `data` to `%USERPROFILE%\AgroClimatic-backups`
  - copies the new code over the folder (nothing is deleted; `data` and `.streamlit/secrets.toml`
    are left alone)
  - installs any new libraries and starts the app.

Where Git can reach GitHub, `git pull` in a clone does the same.

## Layout

| Menu | Tools |
|---|---|
| Overview | Key counts, items needing attention, the latest records by date, greenhouse climate, outdoor weather |
| Nursery | Nursery batches, seed lots, species database, provenance & lineage, stock & forecasts, spatial mapping |
| Measurements | Germination tracker, growth & morphometrics (sample means and individual plants), survival & mortality, treatment logs, irrigation log, substrate & nutrients |
| Environment | Greenhouse climate (with data-logger import), outdoor weather, instrument calibration |
| Research | Method guide, experimental design (ANOVA, binomial and repeated-measures models), field surveys, calculators |
| Tools | Word/PDF reports and labels, Excel/CSV import, research assistant, settings (appearance, backup, users, sign out) |

Settings → Appearance offers six colour themes (Glasshouse, Slate, Forest, Herbarium, Hydrology, High
contrast), each with a light and a dark version (Match device, Light or Dark). All meet
WCAG AAA contrast for text. A psychrometric chart fills the cover
at the top of each page, and the Overview marks the latest greenhouse reading on it. It plots relative-humidity curves from the Tetens equation and the
0.8–1.2 kPa VPD band. The choice is remembered in the browser.

## Deploy

**Streamlit Community Cloud** (free): sign in at https://share.streamlit.io with GitHub,
choose **Create app**, pick this repository and branch, and set the main file to `app.py`.
Add secrets (below) under the app's **Settings → Secrets**.

Its disk is temporary: a SQLite database there is reset whenever the app restarts or
redeploys. For permanent storage, connect a free PostgreSQL database (next section).

### Docker

```bash
docker build -t agroclimatic .
docker run -p 8501:8501 -v agro-data:/app/data \
  -e ADMIN_EMAIL=you@example.org -e ADMIN_PASSWORD='a long password' agroclimatic
```

Open http://localhost:8501. To use it from a phone on the same Wi-Fi, open
`http://<the computer's local IP>:8501` (for example `http://192.168.1.20:8501`; allow port 8501
through the computer's firewall if asked). Records stay in the `agro-data` volume between runs.
Pass secrets with `-e` or `--env-file`; they are never baked into the image.

The same image runs on container hosts that build from GitHub, such as Render (create a
**Web Service** from this repository; it detects the Dockerfile and sets `PORT`). Free tiers
usually have temporary disks, so use `DATABASE_URL` for permanent records.

### Permanent storage (free PostgreSQL)

1. Create a free database. **Neon** (https://neon.com): sign up, create a project, then copy
   the connection string from **Connect** (it looks like
   `postgresql://USER:PASSWORD@ep-….neon.tech/neondb?sslmode=require`). Or **Supabase**
   (https://supabase.com): create a project, press **Connect**, and copy the **Session pooler**
   string (`postgresql://postgres.REF:PASSWORD@aws-0-REGION.pooler.supabase.com:5432/postgres`;
   the direct connection is IPv6-only and may not work from Streamlit Cloud). Free Supabase
   projects pause after a week without use and must be resumed in its dashboard; Neon's free
   databases sleep when idle and wake on the next request.
2. In the Streamlit app's **Settings → Secrets**, add `DATABASE_URL = "…"` with that string.
   The app creates its tables on first start.
3. To bring existing records across, download a backup in **Settings** *before* adding the
   secret, then restore it afterwards. From a computer, `scripts/copy_to_postgres.py` copies a
   local SQLite file directly.

Keep the connection string secret: it contains the database password.

### Sign-in and accounts

Sign-in is on by default. On first start, with no accounts yet, the app shows **Set up
AgroClimatic**: enter your email, a password (at least 8 characters) and the one-time **setup
code**. The code is printed in the window where the app was started (with Docker:
`docker logs <container>`; on Streamlit Cloud: the app's log), never on the page, so only the
person running the app can create the administrator.

The sign-in screen then has two tabs: users sign in with their username on **Sign in**;
administrators sign in separately on **Administrator** with their email (or username), and the
user tab does not accept administrator accounts. Administrator sign-ins last 7 days, other users'
30. The administrator owns the existing records; in **Settings → Users** they add users, who
either share the administrator's records (a team) or get their own. Passwords are stored only as
scrypt hashes; users change their own password in **Settings** and the administrator can reset
others'.

To configure the administrator without the set-up page (useful on hosts), set `ADMIN_PASSWORD`
with `ADMIN_EMAIL` and/or `ADMIN_USERNAME`. `APP_PASSWORD` alone replaces accounts with one
shared password, and `AGROCLIMATIC_NO_LOGIN=1` turns sign-in off for a computer only you use.

## Configuration

Environment variables, or `.streamlit/secrets.toml` (template: `.streamlit/secrets.toml.example`).

| Name | Purpose |
|---|---|
| `AGROCLIMATIC_DB` | Database file (default `data/agroclimatic.db`) |
| `AGROCLIMATIC_EXAMPLES` | `0` to skip example records on first start |
| `DATABASE_URL` | PostgreSQL connection string for permanent storage (Neon, Supabase or any PostgreSQL ≥ 12); without it, SQLite |
| `ADMIN_USERNAME`, `ADMIN_PASSWORD` | Turn on individual accounts; creates this administrator on first start (later password changes are made in the app). `ADMIN_USERNAME` defaults to `admin` when `ADMIN_EMAIL` is set |
| `ADMIN_EMAIL` | Optional. The administrator's email address, used on the separate Administrator sign-in tab. Kept in step with the account on every start |
| `AUTH_SECRET` | Optional key for signing sign-in cookies (default: `ADMIN_PASSWORD`, else a random key generated once and kept in the database) |
| `AGROCLIMATIC_NO_LOGIN` | `1` turns sign-in off (single-user computer) |
| `APP_PASSWORD` | Optional shared password for the whole app. A browser stays signed in for 30 days (signed cookie; changing the password signs everyone out); Settings has a Sign out button |
| `GEMINI_API_KEY` | Optional. Enables open questions, AI trial-design suggestions and germination interpretation. Calls are made from the server, so the key is not sent to browsers |
| `GEMINI_MODEL` | Default `gemini-flash-latest` |

Without a Gemini key, the research assistant answers from your records and a small built-in reference.

## Structure

```
app.py                     navigation, page config, optional password
app_pages/                 one file per screen
agroclimatic/
  science/calculations.py  germination, seedling quality, climate, fertigation formulas
  science/trial_design.py  seeded CRD / RCBD / Latin square / split-plot / factorial randomisation
  science/anova.py         ANOVA, Tukey HSD, compact letters, assumption tests
  science/glm_binomial.py  logistic (binomial) model for counts out of a total
  science/repeated.py      repeated-measures ANOVA and linear mixed model
  science/plants.py        individual-plant summaries and per-plant growth rates
  science/logger.py        daily climate from data-logger readings
  science/sampling.py      seeded field-survey layouts (quadrats, transects, PCQ points)
  science/vegetation.py    phytosociology, PCQ, cover, diversity, rarefaction, sample size
  science/method_guide.py  research-design recommendations with references
  data/schema.py           pydantic models: units and valid ranges for every record type
  data/store.py            SQLite storage; every write is validated first
  data/backup.py           JSON backup and restore
  data/seed.py             reference species and example records
  services/                Gemini client; record summaries for the research assistant
  ui/                      shared Streamlit helpers, chart styling, themes and logo (ui/theme.py)
                           and the navigation frame (ui/shell.py)
tests/                     pytest suite
scripts/                   generators for the SciPy / statsmodels reference values
```

Data model:

```
Species ─< SeedLot ─< Batch ─< germination counts, growth measurements (sample means and
                              individual tagged plants), fertigation,
                              pest observations, pre-sowing treatments, mortality,
                              irrigation, leachate tests
Greenhouse ─< bench placements ─> Batch
Experiment ─< trial variables (one value per plot)
```

## Science

- **Germination** (definitions as in Ranal & Santana 2006): final germination %, mean
  germination time Σ(tᵢnᵢ)/Σnᵢ, speed index Σ(nᵢ/tᵢ) (Maguire 1962), germination energy as
  % germinated by day 7 after sowing; T50 interpolated between counts (Coolbear, Francis &
  Grierson 1984) and a three-parameter log-logistic curve fitted by nonlinear least squares
  (fitted maximum, T50 and uniformity t90 − t10).
- **Seedling quality**: sturdiness quotient H/D, shoot : root dry-mass ratio, Dickson quality
  index (Dickson, Leaf & Hosner 1960), relative growth rate (ln W₂ − ln W₁)/Δt (Hunt 1982).
- **Confidence intervals**: germination and survival percentages carry 95 % Wilson score
  intervals (Wilson 1927), which keep their coverage for small samples and values near 0 or
  100 % (Newcombe 1998; checked against Newcombe's Table I). Climate summaries give n, mean,
  SD, minimum and maximum; means elsewhere use Student's t intervals.
- **Climate**: VPD from the Tetens equation, dew point (Magnus form, same constants), daily
  light integral, growing degree days (simple average method).
- **Fertigation**: product mass for a target ppm, leaching fraction, ΔEC of leachate.
- **Trial layouts**: reproducible from a stored seed (mulberry32 generator, Fisher–Yates
  shuffle). Layouts saved by the earlier JavaScript version reproduce exactly.
- **Trial analysis**: fixed-effects ANOVA for CRD (unequal replication allowed), RCBD, Latin
  square and split-plot (main plots tested against error (a), sub-plots and A × B against
  error (b)); Tukey HSD / Tukey–Kramer from SciPy's studentized range distribution with
  compact letter display (Piepho 2004); CV; effect sizes as partial η² and partial ω²
  (Olejnik & Algina 2003; classical η² and ω² for a CRD; η²p only for split-plot); Shapiro–Wilk and Brown–Forsythe tests on
  residuals, with residual and normal Q–Q plots. Two-factor factorial in RCBD with Tukey tests
  on A, B and A × B combinations. Transformations log₁₀(x), log₁₀(x + 1), √(x + 0.5) and
  arcsine √p (Gomez & Gomez 1984, ch. 7) with back-transformed means. Kruskal–Wallis with
  Dunn's test (tie-corrected, Holm-adjusted) for CRD, Friedman's test for RCBD. ANCOVA (CRD,
  RCBD) with adjusted means, Tukey–Kramer tests and a test of equal slopes; linear regression
  with Spearman's ρ. A replicate planner using the noncentral F distribution. Checked against
  statsmodels and scikit-posthocs (`scripts/stats2_reference.py`).
- **Counts out of a total** (germination, survival, rooting): logistic regression (binomial
  GLM) per plot, rather than ANOVA on percentages (Warton & Hui 2011). Type II
  likelihood-ratio tests; when the data are overdispersed (Pearson φ > 1) quasi-binomial F tests
  and standard errors scaled by √φ (McCullagh & Nelder 1989). Estimated percentages with 95 %
  intervals computed on the logit scale, pairwise odds ratios with Holm adjustment and compact
  letters. CRD, RCBD, Latin square and two-factor factorial. Checked against statsmodels.
- **Measurements repeated over time** on the same plots: split-plot-in-time repeated-measures
  ANOVA with Greenhouse–Geisser and Huynh–Feldt (Lecoutre-corrected) sphericity corrections,
  and a linear mixed model with a random plot intercept fitted by REML, which keeps plots with
  missing dates. Checked against textbook sums of squares and statsmodels MixedLM.
- **Individual plants**: tagged seedlings measured on each date; per-date n, mean, SD, 95 %
  t interval and CV for height and root-collar diameter, H/D and Dickson index computed per plant
  then averaged, and the relative height growth rate as the mean of per-plant
  (ln H₂ − ln H₁)/Δt with a 95 % interval (Hoffmann & Poorter 2002).
- **Data-logger import** (Greenhouse climate page): CSV or Excel exports of temperature/humidity
  loggers, optionally with PAR (or lux, converted for sunlight) and CO₂. Metadata lines are
  skipped, day/month order is detected, and readings become one record per day:
  time-weighted means, minimum and maximum, VPD averaged over the readings (avoiding the
  underestimate of VPD at the mean temperature), the daily light integral summed from PAR, and
  the share of the day logged; days with gaps are left out rather than filled in.

- **Choosing a design** (Method guide page): from the research objective and the site (gradients,
  life form, spatial pattern) to a recommended experimental or sampling design, with how to carry
  it out, assumptions to check, alternatives and references.
- **Field surveys**: reproducible layouts for simple random, systematic (random start),
  stratified random and belt-transect quadrats, nested quadrats, point-centred quarter points and
  line/point-intercept transects, with a to-scale map and CSV field sheet.
- **Survey analysis**: density, frequency, abundance, Whitford's A/F ratio, variance-to-mean
  index of dispersion (χ² test), relative density/frequency/dominance and Importance Value Index
  (Curtis & McIntosh 1950, 1951); stratified mean (Cochran 1977); point-centred quarter density
  by Pollard's (1971) unbiased estimator with an exact χ² confidence interval (Cottam & Curtis
  1956; Mitchell 2007); line-intercept (Canfield 1941) and point-intercept (Levy & Madden 1933)
  cover; Shannon, Simpson, Pielou and Margalef indices; exact sample-based rarefaction and Chao2;
  species–area curves; the number of sampling units needed for ±10 % or ±20 % precision.
  The PCQ estimator and its interval are checked by simulating random forests of known density.

- **Outdoor weather**: daily weather for the nursery site from Open-Meteo (free, no key; CC BY 4.0):
  the last 92 days, a 7-day forecast and ERA5 history on request. Outdoor VPD by FAO-56
  (e° averaged at Tmax and Tmin; Allen et al. 1998), approximate DLI from solar radiation
  (PAR ≈ 45 % × 4.57 µmol J⁻¹; McCree 1972), growing degree days, rain − ET₀ balance, and
  alerts for frost, heat (≥ 35 °C), heavy rain (≥ 64.5 mm, IMD) and strong wind. The app
  server needs internet access to api.open-meteo.com.
- **Stock & forecasts**: live seedlings per batch (germinated − deaths) projected with the
  last 30 days' death rate, ready dates from the latest relative growth rate, months of
  seed stock left at the past year's use, and seed needed for a target number of seedlings.
  Home shows the forecast, 7-day climate trends and alerts from all of these.
- **Data tools**: import Excel/CSV field sheets (templates per record type; rows matched to
  batches, species and seed lots by name; every row validated before saving; re-imports skip
  identical records), edit any record from its table, Word and PDF reports (batch, experiment,
  survey, whole nursery) with an auto-written Methods section and full reference list, and A4
  sheets of plot and batch labels with QR codes. The whole-nursery report gives germination and
  survival with 95 % intervals for every batch, 30-day greenhouse climate statistics (n, mean,
  SD, range), time spent in each VPD class, growing degree-days and the outdoor water balance.

Results are tested against hand-worked values, published tables, and SciPy / statsmodels 0.15
reference output (`tests/*-reference.json`, generated by `scripts/`). The full test report is in
[`docs/test-report.md`](docs/test-report.md).

## Backup and moving from the earlier version

**Settings → Download backup** saves every record as JSON; **Restore** validates each record
and adds or updates it by id. Backups made by the earlier React/Android version of
AgroClimatic use the same format and import unchanged (covered by a test).

## Development

```bash
pip install -r requirements-dev.txt
ruff check . && ruff format --check .
pytest -q
```

The tests include headless runs of every page (`streamlit.testing`), form submissions and
the example trial's analysis. CI (`.github/workflows/ci.yml`) runs lint and tests on Python
3.11 and 3.13 for every pull request.
