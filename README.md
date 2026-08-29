# Kirana_Books

Bilingual kirana billing for shop owner and staff (inventory, bills, daily sales).

**Live site (intended):** [https://bhartiyamasalacentre.com](https://bhartiyamasalacentre.com)

Staff should use that domain, not the Emergent lab URL `desi-retail-app.preview.emergentagent.com`.

## Production (Render + MongoDB Atlas)

The app is one Docker image: React is built with an empty `REACT_APP_BACKEND_URL` so the browser calls `/api` on the same host. FastAPI serves the SPA and the API. That avoids CORS/cookie issues.

### 1. MongoDB Atlas (free M0)

1. Create a cluster (Mumbai / Singapore if offered). Confirm it is **not paused**.
2. Database Access: a database user whose password matches `MONGO_URL`. URL-encode special characters in the password (`@` → `%40`, `/` → `%2F`, `#` → `%23`).
3. Network Access: allow `0.0.0.0/0` (Render egress IPs are not a single address). Restricting to a laptop IP will fail on Render.
4. Copy the `mongodb+srv://...` URI. Database name: `kirana`. SRV already uses TLS; optional query params: `tls=true` (and `retryWrites=true&w=majority`). The app also sets `tlsCAFile` from certifi in code.

### 2. Render web service

1. Sign up at [render.com](https://render.com) (Starter plan stays awake; free web services sleep).
2. **New → Blueprint** and select `https://github.com/NilayParikh33/Kirana_Books` (`main` or `Dev`).
3. Set env vars that Blueprint marks as unsynced:
   - `MONGO_URL` — Atlas URI
   - `GEMINI_API_KEY` — Photo→Bill photos/PDFs and Voice add (see Gemini steps below)
   - `JWT_SECRET` — Render can auto-generate
   - Optional: `OPENAI_API_KEY` if you prefer OpenAI; `EMERGENT_LLM_KEY` only if you still have one
4. After first deploy, copy **Deploy Hook** (Service → Settings) into GitHub:
   - Repo → Settings → Secrets and variables → Actions
   - Secret name: `RENDER_DEPLOY_HOOK`
   - Value: the hook URL  
   Pushes to `main` and `Dev` then trigger a new deploy.

### 3. Custom domain at Render

1. Render service → **Settings → Custom Domains**
2. Add `bhartiyamasalacentre.com` and `www.bhartiyamasalacentre.com`
3. Render shows the hostname to CNAME to (example: `kirana-books.onrender.com`) and sometimes A/AAAA for the apex. Use **exactly** what Render displays.

### 4. DNS at Spaceship (`bhartiyamasalacentre.com`)

Until these records exist **and** Render shows the domain as verified, the shop URL will not serve this app.

Typical pattern (replace the Render target with the one from the dashboard):

| Type | Host | Value | TTL |
|------|------|--------|-----|
| CNAME | `www` | `kirana-books.onrender.com` (Render’s target) | Auto |
| ALIAS / ANAME / CNAME flattening | `@` | same Render target | Auto |

If Spaceship has no ALIAS for `@`, use the **A** (and **AAAA** if given) records Render lists for the apex.

Remove any old A records that point at a parking page or Emergent.

SSL: Render issues Let’s Encrypt after DNS verifies. Wait for “Certificate issued”.

### 5. GitHub secrets (no secrets in git)

| Secret | Required | Purpose |
|--------|----------|---------|
| `RENDER_DEPLOY_HOOK` | Yes, for auto-deploy | POST on every push to `main`/`Dev` |

No `RAILWAY_TOKEN` — this path uses Render, not Railway.

### Env vars on the host

| Variable | Example |
|----------|---------|
| `MONGO_URL` | Atlas connection string |
| `DB_NAME` | `kirana` |
| `JWT_SECRET` | long random string |
| `CORS_ORIGINS` | `https://bhartiyamasalacentre.com,https://www.bhartiyamasalacentre.com` |
| `GEMINI_API_KEY` | Photo→Bill images/PDFs + Voice add (preferred) |
| `OPENAI_API_KEY` | same features if Gemini is not set |
| `EMERGENT_LLM_KEY` | optional fallback only |
| `FRONTEND_BUILD_DIR` | `/app/frontend/build` (set in image) |
| `PORT` | set by Render |

**Photo→Bill photos/PDFs and Voice add** need one of `GEMINI_API_KEY`, `OPENAI_API_KEY`, or `EMERGENT_LLM_KEY`. Manual billing, inventory, CSV/Excel/DOCX Photo→Bill, and PDFs of bills **do not**.

#### Gemini key (usually cheapest in India)

1. Open [Google AI Studio](https://aistudio.google.com/apikey) and sign in with a Google account.
2. Click **Create API key** (a free-tier key is enough to start).
3. Copy the key (starts with `AIza…`). Never commit it to git.
4. Render → your web service → **Environment** → add `GEMINI_API_KEY` → paste → **Save Changes** (this redeploys).

#### OpenAI key (optional alternative)

1. [platform.openai.com/api-keys](https://platform.openai.com/api-keys) → Create new secret key.
2. Set `OPENAI_API_KEY` on Render the same way. Used only if `GEMINI_API_KEY` is empty.

Do not set `REACT_APP_BACKEND_URL` in the Docker build (it is empty so the UI uses `/api` on this domain).

### What we cannot do from this repo

- Log into Spaceship or Render for you
- Click Emergent Republish / Link Domain
- Create the Atlas cluster or paste secrets

Live traffic works only after: Atlas + Render env vars + DNS + TLS.

## Local run

Backend: `MONGO_URL`, `DB_NAME`, `JWT_SECRET` in `backend/.env`, then `uvicorn server:app` from `backend/`. Add `GEMINI_API_KEY` locally if you want photo/voice.

Frontend: `cd frontend && npm install && npm start`. Optionally `REACT_APP_BACKEND_URL=http://127.0.0.1:8000`.
