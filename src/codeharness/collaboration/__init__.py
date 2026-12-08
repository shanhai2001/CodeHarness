"""Multi-agent collaboration system."""
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from enum import Enum
from typing import Any

from codeharness.collaboration.manager import (
    AgentPolicy,
    IsolationMode,
    ParentRunContext,
    SubagentClosedError,
    SubagentError,
    SubagentLimitError,
    SubagentManager,
    SubagentRecord,
    SubagentResult,
    SubagentRunner,
    SubagentSpec,
    SubagentType,
    UnknownSubagentError,
    agent_policy,
)
from codeharness.collaboration.runner import (
    PersistedSubagentRunner,
    SubagentServiceFactory,
    child_task_prompt,
    create_child_tool_registry,
)
from codeharness.collaboration.runtime import build_subagent_manager
from codeharness.collaboration.tools import (
    CancelAgentTool,
    SpawnAgentTool,
    WaitAgentTool,
    register_subagent_tools,
)

__all__ = [
    "AgentConfig",
    "AgentPolicy",
    "AgentRole",
    "CollaborationOrchestrator",
    "CollaborationPlan",
    "CollaborationStrategy",
    "CancelAgentTool",
    "IsolationMode",
    "ParentRunContext",
    "PersistedSubagentRunner",
    "ResultAggregator",
    "SubTask",
    "SubagentClosedError",
    "SubagentError",
    "SubagentLimitError",
    "SubagentManager",
    "SubagentRecord",
    "SubagentResult",
    "SubagentRunner",
    "SubagentServiceFactory",
    "SubagentSpec",
    "SubagentType",
    "SpawnAgentTool",
    "TaskPlanner",
    "UnknownSubagentError",
    "WaitAgentTool",
    "agent_policy",
    "build_subagent_manager",
    "child_task_prompt",
    "collaborate",
    "create_child_tool_registry",
    "register_subagent_tools",
]


class AgentRole(Enum):
    """Agent roles for collaboration."""

    PLANNER = "planner"  # Breaks down tasks
    CODER = "coder"  # Writes code
    REVIEWER = "reviewer"  # Reviews code
    TESTER = "tester"  # Writes and runs tests
    DOCUMENTER = "documenter"  # Writes documentation


@dataclass
class SubTask:
    """A subtask for an agent."""

    id: str
    description: str
    assigned_to: AgentRole
    dependencies: list[str]  # IDs of tasks that must complete first
    status: str = "pending"  # pending, in_progress, completed, failed
    result: Any = None
    error: str | None = None


@dataclass
class AgentConfig:
    """Configuration for an agent."""

    role: AgentRole
    model: str = "gpt-4o-mini"
    temperature: float = 0.7
    max_tokens: int = 4000
    system_prompt: str | None = None


class CollaborationStrategy(Enum):
    """Collaboration strategies."""

    SEQUENTIAL = "sequential"  # Tasks run one after another
    PARALLEL = "parallel"  # Tasks run in parallel where possible
    PIPELINE = "pipeline"  # Output of one feeds into next


@dataclass
class CollaborationPlan:
    """Plan for multi-agent collaboration."""

    task: str
    strategy: CollaborationStrategy
    subtasks: list[SubTask]
    agents: dict[AgentRole, AgentConfig]


class TaskPlanner:
    """
    Plans how to break down complex tasks into subtasks.

    Uses LLM to analyze task and create execution plan.
    """

    def __init__(self, model: str = "gpt-4o-mini"):
        """
        Initialize planner.

        Args:
            model: Model to use for planning
        """
        self.model = model

    async def create_plan(
        self,
        task: str,
        available_roles: list[AgentRole],
        strategy: CollaborationStrategy = CollaborationStrategy.SEQUENTIAL,
    ) -> CollaborationPlan:
        """
        Create collaboration plan for task.

        Args:
            task: Task description
            available_roles: Available agent roles
            strategy: Collaboration strategy

        Returns:
            Collaboration plan
        """
        # In a real implementation, this would use LLM to analyze task
        # For now, return a simple plan

        subtasks = self._simple_breakdown(task, available_roles)

        agents = {
            role: AgentConfig(role=role)
            for role in available_roles
        }

        return CollaborationPlan(
            task=task,
            strategy=strategy,
            subtasks=subtasks,
            agents=agents,
        )

    def _simple_breakdown(self, task: str, roles: list[AgentRole]) -> list[SubTask]:
        """Simple task breakdown (placeholder)."""
        subtasks = []

        # Create one subtask per available role
        for i, role in enumerate(roles):
            subtasks.append(SubTask(
                id=f"task_{i}",
                description=f"{role.value} work for: {task}",
                assigned_to=role,
                dependencies=[] if i == 0 else [f"task_{i-1}"],
            ))

        return subtasks


