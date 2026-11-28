# CampusFest Growth Center - Challenge A (Attendee Growth)

**Live demo:** https://campusfest-growth-center-3ho4c7bwosswbk4fjhtbja.streamlit.app  
**Slides:** Ranjeeta_Mashal_22MT30026_CampusFest_Growth_Strategy_Ranjeeta_Mashal.pdf (submitted separately)  
**Author:** Ranjeeta Mashal

**City:** Bengaluru · **Edition planned:** next CampusFest (default date 10 Apr 2027, editable) · **Baseline:** CampusFest 2025 dataset (synthetic)

A working command center: analytics dashboard + campaign/task manager + embedded AI analyst (Groq) that reads the live data, saved plan and saved tasks.

---
## 1. Headline numbers (all reproducible in the app)

| | 2025 actual (measured) | Base case (model) | Stretch (model) |
|---|---|---|---|
| Verified external attendees | **2,050** | **3,093 (~3,100, +51%)** | **4,001 (~4,000, +95%)** |
| Channel spend | ₹2,74,000 | ₹3,40,000 | ₹4,00,000 |
| + Show-up tooling (WhatsApp/SMS/QR, assumption) | - | ₹15,000 | ₹15,000 |
| **Total budget** | ₹2,74,000 | **₹3,55,000** | **₹4,15,000** |
| Cost / attendee (total budget) | ₹134 | ₹115 | ₹104 |

> Show-up tooling (~₹15k: WhatsApp/SMS, QR passes) is budgeted **on top of** channel spend (setting `tooling_cost` in the Planner), so totals are ₹3.55L / ₹4.15L.

### 2025 baseline (computed from the supplied workbook, de-duplicated, external people only)

| Stage | Actual | Goal in force (revised plan) |
|---|---|---|
| Identified people | 3,625 (3,500 via campaigns + 125 walk-ins) | 3,600 |
| Registered | 2,800 | 3,200 |
| Confirmed (latest status) | 2,500 | – |
| Verified attendees | 2,050 (1,925 campaign-attributed + 125 unattributed walk-ins) | 2,200 |
| Spend | ₹2,74,000 | ₹3,00,000 cap |

2025 opt-out rate among identified people: Paid Social 12.2%, Creators 8.8%, all others 3.0–4.0% (Community 4.0%).

Leak: of 2,800 registered, 875 did not attend; of 2,500 confirmed, **575 did not attend (77% show-up)**.

| Campaign | Identified | Registered | Attended | Spend ₹ | ₹/attendee | Show-up (att/reg) |
|---|---|---|---|---|---|---|
| C01 Campus Ambassadors | 600 | 520 | 390 | 42,000 | 108 | 75% |
| C02 Paid Social | 960 | 680 | 340 | 93,000 | 274 | 50% |
| C03 Creator Partners | 490 | 350 | 175 | 59,000 | 337 | 50% |
| C04 College Partnerships | 500 | 450 | 385 | 31,000 | 81 | 86% |
| C05 Student Referrals | 410 | 350 | 275 | 19,000 | 69 | 79% |
| C06 Organic Search | 290 | 250 | 195 | 14,000 | 72 | 78% |
| C07 Community Groups | 250 | 200 | 165 | 16,000 | 97 | 83% |

## 2. Forecast model (Slide 1)

```
attendees_c = identified_2025_c × (budget_c / spend_2025_c)^elasticity_c × reg_rate_c × min(90%, show_up_c + boost_c)
total       = Σ attendees_c + walk-ins + stretch add-ons          (check against venue capacity)
```
* **Measured from data:** `identified_2025_c`, `spend_2025_c`, `reg_rate_c` (registered/identified), `show_up_c` (attended/registered).
* **Assumptions (not in data — all editable in the Planner tab):**
  * Elasticity (diminishing returns): C01 .80, C02 .60, C03 .50, C04 .85, C05 .70, C06 .50, C07 .60. Higher for channels limited by effort/supply that still have headroom (partnerships), lower for saturating paid channels. These are judgement, not estimates from data (the dataset has no budget-variation experiment); the in-season tests in Slide 3 exist to replace them with measured values.
  * Show-up boost from the reminder program: base +6 pts (+10 for Paid/Creators, which start at 50%); stretch +10 pts (+18 for Paid/Creators). Capped at 90%.
  * Walk-ins 150 base / 250 stretch (2025: 125). Stretch add-ons +170 (club squads, on-ground funnel). Capacity 5,000 unique visitors (no capacity data supplied).
