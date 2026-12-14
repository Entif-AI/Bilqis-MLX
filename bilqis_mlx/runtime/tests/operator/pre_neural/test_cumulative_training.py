"""Cumulative classroom source routing and first-pass sequencing."""
from types import SimpleNamespace

from bilqis_mlx.semantics.frame_schema import FrameTree, SourceSpan, atomic_fallback


def test_only_whole_row_multi_atom_fallback_uses_raw_tokens():
    from bilqis_mlx.runtime.learning_first_source import _numerical_frames

    def tree(end):
        return FrameTree(atomic_fallback(
            {"task": "identify_boolean_operator"}, source_instance_id="source",
            structural_path=(), source_span=SourceSpan(0, end),
            parent_occurrence_id=None, causal_prefix_end=end))

    single = tree(1)
    assert _numerical_frames(single, 1) == (single,)
    assert _numerical_frames(tree(6), 6) == ()
    partial = tree(3)
    assert _numerical_frames(partial, 6) == (partial,)


def test_first_pass_advances_only_after_earlier_ready_group_is_attempted():
    from bilqis_mlx.runtime.active_grade_cadence import _first_pass_group

    grades = (
        SimpleNamespace(capabilities=("x", "y"), cumulative_scope=("x", "y")),
        SimpleNamespace(capabilities=("z",), cumulative_scope=("x", "y", "z")),
    )
    epoch = SimpleNamespace(current_release=SimpleNamespace(
        execution_plan=SimpleNamespace(grades=grades)))
    assert _first_pass_group(epoch, ("x", "y", "z"), ("y", "z")) == ("y",)
    assert _first_pass_group(epoch, ("x", "y", "z"), ("z",)) == ("z",)
    assert _first_pass_group(epoch, ("x", "z"), ("x", "z")) == ("x", "z")


def test_release_reuse_requires_exact_tip_and_current_pointer(tmp_path, monkeypatch):
    from bilqis_mlx.runtime import active_generated_grade_acceptance as acceptance
    from bilqis_mlx.runtime.bamf_bundle import publication
    from bilqis_mlx.runtime.bamf_bundle.publication import accepted_authority_checkpoint as checkpoints
    from bilqis_mlx.runtime import admission

    tip = SimpleNamespace(run_id="run", generation=4, manifest_sha256="m",
                          acceptance_sha256="a", factory_release_sha256="r")
    pointer = dict(run_id="run", generation=4, manifest_sha256="m", acceptance_sha256="a")
    proposal = SimpleNamespace(current_release_sha256="r")
    monkeypatch.setattr(publication, "_read_pointer", lambda path: pointer)
    monkeypatch.setattr(checkpoints, "read_protected_accepted_authority_tip", lambda run: tip)
    monkeypatch.setattr(admission, "_read_executable_factory_release_artifact",
                        lambda root, spec: spec["factory_release_sha256"])
    monkeypatch.setattr(acceptance, "_accepted_release_lineage", lambda *args: ("cold",))
    resolve = acceptance._assessment_release
    assert resolve(tmp_path, "run", proposal) == "r"
    for key in pointer:
        previous = pointer[key]
        pointer[key] = "drift"
        assert resolve(tmp_path, "run", proposal) == "cold"
        pointer[key] = previous
    tip.factory_release_sha256 = "another"
    assert resolve(tmp_path, "run", proposal) == "cold"
