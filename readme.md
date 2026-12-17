# Oracle Flow

Oracle Flow estimates a Pune property's value from recent, user-provided comparable sales. Its two web-app methods have distinct paths: a deterministic calculator and a Gemini-backed LangGraph evaluation. Both start with the same inspectable matched sales; AI evaluations are validated and saved to PostgreSQL.

## Architecture

```mermaid
flowchart TD
    User[User] --> UI[Next.js app<br/>CSV upload and method choice]
    UI --> API[FastAPI]
    API --> Match[Validate and match recent sales<br/>same locality and property type]
    Match --> Enough{At least 3 matched sales?}
    Enough -->|No| Insufficient[Return insufficient-data result]
    Enough -->|Yes| Mode{Selected method}
    Mode -->|Comparable sales| Formula[Calculate median estimate<br/>and inclusive Q1-Q3 range]
    Mode -->|LangGraph + Gemini| Graph[LangGraph orchestration]
    Graph --> Heuristics[Input heuristics<br/>injection classifier<br/>out-of-domain check]
    Heuristics --> Actor[Actor drafts valuation]
    Actor --> Judge[Judge reviews draft]
    Judge --> Validator[Output and evidence validation]
    Actor <-->|Structured model calls| Gemini[Google Gemini]
    Judge <-->|Structured model calls| Gemini
    Validator -->|Valid| Save[Persist evaluation]
    Save --> DB[(PostgreSQL)]
    Validator -->|Rejected| Refusal[Return validation error]
    Formula --> Result[Return estimate and matched evidence]
    Save --> Result
    Insufficient --> Result
    Result --> UI
```

In AI mode, only the target details and matched sale dates, areas, and prices are sent to Gemini and stored with the evaluation; CSV source references are excluded. PostgreSQL backs persisted AI evaluation history. The deterministic calculator remains stateless and does not require PostgreSQL.

## Run locally on Windows (no Docker)

The comparable-sales demo needs only Python 3.12 and Node.js. It does not need Docker, PostgreSQL, environment files, or a Gemini API key. The commands below use the included `.venv312` environment. If you have not installed the Python dependencies yet, create an environment and install them once:

```powershell
py -3.12 -m venv .venv312
.\.venv312\Scripts\python.exe -m pip install -e .
```

To use Gemini mode, set your key in the first PowerShell window before starting the API. Skip this step for formula mode:

```powershell
$env:GEMINI_API_KEY = "your-gemini-api-key"
```

In the first PowerShell window, from the project root, start the API:

```powershell
$env:PYTHONPATH = "backend"
.\.venv312\Scripts\python.exe -m uvicorn main:app --reload
```

In a second PowerShell window, start the web app:

```powershell
Set-Location frontend
npm run dev
```

