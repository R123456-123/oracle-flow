# Oracle Flow

Oracle Flow estimates a Pune property's value from recent, user-provided comparable sales. The main demo is a transparent calculator: it shows which sales matched, which were excluded, and how the estimate was calculated. It does not invent or independently verify sale data.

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
    Mode -->|Gemini AI| Guardrails[Input heuristics<br/>conditional injection classifier<br/>out-of-domain check]
    Guardrails -->|Safe| Gemini[Gemini selects an estimate<br/>within the evidence range]
    Guardrails -->|Rejected| Refusal[Return validation error]
    Formula --> Result[Return estimate and matched evidence]
    Gemini --> Result
    Insufficient --> Result
    Result --> UI

    subgraph Legacy["Separate optional workflow — not connected to the web UI"]
        Evaluate[POST /api/v1/evaluate] --> Graph[LangGraph actor, judge,<br/>and output guardrails]
        Graph --> GeminiLegacy[Gemini valuation<br/>without comparable-sale evidence]
        Evaluate --> PostgreSQL[(PostgreSQL<br/>persisted evaluation history)]
    end
```

In Gemini mode, only matched sale dates, areas, and prices are passed to Gemini; CSV source references are excluded. Both comparable-sales modes are stateless and do not require PostgreSQL.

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

The comparable-sales formula works without a key or database. Gemini mode requires `GEMINI_API_KEY` but works without PostgreSQL; it sends the property details and matched sale dates, areas, and prices to Google Gemini, not the CSV source references. `/health/ready` reports whether the optional database is available.

To run the optional database-backed features using Docker Desktop instead, start the API and PostgreSQL with `docker compose up --build`.

## Deploy the API to Render

For a Render Python web service, use the repository root as the root directory and set:

- **Build command:** `pip install .`
- **Start command:** `cd backend && python -m uvicorn main:app --host 0.0.0.0 --port $PORT`
- **Health check path:** `/health`

The root `.python-version` pins Python 3.12.10, matching the version required by `pyproject.toml`. Do not use `pip install -r requirements.txt`; this project declares dependencies in `pyproject.toml`.

Set `GEMINI_API_KEY` in Render's environment variables to enable Gemini mode. If the frontend is hosted separately, also set `CORS_ORIGINS` to its exact HTTPS origin and configure the frontend's `NEXT_PUBLIC_API_BASE_URL` to the Render API URL. The comparable-sales and Gemini comparable-sales endpoints do not require PostgreSQL; the legacy evaluation-history endpoints do.

## Use the calculator

Enter the target property's locality, type, and area, then upload a CSV. Required columns are `locality`, `property_type`, `area_sqft`, `sale_price_inr`, and `sold_on`; `source_reference` is optional. Download the [blank CSV template](frontend/public/comparable-sales-template.csv) or the [Pune example dataset](frontend/public/pune-comparable-sales-example.csv). The example contains test data only; source references and prices have not been independently verified and should not be presented as real transaction evidence in an interview.

The calculator matches locality and property type without case or whitespace differences, and excludes sales older than 730 days or dated in the future. It needs at least three matching sales. The estimate uses the median sale price per square foot; the range uses the inclusive 25th and 75th percentiles. It makes no adjustments for age, condition, floor, or amenities. Comparable data is submitted with the request and is not saved by this calculator.

## AI estimate and optional experimental workflow

Select **Gemini AI** in the web app to request an estimate using the same matched sales as evidence. Python filters the sales and calculates a reproducible percentile range; Gemini chooses a point estimate within that range and explains its reasoning. The model's confidence is self-reported, not calibrated. Property details and matched sale dates, areas, and prices are sent to Google Gemini; source references are not. Data is user-provided and not independently verified.

The separate `POST /api/v1/evaluate` endpoint runs the experimental Gemini/LangGraph valuation workflow using property details without comparable-sale evidence. It requires `GEMINI_API_KEY` and PostgreSQL for persisted evaluation history. The safety-evaluation reporting endpoints also require the database.

## Tech stack

- **Web app:** Next.js, React, TypeScript, and Tailwind CSS. It reads a CSV, collects the target property, and displays the API result.
- **Calculator API:** Python, FastAPI, and Pydantic validate requests; SlowAPI limits requests; the calculator uses the submitted comparable sales.
- **AI estimate:** Gemini with LangChain structured output, using matched comparable sales supplied by the user.
- **Experimental AI workflow:** Gemini with LangGraph and LangChain Core. Guardrails screen inputs and validate model output.
- **Database:** PostgreSQL with SQLAlchemy and Alembic for the optional evaluation history and report endpoints. Comparable-sales requests are not stored.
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
