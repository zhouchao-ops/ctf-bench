"""Render readable Markdown/HTML reports from Qiming task logs.

The raw Claude Code JSONL is complete but not pleasant to read.  This module
turns one task or a conversation chain into:

    report.md    task/session summary plus numbered steps
    report.html  the same content with collapsible tool arguments/results

Tool inputs and outputs are clipped in the report; the complete content stays
in the raw JSONL and tool-run files shipped in the ZIP.
"""

from __future__ import annotations

import html
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
MAX_TEXT = 20_000
MAX_INPUT = 6_000
MAX_OUTPUT = 8_000
MAX_RESULT = 40_000

HTML_CSS = """
:root{color-scheme:light}
*{box-sizing:border-box}
body{margin:0;padding:32px 20px 60px;background:#f4f6f8;color:#1f2933;
  font:15px/1.7 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC",
  "Hiragino Sans GB","Microsoft YaHei",sans-serif}
main{max-width:980px;margin:0 auto;background:#fff;border:1px solid #dfe5ea;
  border-radius:14px;padding:34px 38px;box-shadow:0 12px 40px rgba(30,50,70,.06)}
h1{font-size:26px;margin:0 0 6px;line-height:1.3}
h2{font-size:20px;margin:38px 0 14px;padding-top:22px;border-top:1px solid #e5eaee}
h3{font-size:15px;margin:22px 0 8px;color:#334155}
.sub{color:#64748b;margin:0 0 20px}
.meta{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));
  gap:10px 22px;margin:18px 0;padding:16px 18px;background:#f8fafc;
  border:1px solid #e5eaee;border-radius:10px}
.meta div{min-width:0}
.meta dt{font-size:12px;color:#718096;margin-bottom:2px}
.meta dd{margin:0;word-break:break-word}
.stats{display:flex;flex-wrap:wrap;gap:10px;margin:14px 0}
.stat{padding:10px 14px;border-radius:9px;background:#eef7f5;border:1px solid #d5e9e4}
.stat b{display:block;font-size:19px;color:#0f766e}
.stat span{font-size:12px;color:#64748b}
.badge{display:inline-block;padding:2px 9px;border-radius:999px;font-size:12px;
  background:#eef2f6;color:#475569;font-weight:500}
.badge.completed{background:#e8f7ef;color:#15803d}
.badge.failed,.badge.cancelled,.badge.interrupted{background:#fdecec;color:#b91c1c}
.badge.running,.badge.queued{background:#eef4ff;color:#1d4ed8}
table{width:100%;border-collapse:collapse;margin:12px 0;font-size:13px}
th,td{padding:7px 9px;border-bottom:1px solid #e5eaee;text-align:left}
th{color:#64748b;font-weight:500;background:#fafbfc}
pre{white-space:pre-wrap;word-break:break-word;background:#f6f8fa;
  border:1px solid #e5eaee;border-radius:8px;padding:12px 14px;margin:8px 0;
  font:13px/1.55 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
  max-height:520px;overflow:auto}
.prompt{background:#fbfcfd}
.result{background:#f7fbfa;border-color:#d8e9e4}
details{margin:8px 0;border:1px solid #e5eaee;border-radius:8px;padding:8px 12px}
summary{cursor:pointer;color:#475569;font-size:13px;font-weight:500}
details pre{max-height:420px}
.steps{list-style:none;padding:0;margin:0}
.steps>li{margin:0 0 16px;padding:14px 16px;border:1px solid #e5eaee;
  border-radius:10px;background:#fff}
.step-head{display:flex;align-items:center;gap:9px;margin-bottom:8px}
.step-no{display:inline-flex;align-items:center;justify-content:center;
  width:24px;height:24px;border-radius:50%;background:#0f766e;color:#fff;
  font-size:12px;font-weight:600;flex:none}
.step-kind{font-size:13px;font-weight:600;color:#0f766e}
.step-kind.thinking{color:#7c3aed}
.step-kind.terminal{color:#b45309}
.step-kind.tool_result{color:#b45309}
.step-head code{font-size:13px;color:#1f2933;background:#f1f5f9;padding:1px 6px;
  border-radius:5px}
.text{white-space:pre-wrap;word-break:break-word}
.text.thinking{color:#5b21b6;background:#faf5ff;border-left:3px solid #c4b5fd;
  padding:8px 12px;border-radius:0 8px 8px 0}
.text.terminal{color:#78350f;background:#fffbeb;border-left:3px solid #fcd34d;
  padding:8px 12px;border-radius:0 8px 8px 0}
.tool-detail{margin-top:6px}
.error{color:#b91c1c}
@media print{body{background:#fff;padding:0}main{border:0;box-shadow:none;padding:0}
  details{break-inside:avoid}pre{max-height:none}}
"""


