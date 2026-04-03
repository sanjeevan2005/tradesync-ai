# Complete TradeSync AI Hosting & Deployment Guide

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                     Production Deployment                       │
├─────────────────────────────────────────────────────────────────┤
│                                                                   │
│  FRONTEND (Vercel)      BACKEND (Railway/Render)    DATABASE     │
│  ─────────────────      ──────────────────────      ─────────    │
│  Next.js/React          FastAPI + uvicorn          PostgreSQL    │
│  TailwindCSS            Python 3.13                (Supabase)    │
│  https://app.url        https://api.url            Managed       │
│                                                                   │
└─────────────────────────────────────────────────────────────────┘
```

---

## Phase 1: Pre-Deployment Setup

### 1.1 Create GitHub Repositories

**Frontend Repository:**
```bash
cd tradesync-frontend-main
git init
git add .
git commit -m "Initial frontend commit: React + Vite + TailwindCSS"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/tradesync-frontend.git
git push -u origin main
```

**Backend Repository:**
```bash
cd ../backend
git init
git add .
git commit -m "Initial backend commit: FastAPI + LangGraph"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/tradesync-backend.git
git push -u origin main
```

### 1.2 Set Up Supabase PostgreSQL Database

1. Go to [supabase.com](https://supabase.com) and sign in
2. Click **"New Project"**
3. Fill in:
   - **Project Name:** `tradesync-prod`
   - **Database Password:** Generate strong password (copy securely)
   - **Region:** Choose closest to users
4. Click **"Create new project"** (wait 2-5 minutes)
5. In **Settings → Database**, copy the connection string:
   ```
   postgresql://postgres:[PASSWORD]@db.[ID].supabase.co:5432/postgres
   ```
6. Rename `postgres` database to `tradesync_db`:
   - Go to **SQL Editor**
   - Run: `ALTER DATABASE postgres RENAME TO tradesync_db;`
7. Save the full `DATABASE_URL` for later

### 1.3 Generate Required Secrets

**JWT Secret (32+ characters):**
```bash
openssl rand -hex 32
# Example output: a3f8e2c1b9d4e7a6f1c3b8e2a5d9f4c7b1e6a3d8f2c5e9b4a7d1e8f3c6b9a0
```

**OpenAI API Key:**
- Visit [platform.openai.com/api-keys](https://platform.openai.com/api-keys)
- Click **"Create new secret key"**
- Name it `TradeSync Prod`
- Copy: `sk-...` (save securely)

**Email Credentials (Optional - only if using email feature):**
- Gmail: [Create App Password](https://myaccount.google.com/apppasswords)
- Copy email and app-specific password

---

## Phase 2: Deploy Backend to Railway

### 2.1 Connect GitHub to Railway

1. Go to [railway.app](https://railway.app)
2. Sign in with GitHub
3. Click **"New Project"** → **"Deploy from GitHub repo"**
4. Select your **tradesync-backend** repository
5. Choose branch: **main**
6. Click **"Deploy now"**

### 2.2 Configure Environment Variables in Railway

1. After deployment starts, go to **Project Settings**
2. Click **"Variables"** tab
3. Add all variables:

| Variable | Value | Source |
|----------|-------|--------|
| `DATABASE_URL` | `postgresql://postgres:[PASSWORD]@db.[ID].supabase.co:5432/tradesync_db` | Supabase step 1.2 |
| `JWT_SECRET` | `a3f8e2c1b9d4e7a6f1c3b8e2a5d9f4c7...` | Secrets step 1.3 |
| `OPENAI_API_KEY` | `sk-proj-...` | OpenAI step 1.3 |
| `SMTP_HOST` | `smtp.gmail.com` | (optional) |
| `SMTP_PORT` | `587` | (optional) |
| `SMTP_USERNAME` | `your-email@gmail.com` | (optional) |
| `SMTP_PASSWORD` | `app-specific-password` | (optional) |
| `PORT` | `8001` | Fixed |
| `HOST` | `0.0.0.0` | Fixed |
| `PYTHONUNBUFFERED` | `1` | Fixed |

4. Click **"Deploy"** to apply variables

### 2.3 Wait for Successful Deployment

- Watch the **Deployment** tab in Railway
- When you see ✅ **"Deployment successful"**, note the public URL:
  ```
  https://tradesync-backend-prod-[random].up.railway.app
  ```
