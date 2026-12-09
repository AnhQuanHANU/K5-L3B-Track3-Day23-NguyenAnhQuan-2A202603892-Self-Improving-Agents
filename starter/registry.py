from pathlib import Path
import shutil
import tempfile

from harness.contracts import atomic_text, file_hash, read_json, tree_hash, write_json
from harness.registry_ops import ReleaseBlocked, smoke, smoke_label, snapshot
from tools import lock as candidate_lock


def release(version: str, gate_report: Path, lock: Path, approve: bool) -> dict:
    """Nhận phiên bản v1, đường dẫn biên bản gate, lock và phê duyệt tường minh."""
    if approve is not True:
        raise ReleaseBlocked("Cần phê duyệt tường minh (approve=True)")
    if version != "v1":
        raise ReleaseBlocked(f"Chỉ hỗ trợ release phiên bản 'v1', nhận {version!r}")

    workspace = lock.parent.parent
    registry = workspace / "versions"

    try:
        locked = candidate_lock.verify(workspace, lock)
    except Exception as exc:
        raise ReleaseBlocked(f"Xác minh lock thất bại: {exc}") from exc

    try:
        report = read_json(gate_report)
    except Exception as exc:
        raise ReleaseBlocked(f"Không đọc được gate_report: {exc}") from exc

    if report.get("decision") != "ACCEPT" or report.get("exit_code") != 0:
        raise ReleaseBlocked("Gate chưa ACCEPT (hoặc exit_code != 0)")

    actual_lock_hash = file_hash(lock)
    if (
        report.get("lock_hash") != actual_lock_hash
        or report.get("cand_hash") != locked.get("cand_hash")
        or report.get("prereg_hash") != locked.get("prereg_hash")
    ):
        raise ReleaseBlocked("Biên bản gate không khớp lock/cand_hash/prereg_hash")

    cand_name = locked.get("candidate")
    cand_src = workspace / "candidates" / str(cand_name)
    if not cand_src.is_dir():
        raise ReleaseBlocked(f"Không tìm thấy thư mục ứng viên: {cand_src}")

    with tempfile.TemporaryDirectory() as tmp_dir:
        staged = Path(tmp_dir) / version
        shutil.copytree(cand_src, staged)

        state_path = staged / "state.json"
        mem_path = staged / "memory.jsonl"
        try:
            state = read_json(state_path)
            state["memory_sha256"] = file_hash(mem_path)
            write_json(state_path, state)
        except Exception as exc:
            raise ReleaseBlocked(f"Lỗi cập nhật state.json: {exc}") from exc

        smoke_res = smoke(staged, workspace)
        if not isinstance(smoke_res, dict) or smoke_res.get("passed") != 3 or smoke_res.get("total") != 3:
            raise ReleaseBlocked(f"Smoke test chưa đạt 3/3: {smoke_res}")

        snap_hash = tree_hash(staged)
        dest = registry / version
        if dest.exists():
            if tree_hash(dest) != snap_hash:
                raise ReleaseBlocked(f"Snapshot {version} đã tồn tại với nội dung khác")
        else:
            shutil.copytree(staged, dest)

        write_json(registry / f"{version}.sha256.json", {"snapshot_hash": snap_hash})
        atomic_text(registry / "ACTIVE", f"{version}\n")

    return {
        "active": version,
        "smoke": smoke_label(smoke_res),
        "snapshot_hash": snap_hash,
    }


def rollback(to: str, registry_dir: Path) -> dict:
    """Nhận phiên bản đích và thư mục registry, trả biên bản khôi phục."""
    try:
        snap_dir, state = snapshot(registry_dir, to)
    except Exception as exc:
        raise ReleaseBlocked(f"Snapshot {to!r} không hợp lệ: {exc}") from exc

    smoke_res = smoke(snap_dir)
    if not isinstance(smoke_res, dict) or smoke_res.get("passed") != 3 or smoke_res.get("total") != 3:
        raise ReleaseBlocked(f"Smoke test thất bại khi rollback về {to!r}: {smoke_res}")

    active_path = registry_dir / "ACTIVE"
    current_active = active_path.read_text(encoding="utf-8").strip() if active_path.is_file() else ""
    if current_active != to:
        atomic_text(active_path, f"{to}\n")

    state_sha = file_hash(snap_dir / "state.json")
    return {
        "active": to,
        "smoke": smoke_label(smoke_res),
        "state_restored": True,
        "state_sha256": state_sha,
        "memory_sha256": state["memory_sha256"],
    }
