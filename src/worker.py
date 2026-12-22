import base64
import hashlib
import hmac
import json
import os
import secrets
import time

from flask import Flask, Response, abort, jsonify, request
from pyodide.ffi import run_sync
from workers import wsgi

app = Flask(__name__)
PUBLIC_ORIGIN = "https://spaghrec2023.nico72113gamer.workers.dev"


def env():
    return request.environ["workers.env"]


def db():
    binding = getattr(env(), "DB", None)
    if binding is None:
        abort(503, description="Cloudflare D1 binding DB is not configured.")
    return binding


def jwt_secret():
    secret = getattr(env(), "JWT_SECRET", None)
    if not secret:
        abort(503, description="Set the JWT_SECRET Worker secret before using authentication.")
    return secret


def b64url(value):
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def make_token(claims, secret, lifetime=86400):
    now = int(time.time())
    payload = dict(claims)
    payload.update({"iat": now, "exp": now + lifetime})
    head = b64url(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    body = b64url(json.dumps(payload, separators=(",", ":")).encode())
    signing = f"{head}.{body}".encode()
    signature = b64url(hmac.new(secret.encode(), signing, hashlib.sha256).digest())
    return f"{head}.{body}.{signature}"


def read_token():
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        abort(401)
    parts = header[7:].strip().split(".")
    if len(parts) != 3:
        abort(401)
    signing = f"{parts[0]}.{parts[1]}".encode()
    expected = b64url(hmac.new(jwt_secret().encode(), signing, hashlib.sha256).digest())
    if not hmac.compare_digest(expected, parts[2]):
        abort(401)
    try:
        header_payload = json.loads(base64.urlsafe_b64decode(parts[0] + "=" * (-len(parts[0]) % 4)))
        payload = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
    except Exception:
        abort(401)
    if header_payload.get("alg") != "HS256" or int(payload.get("exp", 0)) <= int(time.time()):
        abort(401)
    return payload


def current_player():
    claims = read_token()
    player = run_sync(db().prepare(
        "SELECT accountId, platformId, username, displayName, Level, XP, isDeveloper, bio, Authorization "
        "FROM players WHERE accountId = ?"
    ).bind(int(claims["sub"])).first())
    if not player or not hmac.compare_digest(str(player["Authorization"]), str(claims.get("Authorization", ""))):
        abort(401)
    return player


def issue_player_token(player, role="gameclient"):
    claims = {
        "iss": PUBLIC_ORIGIN,
        "aud": "recnet",
        "client_id": "recnet",
        "role": "developer" if player.get("isDeveloper") else role,
        "Authorization": player["Authorization"],
        "sub": int(player["accountId"]),
        "idp": "local",
        "scope": []
    }
    return make_token(claims, jwt_secret())


def json_asset(filename):
    response = run_sync(env().ASSETS.fetch(f"https://assets.local/{filename}"))
    if response.status >= 400:
        abort(response.status)
    return json.loads(run_sync(response.text()))


@app.after_request
def cors(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
    return response



API_ROUTES = [
    {"method": "GET", "path": "/", "description": "Project website and API dashboard"},
    {"method": "GET", "path": "/health", "description": "Service health check"},
    {"method": "GET", "path": "/api", "description": "Built-in API overview"},
    {"method": "GET", "path": "/api/routes", "description": "Machine-readable route list"},
    {"method": "GET", "path": "/api/versioncheck/v4", "description": "Client version check"},
    {"method": "GET", "path": "/auth/eac/challenge", "description": "Legacy 2023 authentication challenge compatibility"},
    {"method": "POST", "path": "/api/PlayerReporting/v1/deviceId", "description": "Device reporting compatibility"},
    {"method": "GET", "path": "/api/config/v1/amplitude", "description": "Telemetry configuration compatibility"},
    {"method": "POST", "path": "/auth/cachedlogin/forplatformids", "description": "Bulk cached-login compatibility"},
    {"method": "GET", "path": "/api/config/v2", "description": "Game configuration"},
    {"method": "GET", "path": "/api/gameconfigs/v1/all", "description": "Game config collection"},
    {"method": "POST", "path": "/accounts/account/create", "description": "Create an account"},
    {"method": "POST", "path": "/auth/connect/token", "description": "Issue a login token"},
    {"method": "GET", "path": "/auth/cachedlogin/forplatformid/<platform>/<platformId>", "description": "Find cached login by platform ID"},
    {"method": "GET", "path": "/accounts/account/me", "description": "Get the authenticated account"},
    {"method": "GET", "path": "/accounts/account/<id>", "description": "Get a public account profile"},
    {"method": "GET", "path": "/api/avatar/v2", "description": "Get avatar data"},
    {"method": "GET", "path": "/api/avatar/v4/items", "description": "Get unlocked avatar items"},
    {"method": "GET", "path": "/api/equipment/v2/getUnlocked", "description": "Get unlocked equipment"},
    {"method": "POST", "path": "/match/player/heartbeat", "description": "Update player heartbeat"},
    {"method": "GET", "path": "/match/config", "description": "Photon and matchmaking diagnostics"}
]

@app.route("/api", methods=["GET"])
def api_overview():
    return jsonify({
        "name": "Spaghetti Rec 2023 API",
        "version": "1.0.0",
        "baseUrl": request.host_url.rstrip("/"),
        "documentation": "/api/routes",
        "routes": API_ROUTES
    })

@app.route("/api/routes", methods=["GET"])
def api_routes():
    return jsonify({"count": len(API_ROUTES), "routes": API_ROUTES})

@app.route("/", methods=["GET"])
def index():
    # Preserve the service-discovery document returned by the legacy server.
    base = request.host_url.rstrip("/")
    services = {
        "Accounts": f"{base}/accounts/", "API": base, "Auth": f"{base}/auth/",
        "BugReporting": f"{base}/bugreporting/", "Cards": f"{base}/cards/",
        "CDN": f"{base}/cdn/", "Chat": f"{base}/chat/", "Clubs": f"{base}/clubs/",
        "CMS": "https://cms.rec.net", "Commerce": f"{base}/commerce/",
        "Data": f"{base}/data/", "DataCollection": f"{base}/datacollection/",
        "Discovery": f"{base}/discovery/", "Econ": f"{base}/econ/",
        "GameLogs": f"{base}/gamelogs/", "Geo": f"{base}/geo/",
        "Images": f"{base}/img/", "Leaderboard": f"{base}/leaderboard/",
        "Link": f"{base}/link/", "Lists": f"{base}/lists/",
        "Matchmaking": f"{base}/match/", "Moderation": f"{base}/moderation/",
        "Notifications": f"{base}/notify/", "PlatformNotifications": f"{base}/platformnotifications/",
        "PlayerSettings": f"{base}/playersettings/", "RoomComments": f"{base}/roomcomments/",
        "Rooms": f"{base}/roomserver/", "Storage": f"{base}/storage/",
        "Strings": f"{base}/strings/", "StringsCDN": f"{base}/strings/",
        "Studio": f"{base}/studio/", "Thorn": f"{base}/thorn/",
        "Videos": f"{base}/videos/", "WWW": "https://OldRecRoom.com/"
    }
    return jsonify(services)


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"ok": True, "service": "Spaghetti Rec 2023 API", "storage": "Cloudflare D1"})


