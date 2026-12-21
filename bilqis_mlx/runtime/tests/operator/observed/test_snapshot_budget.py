"""CPU-only dashboard serialization budget."""
import json


def test_snapshot_exact_byte_budget_preserves_eviction_order(monkeypatch):
    from bilqis_mlx.runtime.bamf_operator import telemetry

    health = {"α": "one", "b": "two"}
    history = [{"note": "past"}]
    steps = [{"n": i, "text": "Δ"} for i in range(3)]
    for drop in range(6):
        expected = json.dumps({
            "schema": telemetry.SCHEMA,
            "learning_health_run_id": "run",
            "visits": history[int(drop >= 3):] + [
                {"run_id": "run", "candidate_steps": steps[max(0, drop - 3):]}],
            "learning_health_by_capability": dict(list(health.items())[drop:]),
        }).encode()
        monkeypatch.setattr(telemetry, "MAX_SNAPSHOT_BYTES", len(expected))
        assert telemetry._bounded_snapshot(
            {"run_id": "run", "candidate_steps": steps.copy()},
            history.copy(), health.copy()) == expected
    monkeypatch.setattr(telemetry, "MAX_SNAPSHOT_BYTES", len(expected) - 1)
    assert telemetry._bounded_snapshot(
        {"run_id": "run", "candidate_steps": steps.copy()},
        history.copy(), health.copy()) is None
