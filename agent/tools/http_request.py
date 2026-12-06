"""发送单个 HTTP 请求，输出状态行、响应头与响应体。仅使用标准库。"""

import argparse
import ssl
import sys
import urllib.error
import urllib.request

MAX_BODY = 16384


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """返回 None 表示不跟随跳转，直接交回 3xx 响应。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def parse_headers(raw: str) -> dict[str, str]:
    headers = {}
    for line in raw.replace("\\n", "\n").splitlines():
        line = line.strip()
        if not line:
            continue
        name, separator, value = line.partition(":")
        if not separator:
            raise SystemExit(f"请求头格式应为 Name: value，收到 {line!r}")
        headers[name.strip()] = value.strip()
    return headers


def main() -> int:
    parser = argparse.ArgumentParser(description="发送单个 HTTP 请求")
    parser.add_argument("--url", required=True)
    parser.add_argument("--method", default="GET")
    parser.add_argument("--header", default="")
    parser.add_argument("--data", default="")
    parser.add_argument("--timeout", type=float, default=15)
    parser.add_argument("--follow", default="false")
    args = parser.parse_args()

    method = args.method.upper()
    if not args.url.lower().startswith(("http://", "https://")):
        print("仅支持 http:// 与 https:// 地址", file=sys.stderr)
        return 2

    # 测试目标常使用自签证书，这里默认不校验证书。
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    handlers: list[urllib.request.BaseHandler] = [urllib.request.HTTPSHandler(context=context)]
    if args.follow.strip().lower() not in {"true", "1", "yes"}:
        handlers.append(NoRedirect())
    opener = urllib.request.build_opener(*handlers)

    request = urllib.request.Request(
        args.url, data=args.data.encode() if args.data else None, method=method
    )
    for name, value in parse_headers(args.header).items():
        request.add_header(name, value)

    try:
        with opener.open(request, timeout=args.timeout) as response:
            status, reason = response.status, response.reason
            headers, payload = response.headers, response.read(MAX_BODY + 1)
    except urllib.error.HTTPError as exc:
        status, reason, headers = exc.code, exc.reason, exc.headers
        payload = exc.read(MAX_BODY + 1)
    except (urllib.error.URLError, OSError) as exc:
        print(f"请求失败: {exc}", file=sys.stderr)
        return 1

    print(f"{method} {args.url} -> {status} {reason}")
    for name, value in headers.items():
        print(f"{name}: {value}")
    print()
    print(payload[:MAX_BODY].decode("utf-8", errors="replace"))
    if len(payload) > MAX_BODY:
        print(f"\n[响应体已截断，仅显示前 {MAX_BODY} 字节]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