If frontend dependencies have not been installed, run `npm ci` in `frontend` once before `npm run dev`. Open [http://localhost:3000](http://localhost:3000). The API is at [http://localhost:8000](http://localhost:8000), with interactive docs at [http://localhost:8000/docs](http://localhost:8000/docs). Stop each server with `Ctrl+C`.

The comparable-sales formula works without a key or database. The web app's AI mode requires `GEMINI_API_KEY` and a PostgreSQL `DATABASE_URL`; it sends the property details and matched sale dates, areas, and prices to Google Gemini and saves the evaluation in PostgreSQL. Source references are excluded. Run database migrations before using AI mode:

```powershell
.\.venv312\Scripts\python.exe -m alembic upgrade head
```

Set `DATABASE_URL` to a SQLAlchemy async URL (`postgresql+asyncpg://...`) and `GEMINI_API_KEY` in the API environment. You can use a managed PostgreSQL service without Docker; run the migration command after that database is reachable. Docker Compose applies migrations when its backend starts. `/health/ready` reports whether the database connection is available.

To run PostgreSQL locally with Docker Desktop, start the services with `docker compose up --build`.

## Deploy the API to Render

For a Render Python web service, use the repository root as the root directory and set:

- **Build command:** `pip install .`
- **Start command:** `if [ -n "$DATABASE_URL" ]; then python -m alembic upgrade head; fi; cd backend && python -m uvicorn main:app --host 0.0.0.0 --port $PORT`
- **Health check path:** `/health`

The root `.python-version` pins Python 3.12.10, matching the version required by `pyproject.toml`. Do not use `pip install -r requirements.txt`; this project declares dependencies in `pyproject.toml`.

Configure `GEMINI_API_KEY` and a PostgreSQL `DATABASE_URL` in Render's environment variables to enable AI mode. The URL must use the `postgresql+asyncpg://` scheme. When `DATABASE_URL` is set, the start command applies Alembic migrations before starting the API; without it, the API can still serve database-free deterministic estimates. If the frontend is hosted separately, set `CORS_ORIGINS` to its exact HTTPS origin and configure the frontend's `NEXT_PUBLIC_API_BASE_URL` to the Render API URL. The AI workflow and evaluation-history endpoints require PostgreSQL.

## Use the calculator

Enter the target property's locality, type, and area, then upload a CSV. Required columns are `locality`, `property_type`, `area_sqft`, `sale_price_inr`, and `sold_on`; `source_reference` is optional. Download the [blank CSV template](frontend/public/comparable-sales-template.csv) or the [Pune example dataset](frontend/public/pune-comparable-sales-example.csv). The example contains test data only; source references and prices have not been independently verified and should not be presented as real transaction evidence in an interview.

The calculator matches locality and property type without case or whitespace differences, and excludes sales older than 730 days or dated in the future. It needs at least three matching sales. The estimate uses the median sale price per square foot; the range uses the inclusive 25th and 75th percentiles. It makes no adjustments for age, condition, floor, or amenities. Comparable data is submitted with the request and is not saved by this calculator.

## AI workflow in the web app

Select **LangGraph + Gemini** in the web app to run the multi-step AI workflow on the same matched sales. LangGraph coordinates input guardrails, an actor draft, a judge review, and output validation; Gemini supplies the structured model responses. The market-value range must stay within the deterministic evidence range. The result and matched sale facts are saved to PostgreSQL, and the UI displays the evaluation run ID. Confidence is model self-assessed, not calibrated. Source references are not sent to Gemini or stored. Data is user-provided and not independently verified.

The API-only `POST /api/v1/evaluate` endpoint also runs the LangGraph workflow for callers that provide property details directly. The web app's AI mode uses `POST /api/v1/ai-comparable-estimates`, which additionally supplies matched comparable-sale evidence. Both paths use Gemini and persist their evaluation records in PostgreSQL.

## Tech stack

- **Web app:** Next.js, React, TypeScript, and Tailwind CSS. It reads a CSV, collects the target property, and displays the API result.
- **Calculator API:** Python, FastAPI, and Pydantic validate requests; SlowAPI limits requests; the calculator uses the submitted comparable sales.
- **AI estimate:** LangGraph coordinates guardrails, actor/judge evaluation, and output validation; Gemini with LangChain structured output provides model responses.
- **Database:** PostgreSQL with SQLAlchemy and Alembic persists AI evaluation inputs/results and serves evaluation history. Comparable sales in deterministic mode are not stored.
- **Run and check:** Uvicorn starts the API and npm starts the web app; Docker Compose is optional for PostgreSQL-backed features. Pytest, Ruff, mypy, and Vitest support development; GitHub Actions runs CI.

## Development checks

Create a local Python environment and install the project tools:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

Run backend tests and lint checks:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check backend
.\.venv\Scripts\python.exe -m ruff format --check backend
.\.venv\Scripts\python.exe -m mypy
```

Run frontend checks from `frontend`:

```powershell
npm test
npm run lint
npm run build
```

The offline safety evaluation does not need Gemini. From the project root in PowerShell:

```powershell
$env:PYTHONPATH = "backend"
.\.venv\Scripts\python.exe -m evals.run_evals --offline --report backend/evals/eval_report.json
```