class CollaborationOrchestrator:
    """
    Orchestrates multi-agent collaboration.

    Manages task execution, dependencies, and result aggregation.
    """

    def __init__(self):
        """Initialize orchestrator."""
        self.active_plans: dict[str, CollaborationPlan] = {}

    async def execute_plan(
        self,
        plan: CollaborationPlan,
        agent_executor: Callable[[AgentRole, str], Coroutine[Any, Any, str]],
    ) -> dict[str, Any]:
        """
        Execute collaboration plan.

        Args:
            plan: Collaboration plan
            agent_executor: Function to execute agent tasks

        Returns:
            Aggregated results
        """
        if plan.strategy == CollaborationStrategy.SEQUENTIAL:
            return await self._execute_sequential(plan, agent_executor)
        elif plan.strategy == CollaborationStrategy.PARALLEL:
            return await self._execute_parallel(plan, agent_executor)
        else:
            return await self._execute_pipeline(plan, agent_executor)

    async def _execute_sequential(
        self,
        plan: CollaborationPlan,
        agent_executor: Callable,
    ) -> dict[str, Any]:
        """Execute tasks sequentially."""
        results = {}

        for subtask in plan.subtasks:
            try:
                subtask.status = "in_progress"
                result = await agent_executor(subtask.assigned_to, subtask.description)
                subtask.status = "completed"
                subtask.result = result
                results[subtask.id] = result
            except Exception as e:
                subtask.status = "failed"
                subtask.error = str(e)
                results[subtask.id] = None

        return results

    async def _execute_parallel(
        self,
        plan: CollaborationPlan,
        agent_executor: Callable,
    ) -> dict[str, Any]:
        """Execute tasks in parallel where possible."""
        import asyncio

        results = {}
        completed_tasks = set()

        while len(completed_tasks) < len(plan.subtasks):
            # Find tasks ready to execute
            ready_tasks = [
                task for task in plan.subtasks
                if task.status == "pending"
                and all(dep in completed_tasks for dep in task.dependencies)
            ]

            if not ready_tasks:
                break

            # Execute ready tasks in parallel
            async def execute_task(task: SubTask):
                try:
                    task.status = "in_progress"
                    result = await agent_executor(task.assigned_to, task.description)
                    task.status = "completed"
                    task.result = result
                    return task.id, result
                except Exception as e:
                    task.status = "failed"
                    task.error = str(e)
                    return task.id, None

            task_results = await asyncio.gather(*[execute_task(t) for t in ready_tasks])

            for task_id, result in task_results:
                results[task_id] = result
                completed_tasks.add(task_id)

        return results

    async def _execute_pipeline(
        self,
        plan: CollaborationPlan,
        agent_executor: Callable,
    ) -> dict[str, Any]:
        """Execute tasks in pipeline (output flows to next)."""
        results = {}
        previous_result = None

        for subtask in plan.subtasks:
            try:
                subtask.status = "in_progress"

                # Include previous result in task description
                task_input = subtask.description
                if previous_result:
                    task_input += f"\n\nPrevious output:\n{previous_result}"

                result = await agent_executor(subtask.assigned_to, task_input)
                subtask.status = "completed"
                subtask.result = result
                results[subtask.id] = result
                previous_result = result
            except Exception as e:
                subtask.status = "failed"
                subtask.error = str(e)
                results[subtask.id] = None
                break

        return results


class ResultAggregator:
    """Aggregates results from multiple agents."""

    @staticmethod
    def aggregate(results: dict[str, Any], strategy: str = "concatenate") -> str:
        """
        Aggregate results.

        Args:
            results: Results from subtasks
            strategy: Aggregation strategy

        Returns:
            Aggregated result
        """
        if strategy == "concatenate":
            return "\n\n".join(str(r) for r in results.values() if r)
        elif strategy == "latest":
            # Return last non-None result
            for result in reversed(list(results.values())):
                if result:
                    return str(result)
            return ""
        else:
            return str(results)


# High-level API

async def collaborate(
    task: str,
    roles: list[AgentRole],
    agent_executor: Callable[[AgentRole, str], Coroutine[Any, Any, str]],
    strategy: CollaborationStrategy = CollaborationStrategy.SEQUENTIAL,
) -> str:
    """
    High-level function for multi-agent collaboration.

    Args:
        task: Task description
        roles: Agent roles to use
        agent_executor: Function to execute agent tasks
        strategy: Collaboration strategy

    Returns:
        Aggregated result
    """
    planner = TaskPlanner()
    orchestrator = CollaborationOrchestrator()

    # Create plan
    plan = await planner.create_plan(task, roles, strategy)

    # Execute plan
    results = await orchestrator.execute_plan(plan, agent_executor)

    # Aggregate results
    aggregator = ResultAggregator()
    return aggregator.aggregate(results)
