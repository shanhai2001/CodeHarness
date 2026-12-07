"""Budget-aware context compaction with durable, commit-before-use snapshots."""
from dataclasses import dataclass

from langchain_core.messages import BaseMessage

from codeharness.context.compaction import (
    CompactionResult,
    ContextCompactor,
    serialize_messages,
)
from codeharness.context.token_counter import (
    BudgetPlan,
    BudgetPlanner,
    ContextBudgetExceeded,
    TokenCounter,
)
from codeharness.infrastructure.models import ContextSnapshot
from codeharness.infrastructure.repositories.memory import ContextSnapshotRepository
from codeharness.observability import annotate, traced_span
from codeharness.workspace.tools import ToolDefinition


@dataclass(frozen=True)
class PreparedContext:
    """The exact context view and persisted snapshot metadata."""

    messages: list[BaseMessage]
    plan_before: BudgetPlan
    plan_after: BudgetPlan
    compaction: CompactionResult | None
    snapshot: ContextSnapshot | None


class ContextManager:
    """Compact only when necessary and persist the replacement view first."""

    def __init__(
        self,
        *,
        snapshot_repo: ContextSnapshotRepository | None,
        token_counter: TokenCounter,
        budget_planner: BudgetPlanner,
        compactor: ContextCompactor,
        model_id: str | None,
    ) -> None:
        self.snapshot_repo = snapshot_repo
        self.token_counter = token_counter
        self.budget_planner = budget_planner
        self.compactor = compactor
        self.model_id = model_id

    async def prepare(
        self,
        messages: list[BaseMessage],
        tools: list[ToolDefinition],
        *,
        session_id: str,
        run_id: str,
        force: bool = False,
    ) -> PreparedContext:
        with traced_span(
            "context.build",
            "CHAIN",
            error_code="CONTEXT_BUILD_FAILED",
        ) as span:
            prepared = await self._prepare_impl(
                messages,
                tools,
                session_id=session_id,
                run_id=run_id,
                force=force,
            )
            annotate(
                span,
                **{
                    "codeharness.context.input_tokens": prepared.plan_before.total_input,
                    "codeharness.context.input_limit": prepared.plan_before.input_limit,
                    "codeharness.context.output_tokens": prepared.plan_after.total_input,
                    "codeharness.context.usage_source": "local_tokenizer",
                    "codeharness.context.compacted": bool(
                        prepared.compaction and prepared.compaction.compacted
                    ),
                },
            )
            return prepared

    async def _prepare_impl(
        self,
        messages: list[BaseMessage],
        tools: list[ToolDefinition],
        *,
        session_id: str,
        run_id: str,
        force: bool = False,
    ) -> PreparedContext:
        plan_before = self.budget_planner.plan(
            messages,
            tools,
            self.token_counter,
        )
        needs_compaction = force or self.compactor.should_compact(
            plan_before.total_input,
            plan_before.input_limit,
        )
        compaction: CompactionResult | None = None
        selected = messages
        if needs_compaction:
            with traced_span(
                "context.compact",
                "CHAIN",
                error_code="CONTEXT_COMPACT_FAILED",
            ) as span:
                compaction = await self.compactor.compact(messages)
                annotate(
                    span,
                    **{
                        "codeharness.context.before_tokens": plan_before.total_input,
                        "codeharness.context.strategy": "rolling_summary",
                        "codeharness.context.compacted": compaction.compacted,
                    },
                )
            if not compaction.compacted:
                # A non-beneficial summary is not allowed to replace the verified
                # view. The hard budget check below yields a typed failure.
                selected = messages
            else:
                selected = compaction.messages

        plan_after = self.budget_planner.plan(
            selected,
            tools,
            self.token_counter,
        )
        if plan_after.total_input > plan_after.input_limit:
            raise ContextBudgetExceeded(
                "Estimated context exceeds the token budget after compaction; "
                f"messages={plan_after.messages}, tools={plan_after.tools}, "
                f"input_limit={plan_after.input_limit}"
            )

        snapshot = None
        if (
            self.snapshot_repo is not None
            and compaction is not None
            and compaction.compacted
        ):
            snapshot = await self.snapshot_repo.save(
                session_id=session_id,
                run_id=run_id,
                summary=compaction.summary,
                snapshot_data=serialize_messages(selected),
                source_message_count=compaction.source_message_count,
                first_kept_message_index=compaction.first_kept_message_index,
                tokens_before=plan_before.total_input,
                tokens_after=plan_after.total_input,
                model_id=self.model_id,
            )
            # The replacement view becomes usable only after its snapshot is
            # durably committed. A failed commit keeps the previous view intact.
            await self.snapshot_repo.commit()

        return PreparedContext(
            messages=selected,
            plan_before=plan_before,
            plan_after=plan_after,
            compaction=compaction,
            snapshot=snapshot,
        )

    async def save_view(
        self,
        messages: list[BaseMessage],
        tools: list[ToolDefinition],
        *,
        session_id: str,
        run_id: str,
    ) -> ContextSnapshot | None:
        """Persist a hard-checked context view after a completed run."""
        if self.snapshot_repo is None:
            return None
        plan = self.budget_planner.require_fit(
            messages,
            tools,
            self.token_counter,
        )
        return await self.snapshot_repo.save(
            session_id=session_id,
            run_id=run_id,
            summary=None,
            snapshot_data=serialize_messages(messages),
            source_message_count=len(messages),
            tokens_before=plan.total_input,
            tokens_after=plan.total_input,
            model_id=self.model_id,
        )
