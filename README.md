# Ultimate Telegram Management Bot

A modular, AI-free Telegram group and channel management bot built with Python, aiogram 3, FastAPI and SQLite.

## Current implementation
- Group moderation: anti-flood, links, word filters, warnings, mute/ban, blacklist and basic CAPTCHA challenge.
- Welcome/goodbye, custom filters, auto-replies and admin commands.
- Persistent group settings, moderation logs, reports, user notes and scheduled posts.
- FastAPI dashboard with signed-cookie login, health and overview endpoints.
- English/Hindi message catalog, Docker support and tests.

Some Telegram capabilities require the bot to be an administrator with the relevant permissions. Telegram Bot API restrictions apply (for example, bots cannot message users who have never started them). RSS/YouTube integrations, advanced media controls, full channel publishing UI and PostgreSQL are documented extension points, not claimed as completed features in this first commit.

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

For moderation commands, reply to the target user's message to avoid ambiguous username resolution.

## Security
Never commit `.env` or share your bot token. Use a long random dashboard secret and a unique dashboard password. Put the dashboard behind HTTPS and a reverse proxy before exposing it publicly. Configure `DASHBOARD_HOST=127.0.0.1` for local-only access.

## Tests
`pytest -q`

## License
MIT
