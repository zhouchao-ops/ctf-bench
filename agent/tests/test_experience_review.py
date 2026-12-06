import asyncio
import json
import stat

import httpx
import pytest
import yaml

from server.evolution_models import Experience
from server.experience_review import CRITIC, EDITOR, PROMPT_VERSION
from server.experience_review_models import ConfigUpdate, GuidanceDraft, ReviewConfig

pytestmark = pytest.mark.anyio


async def test_anthropic_review_connection_and_usage(service):
    client, app = service
    reviewer = app.state.reviewer

    def handle(request):
        assert request.url.path == "/v1/messages"
        assert request.headers["x-api-key"] == "review-secret"
        body = json.loads(request.content)
        assert "system" in body and body["messages"][0]["role"] == "user"
        assert "response_format" not in body
        return httpx.Response(
            200,
            json={
                "content": [{"type": "text", "text": '{"ok":true}'}],
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 50, "output_tokens": 5},
            },
        )

    await reviewer.client.aclose()
    reviewer.client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    response = await client.post(
        "/api/experience-review/test",
        json={
            "yaml": "protocol: anthropic\nmodel: test-model\nbase_url: https://provider.invalid\n",
            "api_key": "review-secret",
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["ok"] and response.json()["usage"]["prompt_tokens"] == 50
    assert "review-secret" not in response.text


BODY = {
    "title": "题目 A 的输出丢失",
    "problem": "题目 A 等待 30 秒后丢失已输出日志",
    "solution": "将输出独立落盘，调用超时返回任务 ID，按游标继续读取。",
    "evidence": ["run:example"],
    "tags": ["输出", "超时"],
}
CONTENT = {
    "title": "长任务超时后的输出恢复",
    "problem": "客户端超时不应导致服务端已产生日志丢失。",
    "solution": "适用于可分离执行的长任务：输出独立持久化，返回任务 ID 和字节游标；"
    "重连后按游标续读，校验字符边界和终止状态，不能据此保证进程在服务重启后存活。",
    "tags": ["输出", "超时"],
}


def draft(action="refine", ids=None):
    return {
        "action": action,
        "content": CONTENT if action != "reject" else None,
        "merge_ids": ids or [],
        "rationale": "提炼任务执行与调用等待解耦的机制",
        "changes": ["删除题号和固定时长，保留持久化与重连条件"],
    }


def critic(acceptable=True, **flags):
    result = {
        "acceptable": acceptable,
        "salvageable": not acceptable,
        "scores": dict.fromkeys(
            ["generality", "correctness", "usefulness", "actionability", "evidence"], 4
        ),
        "question_specific": False,
        "trivial": False,
        "unsupported_claims": False,
        "lost_preconditions": False,
        "conflicting": False,
        "secret_leak": False,
        "custom_responses_abstracted": True,
        "response_checks": [],
        "transfer": {
            "case_independent": True,
            "transferable": True,
            "strategy_focused": True,
            "mechanism": "将请求等待与进程执行生命周期分离，日志独立持久化。",
            "applicability": "可分离执行的长任务，不保证服务重启后进程存活。",
            "validation": "重连按字节游标续读，检查字符边界和终止状态。",
            "alternative_application": "批量数据导出也可在请求断开后按游标读取已持久化的日志。",
        },
        "rationale": "机制明确且保留必要条件",
        "improvements": [],
    }
    result.update(flags)
    return result


async def prepare(service):
    client, app = service
    reviewer = app.state.reviewer
    reviewer.dispatcher.cancel()
    await asyncio.gather(reviewer.dispatcher, return_exceptions=True)
    reviewer.config = ReviewConfig(enabled=True, model="test-model", api_key="secret-for-test")
    return client, app, reviewer


def mock(reviewer, responses):
    requests = []

    def handle(request):
        requests.append(json.loads(request.content))
        response = responses.pop(0)
        if isinstance(response, httpx.Response):
            return response
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"finish_reason": "stop", "message": {"content": json.dumps(response)}}
                ],
                "usage": {"total_tokens": 100},
            },
        )

    old = reviewer.client
    reviewer.client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    return requests, old


async def work(reviewer):
    await reviewer.dispatch()
    await asyncio.gather(*reviewer.workers)


async def get(app, id):
    return await app.state.evolution.required("experience", id)


async def test_refines_before_approval_and_records_original(service):
    client, app, reviewer = await prepare(service)
    calls, old = mock(reviewer, [draft(), critic()])
    await old.aclose()
    item = (await client.post("/api/experiences", json=BODY)).json()
    assert item["review"]["state"] == "queued"
    await work(reviewer)
    result = await get(app, item["id"])
    assert result["status"] == "verified"
    assert result["title"] == CONTENT["title"]
    history = (await client.get(f"/api/experience-review/{item['id']}/history")).json()
    assert history[0]["before"]["title"] == BODY["title"]
    assert history[0]["after"]["title"] == CONTENT["title"]
    assert history[0]["rounds"][0]["usage"][0]["total_tokens"] == 100
    assert history[0]["prompt_version"] == PROMPT_VERSION
    assert history[0]["rounds"][0]["critique"]["transfer"] == critic()["transfer"]
    assert EDITOR in calls[0]["messages"][0]["content"]
    assert CRITIC in calls[1]["messages"][0]["content"]
    assert len((await client.get("/api/experiences/search", params={"q": "长任务"})).json()) == 1


