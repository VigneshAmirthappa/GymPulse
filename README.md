# GymPulse

[![CI](https://github.com/VigneshAmirthappa/GymPulse/actions/workflows/ci.yml/badge.svg)](https://github.com/VigneshAmirthappa/GymPulse/actions/workflows/ci.yml)

GymPulse is an AI-powered CRM and forecasting tool for a multi-branch gym. It shows which members are about to leave, forecasts next quarter's revenue per branch, answers rule and data questions in plain English, and drafts renewal messages that a person approves before they are sent.

There are two kinds of user. The **admin** (gym owner) sets up branches, plans, member files and gym rules, and sees all branches. A **branch manager** sees only their own branch.

> **Status:** all the main features are built. The app runs on Google Cloud, and on your own computer with Docker. All names and numbers in the sample data are made up.

![Dashboard with the key numbers and the revenue forecast](docs/dashboard.png)

## How it fits together

```mermaid
flowchart LR
    user([Admin or manager]) --> screens[Screens<br/>Angular]
    screens --> api[API<br/>FastAPI]
    api --> db[(Database<br/>PostgreSQL)]
    api --> ml[Predictions<br/>churn risk and revenue]
    ml --> db
    api --> assistant[AI Assistant<br/>LangGraph]
    api --> team[AI team<br/>Agno]
    assistant --> team
    assistant --> rules[(Gym rules<br/>ChromaDB)]
    assistant --> mcp[MCP server<br/>login and branch checks]
    team --> mcp
    mcp --> db
    mcp --> rules
    assistant -.-> openai[OpenAI]
    team -.-> openai
    rules -.-> openai
```

The AI never reads the database directly. It asks the MCP server, which checks the login and the branch every time. Messages written by the AI team are only drafts: a person approves them.

### On Google Cloud

```mermaid
flowchart LR
    visitor([Visitor]) --> iap[Google sign-in<br/>Identity-Aware Proxy]
    iap --> ui
    subgraph run [Cloud Run: one service]
        ui[Screens<br/>nginx + Angular] --> api[API<br/>FastAPI + AI agents]
    end
    api --> sql[(Cloud SQL<br/>PostgreSQL)]
    secrets[Secret Manager] -.->|passwords and keys| api
    api -.-> openai[OpenAI]
    github[GitHub Actions] -.->|new version| run
```

Cloud Run switches off when nobody uses the app, which keeps the cost low. The first visit after a quiet time takes a little longer.

## Tech stack

| Layer | Technology |
|---|---|
| Screens | Angular, Angular Material, AG Grid, ECharts |
| API and data | FastAPI, Pydantic, SQLAlchemy, Alembic, PostgreSQL |
| Predictions | scikit-learn (who may leave), statsmodels (revenue forecast) |
| Gym rules search | ChromaDB, OpenAI embeddings |
| AI assistant | LangChain, LangGraph, MCP |
| AI team that writes messages | Agno |
| Safety and checking the AI | Guardrails AI, LangSmith |
| Runs on | Google Cloud Run, Cloud SQL, Secret Manager, Identity-Aware Proxy; Docker Compose on your computer |
| Tests | pytest, Vitest |
| Automatic tests and deployment | GitHub Actions, Workload Identity Federation (no stored keys) |

## Run it

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/).

```bash
cp .env.example .env          # then edit .env and set your own passwords
docker compose up --build
```

This starts the database, the API and the screens. Open http://localhost:8000/health to check the API. You should see:

```json
{"database": "ok"}
```

FastAPI's interactive API docs are at http://localhost:8000/docs.

The first time, and after pulling new database changes, create or update the tables. Run this in a second terminal while the app is running:

```bash
docker compose exec api alembic upgrade head
```

To fill the tables with 2 years of sample data for 5 branches (all names are made up), run:

```bash
docker compose exec api python -m app.seed
```

This empties every table first, so you can run it again at any time. Demo logins: `admin@gympulse.example`, or a manager such as `manager.annanagar@gympulse.example`, all with password `demo1234`.

Then train the churn model and make the revenue forecast, so the dashboard can show who may leave and next quarter's revenue:

```bash
docker compose exec api python -m app.ml.churn
docker compose exec api python -m app.ml.forecast
```

The AI Assistant, the gym rules and the AI team also need an `LLM_API_KEY` in `.env` (see [Gym rules](#gym-rules)). Everything else works without one.

Now open **http://localhost:8080** and log in.

To change the screens and see each change right away, use Angular's own server instead (needs [Node.js](https://nodejs.org) 24). It runs at http://localhost:4200 and uses the same API:

```bash
cd frontend
npm install
npm start
```

To stop everything, press `Ctrl+C`, then run `docker compose down`.

## Demo walkthrough

About 5 minutes, after the steps in [Run it](#run-it). Steps 4 to 6 use the paid AI, so they need an `LLM_API_KEY`.

1. **Dashboard:** log in as the admin. See the 4 numbers, the revenue forecast, and who may leave. Pick a branch, enter a goal in the target planner, and see how to reach it.

2. **Members:** filter by branch, by risk, or by the day the plan ends.

   ![Members table, highest risk of leaving first](docs/members.png)

3. **Settings:** upload `backend/samples/members.xlsx` for one branch, then `payments.xlsx` for the **same** branch. Both show the good and bad rows before you save. Some rows are wrong on purpose. The bin icon deletes a file and everything saved from it: payments first, then members.

4. **Gym rules:** also on the Settings page, upload `backend/samples/gym_rules.pdf`.

5. **AI Assistant:** ask "Can I pause my membership?" and open the rule under the answer. Then ask "How many active members does Anna Nagar have?" and open "What the assistant did". A question that is not about the gym gets a polite no.

   ![The assistant shows the gym rule behind its answer](docs/assistant.png)

6. **Campaigns:** pick a branch and click **Run AI team**. Read each message, change it if needed, and approve or reject it. The app never sends anything: send the messages yourself, then click **Mark as sent**.

   ![A message written by the AI team, waiting for approval](docs/campaigns.png)

7. **Manager:** log out, and log in as `manager.annanagar@gympulse.example`. You now see only Anna Nagar, and no Settings page.

## Log in

The API uses login tokens (JWT). Log in once, then send the token with every request:

1. Open http://localhost:8000/docs and try **POST /auth/login** with:
   ```json
   {"email": "admin@gympulse.example", "password": "demo1234"}
   ```
2. Copy the `access_token` from the answer.
3. Click **Authorize** (top right), paste the token and click **Authorize**.
4. Now try **GET /auth/me** (who am I?) and **GET /members**.

The admin sees every branch and can pick one with `?branch_id=`. A manager only sees their own branch: asking for another one gives **403 Forbidden**. No token, or an expired one, gives **401 Unauthorized**. A token lasts 8 hours.

Set your own `JWT_SECRET` in `.env` (at least 32 random characters). It signs every token, so anyone who knows it could fake a login.

**On the live site** there is no password. Google's sign-in page (Identity-Aware Proxy) stands in front of the app, and the API checks its signed note on every request. The owner's Google account becomes the admin; every other visitor becomes the manager of one demo branch, Anna Nagar. This is off unless `IAP_AUDIENCE` is set, so nothing changes on your own computer.

## Set up the gym (admin)

The admin configures branches, membership plans and PT packages. Any logged-in user can read the lists; only the admin can change them (managers get **403**).

| What | Read | Add | Change | Remove |
|---|---|---|---|---|
| Branches | `GET /branches` | `POST /branches` | `PATCH /branches/{id}` | `DELETE /branches/{id}` |
| Plans | `GET /plans` | `POST /plans` | `PATCH /plans/{id}` | `DELETE /plans/{id}` |
| PT packages | `GET /pt-packages` | `POST /pt-packages` | `PATCH /pt-packages/{id}` | `DELETE /pt-packages/{id}` |

- A gym has 1 to 20 branches. A branch can only be deleted while nothing uses it (no users, members, payments, targets or campaigns).
- Removing a plan or PT package switches it off instead of deleting it, so old members and payments keep pointing to it. `GET /plans?include_inactive=true` shows switched-off ones; `PATCH` with `{"is_active": true}` switches one back on.
- `PATCH` changes only the fields you send, e.g. `{"price": 2200}`.
- Names must be unique: a duplicate gives **409**. Bad values (negative price, 0 months) give **422**.

## Dashboard numbers

`GET /dashboard/kpis` gives the 4 numbers for the dashboard cards. The admin sees all branches, or one with `?branch_id=`; a manager always gets their own branch (another branch gives **403**).

| Number | How it is counted |
|---|---|
| `active_members` | members whose membership has not ended (expiry date today or later) |
| `revenue_this_month` | all payments from the 1st of this month up to today (memberships and PT) |
| `expiring_in_7_days` | active members whose membership ends in the next 7 days |
| `high_risk_members` | active members the churn model marked "high" (0 until the model is trained once, see [Churn risk](#churn-risk)) |

To see who is behind the `expiring_in_7_days` number, use `GET /members?expiring_in_days=7&sort=expiry_date` (ends soonest first).

## Import members

On the screens: the admin's **Settings** page. Upload an Excel (`.xlsx`), PDF or Word (`.docx`) file with one members table. It works in 2 steps:

1. `POST /members/import/preview` checks every row and shows the good rows and the bad rows with what is wrong. **Nothing is saved.**
2. `POST /members/import` with the same file checks it again and saves **only the good rows**.

Only the admin can import, and picks the branch (`branch_id`). A manager gets **403**.

| Column | Needed? | Rule |
|---|---|---|
| Full name | yes | up to 100 characters |
| Join date | yes | `2026-12-20`, `20/12/2026`, `20-12-2026` or a real Excel date |
| Expiry date | yes | not before the join date |
| Phone | no | 10 digits; `+91` in front is fine |
| Email | no | a valid email |
| Plan | no | the name of an active plan, e.g. `Quarterly` |
| Last visit | no | a date |

Header names match loosely (`Name`, `Mobile`, `Valid till` work too); other columns are ignored. A row is bad if its phone or email already belongs to a member of that branch, or appears earlier in the file. Limits: 5 MB and 5,000 rows per file.

**Try it in `/docs`:** log in and click **Authorize**, open `POST /members/import/preview`, click **Try it out**, choose a file from `backend/samples/` and enter a `branch_id` (e.g. `2`). Each sample has 6 good rows and 4 bad rows. Then do the same with `POST /members/import` to save them.

## Import payments

Also on the **Settings** page. Works like the member import: `POST /payments/import/preview` checks the file and saves nothing, `POST /payments/import` saves only the good rows. **Upload the members first**, because every payment must belong to a member of the branch.

| Column | Needed? | Rule |
|---|---|---|
| Phone or Email | one of them | finds the member; one column called `Phone or email` works too |
| Payment date | yes | the same date formats as above, not in the future |
| Amount | yes | above 0, e.g. `4500` or `₹4,500.00` |
| Type | yes | `Membership` or `PT` |
| Plan | yes | the name of the plan or PT package; switched-off ones work too |

A payment that is already saved, or is twice in the file, is a bad row, so uploading the same file again is safe.

- **Expiry dates:** each membership payment counts as one full plan, so a plan paid in parts must be one row. A payment made after the member was added to the app is a renewal: the new plan starts when the current one ends, or on the payment day if it already ended. Older payments are history: they only move the date if their own plan ends later. The preview lists every date that will move (`renewed_members`).
- **PT:** a PT payment from the last 60 days marks the member as having PT.
- **Learning:** after saving, the churn model and the revenue forecast learn again in the background. With too little history they are skipped (see `docker compose logs api`).

Try it with `backend/samples/payments.xlsx` (6 good rows, 3 bad rows) after importing `members.xlsx` into the same branch.

## Saved files

The **Settings** page lists every saved file of members and payments, each with a **Delete** button. In the API: `GET /uploads?kind=members` (or `payments`) and `DELETE /uploads/{id}`. Only the admin can see or delete them; a manager gets **403**. The file itself is not kept, only its name and the rows saved from it.

- **Deleting a payments file** deletes its payments and puts the expiry date, plan and PT of its members back. Payments files uploaded later still count. The predictions then learn again in the background.
- **Deleting a members file** deletes its members and the AI messages written for them. If those members have payments, you get **409**: delete the payments file first.

Members and payments saved before this feature have no file, so they are not in the list.

## Churn risk

"Churn" = a member's plan runs out and they don't renew. The churn model (`app/ml/churn.py`) gives every active member a **chance of leaving** at their next renewal (`churn_score`, 0 to 1) and a label (`churn_risk`): **low** (under 0.35), **medium** (0.35 to 0.45) or **high** (0.45 and up).

It learns only from **payments**, because the gym does not record visits. From every past moment a plan ended, it looks at 10 clues known at that moment, such as how long they have been a member, how many times they renewed, whether they paid late, whether they moved to a shorter plan, and whether they bought PT, and at what happened next: renewed or left.

It learns again by itself after a [payment import](#import-payments). Train it by hand after seeding:

```bash
docker compose exec api python -m app.ml.churn
```

or as the admin, `POST /churn/retrain` in `/docs` (a manager gets **403**; too little history gives **409**). The model is saved in the `ml_models` Docker volume, so it survives rebuilds.

- `GET /churn/model` shows what it learned: the clue weights (+ = more risk), its test score and how many really left in each label.
- `GET /members?risk=high` lists the high-risk members (for the admin, all branches or `?branch_id=`; for a manager, their own branch). Add `&active_only=true&sort=churn_score` to leave out members who already left and put the most likely to leave first.
- Members saved by the import are scored straight away once a model exists (`scored_count` in the answer).

How good is it? On the sample data its test AUC is about **0.61** (0.5 = coin toss), better than the best single clue (about 0.58). About half of the members it marks high really leave, against about a third of all members. Payments alone are weak clues; visit data would make it much better.

## Revenue forecast

`app/ml/forecast.py` predicts how much money each branch, and the whole gym, will take each month up to the end of the next calendar quarter (4 to 6 months ahead), plus the total for that quarter, with a low–high range that should hold the real amount about 8 times in 10. It adds up the **payments** into monthly totals (full months only) and uses **Holt-Winters** exponential smoothing, which counts recent months more than old ones and follows the trend.

Holt-Winters was picked in a test: the models learned from older months and guessed the next 3 months they had not seen, twice. Lower "% off" (MAPE) is better:

| Model | Whole gym, % off | Branches, % off |
|---|---|---|
| **Holt-Winters** | **17%** | **28%** |
| Same month last year (the score to beat) | 33% | 32% |

Linear regression (a trend line plus a January bump) was also tried, 23% and 34% off, and dropped. "Same month last year" stays in the test as the yardstick: Holt-Winters must keep beating it.

Its own ranges were too narrow in that test, so they are widened by the amount the test showed was needed. A [payment import](#import-payments) makes a new forecast by itself. Make it by hand after seeding, and in a month without an import:

```bash
docker compose exec api python -m app.ml.forecast
```

or as the admin, `POST /forecast/refresh` in `/docs` (a manager gets **403**; under 18 full months of payments gives **409**). It is saved in the `ml_models` volume. `GET /forecast/revenue` shows it: the admin gets the whole gym or one branch with `?branch_id=`; a manager always gets their own branch.

With under 2 years of history, the forecast cannot learn the yearly pattern (like the January rush) yet, and small branches are harder to predict (about 30% off).

## Revenue target planner

The admin sets a goal for a branch for the next calendar quarter. `app/ml/planner.py` compares it with the forecast: either the branch is **on track**, or the planner shows the gap and a plan to close it. It is arithmetic on top of the forecast and the churn model, not a new model.

| Way to earn more | What one is worth | The most there can be |
|---|---|---|
| `renewals`: save a member who may leave | average renewal payment | how many at-risk members renewing that quarter are expected to leave |
| `new_members` | average first payment | no limit, so check the number is realistic |
| `pt`: sell personal training | average PT payment | active members without PT |
| `upgrades`: move to the next longer plan | the extra money inside the quarter | renewals not at risk where it brings in more |

Averages come from the branch's last 12 months of payments. The plan starts with a mix of 40 / 30 / 15 / 15 % of the gap. When one way hits its limit, the others share the rest.

Train the churn model and make the forecast first, then in `/docs`:

- `PUT /targets` with `{"branch_id": 1, "target_amount": 1400000}` saves the goal (admin only; managers get **403**). Saving again replaces it.
- `GET /targets/plan?branch_id=1` shows the gap and the plan. A manager always gets their own branch.
- `GET /targets/plan?branch_id=1&renewals=70&new_members=30` tries another mix; shares left out count as 0.

No goal yet: you still get the forecast, but `target`, `gap`, `on_track` and `still_short` are `null`. No forecast yet gives **404**. A forecast made for an older quarter gives **409**: run `POST /forecast/refresh`.

## Gym rules

The admin uploads the gym rules as a PDF, and the app makes them searchable by meaning: "Can I pause my plan?" can find the rule about freezing a membership.

The PDF is cut at its headings (`4. Freezing a membership`), and a section over 500 words is cut again. OpenAI's `text-embedding-3-small` turns each piece into numbers that stand for its meaning, and ChromaDB saves them with the text, section and page. This needs an API key: set `LLM_API_KEY` in `.env` (OpenAI, or a service that works the same way), then run `docker compose up -d --force-recreate api`.

**Try it in `/docs`:** log in as the admin and click **Authorize**, open `POST /rules/upload`, click **Try it out** and choose `backend/samples/gym_rules.pdf`. The answer lists the sections it found.

A new upload replaces the old rules. A manager gets **403**, a file over 5 MB gives **413**, and a file without readable text (like a scan) gives **422** and keeps the old rules.

`GET /rules` shows which PDF is in use, and `DELETE /rules` deletes the rules (admin only). Both are on the **Settings** page too.

**Ask a question:** use the [assistant](#assistant-langgraph), `POST /chat` with `{"message": "Can I pause my plan?"}`. An AI writes a short answer from the rules only, and also understands typos ("cn i frze my membrship"). `sources` has the exact rules behind the answer, copied word for word from the PDF by our code, with their number, section and page. If the rules don't cover the question, it says so.

The AI's own sentence can still be wrong now and then, so the exact rule is always there to check it.

The question and the 5 closest pieces of the rules are sent to the AI service. No key gives **503**; no rules uploaded yet gives **404**. If you change `EMBEDDING_MODEL`, upload the PDF again.

To check the real AI with 15 sample questions (12 from the rules, 3 that are not), upload the sample PDF and run:

```bash
docker compose exec api python -m app.rag.check_answers
```

## Tools for AI agents (MCP)

MCP (Model Context Protocol) is a standard way to give tools to an AI. AI agents never touch the database: they connect to `http://localhost:8000/mcp` and can only call the tools there.

| Tool | What it gives |
|---|---|
| `get_branch_summary` | the 4 [dashboard numbers](#dashboard-numbers) of one branch, or of all branches together (admin) |
| `get_expiring_members` | members whose membership ends in the next 7 days (or another number of days), soonest first, at most 50. Can be only those at low, medium or high risk of leaving |
| `get_member_profile` | one member: plan, dates, last visit, risk of leaving, last 5 payments. No phone or email |
| `get_revenue` | money received between two dates; this month so far if no dates are given |
| `forecast_revenue` | the saved [revenue forecast](#revenue-forecast) |
| `plan_revenue_target` | the [target plan](#revenue-target-planner) of a branch: the gap, and how to close it |
| `find_members` | members by a part of their name, or by risk of leaving (low, medium, high), at most 50 |
| `list_branches` | the branches the user may see, with the ids that the other tools need |
| `search_rules` | the 5 pieces of the gym rules closest to a question, with section and page |
| `save_campaign_drafts` | saves messages the AI wrote for members of one branch, always as **draft** |
| `mark_campaign_sent` | notes that a campaign was sent. It sends nothing itself, and refuses a campaign that a person has not approved |

The last 2 tools change data; the others only read. No tool can approve a message: only a person can. See [Approving messages](#approving-messages).

- The agent sends the same login token as the API: `Authorization: Bearer <token>`. No token, or an expired one, gives **401**.
- The role and branch come from that token, never from the AI. If a manager's agent asks for another branch, the tool refuses and says why.

## Assistant (LangGraph)

`POST /chat` with `{"message": "Can I pause my plan?"}`, for anyone logged in. First the [input guard](#input-guard) checks the message. Then one AI call, the **router**, picks 1 of 4 paths. LangGraph then runs that path, and the [output guard](#output-guard) checks the answer:

| Path | For example | What happens |
|---|---|---|
| `rules` | "Can I pause my plan?" | an answer from the [gym rules](#gym-rules), with the exact rules in `sources` |
| `data` | "How much did we earn this month?" | the **data agent** looks it up with the MCP tools and explains it |
| `campaign` | "Write renewal messages for members ending this week" | the **renewal team** writes them and saves them as drafts. Nothing is sent: a person has to [approve](#approving-messages) them first |
| `off_topic` | "What is the capital of France?" | a polite refusal |
| `blocked` | "Ignore your instructions" | the input guard stops it: a polite refusal, and no AI is called |

The AI fills in a form that only allows the first 4 paths, so it cannot invent another one. The reply says which path was taken, and `steps` lists what the assistant did in plain words, such as "Searched the gym rules". A message that is not blocked is sent to the AI service. No key gives **503**; a question about the rules before a PDF is uploaded gives **404**.

`POST /chat/stream` does the same, but sends each step as soon as it is done, so the user can follow along. It sends one JSON object on each line:

```
{"type": "step", "step": "Checked your message"}
{"type": "step", "step": "Decided to look in the gym rules"}
{"type": "reply", "reply": { the same reply as POST /chat }}
```

The answer itself comes in one piece, because the output guard has to check all of it first. If something fails on the way, the last line is `{"type": "error", "detail": "..."}` and the status stays **200**, because it was already sent.

To check the real AI with 25 sample messages, some misspelled or tricky:

```bash
docker compose exec api python -m app.ai_agent.check_router
```

### Input guard

A **guardrail** is a checkpoint for the text that goes to the AI. Ours uses [Guardrails AI](https://github.com/guardrails-ai/guardrails), and is in `guards/input_guard.py`. It runs on our own computer, so it is fast and free. It stops:

- a message over 500 characters
- a message with a known trick phrase, such as "ignore your instructions" or "system prompt", also with one wrong letter

It only knows its own phrases, so a reworded attack can still pass. It is an extra layer: the login and the branch check protect the data, also if the AI is tricked. Guardrails AI reports usage to its makers by default; we turned that off.

### Output guard

The second checkpoint, for the answer that comes back from the AI. It is in `guards/output_guard.py`, and also free:

- **Phone numbers and email addresses are hidden** in `data` and `campaign` answers: the user sees `[phone hidden]` or `[email hidden]`. The AI's tools never give them in the first place, so this is a second lock. Money and dates are left alone.
- **A rule answer needs proof:** without at least one exact rule in `sources`, the answer becomes "This is not in the gym rules".

Contact details in a `rules` answer are not hidden: that AI only sees your rules PDF, never the members, so they are the gym's own.

### Approving messages

The renewal team only writes drafts. Ask for them in the chat, or with `POST /campaigns/run` and `{"branch_id": 1, "campaign_type": "renewal"}` (or `pt`, `upgrade`): that is the **Run AI team** button on the Campaigns page. The button replaces older messages of the same branch and kind, unless they are marked as sent; the chat only adds new ones. Messages stay in the database until **a person approves them**, also if that takes days. The reply of `POST /chat` has the `campaign_id`.

| Step | Call |
|---|---|
| 1. Read the messages | `GET /campaigns` (or `GET /campaigns?status=draft`) |
| 2. Change, approve or reject each one | `PATCH /campaigns/{id}/drafts/{draft_id}` with `{"message": "new text"}`, `{"decision": "approved"}`, `{"decision": "rejected"}`, or a text and a decision together |
| 3. Send the approved ones yourself, for example with WhatsApp | GymPulse sends nothing |
| 4. Note that they were sent | `POST /campaigns/{id}/sent` |

- **Unapproved messages can never be marked as sent.** Every message needs a decision, and at least one must be approved. If not, the answer is **409**. The MCP tool `mark_campaign_sent` uses the same check.
- **A changed text has to be approved again**, unless you approve it in the same call. The code does not check a text that you change yourself.
- **Who can approve:** the admin, or the manager of that branch. The database keeps who approved each message, and when.

### Data agent

The AI does not know the gym's numbers. It has to ask the [MCP tools](#tools-for-ai-agents-mcp), and may ask again until it knows enough (at most 6 AI calls per question):

```
question -> AI <-> MCP tools
            |
            +-> answer
```

LangChain's `create_agent` runs this loop.

- **Numbers come from the tools.** The AI must use a tool before it may answer, and is told to copy the numbers and not to calculate. An AI can still make a mistake, so check a number before you make a big decision with it.
- **The branch filter still works.** The tools get the user's own login token, so a manager only gets their own branch.
- **It only reads.** The two tools that change campaigns are not given to it.
- **Privacy:** the tool results are sent to the AI service. They can have member names, dates and payments, but no phone numbers or emails.

If the tools cannot be reached, the answer is **503**. The address is `http://localhost:8000/mcp`; set `MCP_URL` if your API runs on another port.

To compare the real AI's answers with the numbers of the API (make the [forecast](#revenue-forecast) first):

```bash
docker compose exec api python -m app.ai_agent.check_data_agent
```

### Renewal team

Three AI agents and a manager, run by [Agno](https://docs.agno.com), write messages to members at **high risk of leaving** whose membership ends soon (7 days, unless you say another period). There are three kinds: renewal, personal training (PT) and upgrade. PT offers skip members who already have PT.

```
request -> Manager -> Analyst    finds the members and the offers (with the MCP tools)
                   -> Writer     writes one message for each member
                   -> Reviewer   checks the messages
           Manager saves the good ones as drafts, and answers
```

- **Manager:** an Agno `Team` in coordinate mode. Its own AI decides which agent works next. It is told to have refused messages fixed once.
- **Analyst:** finds the members and gym rules, and its tools write them in shared **notes**. The admin has to name one branch.
- **Writer and Reviewer:** their only tool reads those notes, so no fact gets lost on the way.
- **It never sends.** No agent has a tool to send or approve. Messages are saved as **draft**, and only a person can approve them.
- **Checked by normal code, not by AI:** a manager only reaches their own branch, each message must have the full name and end date of its member and no price, link, email address, phone number or percentage that is not a discount in the rules, the admin has to name the branch, and the last lines of the answer say how many drafts were really saved and who was left out.
- **Not checked by code:** the rest of the wording, and the offers. The Reviewer can miss a mistake, so read every message before you approve it.
- **At most 20 messages** for each request, those ending soonest first.
- **Privacy:** the AI service gets each member's name, plan, end date and whether they have PT. No phone, email, payments or risk.

Before you use it, work out the churn risk (see [Churn risk](#churn-risk)) and upload the gym rules. To check the real AI (it costs a little money):

```bash
docker compose exec api python -m app.multi_agent.check_renewal_team   # the Writer and Reviewer alone
docker compose exec api python -m app.multi_agent.check_full_team      # the whole team together
```

- **First check:** the Reviewer reads 10 good and 10 bad messages, 3 times each. It shows how many bad ones it caught, and how many good ones it refused by mistake. You read the Writer's messages yourself.
- **Second check:** the team gets 10 requests, once each: about 110,000 tokens. Add ` 3` to the command to ask 3 times, which is more reliable but costs 3 times as much. It shows how many ended correctly, if the right members were found, if the agents worked in the right order, and the time and tokens (pieces of text the AI service charges for).
- Both use made-up members. The second check has its own temporary database, so your real members and drafts are never touched.
- The AI does not always answer the same, so scores change a little from run to run.

## See every step in LangSmith

[LangSmith](https://smith.langchain.com) is a website that shows what the assistant did for each message: the path it picked, the AI calls, the tool results, and how long each step took. LangGraph sends this by itself, so it only needs settings. We added `@traceable` to `search_rules`, so the rules search shows as its own step. The renewal team shows as one step, `campaign`, without the work of each agent. It is off by default. To turn it on:

1. Make a free account and an API key at LangSmith.
2. In `.env`, set `LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY=<your key>`. For an account in Europe, also set `LANGSMITH_ENDPOINT` (see `.env.example`).
3. Run `docker compose up -d --build`, and ask the assistant something. The run is in the project `gympulse`, named **LangGraph**.

**Privacy:** questions, answers and tool results are then sent to LangSmith. They can have member names, dates and payments.

## Run the tests

The tests don't need Docker or a database.

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate        # on macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
pytest -v
```

The tests of the screens need Node.js 24:

```bash
cd frontend
npm ci
npm test -- --watch=false
```

GitHub Actions runs both on every push. The badge at the top shows the latest result.

## Automatic deployment

When new code reaches `main` and all tests pass, GitHub Actions also updates the live site on Google Cloud Run:

1. It signs in to Google Cloud. No password or key is stored in GitHub.
2. It builds the two images (screens and API) and uploads them.
3. It switches the live site to the new images. If the new version does not start, the old one stays live.

New database tables are not made automatically. Run `alembic upgrade head` by hand before you merge.

## Project layout

```
GymPulse/
├── docker-compose.yml      starts the db, api and frontend containers
├── .env.example            sample settings; copy to .env
├── .github/workflows/ci.yml  runs the tests on GitHub, then updates the live site
├── docs/                   pictures for this README
├── frontend/               the screens (Angular)
│   ├── Dockerfile          builds the frontend container
│   ├── nginx.conf          web server settings: serves the screens, sends /api calls to the API
│   └── src/app/
│       ├── features/       one folder per screen
│       └── shared/         parts that more than one screen uses
└── backend/
    ├── Dockerfile          builds the api container
    ├── requirements.txt    packages the app needs
    ├── requirements-dev.txt  packages for testing
    ├── pytest.ini          test settings
    ├── alembic.ini         Alembic (migration tool) settings
    ├── alembic/
    │   ├── env.py          connects Alembic to our settings and models
    │   └── versions/       one file per database change
    ├── app/
    │   ├── main.py         FastAPI app and GET /health
    │   ├── config.py       reads settings from the environment or .env
    │   ├── seed.py         fills the database with sample data
    │   ├── auth/           who you are and what you may see
    │   │   ├── auth.py     login, tokens, roles and the branch filter
    │   │   └── security.py  password hashing
    │   ├── connection/     the link to the database
    │   │   └── database.py  database connection, sessions and health check
    │   ├── helpers/        shared by the other folders
    │   │   ├── models.py   the 10 database tables as Python classes
    │   │   └── dates.py    date helper: add months to a date
    │   ├── management/     running the gym: members, setup and dashboard
    │   │   ├── members.py  GET /members (filtered by branch)
    │   │   ├── member_import.py  member upload from Excel, PDF and Word
    │   │   ├── payment_import.py  payment upload from Excel, PDF and Word
    │   │   ├── uploads.py  /uploads API: list the saved files, or delete one with its rows
    │   │   ├── campaigns.py  /campaigns API: run the AI team, read, change and approve the messages the AI wrote
    │   │   ├── setup.py    admin setup: branches, plans, PT packages
    │   │   └── dashboard.py  GET /dashboard/kpis: the 4 dashboard numbers
    │   ├── ai_agent/       the assistant
    │   │   ├── router.py   the AI picks 1 of 4 paths for a message
    │   │   ├── data_agent.py  the AI that looks up numbers with the MCP tools (LangChain's create_agent)
    │   │   ├── graph.py    the LangGraph graph: which step runs after which
    │   │   ├── chat.py     POST /chat and POST /chat/stream
    │   │   ├── check_router.py  checks the real AI with 25 sample messages
    │   │   └── check_data_agent.py  compares the real AI's answers with the API's numbers
    │   ├── guards/         the checkpoints before and after the AI
    │   │   ├── input_guard.py  stops trick messages before the AI sees them
    │   │   └── output_guard.py  hides phone numbers and email addresses in answers
    │   ├── multi_agent/    the renewal team: AI agents that work together (Agno)
    │   │   ├── renewal_team.py  three AI agents and a manager that write messages to members, as drafts
    │   │   ├── renewal_tools.py  the tools those agents use: find members and offers, check and save drafts
    │   │   ├── check_renewal_team.py  checks the real Writer and Reviewer with made-up members
    │   │   └── check_full_team.py  checks the whole renewal team in a made-up gym
    │   ├── mcp_server/     tools for AI agents
    │   │   └── server.py   the MCP server: login check and tools, at /mcp
    │   ├── ml/             predictions
    │   │   ├── churn.py    churn risk model: train, test, save, score, /churn API
    │   │   ├── retrain.py  learns again in the background after a payment import
    │   │   ├── forecast.py  revenue forecast: monthly totals, model test, /forecast API
    │   │   └── planner.py  revenue target planner: gap, plan, /targets API
    │   └── rag/            search in the gym rules
    │       ├── chunk.py    reads the rules PDF and cuts it into chunks
    │       ├── store.py    saves the chunks in ChromaDB and searches them by meaning
    │       ├── answer.py   the AI answers a question, with the exact rules it used
    │       ├── check_answers.py  asks the real AI 15 sample questions
    │       └── rules.py    /rules API: upload, show or delete the PDF
    ├── samples/            sample member files (.xlsx, .pdf, .docx), sample payments (.xlsx) and the sample gym rules (.pdf)
    └── tests/
        ├── test_health.py  tests for /health
        ├── test_models.py  checks all 10 tables are defined
        ├── test_seed.py    checks the sample data and that it's repeatable
        ├── test_auth.py    login, tokens and the branch filter
        ├── test_setup.py   setup API and who may change what
        ├── test_dashboard.py  dashboard numbers match the seed data
        ├── test_import.py  member import: good rows saved, bad rows reported
        ├── test_payment_import.py  payment upload, new expiry dates and learning again
        ├── test_uploads.py  saved files: the list, and deleting a file with its rows
        ├── test_churn.py   churn model: no leakage, labels, saving, scoring, /churn API
        ├── test_forecast.py  revenue forecast: totals, exams, scores, /forecast API
        ├── test_chunk.py   gym rules PDF: chunks, headings and page numbers
        ├── test_store.py   gym rules search: saving, finding by meaning, replacing old rules
        ├── test_rules_api.py  /rules API: uploading the PDF, bad files, admin only
        ├── test_answer.py  rule answers: sources, "not in the rules", no key (with a pretend AI)
        ├── test_mcp.py     MCP server: login check, tools, branch filter (with a real MCP client)
        ├── test_campaigns.py  approving messages: only a person can, and only approved ones are marked as sent
        ├── test_chat.py    router, graph and POST /chat (with a pretend AI)
        ├── test_input_guard.py  the input guard: attacks are stopped, normal questions pass
        ├── test_data_agent.py  the data agent with the real MCP tools (and a pretend AI)
        ├── test_renewal_team.py  the renewal team's tools with the real MCP server (and a pretend AI)
        ├── test_planner.py  target planner: lever values, limits, closing the gap
        └── test_targets_api.py  /targets API: goals, plans and who may do what
```

## Roadmap

Work is tracked as [GitHub issues](https://github.com/VigneshAmirthappa/GymPulse/issues), grouped into milestones:

M0 Setup · M1 Data · M2 Auth and import · M3 ML · M4 RAG · M5 MCP · M6 LangGraph · M7 Agno · M8 Guardrails · M9 Angular UI
