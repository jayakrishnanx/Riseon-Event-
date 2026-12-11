# Riseon Event Planners — Booking & Agreement PWA

An installable Progressive Web App (PWA) for **Riseon Event Planners** (foam machine, sound, lights, and DJ services). Replaces the paper booking diary for a single owner. Works on **iPhone (Safari → Add to Home Screen)**, **Android (Chrome → Install app)**, and laptop browsers — served as **one unified app from one FastAPI server**.

---

## Project Structure

```text
Riseon Event/
├── backend/
│   ├── app/
│   │   ├── main.py                         # FastAPI API + serves built React PWA + /docs
│   │   ├── config.py                       # .env settings loader
│   │   ├── database.py                     # SQLAlchemy + SQLite (PRAGMA foreign_keys=ON)
│   │   ├── models.py                       # owners, bookings, payments, agreements
│   │   ├── schemas.py                      # Pydantic validation schemas
│   │   ├── auth.py                         # bcrypt password hashing + JWT auth
│   │   ├── assets/
│   │   │   ├── letterhead.jpg              # Extracted original A4 letterhead (1448x2048)
│   │   │   ├── agreement_fixed_terms.json  # Fixed agreement text (Sections 3, 6-11, signatures)
│   │   │   └── fonts/                      # Bundled DejaVuSans.ttf & DejaVuSans-Bold.ttf (₹ support)
│   │   ├── routers/                        # auth, bookings, calendar, agreements, backup
│   │   └── services/                       # booking/balance logic, Indian words, PyMuPDF Story PDF
│   ├── tests/                              # pytest test suite
│   ├── .env.example
│   └── requirements.txt
├── frontend/
│   ├── src/                                # React + Vite + React Router + mobile-first CSS
│   ├── public/icons/                       # PWA & iOS apple-touch-icon PNGs
│   ├── vite.config.js                      # vite-plugin-pwa manifest & service worker
│   └── package.json
├── render.yaml                             # Render deployment blueprint (with persistent disk)
└── Riseon_Event_Services_Agreement_Updated_Foam_Sound11-v4.pdf
```

---

## 1. Windows Local Setup Guide

### Prerequisites (Install Once)
1. **Python 3.12+**: Download from https://www.python.org/downloads/windows/ (check **"Add Python to PATH"** during install).
2. **Node.js (LTS 20+)**: Download from https://nodejs.org/ (includes `npm`).

Verify in **PowerShell**:
```powershell
py --version
node --version
npm --version
```

### Step-by-Step Setup

```powershell
cd "c:\Users\jayak\OneDrive\Desktop\Riseon Event"

# 1. Backend virtual environment & packages
cd backend
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. Configure owner password & JWT secret
Copy-Item .env.example .env
# Open backend\.env and change OWNER_PASSWORD and JWT_SECRET!

# 3. Frontend packages & production PWA build
cd ..\frontend
npm install
npm run build
```

---

## 2. Running Locally on Windows

### Option A: Single-Server Mode (Recommended — Exact Production Setup)
FastAPI serves both the API (`/api/*`), Swagger docs (`/docs`), and the built React PWA (`frontend/dist`) on **one server**:

```powershell
cd "c:\Users\jayak\OneDrive\Desktop\Riseon Event\backend"
.\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000
```

- Open on your PC browser: `http://localhost:8000`
- Swagger API Docs: `http://localhost:8000/docs`
- Default dev login (in `backend/.env` if generated during setup): `owner` / `riseon123` (**change this before deploying!**)

### Option B: Development Mode (Hot Reload for Editing Frontend)
Run two PowerShell windows:
- **Terminal 1 (Backend)**:
  ```powershell
  cd "c:\Users\jayak\OneDrive\Desktop\Riseon Event\backend"
  .\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000 --reload
  ```
- **Terminal 2 (Vite Frontend on port 5173, proxies `/api` to port 8000)**:
  ```powershell
  cd "c:\Users\jayak\OneDrive\Desktop\Riseon Event\frontend"
  npm run dev
  ```
  Open `http://localhost:5173`. Whenever you finish editing frontend code, run `npm run build` so FastAPI serves the latest build.

---

## 3. Run Automated Backend Tests

```powershell
cd "c:\Users\jayak\OneDrive\Desktop\Riseon Event"
.\backend\.venv\Scripts\python.exe -m pytest backend\tests -v
```

---

## 4. Deploying Online with HTTPS (Required for iPhone Install)

iPhone Safari requires **HTTPS** to install a PWA on the Home Screen and enable offline caching & Web Share.