@app.route("/api/versioncheck/v4", methods=["GET"])
def versioncheck():
    # The legacy 2023 client expects a JSON version-status object even when
    # the optional version query parameter is absent.
    return jsonify({"VersionStatus": 0, "UpdateNotificationStage": 0})


@app.route("/auth/eac/challenge", methods=["GET"])
def eac_challenge():
    return jsonify("52e30238-3e90-4025-a7a9-d6cdd66002a1")


@app.route("/api/PlayerReporting/v1/deviceId", methods=["POST"])
def player_reporting_device_id():
    return jsonify([])


@app.route("/api/config/v1/amplitude", methods=["GET"])
def amplitude_config():
    return jsonify({
        "AmplitudeKey": "",
        "UseRudderStack": False,
        "RudderStackKey": "",
        "UseStatSig": False,
        "StatSigKey": "",
        "StatSigEnvironment": 0
    })


@app.route("/auth/cachedlogin/forplatformids", methods=["POST"])
def cached_login_bulk():
    return jsonify([])


@app.route("/api/config/v2", methods=["GET"])
def config_v2():
    data = json_asset("config.json")
    data["ShareBaseUrl"] = request.host_url.rstrip("/") + "/"
    return jsonify(data)


@app.route("/api/gameconfigs/v1/all", methods=["GET"])
def gameconfigs():
    return jsonify(json_asset("GC.json"))


