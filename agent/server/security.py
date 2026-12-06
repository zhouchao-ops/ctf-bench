import secrets
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import JSONResponse


class AccessGuard:
    """Serve the direct-access console while retaining MCP and worker credentials."""

    def __init__(
        self,
        app,
        token: str,
        public_url: str,
        admin_token=None,
        worker_token=None,
        console_no_auth=False,
    ):
        self.app, self.token = app, token
        self.admin_token, self.worker_token = admin_token or token, worker_token
        self.console_no_auth = console_no_auth
        self.origins = {
            public_url.rstrip("/"),
            "http://localhost:8765",
            "http://127.0.0.1:8765",
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        }
        self.hosts = {"localhost", "127.0.0.1", "testserver", urlsplit(public_url).hostname}

    async def __call__(self, scope, receive, send):
        if scope["type"] not in {"http", "websocket"}:
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        host = headers.get("host", "").split(":")[0]
        error, status = None, 403
        if host not in self.hosts:
            error = "Host 不受信任"
        elif headers.get("origin") and headers["origin"] not in self.origins:
            error = "Origin 不受信任"
        elif scope["type"] == "websocket":
            # Terminal sockets authenticate in their first frame, never in the URL.
            return await self.app(scope, receive, send)
        elif scope["path"].startswith(("/api", "/mcp")):
            authorization = headers.get("authorization", "")
            path = scope["path"]
            internal_api = (
                path.startswith(("/api/evolution/worker/", "/api/evolution/agent/"))
                or path == "/api/events"
            )
            if self.console_no_auth and path.startswith("/api/") and not internal_api:
                return await self.app(scope, receive, send)
            allowed = [self.admin_token]
            if path.startswith(("/mcp", "/api/evolution/agent/")) or (
                path == "/api/events" and scope["method"] == "POST"
            ):
                allowed.append(self.token)
            if path.startswith("/api/evolution/worker/"):
                allowed = [self.worker_token] if self.worker_token else []
            if not any(
                secrets.compare_digest(authorization.encode(), f"Bearer {value}".encode())
                for value in allowed
            ):
                error, status = "访问令牌无效", 401
        if error:
            if scope["type"] == "websocket":
                return await send({"type": "websocket.close", "code": 1008, "reason": error})
            response = JSONResponse(
                {"detail": error},
                status_code=status,
                headers={"WWW-Authenticate": "Bearer"} if status == 401 else None,
            )
            return await response(scope, receive, send)
        return await self.app(scope, receive, send)
