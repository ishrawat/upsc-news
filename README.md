# UPSC Daily

A free, clutter-free daily current affairs reader for UPSC/IAS preparation. It rebuilds itself on GitHub Actions and is served as static pages from GitHub Pages.

- **Smart Exam View (default):** an LLM picks exam-relevant developments, merges reports on the same event from different sources, and writes a summary, a UPSC takeaway and key facts for each story. Depth grows with importance (major, standard, brief).
- **Full Wire:** every raw item fetched that day from every enabled source, newest first, with source, search and sort controls. Nothing is hidden.
- **Deprioritized tray:** low-signal headlines sit in a collapsible tray at the bottom of Smart Exam View. Use **Promote to Smart** on any tray or Full Wire item to move it into Smart Exam View on this device.
- **Sync health chip:** the header shows the last sync time in IST, how many sources were OK, and whether AI curation is on. Click it for per-source details: status, items fetched, new items, last OK time, errors, and PIB freshness for today.
- **Sync now button:** sits next to the sync chip on every page. Press it to start a fresh sync at once. The button waits, then the page reloads by itself when the new edition is live. A page left open also shows a small "New edition is ready · Refresh" link when a newer edition arrives.
- **Reading and revision controls:** mark items read, bookmark stories or items into a **Revision Queue**, and export the queue as JSON or Markdown. The controls are saved in your browser.
- **Date navigation:** the reader has a day list (Today and past days). Past days open from `archive/`.

The PIB corner, InsightsIAS Prelims pages, InsightsIAS daily quiz and month calendars still work as before.

## Sources

All sources are configured in one file: `sources.json`. Set `"enabled": false` to turn a source off.

| Source | Type | How it is read |
| --- | --- | --- |
| PIB | `pib` | PIB "All Press Releases" page, then each release page for its IST publish time |
| The Hindu | `rss` | National, international, economy and sci-tech RSS feeds |
| Indian Express | `rss` | Explained, India, world, economy, science and UPSC current affairs feeds |
| Business Standard, Mint | `rss` | Economy RSS feeds |
| Down To Earth, Mongabay India | `rss` | Environment RSS feeds |
| RBI | `rss` | Official press release RSS |
| MEA | `mea` | Official listing endpoint behind mea.gov.in/press-releases.htm (no working RSS) |
| ISRO | `isro` | Official press release table on isro.gov.in/Press.html (no RSS) |
| PRS Legislative Research | `prs` | "Articles by PRS Team" page (no RSS) |
| InsightsIAS, ForumIAS, Civilsdaily | `rss` | Prep-site RSS feeds |

PIB, InsightsIAS Prelims notes and the InsightsIAS quiz keep their own pages and data files (`pib.html`, `pib/`, `insights.html`, `insights/`, `quiz.html`, `quiz/`).

## How the daily run works

1. Each enabled source is fetched independently, with retries and a timeout. A slow or broken source never stops the others. Its result is still recorded in `sync/status.json` with the error.
2. Every fetched item is stored in `wire/data/YYYY-MM-DD.json`, in the day it was first fetched. Items are never deleted. The same item is not stored twice on later runs.
3. PIB releases are also saved in the existing `pib/data/YYYY-MM-DD.json` format, grouped by their IST publish date. Publish times are filled from each release page. If PIB has no releases for today yet, the PIB section keeps showing the latest stored day and the sync chip warns you.
4. The day's wired items are sent to an OpenAI-compatible LLM. It returns stories (with ids of all reports merged into each story), topic, tags, importance, summary, takeaway, facts, and a list of deprioritized ids. The build checks the reply: unknown ids are dropped, and any item the LLM did not mention goes to the tray. So every item is always visible in Full Wire and in the tray.
5. The result is saved in `wire/curated/YYYY-MM-DD.json`. If the LLM is off, has no key, or fails, a fallback file is saved: Smart Exam View shows a note, and every item is available in Full Wire and the tray. Existing AI stories are never overwritten by a failed run. New items that arrive later are added to the tray, and the day is curated again when the LLM is available (up to 2 LLM calls per run).
6. Sync metadata is saved in `sync/status.json`. Pages are then written: today at `index.html`, past days at `archive/YYYY-MM-DD.html` (one page per day, written once and rewritten only if its curation changes), plus PIB, InsightsIAS, quiz and archive index pages.

The LLM sees the newest 320 items of the day (edit `llm.max_items_per_call`). Older items in the day automatically sit in the tray and Full Wire.

