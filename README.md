# DataMind AI (Phase 1: Foundation)

DataMind AI is an AI data analyst platform. Phase 1 implements authentication, dataset upload (CSV/XLSX), immutable dataset versioning, metadata & 100-row preview, Row Level Security (RLS), and in-memory DuckDB loading.

## Prerequisites

- Python 3.11+
- Node.js 20+ and npm
- A Supabase project (Auth, Postgres, Storage)

## 1. Supabase Setup

1. Create a project in [Supabase](https://supabase.com/).
2. Open the **SQL Editor** in your Supabase dashboard and run `backend/migrations/001_init.sql`.
   This creates:
   - `public.datasets` and `public.dataset_versions` tables with Row Level Security (RLS) policies
   - A private Storage bucket named `datasets` with per-user path policies (`user_id/dataset_id/version_no/filename`)
3. In **Authentication -> Providers -> Email**, ensure Email auth is enabled. (For local testing, you may disable "Confirm email" if you want immediate login after signup.)

## 2. Backend Setup

```bash
cd backend
python -m venv .venv
```

Activate the virtual environment:

- **Windows (PowerShell):**
  ```powershell
  .\.venv\Scripts\Activate.ps1
  ```
- **macOS / Linux:**
  ```bash
  source .venv/bin/activate
  ```

Install dependencies and configure environment variables:

```bash
pip install -r requirements.txt
cp .env.example .env
```

Edit `backend/.env` with your Supabase URL, anon key, service role key, and (if your project uses HS256) JWT secret.

Run the FastAPI server:

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Run backend tests:

```bash
pytest
```

## 3. Frontend Setup

```bash
cd frontend
npm install
cp .env.example .env.local
```

Edit `frontend/.env.local` with your `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`, and `NEXT_PUBLIC_API_URL=http://localhost:8000`.

Run the Next.js dev server:

```bash
npm run dev
```

Open [http://localhost:3000](http://localhost:3000) in your browser.
