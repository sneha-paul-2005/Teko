# Teko

Failed-payment recovery platform for any website. Pipeline: Diagnosis -> Policy -> Action -> Audit.

Built with free tools only.

## Quick start (Step 0)

1. Copy `.env.example` to `.env`
2. Start Postgres: `docker compose up -d`
3. Install backend deps: `cd backend && pip install -r requirements.txt`
4. Run the API: `uvicorn app.main:app --reload`
5. Open http://localhost:8000/health and http://localhost:8000/docs
6. Run tests: `pytest`

## Layout

- `backend/app/core` config, database, security
- `backend/app/api` HTTP routes (health, webhooks, events)
- `backend/app/models` database tables
- `backend/app/schemas` request and response shapes
- `backend/app/pipeline` diagnosis, policy, executor, auditor
- `backend/app/services` LLM, email, Razorpay wrappers
- `backend/app/workers` scheduler for delayed retries and reminders (APScheduler)
- `backend/app/simulator` fake failure generator
- `frontend` merchant dashboard (later)
- `docs` architecture notes

## Free stack

FastAPI, SQLAlchemy, Alembic, PostgreSQL (Docker locally, Neon or Supabase free tier when deployed),
APScheduler, Groq free tier (Gemini free tier as fallback), Razorpay test mode,
Brevo or Resend free tier for email, own JWT login, Vercel or Netlify for the frontend,
Render free tier for the backend, Sentry free plan.