@app.route("/match/config", methods=["GET"])
def matchmaking_config():
    # Keep the Photon transport separate from ordinary HTTPS API routing.
    photon_app_id = getattr(env(), "PHOTON_APP_ID", "")
    photon_region = getattr(env(), "PHOTON_REGION", "")
    photon_endpoint = getattr(env(), "PHOTON_ENDPOINT", "")
    return jsonify({
        "apiBaseUrl": request.host_url.rstrip("/"),
        "matchmakingConfigured": bool(photon_endpoint),
        "photonConfigured": bool(photon_app_id and photon_region),
        "photon": {
            "appId": photon_app_id or None,
            "region": photon_region or None,
            "endpoint": photon_endpoint or None
        },
        "note": "Cloudflare Workers HTTP APIs do not create a Photon game server. Configure a real Photon application/region or a separately hosted compatible game transport."
    })


@app.route("/accounts/account/create", methods=["POST"])
def create_account():
    data = request.form.to_dict() if request.form else (request.get_json(silent=True) or {})
    try:
        platform_id = int(data.get("platformId", data.get("platform_id")))
    except (TypeError, ValueError):
        return jsonify({"success": False, "error": "platformId is required and must be numeric."}), 400
    existing = run_sync(db().prepare(
        "SELECT accountId FROM players WHERE platformId = ?"
    ).bind(platform_id).first())
    if existing:
        return jsonify({"success": False, "error": "This platform account is already registered.", "value": ""}), 409
    username = "Player" + secrets.token_hex(4)
    authorization = secrets.token_urlsafe(48)
    run_sync(db().prepare(
        "INSERT INTO players (platformId, deviceId, username, displayName, Authorization, createdAt) VALUES (?, ?, ?, ?, ?, ?)"
    ).bind(platform_id, str(data.get("deviceId", data.get("device_id", ""))), username, username, authorization, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())).run())
    player = run_sync(db().prepare(
        "SELECT accountId, platformId, username, displayName, Level, XP, isDeveloper, bio, Authorization FROM players WHERE platformId = ?"
    ).bind(platform_id).first())
    return jsonify({"success": True, "error": "", "value": player}), 201


@app.route("/auth/connect/token", methods=["POST"])
def connect_token():
    data = request.form.to_dict() if request.form else (request.get_json(silent=True) or {})
    grant = data.get("grant_type", "")
    if grant == "create_account":
        created = create_account()
        if isinstance(created, tuple):
            created_response, created_status = created
            if created_status >= 400:
                return created_response, created_status
        else:
            created_response = created
            if created_response.status_code >= 400:
                return created_response
        try:
            platform_id = int(data.get("platform_id", data.get("platformId")))
        except (TypeError, ValueError):
            return jsonify({"error": "invalid_request", "error_description": "platform_id is required"}), 400
        player = run_sync(db().prepare(
            "SELECT accountId, platformId, username, displayName, Level, XP, isDeveloper, bio, Authorization FROM players WHERE platformId = ?"
        ).bind(platform_id).first())
        if not player:
            return jsonify({"error": "server_error", "error_description": "Account creation did not return an account"}), 500
        token = issue_player_token(player)
        return jsonify({"access_token": token, "refresh_token": token, "token_type": "Bearer", "expires_in": 86400, "error": "", "error_description": "", "key": ""})
    if grant not in ("cached_login", "web_login"):
        return jsonify({"error": "unsupported_grant_type", "error_description": "Unsupported grant_type"}), 400
    try:
        account_id = int(data.get("account_id", data.get("accountId")))
    except (TypeError, ValueError):
        return jsonify({"error": "invalid_request", "error_description": "account_id is required"}), 400
    player = run_sync(db().prepare(
        "SELECT accountId, platformId, username, displayName, Level, XP, isDeveloper, bio, Authorization FROM players WHERE accountId = ?"
    ).bind(account_id).first())
    if not player:
        return jsonify({"error": "invalid_grant", "error_description": "Account not found"}), 401
    token = issue_player_token(player, "webclient" if grant == "web_login" else "gameclient")
    return jsonify({"access_token": token, "refresh_token": token, "token_type": "Bearer", "expires_in": 86400, "error": "", "error_description": "", "key": ""})


