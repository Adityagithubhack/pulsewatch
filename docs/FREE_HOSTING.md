# Free Hosting Guide

PulseWatch can run live for free. The trick is the **embedded scheduler**:
with `EMBEDDED_SCHEDULER=true` the API process runs due checks itself, so
the Celery worker, beat, and Redis services are not needed. Redis becomes
optional (live WebSocket events turn off; everything else works).

## The free stack

| Piece | Service | Notes |
| --- | --- | --- |
| Frontend (Next.js) | Vercel Hobby | Connect the GitHub repo, root directory `frontend` |
| Backend (FastAPI) | Render free web service | Uses `render.yaml` in this repo |
| Database | Neon free Postgres | Paste the connection string as `DATABASE_URL` |

No card is required for any of these free tiers at the time of writing.

## Steps

1. **Neon**: create a free project and copy the Postgres connection string.
   Provider URLs (`postgresql://...?sslmode=require`) are accepted as-is;
   PulseWatch converts them for asyncpg automatically.
2. **Render**: New → Blueprint → connect this repository. Render reads
   `render.yaml`. Fill in:
   - `DATABASE_URL` — the Neon connection string
   - `FRONTEND_ORIGIN` and `PUBLIC_BASE_URL` — your Vercel URL
     (for example `https://pulsewatch.vercel.app`)
   - `ADMIN_EMAIL` / `ADMIN_PASSWORD` — operator login (auth is on)
   - `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` — optional, for alerts
3. **Vercel**: import the repository, set root directory to `frontend`,
   and add `NEXT_PUBLIC_API_URL=https://<your-render-service>.onrender.com`.
4. Open the Vercel URL, log in, and add your first monitor. The public
   status page is at `/status`.

## Honest free-tier limits

- Render free services **sleep after inactivity** and take ~30–60 seconds
  to wake. While asleep, checks pause — so a free deployment is great for
  demos and personal sites, but it is not a 24/7 production monitor.
  A cheap always-on instance (or the Docker Compose stack on any VPS)
  removes this limit.
- ICMP ping monitors need host permission; some hosts block them. PulseWatch
  reports that clearly, and port monitors are the reliable alternative.
- Single region only. Multi-region probing needs more than one deployment.

## Telegram alerts

1. Talk to **@BotFather** on Telegram, create a bot, copy the token.
2. Send your bot any message, then open
   `https://api.telegram.org/bot<token>/getUpdates` to find your chat ID.
3. Set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` and redeploy.

Alerts arrive as rich messages: 🔴 down / 🟢 recovered / 🟡 SSL expiring,
with the service, target, reason, time, and a status-page button.
