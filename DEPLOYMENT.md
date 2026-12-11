# Deployment Guide - GitHub Issue Agent

This guide outlines the steps to deploy the application to production.

## 1. Backend (Render)

**Service Type**: Web Service
**Runtime**: Python 3

### Steps:
1. Connect your repository to [Render](https://render.com/).
2. Set the **Build Command**: `pip install -r requirements.txt`
3. Set the **Start Command**: `gunicorn "backend.app:create_app()"`
4. Add the following **Environment Variables**:
   - `GEMINI_API_KEY`: Your Google AI API Key.
   - `GEMINI_MODEL`: (Optional) Gemini model name. Defaults to `gemini-flash-lite-latest`.
   - `GITHUB_CLIENT_ID`: Your GitHub OAuth App Client ID.
   - `GITHUB_CLIENT_SECRET`: Your GitHub OAuth App Client Secret.
   - `SECRET_KEY`: A long random string for sessions.
   - `DATABASE_URL`: (Optional) SQLAlchemy database URL. Defaults to SQLite; no other driver is bundled, so SQLite is the supported option.
   - `FRONTEND_URL`: (Optional) Frontend origin for CORS. Defaults to `http://localhost:5173`.
   - `ALLOWED_ORIGINS`: (Optional) Comma-separated CORS origins. Defaults to `FRONTEND_URL`.
   - `FLASK_DEBUG`: (Optional) Set to `1`/`true` to enable debug mode. Defaults to off.
   - `FLASK_HOST`: (Optional) Bind host. Defaults to `127.0.0.1`.
   - `FLASK_PORT`: (Optional) Bind port. Defaults to `5000`.
   - `TRUST_PROXY`: **Set to `1` on Render.** Render puts its own proxy in front of the service. Without this value, every request looks like it comes from the proxy address, so ten failed logins block all users for 15 minutes. Set it only when one proxy sits in front of the backend; leave it unset when clients reach the backend directly, or a client can fake its address.
   - `FLASK_ENV`: Set to `production` on a deployed server. This marks the `ia_token` cookie Secure, so browsers send it only over HTTPS. If it is unset or not `production`, the cookie is **not** Secure and can travel over HTTP. Use a non-production value only for local development.

### Database migrations
Run `alembic upgrade head` from the repository root before the new release starts. On Render, put it in the **Build Command**: `pip install -r backend/requirements.txt && alembic upgrade head`. The command reads `DATABASE_URL`, so it upgrades the live database.

Notes: with `FLASK_ENV=production`, the backend refuses to start if `SECRET_KEY` or `TOKEN_ENCRYPTION_KEY` is missing, so GitHub sign-in cannot fail later with a 500. CORS allows only `FRONTEND_URL` (or `ALLOWED_ORIGINS`) by default; debug mode and the Werkzeug debugger are off by default; the server binds to `127.0.0.1` unless `FLASK_HOST` is set. A production deploy without `FLASK_ENV=production` will issue non-Secure cookies. Render always sits behind its own proxy, so set `TRUST_PROXY=1` there, or the login rate limit counts every user under one address.

## 2. Frontend (Vercel)

**Framework Preset**: Vite

### Steps:
1. Connect your repository to [Vercel](https://vercel.com/).
2. The default build settings for Vite should work.
3. Add the following **Environment Variables**:
   - `VITE_API_URL`: The URL of your deployed Render backend (e.g., `https://your-app.onrender.com`).
4. Update the GitHub OAuth **Callback URL** in your GitHub Developer Settings to point to your Vercel production URL.

## 3. Production Build Instructions

### Local Production Build Test
```bash
# Frontend
npm run build
npm run preview

# Backend
export FLASK_ENV=production
python backend/app.py
```

## 4. Post-Deployment Checklist
- [ ] Check that `TRUST_PROXY=1` is set on Render.
- [ ] Verify GitHub OAuth flow works with the production domain.
- [ ] Ensure `GEMINI_API_KEY` is active and not restricted.
- [ ] Test real issue analysis on a production repository.
- [ ] Check if `ActivityLog` persists correctly in the production database.