@app.route("/auth/cachedlogin/forplatformid/<platform>/<int:platform_id>", methods=["GET"])
def cached_login(platform, platform_id):
    player = run_sync(db().prepare(
        "SELECT accountId, platformId, lastLoginTime FROM players WHERE platformId = ?"
    ).bind(platform_id).first())
    if not player:
        return jsonify([])
    return jsonify([{"platform": 0, "platformId": platform_id, "accountId": player["accountId"], "lastLoginTime": player.get("lastLoginTime")} ])


@app.route("/accounts/account/me", methods=["GET"])
def account_me():
    player = dict(current_player())
    player.pop("Authorization", None)
    return jsonify(player)


@app.route("/accounts/account/<int:player_id>", methods=["GET"])
def account_by_id(player_id):
    player = run_sync(db().prepare(
        "SELECT accountId, username, displayName, Level, XP, bannerImage, personalPronouns, identityFlags, createdAt, isDeveloper, isJunior, bio, platforms, profileImage FROM players WHERE accountId = ?"
    ).bind(player_id).first())
    if not player:
        abort(404)
    return jsonify(player)


@app.route("/api/avatar/v2", methods=["GET"])
def avatar_v2():
    player = current_player()
    return jsonify({"OutfitSelections": "", "FaceFeatures": "", "SkinColor": "", "HairColor": "", "AccountId": player["accountId"]})


@app.route("/api/avatar/v4/items", methods=["GET"])
def avatar_items():
    current_player()
    return jsonify([])


@app.route("/api/equipment/v2/getUnlocked", methods=["GET"])
def equipment_unlocked():
    current_player()
    return jsonify([])


@app.route("/match/player/heartbeat", methods=["POST"])
def heartbeat():
    player = current_player()
    payload = request.get_json(silent=True) or {}
    run_sync(db().prepare(
        "INSERT INTO heartbeats (playerId, statusVisibility, platform, deviceClass, roomInstance, appVersion, lastOnline) "
        "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(playerId) DO UPDATE SET "
        "statusVisibility=excluded.statusVisibility, platform=excluded.platform, deviceClass=excluded.deviceClass, "
        "roomInstance=excluded.roomInstance, appVersion=excluded.appVersion, lastOnline=excluded.lastOnline"
    ).bind(int(player["accountId"]), int(payload.get("statusVisibility", 3)), int(payload.get("platform", -1)),
           int(payload.get("deviceClass", 0)), json.dumps(payload.get("roomInstance")), int(payload.get("appVersion", 2023)),
           time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())).run())
    return jsonify({"playerId": player["accountId"], "isOnline": True, "lastOnline": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})


@app.errorhandler(404)
def not_found(error):
    return jsonify({"error": "not_found"}), 404


@app.errorhandler(401)
def unauthorized(error):
    return jsonify({"error": "unauthorized"}), 401


@app.errorhandler(503)
def unavailable(error):
    return jsonify({"error": "service_unavailable", "message": str(error.description)}), 503


Default = wsgi.entrypoint(app)
