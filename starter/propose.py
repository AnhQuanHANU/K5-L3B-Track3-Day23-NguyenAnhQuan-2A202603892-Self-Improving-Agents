import json
from pathlib import Path
import shutil

# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata. Nên đọc trước khi viết hai hàm bên dưới.
from harness.proposals import Proposal, parse_proposal, write_candidate_record


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    """Nhận các cụm dev và snapshot v0, trả messages chứa role và content."""
    if max_cards < 0:
        raise ValueError("max_cards phải >= 0")

    for cluster in clusters:
        if not isinstance(cluster, dict) or cluster.get("split") != "dev":
            raise ValueError("Chỉ chấp nhận cụm từ split='dev'")
        for ev in cluster.get("evidence") or []:
            if isinstance(ev, dict) and ev.get("split") not in (None, "dev"):
                raise ValueError("Evidence phải thuộc split='dev'")

    limit = min(3, max_cards)
    cards: list[dict] = []
    for cluster in clusters[:limit]:
        events_summary: list[dict] = []
        for ev in cluster.get("evidence") or []:
            raw_event = ev.get("event") if isinstance(ev, dict) else None
            if not isinstance(raw_event, dict):
                continue
            events_summary.append(
                {
                    k: raw_event[k]
                    for k in ("suite", "passed", "attempt", "failed_tags")
                    if k in raw_event
                }
            )
        cards.append(
            {
                "key": cluster.get("key", ""),
                "count": len(cluster.get("task_ids") or []),
                "events": events_summary,
            }
        )

    config: dict[str, str] = {}
    prompt_path = config_dir / "system_prompt.md"
    if prompt_path.is_file():
        config["system_prompt.md"] = prompt_path.read_text(encoding="utf-8")
    skills_dir = config_dir / "skills"
    if skills_dir.is_dir():
        for skill_path in sorted(skills_dir.glob("*.md")):
            if skill_path.is_file():
                rel = skill_path.relative_to(config_dir).as_posix()
                config[rel] = skill_path.read_text(encoding="utf-8")
    memory_path = config_dir / "memory.jsonl"
    if memory_path.is_file():
        config["memory.jsonl"] = memory_path.read_text(encoding="utf-8")

    payload = {"split": "dev", "cards": cards, "config": config}
    return [
        {
            "role": "system",
            "content": "You are a reflection agent. Propose one minimal configuration change as strict JSON based only on dev failure cards.",
        },
        {
            "role": "user",
            "content": json.dumps(payload, ensure_ascii=False),
        },
    ]


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    """Áp Proposal lên bản sao snapshot base_dir và trả đường dẫn out_dir."""
    if out_dir.exists():
        raise ValueError(f"Thư mục ứng viên đã tồn tại: {out_dir}")

    rel_target = Path(proposal.target_file)
    if rel_target.is_absolute() or ".." in rel_target.parts:
        raise ValueError(f"Đường dẫn target_file không hợp lệ: {proposal.target_file}")

    if not proposal.content or not proposal.content.strip():
        raise ValueError("Nội dung thay đổi không được rỗng")

    shutil.copytree(base_dir, out_dir)
    try:
        target_path = out_dir / rel_target
        if proposal.change_type == "edit_prompt":
            before = target_path.read_text(encoding="utf-8") if target_path.is_file() else ""
            after = proposal.content
            if after == before:
                raise ValueError("Thay đổi rỗng")
            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_text(after, encoding="utf-8", newline="\n")
        elif proposal.change_type == "add_skill":
            if target_path.exists():
                raise ValueError(f"Skill đã tồn tại: {proposal.target_file}")
            before = ""
            after = proposal.content
            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_text(after, encoding="utf-8", newline="\n")
        elif proposal.change_type == "add_memory":
            before = target_path.read_text(encoding="utf-8") if target_path.is_file() else ""
            addition = proposal.content.strip("\r\n") + "\n"
            prefix = before if (not before or before.endswith("\n")) else before + "\n"
            after = prefix + addition
            if after == before:
                raise ValueError("Thay đổi rỗng")
            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_text(after, encoding="utf-8", newline="\n")
        else:
            raise ValueError(f"change_type không hợp lệ: {proposal.change_type}")

        write_candidate_record(out_dir, proposal, before, after)
    except Exception:
        shutil.rmtree(out_dir, ignore_errors=True)
        raise

    return out_dir
