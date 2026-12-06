#!/usr/bin/env python3
"""Qiming's independent terminal client. Python standard library only."""

import argparse
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

LABELS = {
    "idle": "待机",
    "reading": "读题",
    "thinking": "思考",
    "hint": "获取提示",
    "acting": "场景操作",
    "success": "提交成功",
    "failure": "调整方案",
}
ACTIVE = {"queued", "running"}


def clean(value):
    """Untrusted output must not issue terminal control sequences."""
    value = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", str(value or ""))
    return "".join(char for char in value if char in "\n\t" or ord(char) >= 32).replace("\x7f", "")


class Client:
    def __init__(self, url, token):
        self.url, self.token = url.rstrip("/"), token
        # The Qiming service is local/LAN; a host HTTP proxy would otherwise
        # intercept 127.0.0.1 requests and return 502.
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(self, path, body=None):
        request = urllib.request.Request(
            self.url + "/api/agent" + path,
            data=json.dumps(body, ensure_ascii=False).encode() if body is not None else None,
            headers={
                "Content-Type": "application/json",
                **({"Authorization": "Bearer " + self.token} if self.token else {}),
            },
        )
        try:
            with self.opener.open(request, timeout=20) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            try:
                message = json.load(exc).get("detail", f"服务返回 {exc.code}")
            except (ValueError, AttributeError):
                message = f"服务返回 {exc.code}"
            raise RuntimeError(clean(message)) from None
        except (urllib.error.URLError, TimeoutError) as exc:
            raise RuntimeError("无法连接启明服务，请检查地址与网络") from exc

    def download(self, path, target):
        request = urllib.request.Request(
            self.url + "/api/agent" + path,
            headers={"Authorization": "Bearer " + self.token} if self.token else {},
        )
        try:
            with self.opener.open(request, timeout=120) as response, open(
                target, "wb"
            ) as output:
                shutil.copyfileobj(response, output)
        except urllib.error.HTTPError as exc:
            try:
                message = json.load(exc).get("detail", f"服务返回 {exc.code}")
            except (ValueError, AttributeError):
                message = f"服务返回 {exc.code}"
            raise RuntimeError(clean(message)) from None
        except (urllib.error.URLError, TimeoutError) as exc:
            raise RuntimeError("无法连接启明服务，请检查地址与网络") from exc
        except OSError as exc:
            raise RuntimeError(f"无法写入目标文件: {exc}") from exc

    def watch(self, task_id):
        cursor, failures, streaming = 0, 0, False
        while True:
            try:
                result = self.call(f"/tasks/{task_id}/activity?after={cursor}")
                failures = 0
            except RuntimeError:
                failures += 1
                if failures >= 4:
                    raise
                print("\n  · 连接暂时中断，正在重连…", flush=True)
                time.sleep(2)
                continue
            for event in result["items"]:
                text = clean(event.get("text"))
                if event["kind"] == "text":
                    if not streaming:
                        print("\n  启明 › ", end="", flush=True)
                    print(text, end="", flush=True)
                    streaming = True
                else:
                    if streaming:
                        print()
                        streaming = False
                    label = LABELS.get(event["state"], "执行中")
                    tool = " / " + clean(event["tool"]) if event.get("tool") else ""
                    print(f"\n  ◇ {label}{tool}\n    {text}", flush=True)
            cursor = result["cursor"]
            if result["done"] and len(result["items"]) < 200:
                print(
                    "\n  ────────────────────────────────────────────────\n"
                    "  本轮结束 · 可继续输入追加指令，或 /new 新建任务\n"
                )
                return
            time.sleep(0.05 if len(result["items"]) == 200 else 0.6)


