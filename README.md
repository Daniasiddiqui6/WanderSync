# WanderSync Prototype (4 easy APIs)
This prototype provides 4 ready endpoints to test the easy parts of the WanderSync roadmap:
1. Money Exchange (`/api/fx`)
2. Taxi to Airport distance (`/api/maps/distance`)
3. Places / Guide search (`/api/places/search`)
4. Check-in Counter dummy (`/api/checkin/status`)

## Quick start (local)
1. Create Python virtual environment:
   ```bash
   python -m venv venv
   source venv/bin/activate   # on Windows: venv\Scripts\activate
   ```
2. Install dependencies:
   ```bash
   cd backend
   pip install -r requirements.txt
   ```
3. Copy `.env.example` to `.env` and (optionally) add `GOOGLE_MAPS_API_KEY`:
   ```bash
   cp .env.example .env
   # edit .env to add key if you have one
   ```
4. Run:
   ```bash
   python app.py
   ```
   The server will run at `http://127.0.0.1:5000`

## Notes
- If you set `GOOGLE_MAPS_API_KEY` in `.env`, maps and places endpoints will use Google APIs.
- If you don't set a Google key, the code falls back to free services:
  - Money Exchange: exchangerate.host (no key)
  - Maps: OSRM public endpoint (requires lat,lng inputs)
  - Places: Nominatim (OpenStreetMap)
- The `checkin` endpoint uses a local dummy JSON file (`backend/data/dummy_bookings.json`). Use PNRs `ABC123` or `XYZ789` for testing.

## Files and where APIs live
- `backend/chat.py` - Flask app bootstrap
- `backend/requirements.txt` - Python dependencies
- `frontend/` - simple static HTML test clients

# Fullstack Clerk (Next.js + Flask)

This zip contains **frontend/** (Next.js + Clerk) and **backend/** (Flask + Clerk verification).

## Setup

### 1) Backend (Flask)
```bash
cd backend
pip install -r requirements.txt
# Put your real Clerk secret into backend/.env
# CLERK_SECRET_KEY=sk_test_xxx
python app.py
```
The Flask server runs at http://localhost:5000

### 2) Frontend (Next.js)
```bash
cd frontend
# Put your publishable key and backend base into .env.local
# NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY=pk_test_xxx
# NEXT_PUBLIC_API_BASE=http://localhost:5000
npm install
npm run dev
```
The Next.js dev server runs at http://localhost:3000

### 3) Flow
- Sign in / Sign up using Clerk UI on the frontend.
- Click **Call Flask /profile** to hit the protected backend endpoint.
- The frontend includes the Clerk token in the `Authorization: Bearer <token>` header.
- Flask verifies the token with Clerk and returns basic profile data.

> Never put the SECRET key in the frontend. Keep `sk_...` only in backend/.env