async def test_critic_requests_second_refinement_not_immediate_rejection(service):
    client, app, reviewer = await prepare(service)
    calls, old = mock(reviewer, [draft("reject"), critic(False), draft(), critic()])
    await old.aclose()
    item = (await client.post("/api/experiences", json=BODY)).json()
    await work(reviewer)
    assert (await get(app, item["id"]))["status"] == "verified"
    assert len(calls) == 4
    assert "critique" in json.loads(calls[2]["messages"][1]["content"])


@pytest.mark.parametrize(
    "evidence,correctness,minimum_evidence,approved",
    [(3, 4, 3, True), (2, 4, 3, False), (3, 3, 3, False), (3, 4, 4, False)],
)
async def test_evidence_strength_has_separate_threshold(
    service, evidence, correctness, minimum_evidence, approved
):
    client, app, reviewer = await prepare(service)
    reviewer.config.minimum_evidence_score = minimum_evidence
    review = critic(salvageable=False)
    review["scores"].update(evidence=evidence, correctness=correctness)
    calls, old = mock(reviewer, [draft(), review])
    await old.aclose()
    item = (await client.post("/api/experiences", json=BODY)).json()
    await work(reviewer)
    result = await get(app, item["id"])
    assert result["status"] == ("verified" if approved else "invalid")
    assert result["title"] == (CONTENT["title"] if approved else BODY["title"])
    audit = (await reviewer.store.entities("experience_review"))[0]
    assert audit["review_policy"]["minimum_evidence_score"] == minimum_evidence
    assert json.loads(calls[1]["messages"][1]["content"])["review_policy"] == audit["review_policy"]
    if not approved:
        assert audit["blockers"]
        assert result["review"]["note"].startswith("未生效：")


async def legacy_rejection(service):
    client, app, reviewer = await prepare(service)
    reviewer.config.minimum_evidence_score = 4
    review = critic(salvageable=False)
    review["scores"]["evidence"] = 3
    _, old = mock(reviewer, [draft(), review])
    await old.aclose()
    item = (await client.post("/api/experiences", json=BODY)).json()
    await work(reviewer)
    item = await get(app, item["id"])
    audit = (await reviewer.store.entities("experience_review"))[0]
    audit["prompt_version"] = "experience-review-v1"
    audit["rounds"][-1]["draft"].pop("split_contents", None)
    audit["rounds"][-1]["critique"].pop("transfer")
    await reviewer.store.save_entity("experience_review", audit)
    reviewer.config.minimum_evidence_score = 3
    return client, app, reviewer, item, audit


async def test_legacy_rewrite_recovered_once_then_independently_reviewed(service):
    _, app, reviewer, item, audit = await legacy_rejection(service)
    async with reviewer.evolution.lock:
        await reviewer.recover_rejected_rewrites()
        await reviewer.recover_rejected_rewrites()
    queued = await get(app, item["id"])
    assert queued["status"] == "pending"
    assert queued["title"] == BODY["title"]
    assert queued["review"]["resume_audit_id"] == audit["id"]
    assert len(await reviewer.store.entities("experience_review")) == 2
    assert await reviewer.evolution.get("experience_review", audit["id"]) == audit
    calls, old = mock(reviewer, [draft(), critic()])
    await old.aclose()
    await work(reviewer)
    assert (await get(app, item["id"]))["status"] == "verified"
    assert (await get(app, item["id"]))["title"] == CONTENT["title"]
    payload = json.loads(calls[0]["messages"][1]["content"])
    assert payload["original"]["title"] == BODY["title"]
    assert payload["previous_draft"]["content"] == CONTENT
    assert len(calls) == 2


@pytest.mark.parametrize(
    "reason", ["manual", "edited", "expired", "unsupported", "weak", "v2", "strict"]
)
async def test_recovery_does_not_override_other_decisions(service, reason):
    _, _, reviewer, item, audit = await legacy_rejection(service)
    if reason == "manual":
        item["review"]["state"] = "manual"
        audit["after"] = item
    elif reason == "edited":
        item["solution"] = "管理员已编辑"
    elif reason == "expired":
        item["expires_at"] = "2000-01-01T00:00:00+00:00"
        audit["after"] = item
    elif reason == "unsupported":
        audit["rounds"][-1]["critique"]["unsupported_claims"] = True
    elif reason == "weak":
        audit["rounds"][-1]["critique"]["scores"]["correctness"] = 3
    elif reason == "v2":
        audit["prompt_version"] = "experience-review-v2"
    else:
        reviewer.config.minimum_evidence_score = 4
    await reviewer.store.save_entities([("experience", item), ("experience_review", audit)])
    async with reviewer.evolution.lock:
        await reviewer.recover_rejected_rewrites()
    assert await reviewer.evolution.get("experience", item["id"]) == item
    assert len(await reviewer.store.entities("experience_review")) == 1


async def test_merge_preserves_sources_evidence_and_hides_old_entry(service):
    client, app, reviewer = await prepare(service)
    source = (await client.post("/api/experiences", json={**BODY, "evidence": ["run:old"]})).json()
    await app.state.experiences.decide(source["id"], "verified", "prior verification")
    calls, old = mock(reviewer, [draft("merge", [source["id"]]), critic()])
    await old.aclose()
    item = (await client.post("/api/experiences", json=BODY)).json()
    await work(reviewer)
    result = await get(app, item["id"])
    original = await get(app, source["id"])
    assert original["status"] == "merged" and original["merged_into"] == item["id"]
    assert original["title"] == BODY["title"]
    assert result["evidence"] == ["run:example", "run:old"]
    audit = (await reviewer.store.entities("experience_review"))[0]
    assert audit["related_before"][0]["status"] == "verified"
    docs = (await client.get("/api/experiences/search", params={"q": "输出"})).json()
    assert [x["id"] for x in docs] == [item["id"]]
    assert len(calls) == 2


