# Deploying Right Account

Two supported setups. Both use the synthetic demo data in `data/` (fictional insurers and clients).

| Setup | What runs | Mode | Banner |
|---|---|---|---|
| A. Streamlit Community Cloud (recommended for the pitch) | Streamlit app only, core runs in-process | `RUN_MODE=embedded` (default when `API_URL` is not set) | none |
| B. Railway | API service + app service | app has `API_URL` → `RUN_MODE=api` | only if the API fails (then the app falls back to in-process) |

Python 3.12 or newer is required (3.13 tested). `requirements.txt` holds the pinned runtime dependencies;
`requirements-dev.txt` adds pytest and reportlab for the test suite.

## A. Streamlit Community Cloud (embedded mode)

1. Push the repository to GitHub (public, or private with Streamlit access granted).
2. Go to https://share.streamlit.io → **Create app** → **Deploy a public app from GitHub**.
3. Repository: your repo · Branch: `main` · Main file path: `app/streamlit_app.py`.
4. **Advanced settings** → Python version **3.13** (or 3.12). Leave *Secrets* empty: do **not** set `API_URL`
   (embedded mode, no banner) and do **not** set `ANTHROPIC_API_KEY` (no data leaves the server).
5. Deploy. The theme, 10 MB upload limit and minimal toolbar come from `.streamlit/config.toml`.
6. Check: open `https://<app>.streamlit.app/?demo=1`. The demo runs on load and the headline
   "€1,088.96 to settle in your favour" appears above the fold.

Before the pitch: open the link 5 minutes early (Community Cloud apps sleep when idle and take 30-60 s to wake),
keep `make app` running locally as a backup, and have the recorded video ready.

### Cold-start warm-up (do this before every pitch)

Community Cloud puts idle apps to sleep. The first visitor then sees "Zzz… This app has gone to sleep" and the wake-up
takes 30-60 s (pip cache + first `pdfplumber`/`pandas` import).
1. 10 minutes before: open `https://<app>.streamlit.app/?demo=1` on the pitch laptop; if the sleep page shows, click
   **Yes, get this app back up** and wait for the headline.
2. Reload once (second load < 3 s) and leave the tab open; Cloud keeps an app awake while a session is connected.
3. Check at 1280x720: headline, before/after card and the first table rows are visible without scrolling.
4. Fallbacks, in order: local `make app-embedded` (already running on the laptop), then the recorded video.

### Simulating Community Cloud locally (verified 2026-11-26)

```bash
python3 -m venv /tmp/ccvenv && /tmp/ccvenv/bin/pip install -r requirements.txt   # requirements.txt ONLY
env -i HOME=/tmp PATH=/tmp/ccvenv/bin:/usr/bin:/bin RUN_MODE=embedded \
    /tmp/ccvenv/bin/streamlit run app/streamlit_app.py --server.port 8510
curl -s localhost:8510/_stcore/health          # -> ok
```
Then click **Run the October demo**: headline €1,088.96, no banner, no alerts (checked with Playwright).

## B. Railway (API + app)

1. Install the CLI (`npm i -g @railway/cli`), run `railway login`, then `railway init` in the repo.
2. **API service**: `railway up`. `railway.json` sets the start command
   (`uvicorn api.main:app --host 0.0.0.0 --port $PORT --workers 1`, `CC_ENV=production` hides `/docs`) and the
   healthcheck on `/health`. Optional variables: `CC_MAX_REQUEST_MB` (default 20), `CC_MAX_CONCURRENT_RUNS` (default 4).
   Check: `curl https://<api>.up.railway.app/health` returns `{"status":"ok",...}`.
3. **App service**: in the same project, **New service → GitHub repo** (same repo) and set
   - Start command: `streamlit run app/streamlit_app.py --server.port $PORT --server.address 0.0.0.0`
   - Variables: `API_URL=https://<api>.up.railway.app` (this selects `RUN_MODE=api`).
4. Check: open the app URL, click **Use demo data**. If the API is down the app still answers (in-process) and
   shows a small banner saying so.

`Procfile` holds the same API start command for Heroku-style hosts (Render, Fly with a buildpack, etc.).

## Environment variables

| Variable | Where | Default | Meaning |
|---|---|---|---|
| `RUN_MODE` | app | `embedded` if no `API_URL`, else `api` | `embedded` = core in-process, no banner; `api` = call the API, fall back with a banner |
| `API_URL` | app | — | Base URL of the API |
| `CC_MANUAL_MIN_PER_LINE` | app | `1.5` | Minutes per statement line by hand (estimate, to be validated with brokers) |
| `CC_REVIEW_MIN_PER_ISSUE` | app | `0.75` | Minutes to review one flagged issue (estimate) |
| `CC_ENV` | API | — | `production` hides `/docs` and `/openapi.json` |
| `CC_MAX_REQUEST_MB` | API | `20` | Whole-request body cap (413 above it); per-file cap is 10 MB |
| `CC_MAX_CONCURRENT_RUNS` | API | `4` | Reconciliations running at once; each runs in a killable child process (60 s timeout), started via forkserver (Linux) or spawn (macOS/Windows), never fork() |
| `CC_MP_START` | API | auto | Force `spawn` or `forkserver` (testing the macOS path on Linux) |
| `ANTHROPIC_API_KEY` | both | — | Enables the optional LLM extractor, which also needs a per-request opt-in. Leave unset for the demo |

## Data and logs

Uploaded files are written to a private temp directory for the run and deleted afterwards. `logs/app.log`
rotates at 2 MB × 3 files and records only file names, counts, timings and error types (no client data).
