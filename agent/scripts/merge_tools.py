"""把工具定义种子合并进运行中的 tools.yaml。

默认只新增种子中缺少的工具，保留目标文件里已有的定义。
加 --sync 以种子为准：同名覆盖、删除种子中不存在的工具。

    uv run python scripts/merge_tools.py config/tools.yaml data/tools.yaml
    docker compose exec toolbox python /app/scripts/merge_tools.py \
        /app/config/tools.yaml /data/tools.yaml --sync
"""

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import yaml  # noqa: E402

from server.models import ToolFile  # noqa: E402


def load(path: Path) -> list[dict]:
    if not path.exists():
        return []
    content = yaml.safe_load(path.read_text()) or {}
    return content.get("tools") or []


def main() -> int:
    parser = argparse.ArgumentParser(description="合并工具定义")
    parser.add_argument("seed", type=Path, help="种子文件，如 config/tools.yaml")
    parser.add_argument("target", type=Path, help="运行中的配置，如 data/tools.yaml")
    parser.add_argument("--sync", action="store_true", help="以种子为准，覆盖同名并删除多余工具")
    args = parser.parse_args()

    if not args.seed.exists():
        print(f"种子文件不存在: {args.seed}", file=sys.stderr)
        return 1
    seed = load(args.seed)
    if not seed:
        print(f"种子文件没有工具定义: {args.seed}", file=sys.stderr)
        return 1

    current = load(args.target)
    names = {tool["name"] for tool in seed}
    existing = {tool["name"]: tool for tool in current}
    added = [tool["name"] for tool in seed if tool["name"] not in existing]

    if args.sync:
        merged = seed
        updated = [tool["name"] for tool in seed if existing.get(tool["name"], tool) != tool]
        removed = [name for name in existing if name not in names]
    else:
        merged = [*current, *[tool for tool in seed if tool["name"] not in existing]]
        updated, removed = [], []

    if not (added or updated or removed):
        print(f"目标文件已是最新：{args.target}（共 {len(merged)} 个工具）")
        return 0

    try:
        validated = ToolFile(tools=merged)
    except ValueError as exc:
        print(f"合并结果未通过校验，未写入任何文件: {exc}", file=sys.stderr)
        return 1

    temp = args.target.with_suffix(".tmp")
    temp.parent.mkdir(parents=True, exist_ok=True)
    temp.write_text(
        yaml.safe_dump(validated.model_dump(), allow_unicode=True, sort_keys=False)
    )
    os.replace(temp, args.target)

    for label, items in (("新增", added), ("更新", updated), ("删除", removed)):
        if items:
            print(f"{label} {len(items)} 个工具: {', '.join(items)}")
    print(f"已写入 {args.target}（共 {len(validated.tools)} 个工具），重启服务后生效")
    return 0


if __name__ == "__main__":
    sys.exit(main())