@pytest.mark.parametrize(
    "flag",
    [
        "question_specific",
        "trivial",
        "unsupported_claims",
        "lost_preconditions",
        "conflicting",
        "secret_leak",
    ],
)
async def test_safety_flags_prevent_publication(service, flag):
    client, app, reviewer = await prepare(service)
    _, old = mock(reviewer, [draft(), critic(True, salvageable=False, **{flag: True})])
    await old.aclose()
    item = (await client.post("/api/experiences", json=BODY)).json()
    await work(reviewer)
    result = await get(app, item["id"])
    assert result["status"] == "invalid"
    assert result["title"] == BODY["title"]
    assert result["review"]["state"] == "rejected"


@pytest.mark.parametrize(
    "field,value,reason",
    [
        ("case_independent", False, "仍依赖原题场景或解题过程"),
        ("transferable", False, "未提炼出可迁移方法"),
        ("strategy_focused", False, "仍是具体操作流程，未提炼为场景与思路启发"),
        ("mechanism", " ", "缺少通用机制"),
        ("applicability", "", "缺少适用条件"),
        ("validation", "\n", "缺少验证方法"),
        ("alternative_application", "", "缺少其他任务中的适用说明"),
    ],
)
async def test_transfer_requirements_block_even_high_scoring_drafts(service, field, value, reason):
    client, app, reviewer = await prepare(service)
    reviewer.config.minimum_score = 3
    reviewer.config.refinement_rounds = 1
    assessment = critic(salvageable=False)
    assessment["scores"] = dict.fromkeys(assessment["scores"], 5)
    assessment["transfer"][field] = value
    _, old = mock(reviewer, [draft(), assessment])
    await old.aclose()
    item = (await client.post("/api/experiences", json=BODY)).json()
    await work(reviewer)
    result = await get(app, item["id"])
    assert result["status"] == "invalid"
    assert result["solution"] == BODY["solution"]
    audit = (await reviewer.store.entities("experience_review"))[0]
    assert reason in audit["blockers"]
    assert audit["review_policy"]["require_transfer"] is True
    assert not (await client.get("/api/experiences/search", params={"q": "输出"})).json()


async def test_anonymized_solution_is_refined_again_before_publication(service):
    client, app, reviewer = await prepare(service)
    replay = draft()
    replay["content"] = {
        "title": "某任务的处理方法",
        "problem": "某任务运行后未返回结果。",
        "solution": "先执行指定脚本，再查询某接口，最后读取结果。",
        "tags": ["任务处理"],
    }
    assessment = critic(False)
    assessment["transfer"].update(case_independent=False, transferable=False)
    assessment["improvements"] = ["解释执行与等待解耦，补充持久化和游标续读的条件与验证步骤。"]
    calls, old = mock(reviewer, [replay, assessment, draft(), critic()])
    await old.aclose()
    item = (await client.post("/api/experiences", json=BODY)).json()
    await work(reviewer)
    result = await get(app, item["id"])
    assert result["status"] == "verified"
    assert result["solution"] == CONTENT["solution"]
    feedback = json.loads(calls[2]["messages"][1]["content"])
    assert feedback["critique"]["transfer"]["case_independent"] is False
    assert feedback["previous_draft"]["content"] == replay["content"]
    history = (await client.get(f"/api/experience-review/{item['id']}/history")).json()
    assert len(history[0]["rounds"]) == 2
    found = (await client.get("/api/experiences/search", params={"q": "长任务"})).json()
    assert len(found) == 1 and "题目 A" not in found[0]["text"]


async def test_anonymous_recipe_must_be_rewritten_as_reasoning_guidance(service):
    client, app, reviewer = await prepare(service)
    recipe = draft()
    recipe["content"] = {
        "title": "认证问题处理方法",
        "problem": "认证接口拒绝请求。",
        "solution": "先找交换接口，再上传密钥，然后构造令牌并枚举声明，最后兑换凭据。",
        "tags": ["认证"],
    }
    assessment = critic(False)
    assessment["transfer"]["strategy_focused"] = False
    guidance = draft()
    guidance["content"] = {
        "title": "通过差异化拒绝现象区分认证失败阶段",
        "problem": "认证路径不可见，输入变化会引起不同拒绝现象。",
        "solution": "可以从输入结构、信任来源和身份声明几类假设考虑。单变量对照有助于缩小"
        "范围，但响应变化只提供定位线索；需要独立观察支持，不能单凭提示断言内部步骤已通过。",
        "tags": ["差分分析", "认证"],
    }
    calls, old = mock(reviewer, [recipe, assessment, guidance, critic()])
    await old.aclose()
    item = (await client.post("/api/experiences", json=BODY)).json()
    await work(reviewer)
    result = await get(app, item["id"])
    assert result["status"] == "verified"
    assert result["solution"] == guidance["content"]["solution"]
    feedback = json.loads(calls[2]["messages"][1]["content"])
    assert "仍是具体操作流程，未提炼为场景与思路启发" in feedback["validation_blockers"]


