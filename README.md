# DataMind AI (Phase 1: Foundation)

DataMind AI is an AI data analyst platform. Phase 1 implements Supabase authentication, CSV/XLSX upload validation, immutable dataset versioning, metadata & 100-row preview, Postgres & Storage Row Level Security (RLS), and in-memory DuckDB loading.

## Project Structure

```text
.
├── backend/
│   ├── app/
│   │   ├── auth.py              # Supabase JWT verification (JWKS + HS256)
│   │   ├── config.py            # Environment settings
│   │   ├── duckdb_loader.py     # Safe in-memory DuckDB table loader
│   │   ├── main.py              # FastAPI app & CORS
│   │   ├── supabase_client.py   # Per-user RLS-scoped Supabase client
│   │   ├── validation.py        # CSV/XLSX validation, sniffing & metadata
│   │   └── routers/datasets.py  # /datasets CRUD & upload endpoints
│   ├── migrations/
│   │   └── 001_init.sql         # Tables, RLS policies, private Storage bucket
│   ├── tests/                   # Pytest suite
│   ├── .env.example
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── app/                 # /login, /signup, /datasets, /datasets/[id]
│   │   ├── components/          # Navbar & UI primitives
│   │   ├── lib/                 # Supabase clients & FastAPI API client
│   │   └── middleware.ts        # Route protection
│   ├── .env.example
│   └── package.json
└── README.md
```

## Prerequisites

- **Python 3.11+**
- **Node.js 20+** and **npm**
- A **Supabase** project (Auth, Postgres, Storage)

---

## 1. Supabase Setup

1. Create a project in [Supabase](https://supabase.com/).
2. Open the **SQL Editor** in your Supabase dashboard and run `backend/migrations/001_init.sql`.
   This creates:
   - `public.datasets` and `public.dataset_versions` tables with Row Level Security (RLS) policies
   - A private Storage bucket named `datasets` with per-user path policies (`user_id/dataset_id/version_no/filename`)
3. In **Authentication -> Providers -> Email**, ensure Email auth is enabled.
   *(Tip: for local testing, you can disable "Confirm email" so newly signed-up users can log in immediately.)*
4. From **Project Settings -> API**, copy:
   - Project URL (`SUPABASE_URL`)
   - `anon` public key (`SUPABASE_ANON_KEY`)
   - `service_role` key (`SUPABASE_SERVICE_ROLE_KEY`)
   - Legacy JWT Secret (`SUPABASE_JWT_SECRET`, only needed if your project signs tokens with HS256 instead of JWKS ES256/RS256)

---

## 2. Backend Setup & Run

1. Create and activate a Python virtual environment:

   - **Windows (PowerShell):**
     ```powershell
     cd backend
     python -m venv .venv
     .\.venv\Scripts\Activate.ps1
     ```
   - **macOS / Linux:**
     ```bash
     cd backend
     python -m venv .venv
     source .venv/bin/activate
     ```

2. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

3. Create `backend/.env` from `backend/.env.example`:

   - **Windows (PowerShell):**
     ```powershell
     Copy-Item .env.example .env
     ```
   - **macOS / Linux:**
     ```bash
     cp .env.example .env
     ```

   Update `backend/.env` with your Supabase credentials:

   ```env
   SUPABASE_URL=https://your-project-ref.supabase.co
   SUPABASE_ANON_KEY=your-supabase-anon-key
   SUPABASE_SERVICE_ROLE_KEY=your-supabase-service-role-key
   SUPABASE_JWT_SECRET=
   SUPABASE_STORAGE_BUCKET=datasets
   CORS_ORIGINS=http://localhost:3000
   MAX_UPLOAD_MB=50
   ```

4. Start the FastAPI server:

   ```bash
   uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
   ```

   - API base URL: `http://localhost:8000`
   - Health check: `GET http://localhost:8000/health`
   - Interactive docs: `http://localhost:8000/docs`

5. Run backend tests:

   ```bash
   python -m pytest -v
   ```

---

## 3. Frontend Setup & Run

Open a second terminal:

1. Install dependencies:

   ```bash
   cd frontend
   npm install
   ```

2. Create `frontend/.env.local` from `frontend/.env.example`:

   - **Windows (PowerShell):**
     ```powershell
     Copy-Item .env.example .env.local
     ```
   - **macOS / Linux:**
     ```bash
     cp .env.example .env.local
     ```

   Update `frontend/.env.local`:

   ```env
   NEXT_PUBLIC_SUPABASE_URL=https://your-project-ref.supabase.co
   NEXT_PUBLIC_SUPABASE_ANON_KEY=your-supabase-anon-key
   NEXT_PUBLIC_API_URL=http://localhost:8000
   ```

3. Start the Next.js development server:

   ```bash
   npm run dev
   ```

   Open [http://localhost:3000](http://localhost:3000) in your browser.

4. Other frontend commands:

   ```bash
   npm run build   # Production build
   npm run start   # Serve production build
   npm run lint    # Run ESLint
   ```

---

## API Endpoints (All require `Authorization: Bearer <supabase_jwt>`)

- `POST /datasets` — Upload `.csv` or `.xlsx` (max 50 MB); creates dataset + v1, or a new immutable version if `dataset_id` is passed
- `GET /datasets` — List datasets owned by the authenticated user
- `GET /datasets/{id}` — Dataset metadata, version list, and first 100 rows preview (`?version_no=` optional)
- `PATCH /datasets/{id}` — Rename a dataset (`{"name": "..."}`)
- `DELETE /datasets/{id}` — Delete a dataset, its versions, and its stored files
