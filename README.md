# Kirana_Books

Bilingual kirana billing for shop owner and staff (inventory, bills, daily sales).

**Live site (intended):** [https://bhartiyamasalacentre.com](https://bhartiyamasalacentre.com)

Staff should use that domain, not the Emergent lab URL `desi-retail-app.preview.emergentagent.com`.

## Production (Render + MongoDB Atlas)

The app is one Docker image: React is built with an empty `REACT_APP_BACKEND_URL` so the browser calls `/api` on the same host. FastAPI serves the SPA and the API. That avoids CORS/cookie issues.

### 1. MongoDB Atlas (free M0)

1. Create a cluster (Mumbai / Singapore if offered).
2. Database Access: a user with a strong password.
3. Network Access: allow `0.0.0.0/0` (Render egress IPs are not a single address).
4. Copy the `mongodb+srv://...` URI. Database name: `kirana`.

### 2. Render web service

1. Sign up at [render.com](https://render.com) (Starter plan stays awake; free web services sleep).
2. **New → Blueprint** and select `https://github.com/NilayParikh33/Kirana_Books` (`main` or `Dev`).
3. Set env vars that Blueprint marks as unsynced:
   - `MONGO_URL` — Atlas URI
   - `EMERGENT_LLM_KEY` — only if photo-to-bill / voice should work (same key as Emergent)
   - `JWT_SECRET` — Render can auto-generate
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
| `EMERGENT_LLM_KEY` | optional, photo/voice |
| `FRONTEND_BUILD_DIR` | `/app/frontend/build` (set in image) |
| `PORT` | set by Render |

Do not set `REACT_APP_BACKEND_URL` in the Docker build (it is empty so the UI uses `/api` on this domain).

### What we cannot do from this repo

- Log into Spaceship or Render for you
- Click Emergent Republish / Link Domain
- Create the Atlas cluster or paste secrets

Live traffic works only after: Atlas + Render env vars + DNS + TLS.

## Local run

Backend: `MONGO_URL`, `DB_NAME`, `JWT_SECRET` in `backend/.env`, then `uvicorn server:app` from `backend/`.

Frontend: `cd frontend && npm install && npm start`. Optionally `REACT_APP_BACKEND_URL=http://127.0.0.1:8000`.
