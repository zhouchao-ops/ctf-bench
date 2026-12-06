import json

import httpx
import pytest

from server.model_gateway import to_openai
from server.model_service import ModelConfig

pytestmark = pytest.mark.anyio


async def gateway(service, handle, protocol="openai"):
    client, app = service
    manager = app.state.model_service
    manager.config = ModelConfig(
        protocol=protocol,
        base_url="https://provider.invalid/v1",
        model="test-model",
        api_key="upstream-secret",
    )
    await manager.client.aclose()
    manager.client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    return client, manager, {"x-api-key": manager.register()}


async def test_text_tools_parallel_results_and_reasoning_mapping():
    result = to_openai(
        {
            "system": [{"type": "text", "text": "system"}],
            "messages": [
                {
                    "role": "assistant",
                    "content": [
                        {"type": "thinking", "thinking": "reason"},
                        {"type": "tool_use", "id": "a", "name": "Read", "input": {"path": "a"}},
                        {"type": "tool_use", "id": "b", "name": "Read", "input": {"path": "b"}},
                    ],
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "continue"},
                        {"type": "tool_result", "tool_use_id": "a", "content": "first"},
                        {
                            "type": "tool_result",
                            "tool_use_id": "b",
                            "content": "second",
                            "is_error": True,
                        },
                    ],
                },
            ],
            "tools": [{"name": "Read", "input_schema": {"type": "object"}}],
            "tool_choice": {"type": "any"},
            "stream": True,
        },
        ModelConfig(protocol="openai", model="m"),
    )
    assert [m["role"] for m in result["messages"]] == [
        "system",
        "assistant",
        "tool",
        "tool",
        "user",
    ]
    assert result["messages"][1]["reasoning_content"] == "reason"
    assert len(result["messages"][1]["tool_calls"]) == 2
    assert result["tool_choice"] == "required" and result["stream_options"]["include_usage"]


async def test_gateway_auth_and_nonstream_tool_calls(service):
    def handle(request):
        assert request.headers["authorization"] == "Bearer upstream-secret"
        body = json.loads(request.content)
        assert body["model"] == "test-model"  # Internal aliases never reach provider.
        return httpx.Response(
            200,
            json={
                "id": "r",
                "choices": [
                    {
                        "finish_reason": "tool_calls",
                        "message": {
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "c",
                                    "function": {"name": "Read", "arguments": '{"path":"x"}'},
                                }
                            ],
                        },
                    }
                ],
                "usage": {"prompt_tokens": 20, "completion_tokens": 5},
            },
        )

    client, manager, headers = await gateway(service, handle)
    body = {
        "model": "internal-alias",
        "max_tokens": 1000,
        "messages": [{"role": "user", "content": "read"}],
    }
    assert (await client.post("/model-gateway/v1/messages", json=body)).status_code == 401
    response = await client.post("/model-gateway/v1/messages", json=body, headers=headers)
    assert response.status_code == 200
    assert response.json()["content"][0] == {
        "type": "tool_use",
        "id": "c",
        "name": "Read",
        "input": {"path": "x"},
    }
    assert response.json()["stop_reason"] == "tool_use"
    assert response.json()["usage"] == {"input_tokens": 20, "output_tokens": 5}
    manager.sessions.clear()
    assert (
        await client.post("/model-gateway/v1/messages", json=body, headers=headers)
    ).status_code == 401


async def test_stream_parallel_fragmented_tools_and_usage(service):
    parts = [
        {"choices": [{"delta": {"content": "Checking"}, "finish_reason": None}]},
        {
            "choices": [
                {
                    "delta": {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "a",
                                "function": {"name": "Read", "arguments": '{"path":'},
                            },
                            {
                                "index": 1,
                                "id": "b",
                                "function": {"name": "Read", "arguments": '{"path":'},
                            },
                        ]
                    }
                }
            ]
        },
        {
            "choices": [
                {
                    "delta": {
                        "tool_calls": [
                            {"index": 1, "function": {"arguments": '"b"}'}},
                            {"index": 0, "function": {"arguments": '"a"}'}},
                        ]
                    },
                    "finish_reason": "tool_calls",
                }
            ]
        },
        {"choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": 40}},
    ]
    raw = "".join("data: " + json.dumps(p) + "\n\n" for p in parts) + "data: [DONE]\n\n"
    client, _, headers = await gateway(
        service,
        lambda _: httpx.Response(200, text=raw, headers={"content-type": "text/event-stream"}),
    )
    response = await client.post(
        "/model-gateway/v1/messages",
        headers=headers,
        json={"stream": True, "messages": [{"role": "user", "content": "go"}]},
    )
    events = [
        json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")
    ]
    starts = [x["content_block"] for x in events if x["type"] == "content_block_start"]
    assert [x["type"] for x in starts] == ["text", "tool_use", "tool_use"]
    args = [
        json.loads(x["delta"]["partial_json"])
        for x in events
        if x.get("delta", {}).get("type") == "input_json_delta"
    ]
    assert args == [{"path": "a"}, {"path": "b"}]
    assert events[-2]["usage"] == {"input_tokens": 100, "output_tokens": 40}
    assert events[-2]["delta"]["stop_reason"] == "tool_use"
    assert events[-1]["type"] == "message_stop"


async def test_interrupted_stream_is_not_reported_as_completed(service):
    raw = 'data: {"choices":[{"delta":{"content":"partial"}}]}\n\n'
    client, _, headers = await gateway(service, lambda _: httpx.Response(200, text=raw))
    response = await client.post(
        "/model-gateway/v1/messages", headers=headers, json={"stream": True, "messages": []}
    )
    assert "event: error" in response.text and "event: message_stop" not in response.text


@pytest.mark.parametrize("protocol", ["openai", "anthropic"])
async def test_context_errors_are_recognizable_and_private(service, protocol):
    client, _, headers = await gateway(
        service,
        lambda _: httpx.Response(
            400, json={"error": {"code": "context_length_exceeded", "message": "leaked-secret"}}
        ),
        protocol,
    )
    response = await client.post(
        "/model-gateway/v1/messages", headers=headers, json={"messages": []}
    )
    assert response.status_code == 400 and "prompt is too long" in response.text
    assert "leaked-secret" not in response.text


async def test_anthropic_passthrough_and_token_count_fallback(service):
    seen = []
    raw = 'event: message_stop\ndata: {"type":"message_stop"}\n\n'

    def handle(request):
        seen.append(request)
        assert request.headers["x-api-key"] == "upstream-secret"
        assert request.headers["anthropic-version"] == "2023-06-01"
        if request.url.path.endswith("count_tokens"):
            return httpx.Response(404)
        return httpx.Response(200, text=raw, headers={"content-type": "text/event-stream"})

    client, _, headers = await gateway(service, handle, "anthropic")
    response = await client.post(
        "/model-gateway/v1/messages", headers=headers, json={"messages": [], "stream": True}
    )
    assert response.text == raw and seen[-1].url.path == "/v1/messages"
    response = await client.post(
        "/model-gateway/v1/messages/count_tokens",
        headers=headers,
        json={"messages": [{"role": "user", "content": "你好"}]},
    )
    assert response.json()["input_tokens"] > 0
