"""Learning-first ahead-preparation identities and candidate-local caches."""
from collections import OrderedDict
from copy import deepcopy
from dataclasses import dataclass, field, replace
from bilqis_mlx.data_plane import SHA256_HEX_LENGTH
from bilqis_mlx.factory.teaching import content_digest
from bilqis_mlx.runtime.bamf_bundle import is_authenticated_generation_feature_context
from bilqis_mlx.runtime.source_execution import SourceExecutionContext
from bilqis_mlx.semantics.cognitive_operators import OperatorRegistry
from bilqis_mlx.semantics.domains import contract_digest
from .atlas_training_contracts import _invalid
from .factory_training_source import _learning_eligibility_digest, _prepare_learning_first_model_sources
from .learning_first_source import prepare_learning_first_source_rows

_MAX_PREPARED_SOURCE_ROWS = 1024


@dataclass(frozen=True)
class LearningFirstPreparedSourceInputs:
    """Generation-independent row/model inputs prepared ahead of neural execution."""

    identity: str
    binding: tuple
    rows_sha256: str
    source_seed: int
    source_each: int
    source_rows: tuple
    model_sources: tuple
    source_identity: str | None = None


def _learning_first_preparation_binding(source_context, authenticated) -> tuple:
    return (
        source_context.release.release_sha256,
        authenticated.snapshot.release_sha256,
        authenticated.snapshot.bundle_id,
        authenticated.snapshot.source_bundle_id,
        authenticated.features.semantic_release,
        authenticated.features.digest,
    )


@dataclass
class LearningFirstSourceRowCache:
    """Single-writer, visit-local cache of complete invariant row preparation."""

    _binding: tuple | None = None
    _rows: OrderedDict = field(default_factory=OrderedDict)
    hits: int = 0
    misses: int = 0

    def prepare(self, context, authenticated, rows, *, source_seed, source_each,
                prepare_rows=prepare_learning_first_source_rows,
                prepare_models=_prepare_learning_first_model_sources):
        binding = (str(context.run_dir),
                   *_learning_first_preparation_binding(context, authenticated))
        if self._binding != binding:
            self._binding = binding
            self._rows.clear()
        keyed = tuple(((source_seed, source_each, content_digest(row)), row) for row in rows)
        missing = {}
        for key, row in keyed:
            cached = self._rows.get(key)
            if cached is None or cached[0].row != row:
                missing[key] = row
        prepared = {}
        if missing:
            batch = prepare_rows(
                context, authenticated, tuple(deepcopy(row) for row in missing.values()),
                source_seed=source_seed, source_each=source_each)
            for key, source, model in zip(
                    missing, batch, prepare_models(authenticated, batch), strict=True):
                if (source.row != missing[key]
                        or model.eligibility_digest != _learning_eligibility_digest(source)):
                    _invalid("LEARNING_FIRST_PREPARATION_ELIGIBILITY_DRIFT")
                prepared[key] = (source, model)
        sources, models = [], []
        for key, row in keyed:
            if key in prepared:
                self._rows[key] = prepared.pop(key)
                self.misses += 1
            else:
                self.hits += 1
            source, model = self._rows[key]
            if source.row != row:
                _invalid("LEARNING_FIRST_PREPARATION_ELIGIBILITY_DRIFT")
            self._rows.move_to_end(key)
            sources.append(replace(source, row=row))
            models.append(model)
        while len(self._rows) > _MAX_PREPARED_SOURCE_ROWS:
            self._rows.popitem(last=False)
        return tuple(sources), tuple(models)


def _learning_first_preparation_identity(
        binding, rows_sha256: str, source_seed: int, source_each: int) -> str:
    return contract_digest({
        "schema": "bilqis.mlx.learning-first-ahead-preparation/v1",
        "binding": binding, "rows_sha256": rows_sha256,
        "source_seed": source_seed, "source_each": source_each,
    })


def prepare_learning_first_source_inputs_ahead(
        source_context, authenticated, rows, *, source_seed: int, source_each: int,
        source_identity: str | None = None, content_digest_fn=content_digest,
        row_cache=None):
    """Prepare only source/model inputs that do not depend on optimizer state."""
    rows = tuple(rows)
    if (type(source_context) is not SourceExecutionContext
            or not is_authenticated_generation_feature_context(authenticated)
            or not rows or any(type(row) is not dict for row in rows)
            or type(source_seed) is not int or source_seed < 0
            or type(source_each) is not int or source_each < 1
            or (source_identity is not None and (
                not isinstance(source_identity, str)
                or len(source_identity) != SHA256_HEX_LENGTH
                or any(char not in "0123456789abcdef" for char in source_identity)))):
        _invalid("LEARNING_FIRST_AHEAD_PREPARATION_INVALID")
    binding = _learning_first_preparation_binding(source_context, authenticated)
    # CandidateSourceLane has already authenticated the exact packet. Reuse that
    # identity instead of re-hashing the complete row payload on the overlapped
    # ordinary host-preparation path. Direct callers without a packet identity
    # retain the content digest as the conservative fallback.
    rows_sha256 = (
        source_identity if source_identity is not None else content_digest_fn(rows))
    if row_cache is None:
        source_rows = prepare_learning_first_source_rows(
            source_context, authenticated, rows,
            source_seed=source_seed, source_each=source_each)
        model_sources = _prepare_learning_first_model_sources(authenticated, source_rows)
    else:
        source_rows, model_sources = row_cache.prepare(
            source_context, authenticated, rows,
            source_seed=source_seed, source_each=source_each)
    identity = _learning_first_preparation_identity(
        binding, rows_sha256, source_seed, source_each)
    return LearningFirstPreparedSourceInputs(
        identity, binding, rows_sha256, source_seed, source_each,
        source_rows, model_sources, source_identity)