def _clean(value) -> str:
    text = ANSI_RE.sub("", str(value or ""))
    text = "".join(
        char for char in text if char in "\n\t" or ord(char) >= 32
    ).replace("\x7f", "")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _clip(value, limit: int) -> str:
    text = _clean(value).strip()
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + (
        "\n\n…（已截断；完整内容见 ZIP 内的 raw.jsonl / tool-runs，"
        "或直接查看 activity.jsonl）"
    )


def _pretty(value, limit: int = MAX_INPUT) -> str:
    if isinstance(value, str):
        text = value
    else:
        try:
            text = json.dumps(value, ensure_ascii=False, indent=2)
        except (TypeError, ValueError):
            text = str(value)
    return _clip(text, limit)


def _content_text(content, limit: int = MAX_OUTPUT) -> str:
    if isinstance(content, str):
        return _clip(content, limit)
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text") or ""))
            elif isinstance(block, dict):
                parts.append(_pretty(block, limit))
            else:
                parts.append(str(block))
        return _clip("\n".join(part for part in parts if part), limit)
    return _pretty(content, limit)


def _read_jsonl(path: Path):
    if not path.is_file():
        return
    try:
        with path.open("r", encoding="utf-8", errors="replace") as source:
            for line in source:
                line = line.strip()
                if not line:
                    continue
                try:
                    value = json.loads(line)
                except ValueError:
                    continue
                if isinstance(value, dict):
                    yield value
    except OSError:
        return


