"""Native fixed reference census shared by readonly source and cold study owner."""
from bilqis_mlx.runtime._factory_retention_support import C05_PROBE_EACH
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import strict_evidence_enabled

from ....records import invalid
from ..contracts import StudyFixedPolicyPanel, STUDY_TARGET_CAPABILITY_ID
from ..panel.fixed_panel import _cohort_with_rows


def fixed_policy_panel(context,release,source,plan,target,*,max_rows):
    capabilities=target.evaluated_capability_ids
    if (not strict_evidence_enabled() or context.run_dir is not None
            or target != plan.for_target(STUDY_TARGET_CAPABILITY_ID)
            or not capabilities or capabilities[0] != target.target_capability_id
            or type(max_rows) is not int
            or max_rows<=0 or len(capabilities)*C05_PROBE_EACH>max_rows):
        invalid("BAMF_STUDY_FIXED_PANEL_ROW_BUDGET_EXCEEDED")
    draws=tuple(_cohort_with_rows(context, release, source, capability, target.target_capability_id)
                for capability in capabilities)
    cohorts=tuple(cohort for cohort,_ in draws)
    all_rows=tuple(row for cohort in cohorts for row in cohort.ordered_rows)
    if (len(all_rows)!=len(capabilities)*C05_PROBE_EACH
            or len({row.row_id for row in all_rows})!=len(all_rows)
            or len({row.episode_id for row in all_rows})!=len(all_rows)):
        invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
    witness=StudyFixedPolicyPanel(source.checkpoint_sha256,plan.digest,plan.rubric_sha256,
                                 plan.policy_epoch_sha256,plan.source_sha256,cohorts)
    return witness,draws