def main(argv=None):
    parser = argparse.ArgumentParser(description="启明终端")
    parser.add_argument("prompt", nargs="?", help="直接执行一条任务")
    parser.add_argument(
        "--export",
        metavar="TASK_ID",
        help="下载指定任务的运行记录 zip 后退出",
    )
    parser.add_argument(
        "--output",
        "-o",
        metavar="PATH",
        help="--export 的输出路径（默认 qiming-task-<ID>.zip）",
    )
    parser.add_argument(
        "--chain",
        action="store_true",
        help="--export 时导出整个会话链（默认只导出一轮）",
    )
    parser.add_argument(
        "--report",
        action="store_true",
        help="下载可读报告而不是原始 ZIP（默认 Markdown）",
    )
    parser.add_argument(
        "--format",
        choices=("md", "html"),
        help="--report 的格式（默认 md）",
    )
    parser.add_argument(
        "--url",
        default=os.environ.get("QIMING_URL")
        or os.environ.get("XINGYUN_URL", "http://localhost:8765"),
        help="启明服务地址",
    )
    args = parser.parse_args(argv)
    if args.export and args.prompt is not None:
        parser.error("--export 与任务内容不能同时使用")
    if args.export and not re.fullmatch(r"[0-9a-f]{32}", args.export):
        parser.error("任务 ID 必须是 32 位十六进制")
    if args.format and not args.report:
        parser.error("--format 只能与 --report 一起使用")
    if args.report and not args.export:
        parser.error("--report 需要配合 --export 使用")
    if args.prompt is not None and (not args.prompt.strip() or args.prompt.startswith("/")):
        parser.error("任务内容不能为空；斜杠指令请在交互模式中使用")
    parsed = urllib.parse.urlsplit(args.url)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
    ):
        parser.error("服务地址必须是 http(s) URL，且不能包含访问凭据")
    secret = (
        os.environ.get("QIMING_TOKEN")
        or os.environ.get("XINGYUN_TOKEN")
        or os.environ.get("KALI_ADMIN_TOKEN")
        or ""
    )
    client = Client(args.url, secret)
    print(
        "\n  ✦  启明\n"
        "  面向复杂网络环境的自主漏洞挖掘与风险验证智能体\n\n"
        "  /new 新任务   /tasks 任务列表   /use ID 继续任务\n"
        "  /export [ID] [路径] 原始 ZIP   /report [ID] [路径] 任务报告\n"
        "  /stop 停止任务   /quit 退出   Ctrl+C 中止等待\n"
    )
    if args.export:
        fmt = args.format or ("md" if args.report else "zip")
        stem = (
            "qiming-report"
            if fmt != "zip"
            else ("qiming-session" if args.chain else "qiming-task")
        )
        target = args.output or f"{stem}-{args.export}.{fmt}"
        if os.path.isdir(target):
            target = os.path.join(target, f"{stem}-{args.export}.{fmt}")
        query = f"?chain={'true' if args.chain else 'false'}&format={fmt}"
        try:
            client.download(f"/tasks/{args.export}/export{query}", target)
        except RuntimeError as exc:
            print("  " + clean(exc), file=sys.stderr)
            return 1
        print(f"  已导出: {target}")
        return 0
    current = None
    one_shot = args.prompt
    try:
        status = client.call("/status")
        if not status["available"] or not status["configured"]:
            print("  智能体运行环境尚未配置，请在服务端完成配置。", file=sys.stderr)
            return 1
        while True:
            try:
                prompt = one_shot if one_shot is not None else input("  你 › ").strip()
                if prompt in {"/quit", "/exit"}:
                    return 0
                if prompt == "/new":
                    current = None
                    print("  已开始新会话。")
                    continue
                if prompt == "/tasks":
                    for task in client.call("/tasks")["items"]:
                        turns = task.get("turn_count") or 1
                        suffix = f"  {turns} 轮" if turns > 1 else ""
                        print(
                            f"  {task['id']}  {task['status']:12}  "
                            f"{clean(task['title'])}{suffix}"
                        )
                    continue
                if prompt.startswith("/use "):
                    chosen = prompt.split(maxsplit=1)[1]
                    if not re.fullmatch(r"[0-9a-f]{32}", chosen):
                        print("  请输入 /tasks 中显示的完整任务 ID。")
                        continue
                    task = client.call("/tasks/" + chosen)
                    current = task["id"]
                    print("  已选择：" + clean(task["title"]))
                    if task["status"] in ACTIVE:
                        client.watch(current)
                    continue
                if prompt.startswith("/report"):
                    parts = prompt.split()
                    task_id = parts[1] if len(parts) > 1 else current
                    if not task_id:
                        print("  用法: /report [任务ID] [输出路径]")
                        continue
                    if not re.fullmatch(r"[0-9a-f]{32}", task_id):
                        print("  请输入 /tasks 中显示的完整任务 ID。")
                        continue
                    target = (
                        parts[2]
                        if len(parts) > 2
                        else f"qiming-report-{task_id}.md"
                    )
                    try:
                        client.download(
                            f"/tasks/{task_id}/export?chain=true&format=md",
                            target,
                        )
                        print(f"  已导出报告: {target}")
                    except RuntimeError as exc:
                        print("  " + clean(exc), file=sys.stderr)
                    continue
                if prompt.startswith("/export"):
                    parts = prompt.split()
                    task_id = parts[1] if len(parts) > 1 else current
                    if not task_id:
                        print("  用法: /export [任务ID] [输出路径]")
                        continue
                    if not re.fullmatch(r"[0-9a-f]{32}", task_id):
                        print("  请输入 /tasks 中显示的完整任务 ID。")
                        continue
                    target = parts[2] if len(parts) > 2 else f"qiming-task-{task_id}.zip"
                    try:
                        client.download(f"/tasks/{task_id}/export", target)
                        print(f"  已导出: {target}")
                    except RuntimeError as exc:
                        print("  " + clean(exc), file=sys.stderr)
                    continue
                if prompt == "/stop":
                    if current:
                        client.call(f"/tasks/{current}/cancel", {})
                        print("  停止请求已提交。")
                    else:
                        print("  当前没有任务。")
                    continue
                if not prompt:
                    continue
                if prompt.startswith("/"):
                    print(
                        "  未知指令。可用：/new /tasks /use ID "
                        "/export [ID] [路径] /report [ID] [路径] /stop /quit"
                    )
                    continue
                task = client.call(
                    f"/tasks/{current}/continue" if current else "/tasks", {"prompt": prompt}
                )
                current = task["id"]
                print("  任务已进入队列 · " + current)
                client.watch(current)
                if one_shot is not None:
                    return 0 if client.call(f"/tasks/{current}")["status"] == "completed" else 1
            except KeyboardInterrupt:
                print("\n  已停止等待，服务端任务仍在执行。输入 /stop 可终止任务。")
                if one_shot is not None:
                    return 130
            except RuntimeError as exc:
                print("  " + clean(exc), file=sys.stderr)
                if one_shot is not None:
                    return 1
    except EOFError:
        return 0
    except (RuntimeError, KeyboardInterrupt) as exc:
        print("\n  " + clean(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