async def test_explicit_step_sequence_cannot_pass_with_positive_self_assessment(service):
    client, app, reviewer = await prepare(service)
    recipe = draft()
    recipe["content"] = {**CONTENT, "solution": "第一步定位接口。第二步构造令牌。第三步兑换凭据。"}
    calls, old = mock(reviewer, [recipe, critic(), draft(), critic()])
    await old.aclose()
    item = (await client.post("/api/experiences", json=BODY)).json()
    await work(reviewer)
    result = await get(app, item["id"])
    assert result["status"] == "verified" and result["solution"] == CONTENT["solution"]
    feedback = json.loads(calls[2]["messages"][1]["content"])
    assert "正文仍按连续步骤组织，需聚焦一条判断思路" in feedback["validation_blockers"]


def test_editor_schema_bounds_guidance_without_truncating_source_material():
    from pydantic import ValidationError

    output = draft()
    output["content"] = {**CONTENT, "solution": "长" * 351}
    with pytest.raises(ValidationError):
        GuidanceDraft.model_validate(output)


def split_draft():
    return {
        **draft("split"),
        "split_contents": [
            {
                "title": "重连续读的边界判断",
                "problem": "客户端重连后需要判断读取位置是否可靠。",
                "solution": "可以考虑将字节位置与字符边界分开验证：字节游标能稳定定位存储内容，"
                "但多字节字符可能跨块，因此展示层的完整性需要另外确认。适用于持久化日志的分块读取。",
                "tags": ["游标", "字符边界"],
            }
        ],
    }


async def test_split_publishes_independent_reviewed_entries_with_traceable_history(service):
    client, app, reviewer = await prepare(service)
    output = split_draft()
    calls, old = mock(reviewer, [output, critic(), critic()])
    await old.aclose()
    item = (await client.post("/api/experiences", json=BODY)).json()
    await work(reviewer)
    parent = await get(app, item["id"])
    assert parent["status"] == "verified" and len(parent["split_into"]) == 1
    child = await get(app, parent["split_into"][0])
    assert child["status"] == "verified" and child["derived_from"] == parent["id"]
    assert child["solution"] == output["split_contents"][0]["solution"]
    for key in ["scope", "tool", "revision", "expires_at", "evidence"]:
        assert child[key] == parent[key]
    history = (await client.get(f"/api/experience-review/{child['id']}/history")).json()
    assert history[0]["before"]["id"] == parent["id"]
    assert history[0]["derived_from_audit"] == parent["review"]["audit_id"]
    assert history[0]["after"]["id"] == child["id"]
    payload = json.loads(calls[2]["messages"][1]["content"])
    assert payload["draft"]["content"] == output["split_contents"][0]
    assert payload["sibling_contents"] == [CONTENT]
    found = (await client.get("/api/experiences/search", params={"q": "边界判断"})).json()
    assert any(x["id"] == child["id"] for x in found)


@pytest.mark.parametrize("failure", ["review", "provider"])
async def test_split_never_partially_publishes_when_one_part_fails(service, failure):
    client, app, reviewer = await prepare(service)
    reviewer.config.refinement_rounds = 1
    bad = critic(False, question_specific=True, salvageable=False)
    response = bad if failure == "review" else httpx.Response(503)
    _, old = mock(reviewer, [split_draft(), critic(), response])
    await old.aclose()
    item = (await client.post("/api/experiences", json=BODY)).json()
    await work(reviewer)
    items = await reviewer.store.entities("experience")
    assert len(items) == 1
    assert items[0]["solution"] == BODY["solution"]
    assert items[0]["status"] == ("invalid" if failure == "review" else "pending")
    assert not (await client.get("/api/experiences/search", params={"q": "输出"})).json()
    assert (await get(app, item["id"])).get("split_into") is None


async def test_split_rejects_duplicate_parts_before_review(service):
    client, app, reviewer = await prepare(service)
    output = {**draft("split"), "split_contents": [CONTENT]}
    _, old = mock(reviewer, [output])
    await old.aclose()
    item = (await client.post("/api/experiences", json=BODY)).json()
    await work(reviewer)
    result = await get(app, item["id"])
    assert result["review"]["category"] == "review.split_duplicate"
    assert len(await reviewer.store.entities("experience")) == 1


async def test_missing_transfer_assessment_is_a_provider_error_not_approval(service):
    client, app, reviewer = await prepare(service)
    incomplete = critic()
    incomplete.pop("transfer")
    calls, old = mock(reviewer, [draft(), incomplete])
    await old.aclose()
    item = (await client.post("/api/experiences", json=BODY)).json()
    await work(reviewer)
    result = await get(app, item["id"])
    assert result["status"] == "pending" and result["review"]["state"] == "retrying"
    assert result["review"]["category"] == "response.format"
    assert result["solution"] == BODY["solution"]
    assert '"transfer"' in calls[1]["messages"][0]["content"]
    assert not (await client.get("/api/experiences/search", params={"q": "输出"})).json()


@pytest.mark.parametrize("origin", ["custom", "unknown"])
@pytest.mark.parametrize(
    "response", ["unknown federation group", '{"error":"unknown federation group"}']
)
async def test_custom_response_literal_cannot_pass_with_positive_scores(service, origin, response):
    client, app, reviewer = await prepare(service)
    reviewer.config.refinement_rounds = 1
    replay = draft()
    replay["content"] = {**CONTENT, "solution": "看到 UNKNOWN  FEDERATION GROUP 就枚举组名。"}
    assessment = critic()
    assessment["response_checks"] = [
        {
            "text": response,
            "origin": origin,
            "software": "",
            "source_basis": "",
            "meaning": "身份声明未匹配",
        }
    ]
    _, old = mock(reviewer, [replay, assessment])
    await old.aclose()
    item = (await client.post("/api/experiences", json=BODY)).json()
    await work(reviewer)
    result = await get(app, item["id"])
    assert result["status"] == "invalid"
    assert "仍直接引用题目自定义或来源不明的返回信息" in result["review"]["note"]


