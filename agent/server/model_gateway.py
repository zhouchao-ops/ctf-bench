"""Anthropic Messages facade; OpenAI Chat Completions translation for the runtime.

No agent loop lives here: tools, permissions, Skills and compaction remain in the CLI.
Only an ephemeral credential belonging to a running job can use this endpoint.
"""

import json
import math
from uuid import uuid4

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse

from server.model_service import api_url, provider_headers


def failure(message, status=400, kind="invalid_request_error"):
    return JSONResponse(
        {"type": "error", "error": {"type": kind, "message": message}}, status_code=status
    )


def estimate_tokens(body):
    # Providers have different tokenizers. This fallback is deliberately conservative;
    # actual upstream usage replaces it on completion. It is not a billing counter.
    material = {k: body[k] for k in ("system", "messages", "tools") if k in body}
    return math.ceil(len(json.dumps(material, ensure_ascii=False).encode()) / 2) + 64


def text_blocks(content):
    if isinstance(content, str):
        return content
    return "\n".join(x.get("text", "") for x in content if x.get("type") == "text")


def content_parts(blocks):
    parts = []
    for block in blocks:
        kind = block.get("type")
        if kind == "text":
            parts.append({"type": "text", "text": block["text"]})
        elif kind == "image":
            source = block.get("source", {})
            url = (
                source.get("url")
                if source.get("type") == "url"
                else (f"data:{source.get('media_type')};base64,{source.get('data')}")
            )
            parts.append({"type": "image_url", "image_url": {"url": url}})
        elif kind not in {"tool_use", "tool_result", "thinking", "redacted_thinking"}:
            raise ValueError("当前 OpenAI 模式不支持该内容类型，请改用文本或图片")
    return parts


def to_openai(body, config):
    messages = []
    if body.get("system"):
        messages.append({"role": "system", "content": text_blocks(body["system"])})
    for message in body.get("messages", []):
        role, content = message["role"], message["content"]
        if isinstance(content, str):
            messages.append({"role": role, "content": content})
            continue
        parts = content_parts(content)
        if role == "assistant":
            item = {"role": "assistant", "content": parts or None}
            calls = [
                {
                    "id": x["id"],
                    "type": "function",
                    "function": {
                        "name": x["name"],
                        "arguments": json.dumps(x.get("input", {}), ensure_ascii=False),
                    },
                }
                for x in content
                if x.get("type") == "tool_use"
            ]
            if calls:
                item["tool_calls"] = calls
            # DeepSeek-compatible reasoning is kept across tool turns.
            reasoning = "".join(
                x.get("thinking", "") for x in content if x.get("type") == "thinking"
            )
            if reasoning:
                item["reasoning_content"] = reasoning
            messages.append(item)
        else:
            # All parallel tool replies must precede the next user message.
            for block in content:
                if block.get("type") == "tool_result":
                    result = block.get("content", "")
                    if isinstance(result, list):
                        result = content_parts(result)
                    if block.get("is_error") and isinstance(result, str):
                        result = "Tool error: " + result
                    messages.append(
                        {"role": "tool", "tool_call_id": block["tool_use_id"], "content": result}
                    )
            if parts:
                messages.append({"role": "user", "content": parts})
    payload = {
        "model": config.model,
        "messages": messages,
        config.token_parameter: min(
            body.get("max_tokens", config.max_output_tokens), config.max_output_tokens
        ),
        "stream": bool(body.get("stream")),
    }
    for field in ("temperature", "top_p"):
        if field in body:
            payload[field] = body[field]
    if body.get("stop_sequences"):
        payload["stop"] = body["stop_sequences"]
    if body.get("tools"):
        payload["tools"] = []
        for tool in body["tools"]:
            if "input_schema" not in tool:
                raise ValueError("当前 OpenAI 模式需要函数工具定义")
            payload["tools"].append(
                {
                    "type": "function",
                    "function": {
                        "name": tool["name"],
                        "description": tool.get("description", ""),
                        "parameters": tool["input_schema"],
                    },
                }
            )
    choice = body.get("tool_choice", {})
    if choice.get("type") == "tool":
        payload["tool_choice"] = {"type": "function", "function": {"name": choice["name"]}}
    elif choice.get("type") in {"auto", "none", "any"}:
        payload["tool_choice"] = "required" if choice["type"] == "any" else choice["type"]
    if choice.get("disable_parallel_tool_use"):
        payload["parallel_tool_calls"] = False
    if payload["stream"]:
        payload["stream_options"] = {"include_usage": True}
    return payload