### Turning on the LLM (free)

Smart Exam View needs a free LLM API key. The default config uses Google Gemini's OpenAI-compatible endpoint (free tier, no card needed for the free tier):

1. Get a free API key at https://aistudio.google.com (Google AI Studio).
2. Use it in one of these ways:
   - **GitHub Actions:** in your repo go to Settings → Secrets and variables → Actions → New repository secret. Name it `LLM_API_KEY`. Paste the key.
   - **Local run (macOS/Linux):** `export LLM_API_KEY="your-key"` before `python build.py`.
   - **Local run (Windows PowerShell):** `$env:LLM_API_KEY="your-key"` before `python build.py`.
3. On the next run, the sync chip shows "AI on" and Smart Exam View fills with stories.

To use another provider (any OpenAI-compatible chat completions API), edit the `llm` block in `sources.json`: change `base_url`, `model`, and if needed `api_key_env`. Example for Groq: `"base_url": "https://api.groq.com/openai/v1"`. Keep `llm.enabled` as `true`. To turn AI off completely, set `"enabled": false`; Full Wire and the tray still work.

Free tiers have request limits. With the default 2 calls per run and up to 8 runs a day, the build uses at most 16 calls a day. A run only calls the AI when new items arrived for a day that is not curated yet, so most runs use no calls. Change `max_calls_per_run` or the workflow `cron` if you need fewer calls.

## One-time GitHub setup

1. Create a new GitHub repository (public or private both work on the free plan).
2. From this folder, push the files:

   ```bash
   git init
   git add .
   git commit -m "Initial UPSC Daily"
   git branch -M main
   git remote add origin https://github.com/<your-username>/<repo>.git
   git push -u origin main
   ```

3. In the repo: **Settings → Pages** → Source: *Deploy from a branch* → Branch: `main`, folder `/ (root)` → Save.
4. In the repo: **Settings → General → Features** → tick **Issues**. The "Sync now" button uses a private issue to start a sync when no extra setup is done.
5. In the repo: **Settings → Actions → General** → Workflow permissions: *Read and write permissions* → Save.
6. Optional but recommended: add the `LLM_API_KEY` secret as described above.
7. In the repo: **Actions** tab → "Daily UPSC edition" → *Run workflow*. Wait a few minutes (first run fetches all feeds, PIB times, InsightsIAS notes and quiz).

Your site is then at `https://<your-username>.github.io/<repo>/`.

The workflow runs 8 times a day (8:47 AM to 10:47 PM IST, every 2 hours) and commits `index.html`, `archive`, `pib`, `pib.html`, `insights`, `insights.html`, `quiz`, `quiz.html`, `wire` and `sync`. GitHub's free scheduler can run late or skip a slot when its servers are busy. Use the **Sync now** button when you want fresh news at once.

## Sync now button

The header of every page has a **Sync now** button. It works on the free plan with no server of your own.

How it works:

- **Default (nothing to set up):** the button opens a GitHub page with a ready-made issue, titled `sync: update`. Sign in to GitHub as the repo owner and click **Submit new issue**. The workflow starts, closes the issue by itself, rebuilds the site, and the open page reloads when the new edition is live. Only the repo owner (`ishrawat`) and only titles that start with `sync:` can start a run this way. Issues must be enabled in the repo (see one-time setup).
- **One-click (optional, needs a free Cloudflare account):** deploy the small worker in `sync-button/worker.js`. The button then calls the worker, and the worker starts the workflow with a GitHub token that never appears in the page. One click, no GitHub tab.

  Setup for the worker (about 5 minutes, once):

  1. Create a fine-grained GitHub token at https://github.com/settings/personal-access-tokens/new with access to only the `upsc-news` repo and the permission **Actions: Read and write**. Copy the token.
  2. Sign up free at https://dash.cloudflare.com, then open **Workers & Pages → Create → Worker**. Name it (for example `upsc-sync`), deploy it, then click **Edit code** and paste the contents of `sync-button/worker.js`. Save and deploy.
  3. In the worker: **Settings → Variables and Secrets → Add** → type **Secret**, name `GITHUB_TOKEN`, paste the token. Save.
  4. Copy the worker address (it looks like `https://upsc-sync.<your-name>.workers.dev`).
  5. Put it in `sources.json` under `sync_now.endpoint` and run the workflow once (or send it to your helper to set). The button now works with one click.

  The worker only accepts requests from `https://ishrawat.github.io` and lets one sync start every 3 minutes. If the worker is down, the button shows an error and you can still start a sync from the GitHub Actions tab.