### Option 1: Vercel + Google Firebase (Cloud Firestore Free Spark Plan) or Postgres
This repo includes `vercel.json` (Vercel Services — Vite frontend + FastAPI backend) and `backend/main.py`.
1. **Set up Firebase Firestore (Recommended Free Tier):**
   - Create a project in [Firebase Console](https://console.firebase.google.com/) and enable **Firestore Database** (Production mode).
   - Go to **Project Settings → Service accounts → Generate new private key** and download the `.json` key file.
2. Import this GitHub repo at https://vercel.com/new.
3. Add Environment Variables in Vercel (**Settings → Environment Variables**):
   - `FIREBASE_SERVICE_ACCOUNT_JSON` = *(paste the full JSON contents from your Firebase private key file, OR use `FIREBASE_PROJECT_ID`, `FIREBASE_CLIENT_EMAIL`, and `FIREBASE_PRIVATE_KEY`)*
   - *(Alternatively, instead of Firebase, connect **Neon Postgres** / set `DATABASE_URL`)*
   - `OWNER_USERNAME=owner`
   - `OWNER_PASSWORD=<your-strong-password>`
   - `JWT_SECRET=<long-random-32+-char-secret>`
4. Click **Deploy**.
5. Once live, open **Settings** inside your deployed app to paste your Google Drive folder link (and OAuth client credentials if needed; set the Google Cloud OAuth Redirect URI to `https://<your-vercel-domain>/api/backup/google/callback`).

### Option 2: Render (with Persistent Disk for SQLite)
This repo includes [render.yaml](file:///c:/Users/jayak/OneDrive/Desktop/Riseon%20Event/render.yaml).
1. Push this project to a private GitHub repository.
2. Go to https://render.com → **New +** → **Blueprint** (or **Web Service**) and connect your GitHub repo.
3. Render automatically provisions HTTPS (`https://your-app.onrender.com`) and mounts a persistent disk at `/data` so your SQLite database (`riseon.db`) and generated agreement PDFs survive restarts/deploys.
4. Set `OWNER_PASSWORD` (and optionally `OWNER_USERNAME`) in Render's **Environment** tab.
5. Note: Render's starter plan with persistent disk is ~$7/month (free instances do not include persistent disks — always use a persistent disk or regular backups via **Settings → Download Database Backup** so SQLite data isn't wiped on restart).

### Option 3: Railway (with Persistent Volume)
1. Push this project to a private GitHub repository.
2. Create a new project on https://railway.app from your GitHub repo.
3. Add a **Volume** mounted at `/data`.
4. Set environment variables:
   - `DATABASE_URL=sqlite:////data/riseon.db`
   - `AGREEMENTS_DIR=/data/generated_agreements`
   - `OWNER_USERNAME=owner`
   - `OWNER_PASSWORD=<your-strong-password>`
   - `JWT_SECRET=<long-random-secret>`
5. Set **Build Command**:
   `cd frontend && npm install && npm run build && cd ../backend && pip install -r requirements.txt`
6. Set **Start Command**:
   `cd backend && uvicorn app.main:app --host 0.0.0.0 --port $PORT`
7. Generate a public HTTPS domain in Railway (**Settings → Networking → Generate Domain**).

---

## 5. Installing on iPhone & Android

### iPhone (Safari)
1. Open your HTTPS app URL (e.g. `https://your-app.onrender.com`) in **Safari**.
2. Tap the **Share** button (square with upward arrow at the bottom bar).
3. Scroll down and tap **Add to Home Screen**.
4. Tap **Add**. **"Riseon Diary"** now opens full-screen from your Home Screen with the Riseon logo icon.

### Android (Chrome)
1. Open your app URL in **Chrome**.
2. Tap the menu (**⋮**) in the top-right corner and tap **Install app** (or **Add to Home screen**).
3. Open **Riseon Diary** from your app drawer / Home Screen.

---

## 6. Automatic Google Drive Backup Setup (Optional, 2 Minutes)

The app includes **automatic Google Drive backup** (plus a manual **Back Up to Google Drive Now** button and a **Download Database File (.db)** button in **Settings**).

Once connected, the server automatically uploads a safe SQLite snapshot into a **`Riseon Event Backups`** folder in your Google Drive:
- Shortly after any booking, payment, or agreement change (debounced)
- And automatically on your chosen schedule (every 6h, 12h, or 24h), keeping the latest 30 backups.

### One-Time Setup
1. Open https://console.cloud.google.com/ and create a project (e.g. `Riseon Backup`).
2. Go to **APIs & Services → Library**, search for **Google Drive API**, and click **Enable**.
3. Go to **APIs & Services → OAuth consent screen**:
   - Choose **External**, fill App Name (`Riseon Diary`) and your email.
   - Add your own Gmail address under **Test users** (so you don't need Google verification).
4. Go to **APIs & Services → Credentials → Create Credentials → OAuth client ID**:
   - Application type: **Web application**
   - Authorized redirect URIs:
     - Local: `http://localhost:8000/api/backup/google/callback`
     - Deployed (Render/Railway): `https://your-app-domain/api/backup/google/callback`
5. Copy the **Client ID** and **Client Secret** into `backend/.env` (or Render/Railway Environment Variables):
   ```env
   GOOGLE_CLIENT_ID=your-client-id.apps.googleusercontent.com
   GOOGLE_CLIENT_SECRET=your-client-secret
   ```
6. Restart the backend, open **Settings** in the app, and tap **Connect Google Drive**.

---

## 7. Editing Fixed Agreement Text Later

All fixed text (Section 1 intro, Section 3 police/10:00 PM clause, Sections 6–11, signature labels) is stored in [backend/app/assets/agreement_fixed_terms.json](file:///c:/Users/jayak/OneDrive/Desktop/Riseon%20Event/backend/app/assets/agreement_fixed_terms.json). You can edit the wording there without changing any Python or React code.