def usage_from_openai(usage, fallback=0):
    usage = usage or {}
    return {
        "input_tokens": usage.get("prompt_tokens", fallback),
        "output_tokens": usage.get("completion_tokens", 0),
    }


def stop_reason(reason):
    if reason in {"content_filter", "error"}:
        raise ValueError("模型未能完成响应")
    return {"tool_calls": "tool_use", "length": "max_tokens", "stop": "end_turn"}.get(
        reason, "end_turn"
    )


def from_openai(result, model, fallback=0):
    choice = result["choices"][0]
    msg, blocks = choice["message"], []
    if msg.get("reasoning_content"):
        blocks.append(
            {"type": "thinking", "thinking": msg["reasoning_content"], "signature": "qiming-openai"}
        )
    if msg.get("content"):
        blocks.append({"type": "text", "text": msg["content"]})
    for call in msg.get("tool_calls", []):
        arguments = json.loads(call["function"]["arguments"] or "{}")
        if not isinstance(arguments, dict):
            raise ValueError("工具参数不是对象")
        blocks.append(
            {
                "type": "tool_use",
                "id": call["id"],
                "name": call["function"]["name"],
                "input": arguments,
            }
        )
    if not blocks:
        raise ValueError("模型返回空内容")
    return {
        "id": result.get("id") or "msg_" + uuid4().hex,
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": blocks,
        "stop_reason": stop_reason(choice.get("finish_reason")),
        "stop_sequence": None,
        "usage": usage_from_openai(result.get("usage"), fallback),
    }


def sse(kind, **values):
    return (
        "event: "
        + kind
        + "\ndata: "
        + json.dumps({"type": kind, **values}, ensure_ascii=False)
        + "\n\n"
    )


async def stream_openai(response, config, fallback):
    """Translate deltas, including fragmented/interleaved parallel tool arguments."""
    index, active, calls, finish, used = -1, None, {}, None, None
    size = 0
    yield sse(
        "message_start",
        message={
            "id": "msg_" + uuid4().hex,
            "type": "message",
            "role": "assistant",
            "model": config.model,
            "content": [],
            "stop_reason": None,
            "stop_sequence": None,
            "usage": {"input_tokens": fallback, "output_tokens": 0},
        },
    )
    try:
        async for line in response.aiter_lines():
            size += len(line)
            if size > 16_000_000:
                raise ValueError("模型响应超过上限")
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            part = json.loads(data)
            if part.get("error"):
                raise ValueError("模型流返回错误")
            if part.get("usage"):
                used = usage_from_openai(part["usage"], fallback)
            if not part.get("choices"):
                continue
            choice = part["choices"][0]
            delta = choice.get("delta", {})
            for field, kind in (("reasoning_content", "thinking"), ("content", "text")):
                if not delta.get(field):
                    continue
                if active != kind:
                    if active:
                        if active == "thinking":
                            yield sse(
                                "content_block_delta",
                                index=index,
                                delta={"type": "signature_delta", "signature": "qiming-openai"},
                            )
                        yield sse("content_block_stop", index=index)
                    index, active = index + 1, kind
                    yield sse(
                        "content_block_start", index=index, content_block={"type": kind, kind: ""}
                    )
                yield sse(
                    "content_block_delta",
                    index=index,
                    delta={"type": kind + "_delta", kind: delta[field]},
                )
            for item in delta.get("tool_calls", []):
                call = calls.setdefault(item["index"], {"id": "", "name": "", "arguments": ""})
                call["id"] += item.get("id", "")
                call["name"] += item.get("function", {}).get("name", "")
                call["arguments"] += item.get("function", {}).get("arguments", "")
            if choice.get("finish_reason"):
                finish = choice["finish_reason"]
        if not finish:
            raise ValueError("模型响应中断，请重试")
        reason = stop_reason(finish)
        if active:
            if active == "thinking":
                yield sse(
                    "content_block_delta",
                    index=index,
                    delta={"type": "signature_delta", "signature": "qiming-openai"},
                )
            yield sse("content_block_stop", index=index)
        for call in calls.values():
            arguments = call["arguments"] or "{}"
            if not call["id"] or not call["name"] or not isinstance(json.loads(arguments), dict):
                raise ValueError("模型返回的工具调用无效")
            index += 1
            yield sse(
                "content_block_start",
                index=index,
                content_block={
                    "type": "tool_use",
                    "id": call["id"],
                    "name": call["name"],
                    "input": {},
                },
            )
            yield sse(
                "content_block_delta",
                index=index,
                delta={"type": "input_json_delta", "partial_json": arguments},
            )
            yield sse("content_block_stop", index=index)
        if index < 0:
            raise ValueError("模型返回空内容")
        yield sse(
            "message_delta",
            delta={"stop_reason": reason, "stop_sequence": None},
            usage=used or {"input_tokens": fallback, "output_tokens": 0},
        )
        yield sse("message_stop")
    except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError):
        yield sse(
            "error", error={"type": "api_error", "message": "模型响应中断或格式不兼容，请重试"}
        )
    finally:
        await response.aclose()


