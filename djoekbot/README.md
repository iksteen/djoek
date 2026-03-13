# djoekbot

`djoekbot` is a standalone IRC bot for controlling djoek.

Current behavior:

- connects to a configured IRC server with or without SSL
- optionally identifies to NickServ
- joins one or more configured channels
- joins a configured invite-only channel when invited
- rejoins a configured channel after being kicked
- parses `!dj+ <text containing a YouTube ID>`
- parses `!yay` / `!boo` to vote on the current song
- responds to `!np` with the current song and radio URL
- calls djoek's `/library/` endpoint with an HS256 machine token
- enqueues `youtube:<id>`

## Usage

```bash
cd djoekbot
python -m venv .venv
. .venv/bin/activate
pip install -e .
djoekbot \
  --host irc.example.org \
  --port 6697 \
  --ssl \
  --nickname djoekbot \
  --channel '#music' \
  --channel '#requests' \
  --djoek-url http://localhost:8001 \
  --radio-url https://radio.example.org \
  --djoek-shared-secret change-me \
  --djoek-audience djoek-m2m-api
```

Environment variables are also supported:

- `DJOEKBOT_HOST`
- `DJOEKBOT_PORT`
- `DJOEKBOT_SSL`
- `DJOEKBOT_SSL_VERIFY`
- `DJOEKBOT_DJOEK_URL`
- `DJOEKBOT_RADIO_URL`
- `DJOEKBOT_DJOEK_SHARED_SECRET`
- `DJOEKBOT_DJOEK_AUDIENCE`
- `DJOEKBOT_DJOEK_ISSUER`
- `DJOEKBOT_NICKNAME`
- `DJOEKBOT_REALNAME`
- `DJOEKBOT_USERNAME`
- `DJOEKBOT_CHANNELS`
- `DJOEKBOT_SERVER_PASSWORD`
- `DJOEKBOT_NICKSERV_ACCOUNT`
- `DJOEKBOT_NICKSERV_PASSWORD`
- `DJOEKBOT_NICKSERV_WAIT_SECONDS`

Set `DJOEKBOT_SSL_VERIFY=0` or pass `--insecure` to disable TLS certificate verification.

For multiple channels, repeat `--channel` or set `DJOEKBOT_CHANNELS` to a comma-separated list such as `#music,#requests`.

The bot mints an HS256 bearer token per command with:

- `sub = irc|<server>|<nickname>`
- `userinfo.nickname = <nickname>`