* Tooling cost ₹15k is an assumption (typical WhatsApp Business/SMS per-message pricing × ~3 reminders × ~3,500 registrants + QR pass tooling); not sourced from a quote.
* Base budgets: C01 62k, C02 70k, C03 35k, C04 65k, C05 40k, C06 28k, C07 40k = ₹3.40L. Stretch: 75k, 65k, 30k, 85k, 55k, 40k, 50k = ₹4.00L.
* **Sanity check:** feeding 2025 spend, zero boost and 125 walk-ins reproduces 2,050 exactly.
* **Why believe it:** the base case needs no channel to beat its own 2025 funnel rates except show-up; it mostly re-points money to the channels that already show-up at 79–86%. The biggest single risk is that show-up boosts don't materialise — sensitivity (computed): with *zero* show-up boost the base case is ≈ 2,851 (+39%) and stretch ≈ 3,582 (+75%), so most of the base-case lift comes from budget re-pointing, and about 240 (base) / 420 (stretch) attendees depend on the reminder program working.

## 3. Five bets and prioritisation framework (Slide 2)

**Framework:** *Impact × Confidence ÷ Incremental cost (₹k)*. Impact = incremental attendees in the base case; Confidence = 0.9 if directly evidenced by 2025 data, 0.7 medium, 0.5 low (my judgement); cost = extra spend vs 2025 plus tooling. Contributions are summed, then an overlap haircut (~12%) is applied so they reconcile to the model's +1,043.

| # | Idea | Impact | Conf. | Cost ₹k | Score |
|---|---|---|---|---|---|
| 1 | Show-Up Engine (reminders 7d/48h/2h, QR pass, waitlist backfill) | +290 | 0.8 | 15 | 15.5 |
| 2 | College Partnership Hubs (club squads, leaderboard) | +330 | 0.8 | 34 | 7.8 |
| 3 | Referral Flywheel ("bring 3" group pass) | +210 | 0.7 | 21 | 7.0 |
| 4 | Ambassadors 2.0 (tiers, per-college targets) | +170 | 0.6 | 20 | 5.1 |
| 5 | Always-on Search + Community nurture | +190 | 0.6 | 38* | 3.0 |

\*C06 +₹14k and C07 +₹24k vs 2025. (An earlier chat draft said ₹28k; ₹38k is the number from the plan.)
**Cut/fix, not scale:** Paid Social (−₹23k, retargeting only) and Creators (−₹24k, micro-creators with a traffic gate): ₹274/₹337 per attendee and 50% show-up. **Avoid:** mass cold email, hoardings (no evidence in data; opt-out risk).