async def test_literal_gate_sends_specific_feedback_for_second_refinement(service):
    client, app, reviewer = await prepare(service)
    replay = draft()
    replay["content"] = {**CONTENT, "problem": "响应为 unknown federation group。"}
    assessment = critic()
    assessment["response_checks"] = [
        {
            "text": "unknown federation group",
            "origin": "custom",
            "software": "",
            "source_basis": "",
            "meaning": "身份声明未匹配",
        }
    ]
    calls, old = mock(reviewer, [replay, assessment, draft(), assessment])
    await old.aclose()
    item = (await client.post("/api/experiences", json=BODY)).json()
    await work(reviewer)
    assert (await get(app, item["id"]))["status"] == "verified"
    feedback = json.loads(calls[2]["messages"][1]["content"])
    assert "仍直接引用题目自定义或来源不明的返回信息" in feedback["validation_blockers"]


@pytest.mark.parametrize(
    "basis,expected", [("Python traceback 显示 FileNotFoundError", "verified"), ("", "invalid")]
)
async def test_software_error_requires_attribution(service, basis, expected):
    client, app, reviewer = await prepare(service)
    reviewer.config.refinement_rounds = 1
    output = draft()
    output["content"] = {**CONTENT, "problem": "Python 的 FileNotFoundError 表示路径解析失败。"}
    assessment = critic()
    assessment["response_checks"] = [
        {
            "text": "FileNotFoundError",
            "origin": "software",
            "software": "Python",
            "source_basis": basis,
            "meaning": "文件或目录不存在",
        }
    ]
    _, old = mock(reviewer, [output, assessment])
    await old.aclose()
    item = (await client.post("/api/experiences", json=BODY)).json()
    await work(reviewer)
    assert (await get(app, item["id"]))["status"] == expected


async def test_missing_response_inventory_cannot_publish(service):
    client, app, reviewer = await prepare(service)
    assessment = critic()
    assessment.pop("response_checks")
    _, old = mock(reviewer, [draft(), assessment])
    await old.aclose()
    item = (await client.post("/api/experiences", json=BODY)).json()
    await work(reviewer)
    result = await get(app, item["id"])
    assert result["status"] == "pending"
    assert result["review"]["category"] == "response.format"


async def test_search_does_not_reintroduce_case_responses_from_raw_evidence(service):
    client, app, reviewer = await prepare(service)
    run_id = "a" * 32
    evidence = ["原题返回 unknown federation group", "run:" + run_id]
    _, old = mock(reviewer, [draft(), critic()])
    await old.aclose()
    item = (await client.post("/api/experiences", json={**BODY, "evidence": evidence})).json()
    await work(reviewer)
    found = (await client.get("/api/experiences/search", params={"q": "长任务"})).json()
    assert len(found) == 1
    assert "unknown federation group" not in json.dumps(found)
    assert found[0]["metadata"]["evidence"] == ["run:" + run_id]
    assert found[0]["metadata"]["evidence_count"] == 2
    assert found[0]["metadata"]["review_id"]
    assert (await get(app, item["id"]))["evidence"] == evidence


async def test_case_specific_merge_does_not_replace_verified_sources(service):
    client, app, reviewer = await prepare(service)
    source = (await client.post("/api/experiences", json={**BODY, **CONTENT})).json()
    await app.state.experiences.decide(source["id"], "verified", "checked")
    previous = await get(app, source["id"])
    assessment = critic(True, salvageable=False)
    assessment["transfer"]["case_independent"] = False
    _, old = mock(reviewer, [draft("merge", [source["id"]]), assessment])
    await old.aclose()
    item = (await client.post("/api/experiences", json=BODY)).json()
    await work(reviewer)
    assert (await get(app, item["id"]))["status"] == "invalid"
    assert await get(app, source["id"]) == previous


async def test_provider_failure_does_not_discard_or_verify(service):
    client, app, reviewer = await prepare(service)
    reviewer.config.max_attempts = 1
    _, old = mock(reviewer, [httpx.Response(401, text="secret-for-test")])
    await old.aclose()
    item = (await client.post("/api/experiences", json=BODY)).json()
    await work(reviewer)
    result = await get(app, item["id"])
    assert result["status"] == "pending" and result["review"]["state"] == "failed"
    assert result["title"] == BODY["title"]
    assert "secret-for-test" not in json.dumps(result)
    retried = (await client.post(f"/api/experience-review/{item['id']}/retry")).json()
    assert retried["review"]["state"] == "queued"
    assert retried["review"]["attempts"] == 0


@pytest.mark.parametrize("bad_response", [draft("merge", ["not-allowed"]), {"arbitrary": True}])
async def test_bad_response_fails_closed(service, bad_response):
    client, app, reviewer = await prepare(service)
    _, old = mock(reviewer, [bad_response])
    await old.aclose()
    item = (await client.post("/api/experiences", json=BODY)).json()
    await work(reviewer)
    result = await get(app, item["id"])
    assert result["status"] == "pending" and result["review"]["state"] == "retrying"


