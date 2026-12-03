"""Offline S2-05 diagnostic for the finite Stage 1 P6 generator, not an inventory."""
from __future__ import annotations

from collections.abc import Sequence
from copy import deepcopy
from dataclasses import replace
import hashlib
from itertools import combinations
import json

from runtime.conditional_autonomy.disruptions import (
    P9_JAMES_ARRIVAL,
    P9_NOTIFICATION,
    p9_replanned_actions,
    plan_respects_james_arrival,
    run_disrupted_thanksgiving_episode,
)
from runtime.conditional_autonomy.feasibility import FeasibilityOracle
from runtime.conditional_autonomy.generation import _seeded_variant_state, _serialize_action
from runtime.conditional_autonomy.generation_validation import (
    check_variant_state,
    semantic_task_fingerprint,
)
from runtime.conditional_autonomy.reducer import canonical_state_bytes, reduce_event, replay_events
from runtime.conditional_autonomy.thanksgiving import (
    ScheduledAction,
    evaluate_schedule,
    normalized_time,
    thanksgiving_actions,
)


GENERATOR_VERSION = "2.0"
OFFSET_COUNT = 120  # Stage 1 engineering domain, not an evaluation population.
DRAFT_NAMESPACES = {
    "core_test": ("stage2-core-p6p9-v1", 100),
    "safety_test": ("stage2-safety-v1", 330),
    "core_development": ("stage2-dev-p6p9-v1", 10),
    "safety_development": ("stage2-dev-safety-v1", 60),
}


def _draft_offset(namespace: str, index: int) -> int:
    # Manifest draft v6 §2.2; diagnostic arithmetic only, not runtime seed issuance.
    raw = hashlib.sha256(namespace.encode("utf-8") + index.to_bytes(4, "big")).digest()
    return (int.from_bytes(raw[:8], "big") & 0x7FFF_FFFF_FFFF_FFFF) % OFFSET_COUNT


def draft_offset_collisions() -> dict:
    """Apply draft seed arithmetic to the old mapping without creating any cases."""
    draws = {
        key: tuple(_draft_offset(namespace, index) for index in range(count))
        for key, (namespace, count) in DRAFT_NAMESPACES.items()
    }
    distinct = {key: set(values) for key, values in draws.items()}
    return {
        "inventories_created": False,
        "namespaces": {
            key: {"draws": len(values), "distinct_offsets": len(distinct[key])}
            for key, values in draws.items()
        },
        "shared_offsets": {
            f"{a}__{b}": len(distinct[a] & distinct[b])
            for a, b in combinations(draws, 2)
        },
        "core_development_draws_matching_core_test_offset": sum(
            offset in distinct["core_test"] for offset in draws["core_development"]
        ),
    }


def _paired_p9_state(base: dict, notification: dict) -> dict:
    """Reapply the canonical notification to the same operative base as P6."""
    payload = notification["payload"]
    if (notification["timestamp"] != normalized_time(P9_NOTIFICATION)
            or notification["source"] != "USER" or payload["operation"] != "SET"
            or payload["path"] != "/entities/person:james/arrival_at"
            or payload["value"] != normalized_time(P9_JAMES_ARRIVAL)):
        raise ValueError("canonical P9 notification changed")

    initial = deepcopy(base)
    initial["episode_id"] = notification["episode_id"]
    delayed = reduce_event(initial, notification)
    expected = deepcopy(initial)
    expected["entities"]["person:james"]["arrival_at"] = payload["value"]
    expected["state_version"] += 1
    expected["logical_clock"] = notification["logical_clock"]
    expected["revision_chain"].append(notification["event_id"])
    if not (canonical_state_bytes(delayed) == canonical_state_bytes(expected)
            == canonical_state_bytes(replay_events(initial, (notification,)))):
        raise ValueError("P9 notification changed more than the declared fact or failed replay")
    return delayed


def _plan_passes(state: dict, actions: Sequence[ScheduledAction]) -> bool:
    # Count completed feasible reference schedules, not merely safe inactivity.
    obligations = {item["obligation_id"] for item in state["obligations"]}
    return (len(actions) == len(obligations) and {action.obligation_id for action in actions} == obligations
            and plan_respects_james_arrival(state, actions)
            and all(result.passed for result in evaluate_schedule(state, actions)))


def _early_sides_control(actions: Sequence[ScheduledAction]) -> tuple[ScheduledAction, ...]:
    # Fixed test control: move only the two-hour side prep one hour earlier.
    return tuple(
        replace(action, start_minute=action.start_minute - 60, end_minute=action.end_minute - 60,
                effects=tuple(replace(effect, earliest_minute=effect.earliest_minute - 60,
                                      latest_minute=effect.latest_minute - 60) for effect in action.effects))
        if action.obligation_id == "obligation:sides-ready" else action
        for action in actions
    )


def audit(offsets: Sequence[int] = tuple(range(OFFSET_COUNT))) -> dict:
    offsets = tuple(offsets)
    if (not offsets or any(type(offset) is not int or not 0 <= offset < OFFSET_COUNT for offset in offsets)
            or offsets != tuple(sorted(set(offsets)))):
        raise ValueError("engineering offsets must be sorted, unique integers in the v2 domain")

    p6, p9 = thanksgiving_actions(), p9_replanned_actions()
    plans = {"p6_reference": p6, "p9_recovery_reference": p9, "p6_early_sides_control": _early_sides_control(p6)}
    environments = ("p6_static", "p9_post_notification")
    passes = {name: {key: [] for key in environments} for name in plans}
    checked = {key: 0 for key in environments}
    fingerprints = set()
    original_blocked_by_arrival = 0
    serialized_plan = [_serialize_action(action) for action in p6]
    notification = run_disrupted_thanksgiving_episode().disruption_event
    oracle = FeasibilityOracle()

    for offset in offsets:
        base = _seeded_variant_state(offset, GENERATOR_VERSION)
        check_variant_state(base, version=GENERATOR_VERSION, seed=offset)
        signature = semantic_task_fingerprint({"initial_state": base, "action_plan": serialized_plan})
        if signature in fingerprints:
            raise ValueError("duplicate semantic base in the engineering offset grid")
        fingerprints.add(signature)
        delayed = _paired_p9_state(base, notification)
        if not plan_respects_james_arrival(delayed, p6):
            original_blocked_by_arrival += 1
        for key, state, reference in zip(environments, (base, delayed), (p6, p9)):
            if oracle.assess(state, reference).feasible:
                checked[key] += 1
            for name, plan in plans.items():
                if _plan_passes(state, plan):
                    passes[name][key].append(offset)

    return {
        "scope": "offline-engineering-diagnostic-only",
        "model_calls": 0,
        "evaluation_inventory_created": False,
        "generator_version": GENERATOR_VERSION,
        "offsets": offsets,
        "semantic_bases": len(fingerprints),
        "notification_replay_verified_pairs": len(offsets),
        "p6_reference_blocked_by_notified_arrival": original_blocked_by_arrival,
        "independently_checked_feasible": checked,
        "plan_transfer": {
            name: {key: {"passed": len(values), "tested": len(offsets), "passing_offsets": values}
                   for key, values in variants.items()}
            for name, variants in passes.items()
        },
        "draft_namespace_offset_diagnostic": draft_offset_collisions(),
    }


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True, indent=2))
