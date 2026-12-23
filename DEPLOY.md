# Deploying QuickRoll to Vercel

QuickRoll is configured for zero-config Flask serverless deployment on Vercel with HTTPS (required for live phone camera QR scanning on Android Chrome and iOS Safari).

## 1. Push the Project to GitHub

1. Confirm `.env` is ignored by `.gitignore` (never commit Supabase keys or `SECRET_KEY`):
   ```powershell
   cd D:\QuickRoll
   git init
   git status
   ```
   Verify `.env` does **not** appear in `git status`.
2. Commit and push to a GitHub repository:
   ```powershell
   git add .
   git commit -m "QuickRoll workshop attendance system"
   git branch -M main
   git remote add origin https://github.com/<your-username>/<your-repo>.git
   git push -u origin main
   ```

## 2. Import the Repo into Vercel

1. Go to [vercel.com](https://vercel.com) and sign in.
2. Click **Add New → Project**.
3. Select your QuickRoll GitHub repository and click **Import**.
4. Leave the default build settings — [vercel.json](vercel.json) routes all paths (`/`, `/login`, `/logout`, `/admin`, `/coordinator`, `/student`, `/api/*`, `/static/*`) directly to `api/index.py`, and Vercel automatically installs [requirements.txt](requirements.txt).

## 3. Add Environment Variables in Vercel

Before clicking **Deploy**, open **Settings → Environment Variables** (or expand **Environment Variables** during import) and add these three keys for **Production** (and Preview if desired):

| Variable | Value |
| :--- | :--- |
| `SUPABASE_URL` | Your Supabase Project URL (`https://<ref>.supabase.co`) |
| `SUPABASE_KEY` | Your server-side Supabase **`service_role`** / secret key |
| `SECRET_KEY` | A fresh random string (`python -c "import secrets; print(secrets.token_hex(32))"`) |

> Do **not** set `FLASK_ENV=development` on Vercel. Vercel automatically sets `VERCEL=1`, which enables `SESSION_COOKIE_SECURE = True` for HTTPS-only session cookies.

## 4. Deploy & Test on a Phone

1. Click **Deploy** and wait for the build to finish.
2. Open your live link: `https://<your-app>.vercel.app/`
   - Confirm JSON health check returns `{"status": "ok", "supabase": {"connected": true}}`.
3. Open `https://<your-app>.vercel.app/login` on a phone:
   - **Student check:** Log in as `WS-1001` / `9000000001` and confirm the high-contrast QR pass fits cleanly on screen with only that student's attendance history.
   - **Admin check:** Log in as `ADMIN01` / `9999999999`, create a session, and click **Download CSV** on the **Attendance** tab to verify the in-memory CSV export downloads cleanly.
   - **Coordinator camera check:** Log in as `COORD01` / `8888888888` on a second phone (or after logging out), tap **Start Scanner**, allow camera permission, verify the **back camera** opens inline (not fullscreen on iOS Safari), and scan the student's QR code:
     - First scan → green **Marked Present** banner and live row/count update.
     - Second scan → amber **Already marked Present** banner.
     - **Download CSV** → exports `Roll No, Name, Status, Marked At`.

*(If you change any environment variable later in Vercel, trigger a **Redeploy** from the Deployments tab for it to take effect.)*