async def test_edit_during_review_cannot_be_overwritten(service, monkeypatch):
    client, app, reviewer = await prepare(service)
    item = (await client.post("/api/experiences", json=BODY)).json()
    original_ask = reviewer.ask
    _, old = mock(reviewer, [draft(), critic()])
    await old.aclose()

    async def ask(*args):
        if args[1] == CRITIC:
            await app.state.experiences.save(
                Experience(**{**BODY, "title": "新编辑版本"}), item["id"]
            )
        return await original_ask(*args)

    monkeypatch.setattr(reviewer, "ask", ask)
    await work(reviewer)
    result = await get(app, item["id"])
    assert result["title"] == "新编辑版本" and result["status"] == "pending"
    assert result["review"]["state"] == "queued"


async def test_concurrent_approvals_requeue_to_reconcile_duplicates(service, monkeypatch):
    client, app, reviewer = await prepare(service)
    first = (await client.post("/api/experiences", json=BODY)).json()
    second = (await client.post("/api/experiences", json=BODY)).json()
    barrier = asyncio.Event()
    editors = 0

    async def ask(config, instruction, payload, model):
        nonlocal editors
        if instruction == EDITOR:
            editors += 1
            if editors == 2:
                barrier.set()
            await barrier.wait()
        return model.model_validate(draft() if instruction == EDITOR else critic()), {}

    monkeypatch.setattr(reviewer, "ask", ask)
    await work(reviewer)
    results = [await get(app, x["id"]) for x in [first, second]]
    assert sorted(x["status"] for x in results) == ["pending", "verified"]
    assert next(x for x in results if x["status"] == "pending")["review"]["state"] == "queued"


async def test_config_masking_atomic_file_and_hot_reload(service):
    client, app, reviewer = await prepare(service)
    value = {"enabled": True, "base_url": "http://localhost:1234/v1", "model": "my-model"}
    response = await client.put(
        "/api/experience-review/config",
        json={"yaml": yaml.safe_dump(value), "api_key": "private-api-key"},
    )
    assert response.status_code == 200 and response.json()["ready"]
    assert "private-api-key" not in response.text and response.json()["has_api_key"]
    assert stat.S_IMODE(reviewer.path.stat().st_mode) == 0o600
    assert yaml.safe_load(reviewer.path.read_text())["api_key"] == "private-api-key"
    previous_generation = reviewer.generation
    await client.put("/api/experience-review/config", json={"yaml": response.json()["yaml"]})
    assert reviewer.config.api_key.get_secret_value() == "private-api-key"
    assert reviewer.generation != previous_generation
    invalid = await client.put(
        "/api/experience-review/config",
        json={"yaml": "api_key: private-api-key\nunknown_option: true"},
    )
    assert invalid.status_code == 422 and "private-api-key" not in invalid.text
    await client.put(
        "/api/experience-review/config",
        json={"yaml": response.json()["yaml"], "clear_api_key": True},
    )
    assert not reviewer.config.api_key.get_secret_value()


async def test_unconfigured_waits_and_missing_evidence_cannot_pass(service):
    client, app, reviewer = await prepare(service)
    reviewer.config.enabled = False
    calls, old = mock(reviewer, [draft(), critic()])
    await old.aclose()
    item = (await client.post("/api/experiences", json={**BODY, "evidence": []})).json()
    await work(reviewer)
    assert calls == [] and (await get(app, item["id"]))["review"]["state"] == "queued"
    reviewer.config.enabled = True
    await work(reviewer)
    assert (await get(app, item["id"]))["status"] == "invalid"


async def test_redaction_preserves_json_and_does_not_send_credentials(service):
    client, app, reviewer = await prepare(service)
    calls, old = mock(reviewer, [draft(), critic()])
    await old.aclose()
    await client.post(
        "/api/experiences",
        json={**BODY, "solution": "token=abc secret-for-test " + reviewer.settings.mcp_token},
    )
    await work(reviewer)
    payload = json.loads(calls[0]["messages"][1]["content"])
    assert "[redacted]" in payload["original"]["solution"]
    assert "secret-for-test" not in calls[0]["messages"][1]["content"]


async def test_config_change_during_review_prevents_publication(service, monkeypatch):
    client, app, reviewer = await prepare(service)
    item = (await client.post("/api/experiences", json=BODY)).json()

    async def ask(config, instruction, payload, model):
        if instruction == CRITIC:
            await reviewer.configure(ConfigUpdate(yaml="enabled: false"))
        return model.model_validate(draft() if instruction == EDITOR else critic()), {}

    monkeypatch.setattr(reviewer, "ask", ask)
    await work(reviewer)
    result = await get(app, item["id"])
    assert result["status"] == "pending" and result["review"]["state"] == "queued"


async def test_other_scopes_not_sent_as_merge_targets(service):
    client, app, reviewer = await prepare(service)
    source = (
        await client.post("/api/experiences", json={**BODY, "scope": "another-project"})
    ).json()
    await app.state.experiences.decide(source["id"], "verified", "verified")
    calls, old = mock(reviewer, [draft(), critic()])
    await old.aclose()
    await client.post("/api/experiences", json=BODY)
    await work(reviewer)
    assert json.loads(calls[0]["messages"][1]["content"])["related"] == []