def _prepared_ahead_matches(
        prepared, source_context, authenticated, rows, *, source_seed, source_each,
        source_identity=None, content_digest_fn=content_digest):
    if type(prepared) is not LearningFirstPreparedSourceInputs:
        return False
    rows = tuple(rows)
    binding = _learning_first_preparation_binding(source_context, authenticated)
    packet_bound = source_identity is not None
    if packet_bound:
        if (not isinstance(source_identity, str)
                or len(source_identity) != SHA256_HEX_LENGTH
                or any(char not in "0123456789abcdef" for char in source_identity)
                or prepared.source_identity != source_identity):
            return False
        rows_sha256 = prepared.rows_sha256
    else:
        rows_sha256 = content_digest_fn(rows)
    expected_identity = _learning_first_preparation_identity(
        binding, rows_sha256, source_seed, source_each)
    if (prepared.identity != expected_identity
            or prepared.binding != binding
            or prepared.rows_sha256 != rows_sha256
            or prepared.source_seed != source_seed
            or prepared.source_each != source_each
            or len(prepared.source_rows) != len(rows)
            or len(prepared.model_sources) != len(rows)):
        return False
    for row, source_row, model_source in zip(
            rows, prepared.source_rows, prepared.model_sources, strict=True):
        if (getattr(source_row, "row", None) != row
                or getattr(model_source, "row_id", None) != row.get("id")
                or getattr(model_source, "visible", None) != tuple(row.get("tokens", ()))
                or getattr(model_source, "eligibility_digest", None)
                   != getattr(getattr(source_row, "projection", None), "digest", None)):
            return False
    return True


# Bounded even when a later grade has effectively unlimited distinct problems.
_MAX_PREPARED_TASK_ROUTES = 4096


def task_source_row(row: dict) -> dict:
    """Separate specimen semantics from delivery-family identity.

    Lowerers and resolvers consume this same projection. Semantic seed values
    (for example C13 episode seeds) remain in the specimen record.
    """
    return {key: value for key, value in row.items()
            if key not in ("source_family_id", "source_family_seed")}


class _VisitOperatorRegistry(OperatorRegistry):
    """Reuse successful live operator checks only within one learning visit."""

    def __init__(self, registry: OperatorRegistry):
        super().__init__(registry.semantic_release, registry.specs, registry.schema_version)
        object.__setattr__(self, "_resolved", {})

    def resolve(self, operator_id: str):
        from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import strict_evidence_enabled
        if strict_evidence_enabled():
            return super().resolve(operator_id)
        spec = self._resolved.get(operator_id)
        if spec is None:
            spec = super().resolve(operator_id)
            self._resolved[operator_id] = spec
        return spec


@dataclass
class LearningFirstPreparationCache:
    """Candidate-local source inputs and release-bound reusable task routes."""

    _binding: tuple | None = None
    source_rows: LearningFirstSourceRowCache = field(default_factory=LearningFirstSourceRowCache)
    _task_inputs: OrderedDict = field(default_factory=OrderedDict)
    task_hits: int = 0
    task_misses: int = 0
    _operator_registry: tuple | None = field(default=None, init=False, repr=False)

    def visit_operator_registry(self, registry: OperatorRegistry) -> OperatorRegistry:
        from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import strict_evidence_enabled
        if strict_evidence_enabled() or type(registry) is not OperatorRegistry:
            return registry
        cached = self._operator_registry
        if cached is None or cached[0] is not registry:
            cached = (registry, _VisitOperatorRegistry(registry))
            self._operator_registry = cached
        return cached[1]

    def bind(self, source_context, authenticated) -> None:
        binding = (str(source_context.run_dir),
                   *_learning_first_preparation_binding(source_context, authenticated))
        if self._binding == binding:
            return
        self._binding = binding
        self._operator_registry = None
        self._task_inputs = OrderedDict()
        if (type(source_context) is SourceExecutionContext
                and is_authenticated_generation_feature_context(authenticated)):
            shared = source_context._prepared_task_binding
            if shared is None or shared[0] != binding:
                shared = (binding, self._task_inputs)
                object.__setattr__(source_context, "_prepared_task_binding", shared)
            self._task_inputs = shared[1]

    @property
    def hits(self):
        return self.source_rows.hits

    @property
    def misses(self):
        return self.source_rows.misses

    @staticmethod
    def task_key(row, semantic_release, release_sha256):
        return release_sha256, semantic_release, content_digest(task_source_row(row))

    def get_task_inputs(self, key):
        value = self._task_inputs.get(key)
        if value is None:
            self.task_misses += 1
        else:
            self.task_hits += 1
            self._task_inputs.move_to_end(key)
        return value

    def put_task_inputs(self, key, value) -> None:
        self._task_inputs[key] = value
        self._task_inputs.move_to_end(key)
        if len(self._task_inputs) > _MAX_PREPARED_TASK_ROUTES:
            self._task_inputs.popitem(last=False)