To change the GitHub address used by the default button, edit `sync_now.issue_url` in `sources.json`. Set `sync_now.enabled` to `false` to hide the button.

## Run a manual sync locally

```bash
cd upsc-news
python build.py
```

Then open `index.html` in a browser. It needs Python 3.9+ and only the standard library. A full run takes about 2–4 minutes; most of the time goes to fetching PIB publish times and the LLM call.

- See what the run did: read `sync/status.json`, or click the sync chip at the top of any page.
- Debug fetch results: run `UPSC_DEBUG=1 python build.py` to print source errors and LLM notes.

### Verify PIB freshness

- Click the sync chip in the page header. The PIB row shows `OK`, how many releases were fetched, how many are new, the last OK time in IST, and "today: N releases".
- Or check `pib/data/<today's IST date>.json` exists and has items, and `sync/status.json` has `"pib": {"today": true, ...}`.
- If PIB failed or has not posted yet, the PIB row shows the error or "no PIB releases stored for today yet; latest ...". The latest stored PIB day still appears on the page.

## Add or toggle sources

Edit `sources.json`:

- **Turn a source off/on:** set `"enabled": false` or `true` on its entry. Off sources show as `OFF` in the sync panel.
- **Add an RSS source:** copy an RSS entry and change `id`, `name`, `kind` (`news`, `official`, `prep` or `analysis`) and `feeds` (list of feed URLs). Put it anywhere in `sources`; order sets the row order in the sync panel.
- **Fallback feed:** some sites block cloud servers (GitHub Actions IPs) with HTTP 403. Indian Express and MEA have a `fallback_feeds` entry: a Google News RSS search for that site. The build uses it only when the main feeds fail, and the sync panel shows `PARTIAL` with the reason. Add `fallback_feeds` to any source if its main feeds fail in the cloud.
- **Add another site without RSS:** add a parser in `build.py` (see `fetch_mea_source`, `fetch_isro_source`, `fetch_prs_source`) and a new `type` value.
- **PIB retry and timeout:** edit `pib.timeout` (seconds), `pib.attempts` and `pib.enrich_limit` (max release pages read for publish times per run).
- **LLM settings:** edit `llm.model`, `llm.base_url`, `llm.max_items_per_call`, `llm.max_calls_per_run`, `llm.timeout`.
- **Archive depth:** edit `wire.archive_days` (how many past days get archive pages; default 60) and `wire.nav_days` (day list length).
- **Sync now button:** edit `sync_now.endpoint` (worker address, empty for the default GitHub issue method), `sync_now.issue_url` and `sync_now.enabled` in `sources.json`.

Do not put API keys in `sources.json`. Use environment variables and GitHub secrets.

## Other existing features

- **Search and filters in Smart Exam View:** search text, filter by topic. In Full Wire: search text, filter by source, sort newest or oldest first. Press `/` to jump to the search box.
- **PIB pages:** `pib.html`, `pib/YYYY-MM-DD.html`, `pib/index.html`. Search by keyword, filter by day or ministry, sort by newest published, group by ministry or title; mark as read and hide read items.
- **Calendar in the side:** PIB, Insights and quiz pages show a month calendar with item counts.
- **InsightsIAS Prelims section:** copies only the Prelims in Focus and Mapping groups from the InsightsIAS daily current affairs post (text, tables, images). Search, filter, sort, mark read and hide read. Pages: `insights.html`, `insights/YYYY-MM-DD.html`, `insights/index.html`.
- **InsightsIAS daily quiz:** take the quiz on `quiz.html`, show answers, submit for score with timer, save scores, browse `quiz/index.html`.
- **Archive:** `archive/index.html` lists past editions with Smart story and raw item counts.

## Browser storage

Everything personal stays in your browser's `localStorage`:

- `wire-read` — read item ids for the wire reader
- `wire-promoted` — items you promoted into Smart Exam View
- `wire-rev` — your Revision Queue
- `wire-view` — last view (Smart Exam View or Full Wire)
- `pib-read`, `insights-read` — read marks for PIB and InsightsIAS pages
- `quiz-history` — quiz scores

Store files: `wire/data/` (all raw items, one JSON per day), `wire/curated/` (AI stories and tray, one JSON per day), `pib/data/`, `insights/data/`, `quiz/data/`, and `sync/status.json`.

Note: the old keyword-based edition builder from earlier versions is still in `build.py`, but `main()` no longer uses it.
