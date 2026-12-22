# Spaghetti Rec 2023 — Cloudflare Worker migration

This branch adds a single Cloudflare Python Worker entry point for the HTTP API and a small status website. It replaces the old Dev Tunnel base URL in the legacy URL helper and game configuration, and introduces Cloudflare D1 for persistent account and heartbeat records.

## Important scope note

This is a migration foundation for the core connection path, not a claim that every legacy route in `VisualRec/Server.py` and `VisualRec/WebServer.py` has been ported. The legacy scripts still contain filesystem, image-processing, socket, and multi-process behavior that cannot simply be run unchanged as one Worker. The Worker currently implements health, version/config, account creation/lookup, token issuance/verification, avatar/equipment placeholders, heartbeat persistence, and a separate Photon/matchmaking diagnostic endpoint. Additional legacy routes need to be ported to D1/R2/Workers-compatible APIs before switching all clients over.

## Cloudflare setup

1. Create a D1 database named `spaghetti-rec-2023` in the Cloudflare dashboard.
2. Copy its database ID into `wrangler.jsonc`, replacing `REPLACE_WITH_YOUR_D1_DATABASE_ID`.
3. Install Node.js and uv, then install Wrangler/Python Worker tooling:
   ```sh
   npm install
   uv sync
   ```
4. Apply the schema:
   ```sh
   npx wrangler d1 migrations apply spaghetti-rec-2023 --remote
   ```
5. Set a strong signing secret (do not put it in source code):
   ```sh
   npx wrangler secret put JWT_SECRET
   ```
6. Optional Photon settings are separate Worker variables/secrets. Set `PHOTON_APP_ID`, `PHOTON_REGION`, and `PHOTON_ENDPOINT` only when you have a real Photon application and the matching game transport endpoint. The HTTP Worker itself is not a Photon server.
7. Test locally with `uv run pywrangler dev`, then deploy with `uv run pywrangler deploy`.

## Routes added to the Worker

- `GET /health`
- `GET /api/versioncheck/v4?v=20211022`
- `GET /api/config/v2`
- `GET /api/gameconfigs/v1/all`
- `POST /accounts/account/create`
- `POST /auth/connect/token` (`cached_login`, `web_login`, and `create_account`)
- `GET /accounts/account/me` (Bearer token required)
- `GET /accounts/account/<id>`
- `GET /auth/cachedlogin/forplatformid/<platform>/<platformId>`
- `POST /match/player/heartbeat` (Bearer token required)
- `GET /match/config` (reports Photon configuration independently)

## Photon / matchmaking

The API hostname is HTTPS on Cloudflare. Photon gameplay transport is a separate service/protocol. Do not point a Photon client at the Worker HTTPS URL unless the game build is explicitly designed to use a compatible WebSocket/HTTP transport. Configure a Photon App ID, region, and actual Photon endpoint separately, then verify that the 2023 client expects the same values and protocol. `GET /match/config` reports whether those settings are present; it does not fabricate a successful Photon connection.

## Existing deployment

The source tree contains the older two-port Python server. Deploy this branch as a Python Worker using the configuration above; do not run `main.py` as the Worker entry point. The current production Worker may be deployed from a different repository, so this branch will not change the live `workers.dev` service until it is connected/deployed in Cloudflare.
