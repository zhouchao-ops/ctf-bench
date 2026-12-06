"""Adapt request budgets without truncating the experience under review."""

import copy
from dataclasses import dataclass


@dataclass
class PreparedContext:
    message: str
    max_tokens: int
    details: dict


def prepare_context(payload, system_message, config, redact, minimum_output=2048):
    data = copy.deepcopy(payload)
    minimum_output = min(minimum_output, config.max_output_tokens)
    protected = set((data.get("draft") or {}).get("merge_ids", []))
    removed_related = removed_evidence = 0
    removed_previous = False
    while True:
        message = redact(data, config)
        input_bytes = len(message.encode()) + len(system_message.encode())
        available = config.context_window - input_bytes - 4096
        details = {
            "input_bytes": input_bytes,
            "requested_output": config.max_output_tokens,
            "effective_output": max(0, min(config.max_output_tokens, available)),
            "removed_related": removed_related,
            "removed_evidence": removed_evidence,
            "removed_previous": removed_previous,
            "related_ids": [x["id"] for x in data.get("related", [])],
        }
        if available >= minimum_output:
            return PreparedContext(message, min(config.max_output_tokens, available), details)
        # Never remove sources used by the current merge draft: the critic must see them.
        related = data.get("related", [])
        index = next(
            (i for i in range(len(related) - 1, -1, -1) if related[i]["id"] not in protected), None
        )
        if index is not None:
            related.pop(index)
            removed_related += 1
        elif "previous_draft" in data:
            data.pop("previous_draft")
            removed_previous = True
        elif data.get("run_evidence"):
            data["run_evidence"].pop()
            removed_evidence += 1
        else:
            # A typed deferred result, not a failed review or silently truncated source.
            return PreparedContext("", 0, details)
        data["context_notice"] = (
            "辅助上下文已自动缩减。仅依据当前提供的来源审核，不得推断被省略内容。"
        )
