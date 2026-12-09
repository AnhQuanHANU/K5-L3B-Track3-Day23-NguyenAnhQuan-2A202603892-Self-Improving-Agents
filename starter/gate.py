import math

# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci


class EvidenceError(ValueError):
    pass


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ."""
    if not isinstance(lock, dict) or not isinstance(lock.get("tasks"), dict) or not lock["tasks"]:
        raise EvidenceError("Thiếu bản đồ tác vụ trong lock")

    expected_tasks: dict = lock["tasks"]
    expected_ids = set(expected_tasks.keys())

    def parse_branch(rows: list[dict], expected_version: str, expected_cfg_hash: str) -> dict[str, TraceRow]:
        if not isinstance(rows, list):
            raise EvidenceError(f"Trace {expected_version} phải là danh sách")
        by_id: dict[str, TraceRow] = {}
        for raw in rows:
            try:
                row = TraceRow.from_dict(raw)
            except Exception as exc:
                raise EvidenceError(f"Dòng trace không hợp lệ: {exc}") from exc
            if row.task_id in by_id:
                raise EvidenceError(f"Trùng task_id {row.task_id} ở {expected_version}")
            if row.task_id not in expected_tasks:
                raise EvidenceError(f"Thừa task_id {row.task_id} ở {expected_version}")
            if row.split != "val":
                raise EvidenceError(f"Sai split {row.split!r} cho {row.task_id}")
            if row.version != expected_version:
                raise EvidenceError(f"Sai version {row.version!r}, cần {expected_version!r}")
            if row.config_hash != expected_cfg_hash:
                raise EvidenceError(f"Sai config_hash ở {expected_version}/{row.task_id}")
            meta = expected_tasks[row.task_id]
            if row.task_hash != meta.get("sha256"):
                raise EvidenceError(f"Sai task_hash cho {row.task_id}")
            if row.family != meta.get("family"):
                raise EvidenceError(f"Sai family cho {row.task_id}")
            if row.protected != bool(meta.get("protected")):
                raise EvidenceError(f"Sai protected cho {row.task_id}")
            if row.evaluator_hash != lock.get("evaluator_hash"):
                raise EvidenceError(f"Sai evaluator_hash cho {row.task_id}")
            if row.budget_hash != lock.get("budget_hash"):
                raise EvidenceError(f"Sai budget_hash cho {row.task_id}")
            if row.lock_hash != lock.get("lock_hash"):
                raise EvidenceError(f"Sai lock_hash cho {row.task_id}")
            call_ids = row.usage.get("call_ids") if isinstance(row.usage, dict) else None
            if (
                not isinstance(call_ids, list)
                or not (1 <= len(call_ids) <= 3)
                or any(not isinstance(cid, str) or not cid for cid in call_ids)
                or len(set(call_ids)) != len(call_ids)
            ):
                raise EvidenceError(f"usage.call_ids không hợp lệ cho {row.task_id}")
            by_id[row.task_id] = row

        if set(by_id.keys()) != expected_ids:
            missing = sorted(expected_ids - set(by_id.keys()))
            raise EvidenceError(f"Thiếu task_id ở {expected_version}: {missing[:3]}")
        return by_id

    base_map = parse_branch(base, "v0", lock.get("base_hash", ""))
    cand_map = parse_branch(cand, "v1", lock.get("cand_hash", ""))

    all_rows = list(base_map.values()) + list(cand_map.values())
    ref = all_rows[0]
    ref_key = (ref.mode, ref.model, ref.seed, ref.run_id)
    for row in all_rows[1:]:
        if (row.mode, row.model, row.seed, row.run_id) != ref_key:
            raise EvidenceError("Hai nhánh không cùng bộ (mode, model, seed, run_id)")

    for i, tid in enumerate(sorted(expected_ids)):
        b_row = base_map[tid]
        c_row = cand_map[tid]
        expected_b_order = 2 * i if i % 2 == 0 else 2 * i + 1
        expected_c_order = 2 * i + 1 if i % 2 == 0 else 2 * i
        if b_row.pair_order != expected_b_order or c_row.pair_order != expected_c_order:
            raise EvidenceError(f"Sai pair_order cho {tid}")


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp."""
    base_map = {row["task_id"]: row for row in base}
    cand_map = {row["task_id"]: row for row in cand}

    n11 = b = c = n00 = c_protected = 0
    flips: list[dict] = []

    for tid in sorted(base_map.keys()):
        b_row = base_map[tid]
        c_row = cand_map[tid]
        b_pass = bool(b_row["passed"])
        c_pass = bool(c_row["passed"])
        is_prot = tid in protected

        if b_pass and c_pass:
            n11 += 1
        elif (not b_pass) and c_pass:
            b += 1
            flips.append(
                {
                    "task_id": tid,
                    "family": b_row.get("family", ""),
                    "direction": "b",
                    "protected": is_prot,
                }
            )
        elif b_pass and (not c_pass):
            c += 1
            if is_prot:
                c_protected += 1
            flips.append(
                {
                    "task_id": tid,
                    "family": b_row.get("family", ""),
                    "direction": "c",
                    "protected": is_prot,
                }
            )
        else:
            n00 += 1

    return {
        "n11": n11,
        "b": b,
        "c": c,
        "n00": n00,
        "c_protected": c_protected,
        "flips": flips,
    }


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía."""
    if isinstance(b, bool) or isinstance(c, bool) or not isinstance(b, int) or not isinstance(c, int):
        raise ValueError("b và c phải là số nguyên không âm")
    if b < 0 or c < 0:
        raise ValueError("b và c phải >= 0")
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1))
    return min(1.0, (2.0 * tail) / (2**n))


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do."""
    reasons: list[str] = []

    net_gain = stats["b"] - stats["c"]
    if net_gain < prereg["min_net_gain"]:
        reasons.append(f"Lợi ích ròng {net_gain} < ngưỡng tối thiểu {prereg['min_net_gain']}")

    if stats["c"] > prereg["max_broken"]:
        reasons.append(f"Số bài hồi quy c={stats['c']} > ngưỡng tối đa {prereg['max_broken']}")

    if stats["c_protected"] > prereg["max_protected_broken"]:
        reasons.append(
            f"Hồi quy trên nhóm protected c_protected={stats['c_protected']} > ngưỡng {prereg['max_protected_broken']}"
        )

    if prereg.get("require_significance") and stats["p_value"] > prereg["alpha"]:
        reasons.append(f"p_value={stats['p_value']:.4f} > alpha={prereg['alpha']}")

    if stats["token_increase_pct"] > prereg["max_token_increase_pct"]:
        reasons.append(
            f"Tăng token {stats['token_increase_pct']:.2f}% > ngưỡng {prereg['max_token_increase_pct']}%"
        )

    if stats["critical"] > prereg["max_critical"]:
        reasons.append(f"Lỗi nghiêm trọng critical={stats['critical']} > ngưỡng {prereg['max_critical']}")

    if reasons:
        return ("REJECT", reasons)
    return ("ACCEPT", [])
