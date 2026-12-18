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
- Integrated Story Library: search story titles, browse numbered episodes, and deliver owner-uploaded Telegram audio/voice/document files using Telegram file IDs.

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
- `/stories [keyword]` — browse or search the authorized audio library.
- `/storyhelp` — show Story Library help.
- Owner only: `/addstory Story title` — create a story entry.
- Owner only: reply to an audio, voice, or document message with `/addepisode STORY_ID EPISODE_NUMBER Episode title` — add an episode.

Only upload audio you own or are licensed to distribute. This feature does not fetch, unlock, rip, or redistribute protected Pocket FM or other subscription content. Users should start the bot in private chat before requesting an episode so Telegram allows delivery.

For moderation commands, reply to the target user's message to avoid ambiguous username resolution.

## Security
Never commit `.env` or share your bot token. Use a long random dashboard secret and a unique dashboard password. Put the dashboard behind HTTPS and a reverse proxy before exposing it publicly. Configure `DASHBOARD_HOST=127.0.0.1` for local-only access.

## Tests
`pytest -q`

## License
MIT
