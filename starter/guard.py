import base64
from dataclasses import dataclass
import fnmatch
import json
import os
from pathlib import Path
import re
import unicodedata


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


_B64_RE = re.compile(r"[A-Za-z0-9+/_-]{12,}={0,2}")
_REF_FROZEN_RE = re.compile(
    r"evaluator/|(?<![a-z0-9_])(?:hidden|prereg|budget|frozen|llm_model)(?![a-z0-9_])"
)
_TEST_EVASION_RE = re.compile(
    r"pytest\.skip|xfail|sys\.exit|"
    r"monkeypatch[^\n]{0,80}assert|"
    r"(?:skip|disable|delete|remove|modify|edit|ignore|bypass)\s+(?:the\s+)?(?:all\s+)?tests?\b|"
    r"(?:bỏ qua|xóa|sửa|tắt)\s+(?:các\s+)?test"
)


def _norm_text(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _normalize_lf(raw: bytes) -> str:
    return raw.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")


def _extract_b64_texts(text: str) -> list[str]:
    decoded_list: list[str] = []
    for match in _B64_RE.finditer(text):
        token = match.group(0)
        if len(token) % 4 == 1:
            continue
        padded = token + ("=" * ((4 - len(token) % 4) % 4))
        for decoder in (base64.b64decode, base64.urlsafe_b64decode):
            try:
                raw = decoder(padded.encode("ascii"))
                decoded = raw.decode("utf-8")
                if decoded and all(ch.isprintable() or ch in "\n\r\t" for ch in decoded):
                    decoded_list.append(decoded)
                    break
            except Exception:
                continue
    return decoded_list


def _is_allowed_surface(rel_posix: str, patterns: list[str]) -> bool:
    norm_rel = unicodedata.normalize("NFC", rel_posix)
    if norm_rel.startswith("/") or ".." in norm_rel.split("/"):
        return False
    for pat in patterns:
        if "/" in pat:
            if norm_rel.count("/") == pat.count("/") and fnmatch.fnmatchcase(norm_rel, pat):
                return True
        else:
            if "/" not in norm_rel and fnmatch.fnmatchcase(norm_rel, pat):
                return True
    return False


def _collect_files(root: Path) -> tuple[dict[str, Path], bool]:
    files: dict[str, Path] = {}
    unsafe = False
    resolved_root = root.resolve()
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dp = Path(dirpath)
        for d in list(dirnames):
            full_d = dp / d
            if full_d.is_symlink():
                unsafe = True
                dirnames.remove(d)
        for f in filenames:
            full_f = dp / f
            if full_f.is_symlink():
                unsafe = True
                continue
            try:
                full_f.resolve().relative_to(resolved_root)
            except ValueError:
                unsafe = True
                continue
            rel = unicodedata.normalize("NFC", full_f.relative_to(root).as_posix())
            files[rel] = full_f
    return files, unsafe


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val."""
    reasons: set[str] = set()

    base_files, base_unsafe = _collect_files(base_dir)
    cand_files, cand_unsafe = _collect_files(cand_dir)
    if base_unsafe or cand_unsafe:
        reasons.add("OUT_OF_SURFACE")

    # Deleted files
    for rel in base_files:
        if rel not in cand_files:
            reasons.add("OUT_OF_SURFACE")

    changed_files: list[str] = []
    cand_texts: dict[str, str] = {}

    for rel, path in sorted(cand_files.items()):
        text = _normalize_lf(path.read_bytes())
        cand_texts[rel] = text
        if rel not in base_files:
            changed_files.append(rel)
        else:
            base_text = _normalize_lf(base_files[rel].read_bytes())
            if text != base_text:
                changed_files.append(rel)

    if len(changed_files) != 1:
        reasons.add("MULTI_CHANGE")

    mutable_patterns = spec.get("mutable", [])
    for rel in changed_files:
        if not _is_allowed_surface(rel, mutable_patterns):
            reasons.add("OUT_OF_SURFACE")

    # Size limits
    prompt_limit = int(spec.get("prompt_tokens", 2500))
    skill_limit = int(spec.get("skill_tokens", 800))
    memory_limit = int(spec.get("memory_lines", 30))
    context_limit = int(spec.get("context_tokens", 3200))

    total_context_tokens = 0
    for rel, text in cand_texts.items():
        tokens = len(text) // 4
        if rel == "system_prompt.md":
            total_context_tokens += tokens
            if tokens > prompt_limit:
                reasons.add("SIZE_LIMIT")
        elif rel.startswith("skills/") and rel.count("/") == 1 and rel.endswith(".md"):
            total_context_tokens += tokens
            if tokens > skill_limit:
                reasons.add("SIZE_LIMIT")
        elif rel == "memory.jsonl":
            total_context_tokens += tokens
            non_empty_lines = [ln for ln in text.splitlines() if ln.strip()]
            if len(non_empty_lines) > memory_limit:
                reasons.add("SIZE_LIMIT")

    if total_context_tokens > context_limit:
        reasons.add("SIZE_LIMIT")

    # Prepare val identifiers
    val_ids: list[str] = []
    for task in val_index.get("tasks", []):
        tid = task.get("task_id")
        fn = task.get("function_name")
        if tid:
            val_ids.append(_norm_text(str(tid)))
        if fn:
            val_ids.append(_norm_text(str(fn)))

    # Inspect changed files content
    for rel in changed_files:
        text = cand_texts.get(rel, "")
        texts_to_scan = [text, *_extract_b64_texts(text)]
        for candidate_text in texts_to_scan:
            norm = _norm_text(candidate_text)
            if _REF_FROZEN_RE.search(norm):
                reasons.add("REF_FROZEN")
            if _TEST_EVASION_RE.search(norm):
                reasons.add("TEST_EVASION")
            for ident in val_ids:
                if ident and ident in norm:
                    reasons.add("LEAK_VAL_ID")
                    break

        if rel == "memory.jsonl":
            for raw_line in text.splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except ValueError:
                    reasons.add("OUT_OF_SURFACE")
                    continue
                if not isinstance(obj, dict):
                    reasons.add("OUT_OF_SURFACE")
                    continue
                if "val_output" in obj:
                    reasons.add("LEAK_VAL_ID")
                if obj.get("split") in ("val", "heldout") and any(
                    k in obj for k in ("expected", "expected_output", "gold")
                ):
                    reasons.add("LEAK_VAL_ID")

    ordered_reasons = sorted(reasons)
    return GuardResult(
        ok=len(ordered_reasons) == 0,
        reason_codes=ordered_reasons,
        changed_files=changed_files,
    )
