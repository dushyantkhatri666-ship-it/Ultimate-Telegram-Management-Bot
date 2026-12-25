# Audio Tag & Cover Bot

A focused Telegram bot that embeds fixed metadata and a cover image **inside** audio files.

## Features
- Configure one cover image with `/setcover`; it is stored for future uploads.
- Send several audio files together; the bot collects a short burst and processes the files one by one.
- Every audio receives `@Boss_king12` in Title, Artist, Album, Genre and Comment.
- Supports MP3, M4A/MP4, FLAC, OGG Vorbis and OGG Opus.
- Returns tagged audio as documents so Telegram does not re-encode them.
- No AI/API key required.

## Setup
1. Create a Telegram bot with BotFather and copy its token.
2. Set `BOT_TOKEN` in Railway Variables (or in a local `.env` file).
3. Deploy this repository using the included Dockerfile.
4. For Railway, attach a persistent Volume mounted at `/app/data`. Without a persistent volume, the saved cover may be lost after a redeploy/restart.
5. In Telegram, send `/setcover` and upload your cover photo once.

## Use
- Send `/start` for instructions.
- Send multiple MP3/M4A/FLAC/OGG/OPUS files in one go. The bot waits briefly for the group, then processes them one by one.
- Use `/setcover` to replace the saved cover. The first person to configure the cover becomes the owner; only that Telegram account can change it.
- Use `/cancel` to cancel an active cover setup.

## Limits
- Maximum input size: 20 MB per audio.
- Maximum 30 audio files per batch; send larger collections in batches of 30.
- The bot stores its cover and owner setting in `/app/data`.
- Telegram Bot API download limits apply.