async def test_restart_recovers_inflight_review_and_invalid_config_pauses(service):
    from server.experience_review import ExperienceReviewer

    client, app, reviewer = await prepare(service)
    item = (await client.post("/api/experiences", json=BODY)).json()
    item["review"] = {"state": "reviewing", "attempts": 1}
    await reviewer.store.save_entity("experience", item)
    reviewer.path.write_text("enabled: [invalid configuration]\n")
    recovered = ExperienceReviewer(app.state.experiences, reviewer.settings, reviewer.redact_event)
    await recovered.open()
    try:
        assert not recovered.ready and recovered.config_error
        result = await get(app, item["id"])
        assert result["review"]["state"] == "queued"
        assert result["title"] == BODY["title"]
    finally:
        await recovered.close()


async def test_real_dispatch_loop_picks_up_new_submission(service):
    client, app = service
    reviewer = app.state.reviewer
    calls, old = mock(reviewer, [draft(), critic()])
    await old.aclose()
    await reviewer.configure(ConfigUpdate(yaml="enabled: true\nmodel: fake"))
    item = (await client.post("/api/experiences", json=BODY)).json()
    async with asyncio.timeout(5):
        while (await get(app, item["id"]))["status"] == "pending":
            await asyncio.sleep(0.02)
    assert (await get(app, item["id"]))["status"] == "verified"
    assert len(calls) == 2


async def test_configured_credentials_retry_failed_jobs(service):
    client, app, reviewer = await prepare(service)
    item = (await client.post("/api/experiences", json=BODY)).json()
    item["review"] = {"state": "failed", "attempts": 3}
    await reviewer.store.save_entity("experience", item)
    await reviewer.configure(ConfigUpdate(yaml="enabled: true\nmodel: fake", api_key="new-key"))
    assert (await get(app, item["id"]))["review"] == {
        "state": "queued",
        "attempts": 0,
        "next_at": 0,
    }


async def test_merge_evidence_remains_editable(service):
    client, app, reviewer = await prepare(service)
    source = (
        await client.post(
            "/api/experiences", json={**BODY, "evidence": [f"source:{i}" for i in range(30)]}
        )
    ).json()
    await app.state.experiences.decide(source["id"], "verified", "checked")
    _, old = mock(reviewer, [draft("merge", [source["id"]]), critic()])
    await old.aclose()
    item = (await client.post("/api/experiences", json=BODY)).json()
    await work(reviewer)
    result = await get(app, item["id"])
    assert len(result["evidence"]) == 31
    body = {key: value for key, value in result.items() if key in Experience.model_fields}
    assert (await client.put(f"/api/experiences/{item['id']}", json=body)).status_code == 200


async def test_connection_uses_draft_and_saved_key_without_saving_or_reviewing(service):
    client, app, reviewer = await prepare(service)
    item = (await client.post("/api/experiences", json=BODY)).json()
    before = await get(app, item["id"])
    generation = reviewer.generation
    calls = []

    def respond(request):
        assert str(request.url) == "https://draft.example/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer secret-for-test"
        calls.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "choices": [{"finish_reason": "stop", "message": {"content": '{"ok":true}'}}],
                "usage": {"total_tokens": 12},
            },
        )

    await reviewer.client.aclose()
    reviewer.client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    response = await client.post(
        "/api/experience-review/test",
        json={"yaml": "enabled: false\nmodel: draft-model\nbase_url: https://draft.example/v1"},
    )
    assert response.status_code == 200
    assert response.json()["ok"] and response.json()["latency_ms"] >= 0
    assert response.json()["model"] == "draft-model"
    assert len(calls) == 1 and calls[0]["model"] == "draft-model"
    assert json.loads(calls[0]["messages"][1]["content"]) == {"test": "connection"}
    assert reviewer.generation == generation and reviewer.config.model == "test-model"
    assert not reviewer.path.exists()
    assert before == await get(app, item["id"])


@pytest.mark.parametrize("result", [httpx.Response(401, text="secret-for-test"), {"ok": False}])
async def test_connection_failure_is_visible_without_key_leak(service, result):
    client, _, reviewer = await prepare(service)
    calls, old = mock(reviewer, [result])
    await old.aclose()
    response = await client.post("/api/experience-review/test", json={"yaml": "model: test"})
    assert response.status_code == 502
    assert "secret-for-test" not in response.text
    assert len(calls) == 1


async def test_connection_requires_model_before_network_call(service):
    client, _, reviewer = await prepare(service)
    calls, old = mock(reviewer, [])
    await old.aclose()
    response = await client.post("/api/experience-review/test", json={"yaml": "enabled: false"})
    assert response.status_code == 422 and not calls


async def test_enabling_review_automatically_processes_existing_pending_backlog(service):
    client, app = service
    reviewer = app.state.reviewer
    calls, old = mock(reviewer, [draft(), critic(), draft(), critic()])
    await old.aclose()
    legacy = (await client.post("/api/experiences", json=BODY)).json()
    legacy.pop("review")
    await reviewer.store.save_entity("experience", legacy)
    failed = (await client.post("/api/experiences", json={**BODY, "scope": "different"})).json()
    failed["review"] = {"state": "failed", "attempts": 3}
    await reviewer.store.save_entity("experience", failed)
    approved = (await client.post("/api/experiences", json={**BODY, "scope": "approved"})).json()
    await app.state.experiences.decide(approved["id"], "verified", "already checked")
    previous = await get(app, approved["id"])
    assert not calls
    response = await client.put(
        "/api/experience-review/config",
        json={"yaml": "enabled: true\nmodel: fake\nconcurrency: 1", "api_key": "new-key"},
    )
    assert response.status_code == 200 and response.json()["pending_count"] == 2
    async with asyncio.timeout(6):
        while any(
            [(await get(app, item["id"]))["status"] == "pending" for item in [legacy, failed]]
        ):
            await asyncio.sleep(0.02)
    assert (await get(app, legacy["id"]))["status"] == "verified"
    assert (await get(app, failed["id"]))["status"] == "verified"
    assert previous == await get(app, approved["id"])
    assert len(calls) == 4


