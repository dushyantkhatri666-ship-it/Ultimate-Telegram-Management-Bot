# Ultimate Telegram Management Bot

A modular, AI-free Telegram group and channel management bot built with Python, aiogram 3, FastAPI and SQLite.

## Current implementation
- Group moderation: anti-flood, link blocking, suspicious-link heuristics, word filters, duplicate-message detection, media/sticker/forward filters, warnings, temporary/permanent mute/ban, blacklist and basic CAPTCHA challenge.
- Anti-raid join-burst detection, join-request auto-approval, group welcome/goodbye, emergency lockdown, pin/unpin and purge commands.
- Custom filters, auto-replies, group-to-group/channel forwarding rules, scheduled group posts, user notes, reports/appeals, admin logs and CSV activity export.
- Welcome/goodbye, custom filters, auto-replies and admin commands.
- Persistent group settings, moderation logs, reports, user notes and scheduled posts.
- FastAPI dashboard with signed-cookie login, health, group overview, admin logs and authenticated database backup endpoints.
- English/Hindi message catalog, Docker support and tests.
- Integrated Story Library: create and browse story entries, preserve owner-provided channel links, display owner-verified metadata, and deliver owner-uploaded Telegram audio/voice/document files using Telegram file IDs.

Some planned Ultimate features are not implemented yet: PostgreSQL backend, RSS/YouTube feeds, a complete channel publishing/management UI, full dashboard-based settings editing, backup restore workflow, multi-group broadcast, birthday automation, member inactivity reports and full appeal review UI. Anti-scam detection currently uses URL heuristics and a small known-shortener list; it is not a threat-intelligence service. CAPTCHA answers are held in memory, so pending verification challenges are lost on bot restart. These limitations are stated explicitly rather than represented as finished features.

## Setup
1. Create a bot with @BotFather and copy its token.
2. Copy `.env.example` to `.env`, then set `BOT_TOKEN`, `OWNER_IDS`, `DASHBOARD_SECRET`, and `DASHBOARD_PASSWORD`.
3. Install Python 3.11+ and run:
   ```bash
   python -m venv .venv
   source .venv/bin/activate  # Windows: .venv\\Scripts\\activate
   pip install -r requirements.txt
   python -m bot
   ```
4. Open the dashboard at `http://localhost:8080`.

## Railway deployment (persistent hosted bot)

1. Sign in to Railway and create a new project from this GitHub repository. The included `railway.json` selects the Dockerfile and restarts the bot after failures.
2. Add a Railway Volume and mount it at `/app/data`. This is important: without persistent storage, the SQLite database and story catalogue can be lost when the service is replaced.
3. Add these service variables in Railway (never commit real secrets):
   - `BOT_TOKEN`: token from @BotFather.
   - `OWNER_IDS`: your numeric Telegram user ID (comma-separated if there are multiple owners). You can obtain it from a trusted Telegram ID bot before first launch.
   - `DATABASE_PATH=/app/data/bot.sqlite3`
   - `DASHBOARD_HOST=0.0.0.0`
   - `DASHBOARD_COOKIE_SECURE=true`
   - `DASHBOARD_USERNAME`: choose a private username.
   - `DASHBOARD_PASSWORD`: choose a long, unique password.
   - `DASHBOARD_SECRET`: generate a random secret of at least 24 characters.
   - `DEFAULT_LANGUAGE=hi` (or `en`).
   Railway provides `PORT` automatically; the app uses it for the dashboard.
4. Deploy, then open the generated HTTPS domain and sign in to the dashboard. The Telegram bot itself starts polling automatically.
5. Add the bot to your group and grant only the admin permissions required by the moderation features. Start a private chat with the bot before using Story Library playback.

Railway account creation, any required billing/plan choice, adding the volume, entering private environment variables and approving deployment must be done by the account owner. Do not send the bot token or dashboard password in this chat. Hosting availability and price depend on Railway's current plan; this repository does not make the service live by itself.

## Docker
```bash
cp .env.example .env
docker compose up --build
```

## Bot permissions
Add the bot to your group and promote it with only the permissions it needs: delete messages, restrict members, ban members, invite users (for join requests), and pin messages if those features are used. Disable privacy mode in BotFather only if you need the bot to inspect ordinary group messages.

## Commands
- `/start`, `/help`, `/id`
- `/warn @user [reason]`, `/warnings [user_id]`
- `/mute @user [minutes]`, `/unmute @user`
- `/ban @user`, `/unban user_id`, `/kick @user`
- `/locklinks on|off`, `/antiflood on|off`
- `/setwelcome message`, `/setrules text`
- `/filter keyword reply`, `/stop keyword`
- `/report reason`, `/stats`

Story Library commands:
- Owner: forward a channel post containing a photo and your channel link to the bot, then reply to the forwarded post with `/storycard`. The bot keeps the same photo, updates its caption, and adds `Play Story` (your original channel link) plus an official Pocket FM Search link. It can also post a longer synopsis supplied by the owner. The bot must be a channel admin with Edit Messages and Post Messages rights.
- Optional owner metadata format: reply to the forwarded post with `/storycard Genre | Episodes | Status | Rating | Hindi description`.
- Owner: `/story Story name | Pocket FM link | Description` — create/update a library entry using information supplied by the owner. The bot does not automatically scrape Pocket FM.
- `/stories [keyword]` — browse or search the authorized audio library.
- `/storyhelp` — show Story Library help.
- Owner only: `/addstory Story title` — create a story entry.
- Owner only: reply to an audio, voice, or document message with `/addepisode STORY_ID EPISODE_NUMBER Episode title` — add an episode.

Only upload audio you own or are licensed to distribute. This feature does not fetch, unlock, rip, scrape, or redistribute Pocket FM or other subscription content. Verify Pocket FM story details manually and provide them to the bot; episode audio must be uploaded by the owner and must be owned or licensed for distribution. Users should start the bot in private chat before requesting an episode so Telegram allows delivery.

For moderation commands, reply to the target user's message to avoid ambiguous username resolution.

## Security
Never commit `.env` or share your bot token. Use a long random dashboard secret and a unique dashboard password. Put the dashboard behind HTTPS and a reverse proxy before exposing it publicly. Configure `DASHBOARD_HOST=127.0.0.1` for local-only access.

## Tests
`pytest -q`

## License
MIT