## 4. Metric definitions (dashboard + chatbot use the same code: `gcenter/metrics.py`)
* De-duplicate exact repeated IDs (import retries); count only `person_type = external`.
* **Identified** = distinct people with `first_seen_at` ≤ end of selected day (IST), credited to `first_campaign_id`.
* **Registered** = distinct people with a registration ≤ date, credited to the registration's campaign.
* **Confirmed** = registered people whose *latest* status version ≤ date is `confirmed` (reconfirmations don't create people).
* **Attended** = distinct people with `result = admitted` **and** `verification = verified` ≤ date, credited to the check-in's campaign (blank = unattributed walk-in). Pending/unverified/denied don't count.
* **Spend** = sum of net posted daily marketing spend ≤ date. Impressions/clicks/sessions/form-starts are **anonymous counts, not people**; reach is never summed into "people".
* **Target in force** = latest targets row effective ≤ date.
* **Attribution:** recorded source relationships (first touch / registration campaign / check-in campaign). Alternatives (last touch, multi-touch) are not supported by the data.
* **Projection (pre-event only, estimate):** registrations + last-14-day run rate × days to event, × assumed show-up (69%, 2025 average).

## 5. Diagnosis rules (`scorecard`)
Thresholds are *relative to the portfolio* so they adapt when data changes. Before the event: efficiency = cost/registration, quality = confirmation rate. After: cost/attendee and show-up rate.
* **SCALE:** efficiency ≤ 0.9× median AND quality ≥ portfolio · **CUT:** efficiency ≥ 1.5× median AND quality < portfolio · **FIX:** quality < 90% of portfolio OR efficiency ≥ 1.25× median · else **HOLD**.
* **Bottleneck:** the stage whose rate is furthest below the portfolio rate (identified→registered, registered→confirmed, registered→attended).
On 2025 final data: SCALE = Partnerships, Referrals, Organic; HOLD = Ambassadors, Community; CUT = Paid Social, Creators.

## 6. AI analyst design
Groq `openai/gpt-oss-120b` (fallback `openai/gpt-oss-20b`, then any other available chat model discovered via the Groq models API) with function calling. (Groq retired the Llama 3.3 70B / 3.1 8B models on 2026-08-16.) The model never sees raw tables; it calls tools in `gcenter/tools.py`: `dataset_overview` (incl. what the data *cannot* answer), `get_funnel`, `get_campaign_scorecard`, `run_sql` (single read-only SELECT over de-duplicated tables + `person_stage`), `calculate` (exact arithmetic), `get_plan`, `what_if_plan`, `list_tasks`, `propose_task`, `propose_budget_change`.
* **Grounding:** system prompt forbids numbers without a tool call and requires the as-of date, evidence vs assumption labels, and an explicit "data cannot answer this" for colleges, demographics, revenue, capacity, unique reach, causality.
* **Execution link:** `propose_*` tools only return a pending proposal; the UI shows **Confirm / Dismiss**; only Confirm writes to the store (logged as `ai-confirmed`).
* **Changed data:** uploading a new workbook in the same format re-computes everything; the original stays at `data/Attendee_Dataset.xlsx`.
* **Evidence:** every answer has an expandable list of the tool calls and raw results.

## 7. Setup
**Live demo:** https://campusfest-growth-center-3ho4c7bwosswbk4fjhtbja.streamlit.app (Streamlit Community Cloud + Supabase + Groq). A free app may show a "wake up" button if it has been idle.

Run locally:
```bash
pip install -r requirements.txt
cp .streamlit/secrets.toml.example .streamlit/secrets.toml   # add GROQ_API_KEY (free at console.groq.com)
streamlit run app.py
```
* **Storage:** by default a local SQLite file (`data/growth.db`) holds the editable state (plan, settings, tasks, audit log). The deployed demo uses **Supabase Postgres**: create a project, run `supabase_schema.sql` once in the SQL editor, run the grants (`grant all on all tables in schema public to anon, authenticated, service_role;` plus `usage` on the schema), then set `SUPABASE_URL` and `SUPABASE_KEY` (the project's secret key) as Streamlit secrets. The sidebar shows which storage is active and any connection error; if Supabase is unreachable the app falls back to SQLite.
* **Deploy:** push to GitHub → Streamlit Community Cloud (main file `app.py`) → add `GROQ_API_KEY`, `SUPABASE_URL`, `SUPABASE_KEY` in app Secrets.
* **Demo flow:** Command Center (set the as-of date) → Campaigns (SCALE/FIX/CUT, create a task) → Planner (edit budgets, Save) → Execution (edit tasks) → AI Analyst (ask, Confirm a proposed task).

## 8. Tools used
Python, pandas, openpyxl, Streamlit + Altair, Supabase Postgres (persistence; SQLite fallback), Groq API (`openai/gpt-oss-120b`), Streamlit Community Cloud (hosting), GitHub. Code was written with Claude (Claude Code); I reviewed it and tested it as described below. All free tiers; no paid tools. Nothing reused from templates.

## 9. Verification done & known limitations (honest list)
**Verified by testing before deployment:** (a) funnel, per-campaign and target numbers reproduce the figures in §1 from the raw workbook; (b) 2025 forecast sanity check (2,050); (c) all chatbot tools, including bad SQL, write attempts, out-of-range dates, unknown campaign IDs, and confirmed proposals changing the saved plan and projection; (d) the Streamlit script runs end-to-end against a stub Streamlit; (e) the model-fallback and leaked-markup handling against a mocked Groq client.
**Verified manually on the live deployment (author):** all five tabs load with the expected numbers; the Planner recalculates and saves; tasks can be added and edited; the AI Analyst (i) answers the scale/fix/cut question from the scorecard with evidence, (ii) answers a what-if budget move from the planner tool, (iii) says the data cannot answer a ticket-price question, (iv) proposes a task that is only saved after clicking Confirm; and Supabase is connected as the storage backend (sidebar shows it).
**Issues found and fixed during testing:** Groq retired the Llama models the chatbot first used (switched to GPT-OSS with automatic fallback); the new model sometimes printed raw tool markup (now filtered, with a retry); an earlier draft quoted wrong no-show and sensitivity numbers (corrected after recomputing).
**Limitations:** elasticities, show-up boosts, walk-ins, ₹15k tooling cost and capacity are assumptions, not measured · city choice (Bengaluru) is a qualitative judgement, **not** sourced from external research · 2025 data is synthetic with no college/city/demographic/revenue fields · attribution is first-touch only · projection is a simple run-rate · the plan dates (April 2027) are placeholders · AI answers depend on a third-party model and can still occasionally phrase things imperfectly (the numbers come from tools, but wording is the model's) · no authentication and a single shared workspace · Supabase is accessed with a server-side secret key kept in Streamlit secrets, with row-level security off, which is acceptable for a demo but not for production · responsive/mobile layout was not tested.