def _read_text(path: Path) -> str:
    if not path.is_file():
        return ""
    try:
        return _clean(path.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return ""


def _activity_steps(path: Path) -> list[dict]:
    steps: list[dict] = []
    buffer: list[str] = []

    def flush() -> None:
        text = "".join(buffer).strip()
        buffer.clear()
        if text:
            steps.append({"kind": "text", "text": _clip(text, MAX_TEXT)})

    for event in _read_jsonl(path):
        kind = event.get("kind")
        text = _clip(event.get("text") or "", MAX_TEXT)
        if kind == "text":
            buffer.append(text)
            continue
        flush()
        if kind == "tool":
            steps.append(
                {
                    "kind": "tool",
                    "name": str(event.get("tool") or "tool"),
                    "input": "",
                    "output": text,
                    "is_error": False,
                }
            )
        elif kind in {"submission", "result", "warning"} and text:
            steps.append({"kind": "text", "text": text})
    flush()
    return steps


def parse_task(data_dir: Path, task: dict) -> dict:
    data_dir = Path(data_dir)
    task_id = str(task.get("id") or "")
    task_dir = data_dir / "claude-tasks"
    steps: list[dict] = []
    tool_steps: dict[str, dict] = {}
    seen_text: set[str] = set()
    stream_parts: list[str] = []
    final_result = ""
    final_error = ""
    model = str(task.get("model") or "")

    for event in _read_jsonl(task_dir / (task_id + ".log")):
        kind = event.get("type")
        if kind == "system":
            if event.get("subtype") == "init" and event.get("model"):
                model = str(event["model"])
            continue
        if kind == "assistant":
            message = event.get("message")
            blocks = message.get("content") if isinstance(message, dict) else None
            if not isinstance(blocks, list):
                continue
            for block in blocks:
                if not isinstance(block, dict):
                    continue
                block_type = block.get("type")
                if block_type == "text":
                    text = _clip(block.get("text") or "", MAX_TEXT)
                    if text and text not in seen_text:
                        seen_text.add(text)
                        steps.append({"kind": "text", "text": text})
                elif block_type == "thinking":
                    text = _clip(
                        block.get("thinking") or block.get("text") or "", MAX_TEXT
                    )
                    if text:
                        steps.append({"kind": "thinking", "text": text})
                elif block_type == "tool_use":
                    tool_id = str(block.get("id") or "")
                    step = {
                        "kind": "tool",
                        "id": tool_id,
                        "name": str(block.get("name") or "tool"),
                        "input": _pretty(block.get("input")),
                        "output": "",
                        "is_error": False,
                    }
                    steps.append(step)
                    if tool_id:
                        tool_steps[tool_id] = step
        elif kind == "user":
            message = event.get("message")
            blocks = message.get("content") if isinstance(message, dict) else None
            if not isinstance(blocks, list):
                continue
            for block in blocks:
                if not isinstance(block, dict) or block.get("type") != "tool_result":
                    continue
                tool_id = str(block.get("tool_use_id") or "")
                output = _content_text(block.get("content"))
                is_error = bool(block.get("is_error"))
                step = tool_steps.get(tool_id)
                if step is not None:
                    step["output"] = output
                    step["is_error"] = is_error
                else:
                    steps.append(
                        {
                            "kind": "tool_result",
                            "name": "tool",
                            "output": output,
                            "is_error": is_error,
                        }
                    )
        elif kind == "result":
            final_result = _clip(event.get("result") or "", MAX_RESULT)
            if event.get("is_error"):
                final_error = _clip(
                    "; ".join(str(item) for item in event.get("errors") or [])
                    or "任务返回错误",
                    2000,
                )
        elif kind == "stream_event":
            inner = event.get("event")
            delta = inner.get("delta") if isinstance(inner, dict) else None
            if isinstance(delta, dict) and delta.get("type") == "text_delta":
                stream_parts.append(str(delta.get("text") or ""))

    if not steps and not final_result:
        fallback = "".join(stream_parts).strip()
        if fallback:
            steps.append(
                {
                    "kind": "text",
                    "text": _clip(fallback, MAX_TEXT),
                    "fallback": True,
                }
            )
    if not steps:
        steps = _activity_steps(task_dir / (task_id + ".activity"))
    if not steps:
        terminal = _read_text(task_dir / (task_id + ".terminal"))
        if terminal:
            steps.append({"kind": "terminal", "text": _clip(terminal, MAX_TEXT)})
    if not final_result:
        final_result = _clip(task.get("result") or "", MAX_RESULT)
    if not final_error:
        final_error = _clip(task.get("error") or "", 2000)

    tool_calls = [step for step in steps if step.get("kind") in {"tool", "tool_result"}]
    counts = Counter(
        str(step.get("name") or "tool") for step in tool_calls
    )
    return {
        "id": task_id,
        "title": str(task.get("title") or ""),
        "status": str(task.get("status") or ""),
        "model": model,
        "created_at": task.get("created_at"),
        "started_at": task.get("started_at"),
        "finished_at": task.get("finished_at"),
        "prompt": _clip(task.get("prompt") or "", MAX_TEXT),
        "result": final_result,
        "error": final_error,
        "steps": steps,
        "tool_counts": dict(counts),
        "tool_calls": len(tool_calls),
    }


def build_report(
    data_dir: Path, tasks: list[dict], root_id: str | None = None
) -> dict:
    reports = [parse_task(data_dir, task) for task in tasks]
    total_tools = Counter()
    for report in reports:
        total_tools.update(report["tool_counts"])
    total_steps = sum(len(report["steps"]) for report in reports)
    total_calls = sum(report["tool_calls"] for report in reports)
    latest = reports[-1] if reports else None
    return {
        "root_id": root_id or (reports[0]["id"] if reports else ""),
        "tasks": reports,
        "turn_count": len(reports),
        "total_steps": total_steps,
        "total_tool_calls": total_calls,
        "tool_counts": dict(total_tools.most_common()),
        "status": latest["status"] if latest else "",
        "created_at": reports[0]["created_at"] if reports else None,
        "finished_at": latest["finished_at"] if latest else None,
    }


def _fence(text: str, language: str = "") -> str:
    fence = "```"
    while fence in text:
        fence += "`"
    return f"{fence}{language}\n{text}\n{fence}"


def _quote(text: str) -> str:
    return "\n".join("> " + line if line else ">" for line in text.splitlines())


def _step_markdown(index: int, step: dict) -> str:
    kind = step.get("kind")
    if kind == "tool":
        name = step.get("name") or "tool"
        parts = [f"#### 步骤 {index} · 工具 `{name}`"]
        if step.get("input"):
            parts.append("参数：\n\n" + _fence(step["input"], "json"))
        if step.get("output"):
            label = "结果（异常）" if step.get("is_error") else "结果"
            parts.append(f"{label}：\n\n" + _fence(step["output"], "text"))
        else:
            parts.append("结果：（无输出）")
        return "\n\n".join(parts)
    if kind == "tool_result":
        label = "工具结果（异常）" if step.get("is_error") else "工具结果"
        return (
            f"#### 步骤 {index} · {label}\n\n"
            + _fence(step.get("output") or "（无输出）", "text")
        )
    if kind == "thinking":
        return f"#### 步骤 {index} · 思考\n\n" + _quote(step.get("text") or "")
    if kind == "terminal":
        return f"#### 步骤 {index} · 终端记录\n\n" + _fence(
            step.get("text") or "", "text"
        )
    return f"#### 步骤 {index} · 助手\n\n" + (step.get("text") or "")


def render_markdown(report: dict) -> str:
    tasks = report["tasks"]
    title = tasks[0]["title"] if tasks else "任务记录"
    lines = [
        f"# Qiming 任务报告：{title}",
        "",
        f"- 会话根：`{report['root_id']}`",
        f"- 轮次：{report['turn_count']}",
        f"- 状态：{report['status'] or '未知'}",
        f"- 步骤：{report['total_steps']}（工具调用 {report['total_tool_calls']} 次）",
    ]
    if report["tool_counts"]:
        lines.append(
            "- 使用工具："
            + "、".join(
                f"`{name}` × {count}" for name, count in report["tool_counts"].items()
            )
        )
    if report["created_at"]:
        lines.append(f"- 开始：{report['created_at']}")
    if report["finished_at"]:
        lines.append(f"- 结束：{report['finished_at']}")
    lines += [
        "",
        "## 概要",
        "",
        (
            f"本报告包含 {report['turn_count']} 轮对话，共 {report['total_steps']} 个步骤、"
            f"{report['total_tool_calls']} 次工具调用。当前状态："
            f"{report['status'] or '未知'}。"
        ),
        "",
    ]
    if len(tasks) > 1:
        lines += [
            "## 轮次概览",
            "",
            "| 轮次 | 任务 ID | 状态 | 步骤 | 工具调用 | 开始 | 结束 |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
        for index, task in enumerate(tasks, 1):
            lines.append(
                f"| {index} | `{task['id'][:8]}` | {task['status'] or '-'} | "
                f"{len(task['steps'])} | {task['tool_calls']} | "
                f"{task['created_at'] or '-'} | {task['finished_at'] or '-'} |"
            )
        lines.append("")

    for index, task in enumerate(tasks, 1):
        lines += [
            f"## 轮次 {index} · {task['status'] or '未知'}",
            "",
            f"- 任务 ID：`{task['id']}`",
        ]
        if task["model"]:
            lines.append(f"- 模型：`{task['model']}`")
        if task["started_at"]:
            lines.append(f"- 开始：{task['started_at']}")
        if task["finished_at"]:
            lines.append(f"- 结束：{task['finished_at']}")
        if task["error"]:
            lines.append(f"- 错误：{task['error']}")
        lines += [
            "",
            "### 用户指令",
            "",
            _fence(task["prompt"] or "（空）", "text"),
            "",
            "### 执行步骤",
            "",
        ]
        if task["steps"]:
            for step_index, step in enumerate(task["steps"], 1):
                lines.append(_step_markdown(step_index, step))
                lines.append("")
        else:
            lines += ["（没有可解析的执行步骤）", ""]
        lines += ["### 本轮结果", ""]
        lines.append(task["result"] or "（没有最终结果）")
        lines.append("")

    lines += [
        "---",
        "",
        "> 报告由 Qiming 自动生成；工具参数/结果可能被截断，完整内容见 ZIP 内的 "
        "`raw.jsonl`、`activity.jsonl` 和 `tool-runs/`。报告可能包含 token 或 flag，"
        "请按敏感数据处理。",
        "",
    ]
    return "\n".join(lines)


def _esc(value) -> str:
    return html.escape(str(value or ""), quote=True)


def _step_html(index: int, step: dict) -> str:
    kind = step.get("kind")
    if kind == "tool":
        name = _esc(step.get("name") or "tool")
        body = [
            f'<div class="step-head"><span class="step-no">{index}</span>'
            f'<span class="step-kind">工具</span><code>{name}</code></div>'
        ]
        if step.get("input"):
            body.append(
                f'<details class="tool-detail"><summary>参数</summary>'
                f"<pre>{_esc(step['input'])}</pre></details>"
            )
        label = "结果（异常）" if step.get("is_error") else "结果"
        if step.get("output"):
            body.append(
                f'<details class="tool-detail"><summary>{label}</summary>'
                f"<pre>{_esc(step['output'])}</pre></details>"
            )
        else:
            body.append('<div class="text">（无输出）</div>')
        return f'<li>{"".join(body)}</li>'
    if kind == "tool_result":
        label = "工具结果（异常）" if step.get("is_error") else "工具结果"
        return (
            f'<li><div class="step-head"><span class="step-no">{index}</span>'
            f'<span class="step-kind tool_result">{label}</span></div>'
            f"<pre>{_esc(step.get('output') or '（无输出）')}</pre></li>"
        )
    if kind == "thinking":
        return (
            f'<li><div class="step-head"><span class="step-no">{index}</span>'
            f'<span class="step-kind thinking">思考</span></div>'
            f'<div class="text thinking">{_esc(step.get("text"))}</div></li>'
        )
    if kind == "terminal":
        return (
            f'<li><div class="step-head"><span class="step-no">{index}</span>'
            f'<span class="step-kind terminal">终端记录</span></div>'
            f'<div class="text terminal">{_esc(step.get("text"))}</div></li>'
        )
    return (
        f'<li><div class="step-head"><span class="step-no">{index}</span>'
        f'<span class="step-kind">助手</span></div>'
        f'<div class="text">{_esc(step.get("text"))}</div></li>'
    )


def render_html(report: dict) -> str:
    tasks = report["tasks"]
    title = tasks[0]["title"] if tasks else "任务记录"
    parts = [
        "<!doctype html>",
        '<html lang="zh-CN"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>Qiming 任务报告：{_esc(title)}</title>",
        f"<style>{HTML_CSS}</style></head><body><main>",
        f"<h1>Qiming 任务报告：{_esc(title)}</h1>",
        f'<p class="sub">会话根 <code>{_esc(report["root_id"])}</code> · '
        f'{report["turn_count"]} 轮 · 状态 {_esc(report["status"] or "未知")}</p>',
    ]
    stats = [
        ("轮次", report["turn_count"]),
        ("步骤", report["total_steps"]),
        ("工具调用", report["total_tool_calls"]),
    ]
    parts.append('<div class="stats">')
    for label, value in stats:
        parts.append(
            f'<div class="stat"><b>{_esc(value)}</b><span>{_esc(label)}</span></div>'
        )
    parts.append("</div>")
    parts.append('<dl class="meta">')
    meta = [
        ("会话根", report["root_id"]),
        ("状态", report["status"] or "未知"),
        ("开始", report["created_at"] or "-"),
        ("结束", report["finished_at"] or "-"),
        (
            "使用工具",
            "、".join(
                f"{name} × {count}" for name, count in report["tool_counts"].items()
            )
            or "-",
        ),
    ]
    for name, value in meta:
        parts.append(
            f"<div><dt>{_esc(name)}</dt><dd>{_esc(value)}</dd></div>"
        )
    parts.append("</dl>")
    parts.append(
        "<p>本报告由 Qiming 自动生成；工具参数/结果可能被截断，完整内容见 ZIP 内的 "
        "<code>raw.jsonl</code>、<code>activity.jsonl</code> 和 "
        "<code>tool-runs/</code>。报告可能包含 token 或 flag，请按敏感数据处理。</p>"
    )
    if len(tasks) > 1:
        parts.append("<h2>轮次概览</h2><table><thead><tr>"
                     "<th>轮次</th><th>任务 ID</th><th>状态</th><th>步骤</th>"
                     "<th>工具调用</th><th>开始</th><th>结束</th></tr></thead><tbody>")
        for index, task in enumerate(tasks, 1):
            parts.append(
                f"<tr><td>{index}</td><td><code>{_esc(task['id'][:8])}</code></td>"
                f"<td><span class=\"badge {_esc(task['status'])}\">"
                f"{_esc(task['status'] or '-')}</span></td>"
                f"<td>{len(task['steps'])}</td><td>{task['tool_calls']}</td>"
                f"<td>{_esc(task['created_at'] or '-')}</td>"
                f"<td>{_esc(task['finished_at'] or '-')}</td></tr>"
            )
        parts.append("</tbody></table>")

    for index, task in enumerate(tasks, 1):
        parts.append(f'<section id="turn-{index}">')
        parts.append(
            f'<h2>轮次 {index} <span class="badge {_esc(task["status"])}">'
            f'{_esc(task["status"] or "未知")}</span></h2>'
        )
        parts.append('<dl class="meta">')
        for name, value in (
            ("任务 ID", task["id"]),
            ("模型", task["model"] or "-"),
            ("开始", task["started_at"] or "-"),
            ("结束", task["finished_at"] or "-"),
            ("步骤", len(task["steps"])),
            ("工具调用", task["tool_calls"]),
        ):
            parts.append(
                f"<div><dt>{_esc(name)}</dt><dd>{_esc(value)}</dd></div>"
            )
        parts.append("</dl>")
        if task["error"]:
            parts.append(f'<p class="error">错误：{_esc(task["error"])}</p>')
        parts.append("<h3>用户指令</h3>")
        parts.append(f'<pre class="prompt">{_esc(task["prompt"] or "（空）")}</pre>')
        parts.append("<h3>执行步骤</h3>")
        if task["steps"]:
            parts.append('<ol class="steps">')
            for step_index, step in enumerate(task["steps"], 1):
                parts.append(_step_html(step_index, step))
            parts.append("</ol>")
        else:
            parts.append("<p>（没有可解析的执行步骤）</p>")
        parts.append("<h3>本轮结果</h3>")
        parts.append(
            f'<pre class="result">{_esc(task["result"] or "（没有最终结果）")}</pre>'
        )
        parts.append("</section>")

    parts.append("</main></body></html>")
    return "\n".join(parts)


def report_pair(
    data_dir: Path, tasks: list[dict], root_id: str | None = None
) -> tuple[str, str, dict]:
    report = build_report(data_dir, tasks, root_id=root_id)
    return render_markdown(report), render_html(report), report