async def bounded_read(response, limit=16_000_000):
    data = bytearray()
    async for chunk in response.aiter_bytes():
        data.extend(chunk)
        if len(data) > limit:
            raise ValueError("模型响应超过上限")
    return bytes(data)


async def upstream_error(response):
    data = (await bounded_read(response, 1_000_000)).decode(errors="replace").lower()
    # Claude Code recognizes this error and invokes its native compact-and-retry path.
    if response.status_code in {400, 413, 422} and any(
        x in data
        for x in (
            "context_length",
            "context window",
            "contextwindow",
            "maximum context",
            "prompt is too long",
            "too many tokens",
            "token count",
            "context length",
        )
    ):
        return failure("prompt is too long: please compact the conversation", 400)
    status = response.status_code
    kind = {
        401: "authentication_error",
        403: "permission_error",
        429: "rate_limit_error",
        529: "overloaded_error",
    }.get(status, "api_error" if status >= 500 else "invalid_request_error")
    # Never echo upstream bodies: they can contain credentials and submitted prompts.
    return failure(f"模型服务 HTTP {status}，请检查设置或稍后重试", status, kind)


def router(service):
    api = APIRouter(prefix="/model-gateway/v1")

    @api.post("/messages")
    @api.post("/messages/count_tokens")
    async def messages(request: Request):
        token = request.headers.get("x-api-key") or request.headers.get(
            "authorization", ""
        ).removeprefix("Bearer ")
        config = service.sessions.get(token)
        if not config:
            return failure("运行凭据无效或已过期", 401, "authentication_error")
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > 24_000_000:
                return failure("prompt is too long", 413)
        try:
            body = json.loads(raw)
            if not isinstance(body, dict) or not isinstance(body.get("messages"), list):
                raise ValueError()
            count = request.url.path.endswith("count_tokens")
            estimate = estimate_tokens(body)
            if count and config.protocol == "openai":
                return JSONResponse({"input_tokens": estimate})
            payload = {**body, "model": config.model}
            if not count:
                payload["max_tokens"] = min(
                    body.get("max_tokens", config.max_output_tokens), config.max_output_tokens
                )
            resource = "messages/count_tokens" if count else "messages"
            if config.protocol == "openai":
                payload, resource = to_openai(body, config), "chat/completions"
        except (ValueError, KeyError, TypeError, AttributeError):
            return failure("请求内容或工具格式不兼容")
        headers = provider_headers(config)
        if config.protocol == "anthropic" and request.headers.get("anthropic-beta"):
            headers["anthropic-beta"] = request.headers["anthropic-beta"]
        response = None
        handed_off = False
        try:
            response = await service.client.send(
                service.client.build_request(
                    "POST",
                    api_url(config.base_url, config.protocol, resource),
                    headers=headers,
                    json=payload,
                ),
                stream=True,
            )
            if response.status_code >= 300:
                if count and response.status_code in {404, 405, 501}:
                    return JSONResponse({"input_tokens": estimate})
                return await upstream_error(response)
            if payload.get("stream") and not count:
                if config.protocol == "openai":
                    stream = stream_openai(response, config, estimate)
                else:

                    async def passthrough():
                        try:
                            async for chunk in response.aiter_bytes():
                                yield chunk
                        except httpx.HTTPError:
                            yield sse(
                                "error", error={"type": "api_error", "message": "模型连接中断"}
                            ).encode()
                        finally:
                            await response.aclose()

                    stream = passthrough()
                handed_off = True
                return StreamingResponse(
                    stream, media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
                )
            result = json.loads(await bounded_read(response))
            if config.protocol == "openai":
                result = from_openai(result, config.model, estimate)
            return JSONResponse(result)
        except httpx.HTTPError:
            return failure("模型连接失败或超时，请检查服务器网络和 API 地址", 502, "api_error")
        except (ValueError, KeyError, IndexError, TypeError):
            return failure("模型响应格式不兼容", 502, "api_error")
        finally:
            if response is not None and not handed_off:
                await response.aclose()

    return api
