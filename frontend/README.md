# DataMind AI — Frontend

Next.js (App Router) + TypeScript + Tailwind CSS frontend for **DataMind AI (Phase 1: Foundation)**.

For full project setup (including Supabase SQL migration and FastAPI backend), see the root [README.md](../README.md).

## Prerequisites

- Node.js 20+ and npm
- Running FastAPI backend (default: `http://localhost:8000`)
- Supabase project configured with `backend/migrations/001_init.sql`

## Setup & Run

1. Install dependencies:

   ```bash
   cd frontend
   npm install
   ```

2. Create `.env.local` from `.env.example`:

   - **Windows (PowerShell):**
     ```powershell
     Copy-Item .env.example .env.local
     ```
   - **macOS / Linux:**
     ```bash
     cp .env.example .env.local
     ```

3. Fill in `frontend/.env.local`:

   ```env
   NEXT_PUBLIC_SUPABASE_URL=https://your-project-ref.supabase.co
   NEXT_PUBLIC_SUPABASE_ANON_KEY=your-supabase-anon-key
   NEXT_PUBLIC_API_URL=http://localhost:8000
   ```

4. Start the development server:

   ```bash
   npm run dev
   ```

   Open [http://localhost:3000](http://localhost:3000).

## Other Commands

- **Production build:**
  ```bash
  npm run build
  ```
- **Start production server:**
  ```bash
  npm run start
  ```
- **Lint:**
  ```bash
  npm run lint
  ```

## Pages (Phase 1)

- `/login` — Email/password login via Supabase Auth
- `/signup` — Account registration via Supabase Auth
- `/datasets` — Protected page with CSV/XLSX upload dropzone (max 50 MB) and dataset list (rename, delete)
- `/datasets/[id]` — Protected dataset detail page with metadata, version selector, new-version upload, schema, and 100-row preview table