- Copy this URL (you'll need it for frontend)

### 2.4 Verify Backend Health

```bash
curl https://tradesync-backend-prod-[random].up.railway.app/health
# Should return: {"status":"ok"}
```

If health endpoint returns 404, add it to `backend/api_server.py`:
```python
@app.get("/health")
def health_check():
    return {"status": "ok"}
```

---

## Phase 3: Deploy Frontend to Vercel

### 3.1 Connect GitHub to Vercel

1. Go to [vercel.com](https://vercel.com)
2. Sign in with GitHub
3. Click **"Add New..."** → **"Project"**
4. Import your **tradesync-frontend** repository
5. Select:
   - **Framework:** Vite
   - **Root Directory:** `./` (default)
   - **Build Command:** `npm run build`
   - **Output Directory:** `dist`

### 3.2 Configure Environment Variables in Vercel

1. Before deploying, go to **Settings → Environment Variables**
2. Add variable:

| Variable | Value |
|----------|-------|
| `VITE_API_BASE_URL` | `https://tradesync-backend-prod-[random].up.railway.app/api/v1` |

3. Click **"Deploy"** to start build

### 3.3 Wait for Frontend Deployment

- Watch the build logs
- When you see ✅ **"Deployment complete"**, your app is live at:
  ```
  https://tradesync-[random].vercel.app
  ```

### 3.4 Add Frontend Domain to Backend CORS

Go back to **Railway → Project Settings → Variables**:

| Variable | Value |
|----------|-------|
| `ALLOWED_ORIGINS` | `https://tradesync-[random].vercel.app` |

- Click **"Deploy"** to apply the change

---

## Phase 4: End-to-End Testing

### 4.1 Test Frontend Access

```bash
# Visit the frontend URL in browser
https://tradesync-[random].vercel.app

# You should see the login page
```

### 4.2 Test Login

Use demo credentials:
- **Email:** `client.demo@example.com`
- **Password:** `client123`
- **Role:** Client

Expected result: Logged in successfully, can see dashboard.

### 4.3 Test API Connectivity

Open browser developer tools **F12 → Network** and:

1. Click **"New Shipment"** (or any page action)
2. Look for API request to `/api/v1/shipments` (or similar)
3. Expected: **Status 200** (or 400-500 from business logic, not network error)
4. If **CORS error** (status 0), check `ALLOWED_ORIGINS` in Railway

### 4.4 Test Full Workflow

1. **Login** → Should see demo data (synthetic rows seeded in SQL)
2. **Create Shipment** → Upload invoice PDF → Should succeed (status 200)
3. **View Dashboard** → Stats should update with new shipment
4. **Filter/Search** → Should work instantly
5. **Logout** → Should redirect to login

---

## Phase 5: Custom Domain Setup (Optional)

### 5.1 For Frontend (Vercel)

1. Go to **Vercel Project → Settings → Domains**
2. Click **"Add Domain"**
3. Enter: `app.yourdomain.com`
4. Follow DNS setup instructions:
   - Add CNAME record pointing to Vercel
   - Wait 24-48 hours for propagation

### 5.2 For Backend (Railway)

1. Go to **Railway Project → Settings → Domains**
2. Click **"Add Domain"**
3. Enter: `api.yourdomain.com`
4. Follow DNS setup instructions
5. Update Vercel `VITE_API_BASE_URL` to:
   ```
   https://api.yourdomain.com/api/v1
   ```

---

## Phase 6: Production Hardening Checklist

### Security
- [ ] JWT_SECRET is 32+ characters and truly random
- [ ] Database password is strong (20+ chars, mixed case, symbols)
- [ ] Email credentials (if used) are from app-specific passwords, not main password
- [ ] OPENAI_API_KEY is from restricted API key (set usage limits on OpenAI dashboard)
- [ ] ALLOWED_ORIGINS only includes your actual frontend domain(s)
- [ ] Vercel project has authentication enabled (if sensitive)

### Monitoring
- [ ] Railway: Set up error alerts (Settings → Alerts)
- [ ] Vercel: Enable analytics (Settings → Analytics)
- [ ] Database: Set up automated backups (Supabase → Settings → Backups)

### Performance
- [ ] Frontend: Verify build size < 500KB (Vercel → Deployments → Size)
- [ ] Backend: Monitor CPU/RAM usage in Railway dashboard
- [ ] Database: Set up query performance monitoring in Supabase

### Data
- [ ] Test database backup restore process
- [ ] Document admin procedures for emergency access
- [ ] Set up regular exports of user data (if GDPR compliance needed)

---

## Phase 7: Post-Deployment Commands

### View Backend Logs (Railway)
```
In Railway UI: Deployments → Select Latest → View Logs
Or via CLI:
railway logs
```

### View Frontend Logs (Vercel)
```
In Vercel UI: Deployments → Select Latest → Functions → Logs
```

### SSH into Production Backend (if needed)
```bash
# Railway doesn't offer SSH, but Docker logs are available via:
railway logs --follow

# For emergency access, use Railway CLI:
npm install -g @railway/cli
railway login
railway logs --tail
```

### Database Access

**Connect via psql:**
```bash
psql postgresql://postgres:PASSWORD@db.ID.supabase.co:5432/tradesync_db
```

**Common queries:**
```sql
-- Check shipments
SELECT COUNT(*) FROM thread_events;

-- Check users
SELECT * FROM users LIMIT 5;

-- Clear test data (if needed)
DELETE FROM thread_events WHERE created_at < NOW() - INTERVAL '7 days';
```

---

## Phase 8: Rollback & Disaster Recovery

### Rollback Frontend (Vercel)
1. Go to **Vercel → Deployments**
2. Find previous stable deployment
3. Click **"Promote to Production"**
4. Done! Old version is live within seconds

### Rollback Backend (Railway)
1. Go to **Railway → Deployments**
2. Find previous stable deployment
3. Click **"Redeploy"**
4. Confirm environment variables are still set

### Database Restore (Supabase)
1. Go to **Supabase → Settings → Backups**
2. Find backup point (daily automated backups available)
3. Click **"Restore"**
4. Confirm restoration (creates new database, then swaps)

---

## Phase 9: Scaling & Optimization

### If Backend Gets Slow

**Option 1: Upgrade Railway Plan**
- Railway → Settings → Billing
- Upgrade from Starter to Growth ($5 → $20/month)
- Get more CPU/RAM

**Option 2: Enable Caching**
- Add Redis to Railway (new service)
- Integrate with FastAPI via `redis-py`

### If Frontend Gets Slow

**Option 1: Enable Vercel Analytics**
- Vercel → Settings → Analytics
- See which pages are slow
- Optimize rendering

**Option 2: Implement Code Splitting**
- Vite already does this (chunks in `dist/`)
- Monitor bundle size: `npm run build -- --analyze`

---

## Troubleshooting

### "CORS error on frontend"
```
Error: No 'Access-Control-Allow-Origin' header
Solution:
1. Check ALLOWED_ORIGINS in Railway env var
2. Include https:// schema (not http://)
3. Verify frontend domain exactly matches ALLOWED_ORIGINS
4. Redeploy backend after changing ALLOWED_ORIGINS
```

### "Database connection refused"
```
Solution:
1. Check DATABASE_URL in Railway matches Supabase connection string
2. Verify password hasn't changed
3. Test locally first: psql postgresql://...
4. Check Supabase project isn't paused (Settings → General)
```

### "Timeout errors on file upload"
```
Solution:
1. Frontend has 120s timeout (SUBMISSION_TIMEOUT_MS = 120000)
2. If still timing out, check backend logs for processing delays
3. Consider async file processing (celery/background task)
```

### "Login not working"
```
Solution:
1. Check JWT_SECRET is set on both frontend and backend
2. Clear browser cookies: F12 → Application → Clear storage
3. Check backend logs for auth errors
4. Verify demo user was created at startup
```

---

## Maintenance Schedule

| Task | Frequency | Responsible |
|------|-----------|-------------|
| Check dashboard for errors | Daily | DevOps/Dev |
| Review Railway logs | Weekly | Dev |
| Database backup verification | Weekly | DevOps |
| Security updates (dependencies) | Monthly | Dev |
| Performance review | Monthly | DevOps |
| Full disaster recovery drill | Quarterly | DevOps |

---

## Cost Breakdown (Monthly)

| Service | Plan | Cost | Notes |
|---------|------|------|-------|
| Vercel Frontend | Pro | $20 | 100GB bandwidth included |
| Railway Backend | Growth | $20 | 4GB RAM + auto-scaling |
| Supabase Database | Pro | $25 | Daily backups + 200GB storage |
| Optional: Email Worker | Add-on | $0-30 | Pay-as-you-go (not required) |
| **Total** | | **~$65-95** | Scales with usage |

---

## Next Steps

1. ✅ Complete Phase 1: Pre-Deployment Setup
2. ✅ Complete Phase 2: Deploy Backend
3. ✅ Complete Phase 3: Deploy Frontend
4. ✅ Complete Phase 4: End-to-End Testing
5. ✅ Optional: Phase 5 Custom Domains
6. ✅ Complete Phase 6: Security Checklist
7. ✅ Set up Phase 7: Monitoring & Logs
8. Document Phase 8: Emergency Procedures
9. Plan Phase 9: Growth Strategy

Good luck with your deployment! 🚀
