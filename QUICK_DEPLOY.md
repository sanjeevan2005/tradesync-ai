# TradeSync AI - Quick Deployment Checklist

## ✅ Code Changes Complete

### 1. Frontend API Base (Environment-Injectable)
**File:** `tradesync-frontend-main/src/lib/api.ts`
```typescript
// OLD: const API_BASE = "http://127.0.0.1:8001/api/v1";
// NEW: 
const API_BASE = 
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8001/api/v1";
```
✅ Now reads from `VITE_API_BASE_URL` env var (fallback to localhost)

### 2. Backend CORS Configuration (Production Ready)
**File:** `backend/api_server.py`
- Keeps localhost origins for local development
- Reads production domains from `ALLOWED_ORIGINS` env var
- Dynamically combines both: `_ALL_ORIGINS = _BASE_ORIGINS + _PROD_ORIGINS`

✅ Now accepts both dev and production frontend URLs

### 3. Configuration Files Created

| File | Purpose |
|------|---------|
| `tradesync-frontend-main/vercel.json` | Vercel deployment config (SPA rewrites, env vars) |
| `tradesync-frontend-main/.env.example` | Frontend env var template |
| `backend/.env.example` | Backend env var template (updated) |
| `backend/Dockerfile` | Docker image for Railway/Render deployment |
| `railway.json` | Railway project configuration |
| `DEPLOYMENT_GUIDE.md` | Complete 9-phase deployment guide |

✅ All infrastructure as code ready

---

## 🚀 Quick Start: 3 Services, 5 Steps

### Step 1: Set Up Database (Supabase) - 5 minutes
1. Create Supabase account: https://supabase.com
2. New Project → Name: `tradesync-prod`
3. Copy connection string: `postgresql://postgres:PASSWORD@db.ID.supabase.co:5432/postgres`
4. Run SQL: `ALTER DATABASE postgres RENAME TO tradesync_db;`
5. Save full URL: `postgresql://postgres:PASSWORD@db.ID.supabase.co:5432/tradesync_db`

**Secrets to save:**
- `DATABASE_URL` = full URL from step 4

### Step 2: Generate Secrets - 2 minutes
```bash
# Generate JWT_SECRET (32+ chars)
openssl rand -hex 32
# Copy output → save as JWT_SECRET

# Get OPENAI_API_KEY
# Visit: https://platform.openai.com/api-keys
# Create new secret key → copy as OPENAI_API_KEY
```

**Secrets to save:**
- `JWT_SECRET` = output from openssl
- `OPENAI_API_KEY` = sk-... from OpenAI

### Step 3: Deploy Backend to Railway - 10 minutes
1. Go to https://railway.app
2. **New Project** → **Deploy from GitHub** → Select `tradesync-backend`
3. Wait for build to complete
4. **Settings** → **Variables** → Add all:
   ```
   DATABASE_URL = postgresql://...
   JWT_SECRET = a3f8e2c1b9d4e7a...
   OPENAI_API_KEY = sk-...
   PORT = 8001
   HOST = 0.0.0.0
   PYTHONUNBUFFERED = 1
   ```
5. Copy public URL: `https://tradesync-backend-prod-[random].up.railway.app`

**Test:** 
```bash
curl https://tradesync-backend-prod-[random].up.railway.app/health
# Should return: {"status":"ok"}
```

### Step 4: Deploy Frontend to Vercel - 5 minutes
1. Go to https://vercel.com
2. **Add New** → **Project** → Import `tradesync-frontend`
3. **Settings** → **Environment Variables** → Add:
   ```
   VITE_API_BASE_URL = https://tradesync-backend-prod-[random].up.railway.app/api/v1
   ```
4. **Deploy**
5. Wait for build → Copy URL: `https://tradesync-[random].vercel.app`

### Step 5: Enable Bidirectional Communication - 2 minutes
1. Go back to **Railway** → **Settings** → **Variables**
2. Add:
   ```
   ALLOWED_ORIGINS = https://tradesync-[random].vercel.app
   ```
3. **Deploy**

**Test in browser:**
```
https://tradesync-[random].vercel.app
- Login: client.demo@example.com / client123
- Should see dashboard with synthetic data
- Should be able to upload shipments
```

---

## 📋 Environment Variables Needed

### Supabase (Step 1)
- `DATABASE_URL` = `postgresql://postgres:[PASSWORD]@db.[ID].supabase.co:5432/tradesync_db`

