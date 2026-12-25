# Audio Tag & Cover Bot

A focused Telegram bot that embeds metadata and a cover image **inside** an audio file.

## Features
- Upload an audio file, then a cover photo.
- Enter `Title | Artist | Album | Genre`.
- Returns a new file with tags and cover artwork embedded.
- Supports MP3, M4A, FLAC, OGG Vorbis and OGG Opus.
- No AI/API key required.

## Setup
1. Create a Telegram bot with BotFather and copy its token.
2. Set `BOT_TOKEN` in Railway Variables (or in a local `.env` file).
3. Deploy this repository using the included Dockerfile.

## Use
Send `/start`, upload audio, upload the cover photo, then send:
`Title | Artist | Album | Genre`

Use `/cancel` to stop.

## Limits
Telegram bot file downloads are limited by Telegram's Bot API. This project currently accepts files up to 20 MB. It sends the finished audio as a document so Telegram does not re-encode or strip its embedded metadata.
