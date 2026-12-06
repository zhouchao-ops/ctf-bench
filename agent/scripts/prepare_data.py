#!/usr/bin/env python3
"""Seed portable Skill files and original exports without replacing local data."""

import argparse
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def prepare(root: Path, data: Path) -> list[str]:
    for path in (data, data / "skills", data / "original-package"):
        if path.is_symlink():
            raise ValueError(f"持久化目录不能是符号链接：{path}")
    skills = root / "integrations/claude/skills"
    exports = root / "exports"
    if not list(skills.glob("*/SKILL.md")) or not all(
        (exports / name).is_file() for name in ("tools.json", "toolsets.json")
    ):
        raise ValueError("项目缺少原始 Skill 或导出文件，请使用完整工程")
    sources = [p for p in skills.iterdir() if p.is_dir()]
    # Real files, not host-specific links, must travel with the data directory.
    for source in [skills, exports]:
        if source.is_symlink() or any(p.is_symlink() for p in source.rglob("*")):
            raise ValueError(f"种子数据不能包含符号链接：{source}")
    created = []
    for source, target in [
        *((p, data / "skills" / p.name) for p in sorted(sources)),
        (exports, data / "original-package/exports"),
    ]:
        if target.is_symlink():
            raise ValueError(f"持久化目录不能是符号链接：{target}")
        if target.exists():
            if not target.is_dir():
                raise ValueError(f"持久化路径必须是目录：{target}")
            continue  # Preserve complete user-managed directories, including edits/deletions.
        target.parent.mkdir(parents=True, exist_ok=True)
        staging = target.with_name(f".{target.name}.initializing")
        if staging.exists():
            raise ValueError(f"初始化暂存目录已存在，请先检查：{staging}")
        try:
            shutil.copytree(source, staging, ignore=shutil.ignore_patterns(".DS_Store", "._*"))
            staging.rename(target)
        finally:
            if staging.exists():
                shutil.rmtree(staging)
        created.append(str(target.relative_to(data)))
    return created


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    args = parser.parse_args()
    try:
        created = prepare(ROOT, args.data_dir.resolve())
    except (OSError, ValueError) as exc:
        parser.exit(1, f"数据准备失败：{exc}\n")
    print(f"持久化数据已就绪，新增 {len(created)} 个目录；现有内容保持不变。")


if __name__ == "__main__":
    main()