async def test_ustc_preset_waits_for_key_and_sends_large_model_settings(service):
    from pathlib import Path

    client, app, reviewer = await prepare(service)
    preset = Path("config/experience-review.ustc.yaml").read_text()
    calls, old = mock(reviewer, [{"ok": True}])
    await old.aclose()
    saved = await client.put(
        "/api/experience-review/config", json={"yaml": preset, "clear_api_key": True}
    )
    assert saved.status_code == 200
    assert saved.json()["waiting_for_key"] and not saved.json()["ready"]
    item = (await client.post("/api/experiences", json=BODY)).json()
    await work(reviewer)
    assert not calls and (await get(app, item["id"]))["review"]["state"] == "queued"
    missing = await client.post("/api/experience-review/test", json={"yaml": preset})
    assert missing.status_code == 422 and not calls
    tested = await client.post(
        "/api/experience-review/test", json={"yaml": preset, "api_key": "user-filled-key"}
    )
    assert tested.status_code == 200
    assert calls[0]["model"] == "deepseek-flash"
    assert calls[0]["temperature"] == 0.3
    assert calls[0]["max_tokens"] == 393216
    assert "context_window" not in calls[0]
    configured = await client.put(
        "/api/experience-review/config", json={"yaml": preset, "api_key": "user-filled-key"}
    )
    assert configured.json()["ready"] and not configured.json()["waiting_for_key"]
    assert reviewer.config.context_window == 1048576
    assert "user-filled-key" not in configured.text


async def test_context_output_is_reduced_automatically_and_logged(service):
    from server.experience_review_models import ConnectionProbe

    client, _, reviewer = await prepare(service)
    response = await client.put("/api/experience-review/config", json={"yaml": "temperature: 2.1"})
    assert response.status_code == 422
    calls, old = mock(reviewer, [{"ok": True}])
    await old.aclose()
    config = ReviewConfig(context_window=8192, max_output_tokens=8192)
    output, usage = await reviewer.ask(
        config, "test", {"test": True}, ConnectionProbe, system="只返回连接探针 JSON。"
    )
    assert output.ok and 256 <= calls[0]["max_tokens"] < 8192
    assert config.max_output_tokens == 8192
    assert usage["budget"]["effective_output"] == calls[0]["max_tokens"]
    records = [
        json.loads(line)
        for line in (reviewer.settings.data_dir / "experience-review.log").read_text().splitlines()
    ]
    assert any(record["category"] == "budget.output_reduced" for record in records)


async def test_budget_compacts_auxiliary_context_but_keeps_merge_sources(service):
    from server.experience_review_models import Critique

    _, _, reviewer = await prepare(service)
    calls, old = mock(reviewer, [critic()])
    await old.aclose()
    payload = {
        "original": BODY,
        "draft": draft("merge", ["keep"]),
        "related": [
            {"id": "keep", "solution": "necessary merge source"},
            {"id": "drop", "solution": "auxiliary material" * 4000},
        ],
        "run_evidence": [],
    }
    config = ReviewConfig(context_window=32768, max_output_tokens=4000)
    output, usage = await reviewer.ask(config, CRITIC, payload, Critique)
    assert output.acceptable and usage["budget"]["removed_related"] == 1
    sent = json.loads(calls[0]["messages"][1]["content"])
    assert sent["original"] == BODY and sent["draft"] == payload["draft"]
    assert [item["id"] for item in sent["related"]] == ["keep"]
    assert len(payload["related"]) == 2


async def test_irreducible_context_is_retained_and_resumes_after_configuration(service):
    client, app, reviewer = await prepare(service)
    reviewer.config.context_window = 8192
    reviewer.config.max_output_tokens = 4000
    calls, old = mock(reviewer, [draft(), critic()])
    await old.aclose()
    item = (await client.post("/api/experiences", json={**BODY, "solution": "中" * 8000})).json()
    await work(reviewer)
    result = await get(app, item["id"])
    assert not calls and result["status"] == "pending"
    assert result["solution"] == "中" * 8000
    assert result["review"]["state"] == "deferred" and result["review"]["attempts"] == 0
    await work(reviewer)
    assert not calls
    logs = (reviewer.settings.data_dir / "experience-review.log").read_text()
    assert '"category": "budget.deferred"' in logs and "secret-for-test" not in logs
    configured = await client.put(
        "/api/experience-review/config",
        json={"yaml": "enabled: true\nmodel: fake\ncontext_window: 131072"},
    )
    assert configured.status_code == 200
    await work(reviewer)
    assert (await get(app, item["id"]))["status"] == "verified"


async def test_provider_errors_are_classified_and_log_body_is_not_recorded(service):
    client, app, reviewer = await prepare(service)
    _, old = mock(reviewer, [httpx.Response(429, text="secret-for-test")])
    await old.aclose()
    item = (await client.post("/api/experiences", json=BODY)).json()
    await work(reviewer)
    result = await get(app, item["id"])
    assert result["review"]["category"] == "provider.rate_limit"
    assert result["review"]["state"] == "retrying"
    logs = (reviewer.settings.data_dir / "experience-review.log").read_text()
    assert '"category": "provider.rate_limit"' in logs and "secret-for-test" not in logs
