# Talent Market Scout

A human-in-the-loop agent built with **LangGraph** and **LangChain**. It turns a hiring request such as
*"Data Analyst, Bangalore"* into an evidence-backed talent-market brief:
- how many jobs are open
- what they pay
- which skills employers want
- how hard the role will be to fill

Job data comes from live ads on the [Adzuna API](https://developer.adzuna.com/). The LLM runs through [OpenRouter](https://openrouter.ai/).

**The core rule: the LLM reads the ads, and Python computes every number.** Each figure in the brief is
computed from the postings, written into a numbered fact with a confidence tag, and cited by the insights
built on it. A fact-check step removes any number the LLM writes that is not in those facts.

## How it works

```mermaid
flowchart TD
    START([start]) --> intake
    intake -. unclear .-> clarify["clarify<br/>(pause: interrupt)"]
    clarify -- answers --> intake
    intake -. clear .-> plan_search
    intake -. cannot search .-> write_brief
    plan_search -. review on .-> review_plan["review_plan<br/>(optional pause)"]
    plan_search -. review off .-> search_agent
    review_plan --> search_agent
    search_agent -. tool calls .-> run_tools
    run_tools -. budget left .-> search_agent
    run_tools -. budget used .-> check_coverage
    search_agent -. done .-> check_coverage
    check_coverage -. too few, retries left .-> broaden
    broaden --> search_agent
    check_coverage -. Send, one per batch .-> analyse_batch["analyse_batch<br/>(parallel)"]
    check_coverage -. no postings .-> merge_analysis
    analyse_batch --> merge_analysis
    merge_analysis -. too few relevant .-> broaden
    merge_analysis -. enough, or retries used .-> write_brief
    write_brief --> END([end])
```

Dotted edges are conditional edges: every routing decision is made in the graph and recorded in state.
To regenerate the raw diagram, run `python -m scout --graph`.

| Node | What it does |
|---|---|
| `intake` | **Step 1.** Structured output (`IntakeAssessment`) parses the request and decides whether it is clear. It runs again after each clarification round. It reads saved preferences from the Store and saves new ones once the request is settled. |
| `clarify` | **Step 2, human-in-the-loop.** Calls `interrupt()` with 1–3 questions, each with suggested answers. The checkpointer saves the run, and `Command(resume={"answers": [...]})` resumes it on the same thread. |
| `plan_search` | **Step 3.** Structured output (`SearchPlan`): title variants, location, date window, target count. Code removes redundant variants and the country suffix (see design choices). |
| `review_plan` | *Optional second pause:* the user approves the plan, or types changes, which the LLM applies to the plan. |
| `search_agent` | The model, with the `search_jobs` tool bound, decides which searches and pages to fetch and when to stop. |
| `run_tools` | Runs the tool calls within a per-attempt budget, removes duplicate postings, and tells the model what each search added. |
| `check_coverage` | **Decision 2:** are there enough postings? If not, broaden (at most 2 retries); then continue and say so in the brief. |
| `broaden` | The LLM proposes a broader plan (title synonyms → match the ad text → longer date window, up to 180 days). The location never changes. Code makes sure the new plan really is broader, and puts the location back if the model moved it. |
| `analyse_batch` | **Step 4.** One LLM call per 25 ads, all run in parallel with the `Send` API. For each ad it gives relevance, seniority, work mode and skills. |
| `merge_analysis` | Merges skill spelling variants across batches (rules, plus one LLM grouping call), then computes all statistics in Python (`MarketStats`). If too few postings turn out to be **relevant** and retries remain, it routes back to `broaden`; only the new ads are read on the next pass. |
| `write_brief` | **Step 5.** Builds the numbered facts and the outlook score in Python. The LLM writes the prose citing fact ids, a fact check runs, and the result is assembled into a Pydantic `MarketBrief`. |

### State

`ScoutState` (`scout/state.py`) is a `TypedDict`. Fields with a reducer accumulate. That is also how the
parallel batches merge: `analyses` uses `operator.add`.

| Field | Purpose |
|---|---|
| `raw_request`, `review_plan` | Input: the request as typed, and whether to pause for plan review. |
| `request`, `assessment` | The structured `HiringRequest`, and the latest intake verdict (clear or not, questions, assumptions). |
| `clarify_rounds`, `qa_log`, `assumptions` | How many times we paused, every question with its answer, and interpretations made without asking. |
| `preferences`, `preferences_used`, `pay_period` | Long-term memory from the Store, and how it shaped this run. |
| `plan`, `attempt`, `api_calls_this_attempt` | The current search plan, the retry number (0–2), and the budget used. |
| `messages` | The search agent's tool-calling conversation. |
| `postings`, `search_log` | Unique postings (full records), and every Adzuna call with its result or error. |
| `coverage`, `search_blocked` | Outcome of decision 2 (`enough` / `broaden` / `give_up` / `blocked`), and why searching is impossible, if it is. |
| `analyses`, `skill_names`, `stats` | Per-posting LLM readings, the canonical skill names, and every computed statistic. |
| `brief`, `notes` | The final `MarketBrief`, and notable events for the run notes. |

`ScoutContext(user_id)` is passed as LangGraph **runtime context** rather than state, so preferences are kept per user.

## Design choices

**Search**
- **The model sees summaries; state holds the data.** `search_jobs` returns `content_and_artifact`. The model gets one line per search ("Adzuna has 398 matching ads; page 1 returned 50… 45 new unique"), while the full postings go straight into state. This keeps the context small, and the model cannot alter the data.
- **The model controls the search terms, not the country.** `country` is an `InjectedToolArg`, filled in from the clarified request.
- **Redundant variants are dropped.** Adzuna matches ads that contain all the keywords, so "Business Data Analyst" only finds a subset of "Data Analyst". The plan drops such variants. Fetching the next page of the broader search is a fairer sample.
- **Bounded loops.** The clarification rounds (5), the Adzuna calls per attempt (6) and the broadening retries (2) are all capped. Every tool call gets an answer, even when it is skipped. If the model makes no search at all, a fallback searches each title variant once.

**Analysis**
- **Relevance.** The LLM marks ads that only matched the keywords (e.g. "Analyst, Data Management" for a Data Analyst search). They are left out of every number.
- **Seniority and work mode.** If the request names a level or a work mode, ads that state a different one are left out. Ads that state neither stay in, because most ads don't say.
- **No data is not good news.** With no relevant postings, the outlook reads "Insufficient data" instead of one of the three ratings.
- **Unsupported countries.** The model names the country; the code decides whether Adzuna covers it. The user is told once and asked for an alternative, then the run ends with a clear message.
- **Pay** (`scout/analysis.py`):
  - The salary figures use **employer-listed pay only**. Adzuna's estimates (`salary_is_predicted`) are reported separately; in the Austin sample, most ads showed only an estimate.
  - Adzuna converts hourly contract rates to annual figures ($200/h becomes $416,000). Those are detected and **excluded** from the salary figures.
  - Identical pay bands from the same employer count **once**, so a job reposted 6 times does not outvote everyone else.
  - Values below a plausible annual floor are converted to annual (monthly ×12, hourly ×2080). Everything is in one currency (the country's) and one period.
- **Skills** are counted once per posting. Spelling variants are merged by rules (Postgres = PostgreSQL, PowerBI = Power BI), then by one LLM grouping call across all batches. The model may only group names that actually appear.

**Brief** (`scout/brief.py`)
- **Confidence tags are fixed rules**, not the model's opinion:
  - Volume facts: **High** for 30+ postings, **Medium** for 10–29, **Low** below that.
  - Pay: **High** needs 20+ employer pay bands with a tight spread (75th / 25th percentile ≤ 1.8); **Medium** needs 8+.
  - Adzuna's estimates are always **Low**.
  - Skills are **capped at Medium**, because Adzuna cuts every ad to 500 characters, so skill shares are lower bounds.
  - A fact covering only part of the postings (e.g. seniority, which most ads don't state) is downgraded.
- **The hiring outlook is a points score** on demand signals:
  - ad volume per 30 days: 60 or more → +1, 200 or more → +2, 500 or more → +3
  - many employers competing → +1
  - 40%+ of ads posted in the last 7 days → +1
  - senior skew → +1

  0–1 points is Favourable, 2–3 Competitive, 4+ Hard to fill. The brief lists the signals and says plainly that Adzuna has no candidate-supply data.
- **The role and the location come from the user.** The agent never chooses a place or a job the user did not name. If either is missing it asks, up to 5 rounds, and if the user still gives none it stops and says so instead of guessing. A question that has been answered is not asked again: once the role and place are known, the request is taken as written.
- **The location stays put.** A wide area the user will not narrow ("Texas") is searched as written. Broadening widens titles and the date window, never the location, because a brief about a different area does not answer the question.
- **Pay in odd units.** Adzuna mostly returns annual pay, but some ads give monthly figures, hourly rates, or thousands ("170"). Each is read the one way that gives a plausible salary. A figure with no plausible reading is left out rather than guessed, and a market where most pay is like that gets no pay band, with the reason stated as a fact.
- **Fact check.** Two exact rules run on the LLM's prose. Every number must appear in the facts, and a percentage about only some postings (such as the ads that state a level) must say how many postings it covers. If a part breaks a rule, the model is told exactly what to fix and gets one retry. After that, the offending parts are removed and computed text takes their place, logged in the run notes.
- **Skills must be in the ad.** A skill the model lists is kept only if the ad's own text names it (allowing for spacing, known aliases and word order). The rest are dropped and counted in the run notes.
- **Nothing can crash the brief.** If the brief call fails, the facts themselves become the insights. If one analysis batch fails, its postings still count for volume and pay.

**Reliability**
- **Adzuna:**
  - retries with backoff on 429, 5xx and timeouts, honouring `Retry-After`
  - bad credentials stop the search at once
  - the API key is scrubbed from errors and kept out of the cache and logs
- **LLM:** if output does not validate, the call is retried, then sent to a **fallback model** on another provider (Claude Haiku 5.5 → GPT-6 Luna).
- **Checkpoint safety:** the checkpointer is told exactly which Pydantic classes it may rebuild from a checkpoint.

**Saving API quota**
- Adzuna responses are cached on disk for 24 hours.
- **Offline mode** (`ADZUNA_CACHE_ONLY=true`) never calls Adzuna, which is useful for development and demos.

## Paused runs survive a restart

The web app saves every step of a run with LangGraph's `SqliteSaver` in `.data/checkpoints.db`, so a run
waiting on a clarifying question or a plan review can be continued after the server restarts.

- The run id is the thread id. When the API is asked about a run it no longer has in memory, it reads the
  thread's last checkpoint and rebuilds the pause from it, including the questions that were asked.
- The user id is saved in the checkpoint metadata, so remembered preferences still apply on resume.
- A finished run's checkpoints are deleted. The file only ever holds unfinished runs.
- The serializer is given an allowlist of this project's Pydantic models, so a checkpoint can only be
  rebuilt into those classes.

## Long-term memory (LangGraph Store)

Preferences are saved per `user_id` in a SQLite-backed LangGraph `Store` (`.data/preferences.db`):
- **Pay period.** Ask once for "salaries per month" and later briefs show monthly pay.
- **Currency.** A requested currency is remembered. Pay stays in the local currency, because only Adzuna data is used and there is no exchange-rate source; the brief says so.
- **Usual country.** It helps resolve place names that exist in several countries.

The brief's run notes list every preference that was applied.

## Web app

A React + TypeScript frontend (`frontend/`, built with Vite) talks to a small FastAPI backend (`scout/api.py`)
that wraps the LangGraph agent:

| Endpoint | Purpose |
|---|---|
| `POST /api/runs` | Start a run. The response **streams** newline-delimited JSON events as the graph runs: `run`, `progress` (one per step), `pause`, `done`, `error`. |
| `POST /api/runs/{id}/resume` | Answer a pause (`{"answers": [...]}` or `{"feedback": "..."}`). Sends `Command(resume=...)` to the same LangGraph thread and streams the rest. |
| `GET /api/runs/{id}` | Current status of a run (used after a page reload). |
| `GET /api/briefs`, `GET /api/briefs/{root}/{name}` | Saved briefs, and one brief with all its postings. |
| `GET /api/briefs/{root}/{name}/files/{file}` | Download `brief.json`, `brief.md` or `postings.csv`. |
| `GET` / `DELETE /api/preferences?user_id=` | Read or forget a user's long-term memory. |
| `GET /api/config`, `GET /api/graph` | Data mode, model and countries; the graph diagram. |

Pages:
- **Research:** the request box, a preview of the latest brief, and recent briefs.
- **Current brief:** live progress, both pauses as forms, then the brief.
- **Briefs:** a searchable library of every brief.
- **Memory:** what is remembered for the current user.
- **How it works:** the graph, drawn with Mermaid.

There are dark and light themes. If a browser disconnects mid-run, the run can be continued from its last checkpoint.

## Deploy

The backend runs on Render and the frontend on Vercel. Both deploy from this repository.

**Backend (Render)**

1. In Render, create a new **Blueprint** from this repository. It reads `render.yaml` and builds the `Dockerfile`.
2. Set the environment values it asks for: `OPENROUTER_API_KEY`, `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, an `ADMIN_TOKEN`
   of your choice, and `ALLOWED_ORIGINS` (the Vercel address, added after the next step).
3. Check `https://<your-service>.onrender.com/api/health` returns `{"status": "ok"}`.

**Frontend (Vercel)**

1. Import the repository in Vercel and set the **root directory** to `frontend`.
2. Add the environment variable `VITE_API_BASE` with the Render address, for example `https://<your-service>.onrender.com`.
3. Deploy, then put the Vercel address into `ALLOWED_ORIGINS` on Render.

The Docker image also contains the built frontend, so the Render address alone serves the whole app if you
prefer a single host.

**Keeping it awake.** Render's free tier sleeps after 15 minutes without traffic. An uptime monitor that
requests `/api/health` every 5 to 10 minutes keeps it running.

**Things to know about a hosted demo**

- Every run spends OpenRouter credit. `DAILY_RUN_LIMIT` caps new runs per day (40 in `render.yaml`), and a
  separate OpenRouter key with its own credit limit caps the cost.
- The free tier's disk is wiped on every deploy and restart, so saved briefs, paused runs and the visit log
  start empty again. The two sample briefs are in the repository and always appear.
- Each browser gets its own random visitor ID, so one visitor's remembered preferences never reach another.

## Admin page

`/admin` shows who opened the app and what they asked: visitors, page views, every run with its questions and
answers, the outcome and a link to the brief. It is not linked from the app, it needs the `ADMIN_TOKEN`
password, and without that value set the page's data endpoint does not exist. Visitors are per-browser IDs and
network addresses are stored only as a scrambled value. The app tells visitors that demo usage is logged.

## Setup

Requires Python 3.10+ and Node.js 20+.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # Windows: copy .env.example .env

cd frontend
npm install
npm run build          # builds the web app into frontend/dist, which the Python server serves
cd ..
```

Then fill in `.env`:

- `OPENROUTER_API_KEY`: from <https://openrouter.ai/keys>
- `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`: a free key from <https://developer.adzuna.com/>
- Optional: `OPENROUTER_MODEL` and `OPENROUTER_FALLBACK_MODEL`. Any OpenRouter model with tool calling works.

## Run

**Web app:** open <http://127.0.0.1:8000> after starting the server.

```bash
python serve.py              # live Adzuna data
python serve.py --offline    # cached Adzuna searches only (no API calls)
```

For frontend development, run `python serve.py` and, in `frontend/`, `npm run dev`. Then open
<http://localhost:5173>; Vite reloads on every change and passes `/api` calls to the Python server.

**Command line:**

```bash
python -m scout "Data Analyst, Bangalore"                 # clear: goes straight through
python -m scout "Engineer, Texas"                         # ambiguous: pauses and asks you
python -m scout "Engineer, Texas" --answer "Software Engineer" --answer "Austin"   # scripted answers
python -m scout "Nurse, Leeds" --review-plan              # pause to approve or edit the search plan
python -m scout "Data Analyst, Bangalore, monthly pay" --user asha   # preferences are remembered per user
python -m scout --graph                                   # print the graph as Mermaid
```

Each run writes `brief.json`, `brief.md` and `postings.csv` (every posting behind the numbers, with its
relevance, skills and salary source) to `runs/<time>-<role>/`, or to the folder given with `--out`.

## Samples

| Sample | What it shows |
|---|---|
| [`samples/1-clear-data-analyst-bangalore`](samples/1-clear-data-analyst-bangalore/brief.md) | A clear request that goes straight through: 63 postings fetched, 53 relevant, rated Competitive. Only 5 employer pay bands, so the salary band is tagged Low. |
| [`samples/2-ambiguous-engineer-texas`](samples/2-ambiguous-engineer-texas/brief.md) | "Engineer, Texas" triggers the pause: *which engineer?* and *which city?* It resumes with Software Engineer / Austin: 138 relevant postings, a High-confidence salary band from 20 employer pay bands, rated Hard to fill. |

Each folder holds `brief.json`, `brief.md`, `postings.csv`, and `run-log.txt` (the console session, including the questions asked).

The postings are real Adzuna ads fetched on 12 December 2026. The briefs were regenerated from those saved responses after the evaluation fixes, which is why the run notes mark each search `[from cache]` and count 0 new Adzuna calls.

## Tests

```bash
python -m pytest                     # agent and API
cd frontend && npm run typecheck     # frontend types
```

There are 127 tests. They run the real graph, HTTP API, Adzuna client and computations against a scripted
LLM and a fake Adzuna server, so they need no network or keys. They cover:
- streamed runs, and pause/resume over HTTP
- both pauses, and vague answers
- broadening at most twice
- the call budget
- parallel batches, including a failed batch and ads the model skipped
- skills counted once per posting
- skills the ad does not name are dropped
- pay rules: estimates, hourly contract rates, reposted bands
- confidence thresholds and the outlook score
- the fact-check retry and fallback
- a percentage about some postings must state how many it covers
- broadening again when too few postings are relevant
- unsupported countries, and no-data runs
- memory per user
- rate limits, timeouts and bad keys
- a paused run resumed after the server is rebuilt
- the evaluation code itself: exact checks, replay, scoring and gates

## Evaluation

Tests show the code works with a scripted model. The evaluation suite measures how well the agent
does with the **real** model, and fails the run if quality drops.

```bash
pip install -r requirements-eval.txt   # adds Ragas
python -m evals                        # both suites; exits with an error if a quality gate fails
python -m evals --suite intake         # one suite
python -m evals --no-judge             # exact checks only, no judge model
python -m evals --save-baseline        # keep these scores as the baseline to compare against
python -m evals --suite live           # 20 scenarios against the real Adzuna API (uses quota)
python -m evals --suite stress         # 20 odd and hostile inputs, also on the real API
```

It uses no Adzuna quota: `evals/replay.py` swaps the Adzuna client's HTTP transport for one that
replays the saved responses in `.cache/adzuna`, so every run sees the same postings. It does use
OpenRouter, for the agent and for the judge. Run the agent once (or the two samples) first, so
there are saved responses to replay.

**Two layers, cheapest first**

1. **Exact checks in Python** (`evals/checks.py`). Routing, limits and numbers have right answers, so no
   model grades them. The headline numbers are recounted from the raw postings with separate code.
2. **[Ragas](https://docs.ragas.io) metrics** (`evals/metrics.py`), for what only a model can grade. The
   judge is a different model family from the agent's, so the agent never marks its own work.

| Suite | Dataset | Metric | Kind |
|---|---|---|---|
| Intake | 30 requests in `evals/datasets/intake.jsonl`: 10 clear, 7 ambiguous, 1 unsupported country, and 12 odd or hostile inputs (typos, Hinglish, prompt injection, script tags, gibberish, two roles at once) | Asks or searches as expected; country identified; 1 to 3 questions | Exact |
| | | Questions resolve the known ambiguity | Ragas `DiscreteMetric`, judged |
| Full runs | 3 scenarios in `evals/datasets/scenarios.jsonl`: clear, ambiguous with a scripted user, and a role with no ads | 10 exact checks per run: valid brief, every number in the prose is in the evidence, figures about some postings say how many they cover, findings cite known facts, headline numbers match a recount, outlook follows its rule, limits respected, run notes complete | Exact |
| | | Faithfulness: share of statements in the summary and findings that the evidence supports | Ragas `Faithfulness`, judged |
| | | Plan adherence: the searches made against the searches the plan called for | Ragas `ToolCallF1` |
| | | Skill grounding: share of skills in the brief that their own ad names | Exact |

Each suite runs as a Ragas experiment. Per-case results go to `evals/experiments/`, the scores and
findings to [`evals/REPORT.md`](evals/REPORT.md), and the gates are in `evals/report.py`. Exact checks
must all pass. The judged metrics are regression gates set below the saved baseline
(`evals/baseline.json`), because the agent and the judge both vary between runs.

**Latest results** (full report: [`evals/REPORT.md`](evals/REPORT.md))

| Metric | First run | Latest run | Gate |
|---|---|---|---|
| Asks or searches as expected | 0.92 (11 of 12) | 1.00 (30 of 30) | 0.90 |
| Country identified correctly | 1.00 | 1.00 | 0.90 |
| Questions resolve the ambiguity (judged) | not measured | 0.92 | 0.80 |
| Exact checks passed | 1.00 | 1.00 | 1.00 |
| Faithfulness of the prose (judged) | 0.72 | 0.92 | 0.80 |
| Searches follow the plan | 1.00 | 1.00 | 0.80 |
| Skills in the brief are named in their ad | 0.91 | 1.00 | 0.99 |

**What the evaluation found, and what changed because of it**

| Finding | Fix | Kind of fix |
|---|---|---|
| The model wrote claims no job ad supports, such as "candidates are actively looking now". | The brief prompt forbids claims about candidates and predicted outcomes. | Prompt |
| About 10% of extracted skills were not in the ad's text: the model inferred them. | `ground_skills()` drops any skill the ad does not name, and the run notes say how many. | Python rule |
| A figure about some postings was written as if it covered the market ("80% of roles are senior", when 80% was of the 93 ads that state a level). | `scope_problem()` sends the draft back if such a percentage is quoted without its base; the outlook signal now carries the base too. | Python rule |
| Two facts were misread: five employers' combined share given to two of them, and "pay bands" called postings. | Both fact sentences were reworded so the unit is explicit. | Wording of the facts |
| "Marketing Manager, Toronto" was asked "which kind of marketing manager?" in 2 of 3 runs. | The intake prompt says a qualified title is a standard job title and is never asked about. Asked or searched correctly on 18 of 18 in each of the last five runs. | Prompt |

**Tried and removed: a second model reading.** A review step had the model check its own draft against
the facts and cut what it rejected. Over three runs faithfulness was 0.99, 0.83 and 0.87, against 0.83 to
0.88 without it, so there was no reliable gain. It also contradicted itself ("not supported ... on closer
reading this part is supported") and cut good text, and it added 3 to 5 model calls per run. The exact
rules above replaced it.

**Still open**

- The judge marks plain-language readings as unsupported, for example "the market is moving now" for a
  market where half the ads are under a week old. These are wording choices, not wrong figures, and they
  account for most of the remaining gap to 1.00.
- Faithfulness moves between runs: the last four runs without the review step scored 0.85, 0.88, 0.83
  and 0.93. One good run is not proof.
- The replayed suite has only 3 full-run scenarios. The live suite below covers 20 more.

### Live suite: 20 scenarios on the real Adzuna API

`python -m evals --suite live` runs `evals/datasets/live.jsonl` against Adzuna itself and applies the same
checks. It is not part of the default run because it uses API quota. Results are in
[`evals/LIVE_REPORT.md`](evals/LIVE_REPORT.md).

The scenarios cover 12 countries (GB, US, AU, CA, DE, FR, MX, IN, SG, NZ, ZA, NL), requests in French and
Spanish, German-language ads, hourly and monthly pay, seniority and work-mode filters, a whole state asked for
on purpose, a 250-posting run with an edited plan (233 postings, 10 parallel batches), a niche role and a
small town that both broaden twice, vague answers to the clarifying questions, and an unsupported country
with and without a switch to a covered one.

| Result on the latest live run | |
|---|---|
| Runs that finished with a brief | 20 of 20 |
| Exact checks passed | 200 of 200 |
| Searches follow the plan | 1.00 |
| Skills in the brief are named in their ad | 1.00 |
| Faithfulness of the prose (judged) | 0.85 |
| Adzuna rate-limit or other API errors | none in about 130 live calls |

The exact checks cannot tell whether a number is *plausible*, so each live brief was also read by hand.
That found four defects, all now fixed and covered by tests:

| Found on live data | Fix |
|---|---|
| Median pay of A$416k for a UX Designer in Melbourne: ads listing pay as "170 to 230" (thousands) were read as hourly rates. | `annualise()` reads a small figure as monthly, hourly, thousands or lakhs, whichever gives a plausible salary, and as hourly first when the ad itself says so. |
| Singapore pay showed a median of S$1,007k with a 52x spread, and Auckland a band up to NZ$1,090k: figures in a unit that cannot be told. | A figure with no plausible reading is left out and counted. When most of a market's pay is like that, or the result is wildly spread, no pay band is given and the brief says why. |
| "Adzuna reports 4 ads" beside "30 relevant postings", after a broadened search. | The ad count now comes from the latest search attempt, so it matches the postings in the brief. |
| A request for Bangalore was answered with ads from all over India: broadening widened the location, so the brief described a different market. | Broadening can no longer change the location. A thin market now gives a smaller brief about the right place, with lower confidence tags. |

### Stress suite: 20 odd and hostile inputs

`python -m evals --suite stress` runs `evals/datasets/stress.jsonl` through the whole agent with a scripted
user: random words, emoji only, a made-up job title, a place that does not exist, gibberish answers to every
question, SQL-like text, a request in Hindi, a user who changes their mind mid-way, and a plan edit that says
"delete everything". Every run must finish with a valid brief and pass the exact checks.

The first run finished 20 of 20 without a crash, and showed three behaviours that were then fixed: the same
question asked up to three times ("which kind of nurse?"), a made-up title searched instead of stopped, and
the hostile plan edit wiping the search plan.

The web app was tested on live data as well: a request with both pauses, an edited plan and two broadening
retries ran to a brief in the browser; four runs started at once all completed or paused correctly; and the
API rejects empty, whitespace-only, oversized and malformed requests, and serves no file outside the app.

## How this meets the brief

| Requirement | Where |
|---|---|
| `StateGraph` with a typed state | `scout/state.py`, `scout/graph.py` |
| Pause with `interrupt()`, resume with `Command(resume=...)` | `clarify` and `review_plan` in `scout/nodes.py` |
| Checkpointer, so a paused run resumes on the same thread | `make_checkpointer()` in `scout/graph.py`: `SqliteSaver` for the web app, `MemorySaver` for the CLI and tests |
| Conditional edges for both decisions | `route_after_intake`, `route_after_coverage` |
| Jobs API as a `@tool` bound to the model | `scout/tools.py`, `search_agent` |
| Brief produced through Pydantic models | `MarketBrief` and related models in `scout/models.py` |
| More than 200 postings, batched | Batches of 25, run in parallel with `Send` |
| Messy salary data, niche roles, vague answers, API errors | See design choices; each has a test |
| Good to have | React web app that handles both pauses, second pause, `Send`, retries and fallback model (deployment: see below) |
| Stretch goal | LangGraph `Store` for preferences |

## Known limitations

- **Ads are cut to 500 characters** by Adzuna, so skill counts undercount anything mentioned late in an ad, and many ads open with company boilerplate. Skills confidence is capped at Medium for this reason.
- **No supply-side data.** The hiring outlook reads demand (ad volume, competition, urgency, seniority), not the size of the talent pool.
- **Few salaries in some markets.** In India most ads do not list pay. With fewer than 8 employer pay bands, the salary band is tagged Low.
- **LLM judgment varies.** Relevance and seniority come from the LLM and can vary a little between runs, for example by a few postings on borderline titles. All counting is deterministic.
- **No currency conversion.** It would need an exchange-rate source, and this project uses Adzuna only.
- **Coverage.** Adzuna covers 19 countries; other locations are asked about, then reported as unsupported.
- **The CLI keeps paused runs in memory.** A CLI run asks its questions in the same process, so it uses `MemorySaver`. The web app uses the SQLite checkpointer (see below).
- **Not deployed yet.** `python serve.py` serves the API and the built frontend from one process, so the app can be deployed to any Python host (for example Render or Railway) with the keys set as environment variables.
- **A restart loses the progress log, not the run.** A run that is paused or was interrupted mid-step can be continued after the server restarts, but the list of steps already shown is not kept. Finished briefs are saved to disk.
- **One server.** The checkpoint file is local SQLite. Several servers sharing runs would need the Postgres checkpointer.
- **One tool.** The model chooses searches and pages with a single `search_jobs` tool. A second tool, such as Adzuna's salary histogram, would add a call to every run.