### Secrets (Step 2)
- `JWT_SECRET` = 32+ character random string (use `openssl rand -hex 32`)
- `OPENAI_API_KEY` = From https://platform.openai.com/api-keys

### Railway Backend (Step 3)
```
DATABASE_URL=postgresql://postgres:[PASSWORD]@db.[ID].supabase.co:5432/tradesync_db
JWT_SECRET=a3f8e2c1b9d4e7a6f1c3b8e2a5d9f4c7...
OPENAI_API_KEY=sk-proj-...
PORT=8001
HOST=0.0.0.0
PYTHONUNBUFFERED=1
ALLOWED_ORIGINS=https://tradesync-[random].vercel.app
```

### Vercel Frontend (Step 4)
```
VITE_API_BASE_URL=https://tradesync-backend-prod-[random].up.railway.app/api/v1
```

---

## ⏱️ Total Time
- Database setup: ~5 min
- Secrets generation: ~2 min
- Backend deployment: ~10 min
- Frontend deployment: ~5 min
- Configuration: ~2 min
- **TOTAL: ~24 minutes**

---

## ✨ Demo Credentials

| Role | Email | Password |
|------|-------|----------|
| Client | client.demo@example.com | client123 |
| Client | alpha.exports@example.com | client123 |
| Logistics | logistics.ops@tradesync.local | logistics123 |

---

## 🆘 Common Issues

### 1. CORS Error on Frontend
```
Error: Access-Control-Allow-Origin header missing
Fix:
1. Check ALLOWED_ORIGINS in Railway is exactly: 
   https://tradesync-[random].vercel.app
2. NO http:// prefix (must be https://)
3. Redeploy backend after changing
4. Wait 2 min and refresh browser
```

### 2. Database Connection Refused
```
Error: could not connect to server
Fix:
1. Verify DATABASE_URL is correct (copy from Supabase)
2. Check password hasn't changed
3. Test locally: psql postgresql://postgres:PASSWORD@...
4. Check Supabase project isn't paused
```

### 3. Login Fails
```
Error: Invalid credentials or 500 error
Fix:
1. Check JWT_SECRET is set (same as backend use)
2. Clear browser cache: F12 → Application → Clear storage
3. Try demo account: client.demo@example.com / client123
4. Check backend logs in Railway
```

### 4. File Upload Timeout
```
Error: Request took longer than 120 seconds
Fix: Don't upload files >50MB (PDF processing limit)
Or increase timeout (advanded setting in Vercel)
```

---

## 📚 Full Documentation
See **DEPLOYMENT_GUIDE.md** for:
- Detailed 9-phase deployment process
- Custom domain setup (optional)
- Monitoring & logging
- Rollback procedures
- Scaling recommendations
- Cost breakdown

---

## 🎯 What's Next?

1. **Local Testing** (if not already done):
   ```bash
   cd backend
   source ../.venv/bin/activate
   python -m uvicorn api_server:app --port 8001
   
   # In another terminal:
   cd tradesync-frontend-main
   npm run dev
   # Visit http://localhost:5173
   ```

2. **Follow the 5 steps above** for production deployment

3. **After deployment:**
   - Test login with demo credentials
   - Upload a test PDF file
   - Verify dashboard updates
   - Check backend logs for errors

4. **Optional:** 
   - Add custom domain (Step 5 in DEPLOYMENT_GUIDE.md)
   - Set up monitoring (Phase 7 in DEPLOYMENT_GUIDE.md)
   - Enable email feature (email credentials in env vars)

---

## 💡 Pro Tips

✅ **Use GitHub** for version control:
```bash
git init
git add .
git commit -m "Initial commit"
git remote add origin https://github.com/YOUR_USERNAME/tradesync-backend.git
git push -u origin main
```

✅ **Test locally first** before pushing to production

✅ **Save all secrets somewhere safe** (password manager, `.env.local`)

✅ **Pin exact package versions** in `requirements.txt` and `package.json`

✅ **Monitor resource usage** in Railway/Vercel dashboards first few hours

✅ **Set up email alerts** for failed deployments

---

## 📞 Support

If you encounter issues:
1. Check troubleshooting section in DEPLOYMENT_GUIDE.md
2. View backend logs: Railway → Deployments → Logs
3. View frontend logs: Vercel → Deployments → Functions
4. Test database connection: `psql [DATABASE_URL]`

---

Good luck with deployment! 🚀
