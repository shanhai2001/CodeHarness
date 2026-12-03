"""Tests for multi-agent collaboration."""
import pytest

from codeharness.collaboration import (
    AgentRole,
    CollaborationOrchestrator,
    CollaborationStrategy,
    ResultAggregator,
    SubTask,
    TaskPlanner,
    collaborate,
)


@pytest.mark.asyncio
async def test_task_planner_create_plan():
    """Test creating collaboration plan."""
    planner = TaskPlanner()

    plan = await planner.create_plan(
        task="Build a web app",
        available_roles=[AgentRole.PLANNER, AgentRole.CODER, AgentRole.TESTER],
        strategy=CollaborationStrategy.SEQUENTIAL,
    )

    assert plan.task == "Build a web app"
    assert plan.strategy == CollaborationStrategy.SEQUENTIAL
    assert len(plan.subtasks) == 3
    assert len(plan.agents) == 3


@pytest.mark.asyncio
async def test_orchestrator_sequential():
    """Test sequential execution."""
    orchestrator = CollaborationOrchestrator()

    # Create simple plan
    plan = await TaskPlanner().create_plan(
        task="Test task",
        available_roles=[AgentRole.CODER, AgentRole.TESTER],
        strategy=CollaborationStrategy.SEQUENTIAL,
    )

    # Mock executor
    call_count = []

    async def mock_executor(role: AgentRole, task: str):
        call_count.append(role)
        return f"Result from {role.value}"

    results = await orchestrator.execute_plan(plan, mock_executor)

    assert len(call_count) == 2
    assert len(results) == 2
    assert all(task.status == "completed" for task in plan.subtasks)


@pytest.mark.asyncio
async def test_orchestrator_parallel():
    """Test parallel execution."""
    orchestrator = CollaborationOrchestrator()

    # Create plan with independent tasks
    from codeharness.collaboration import CollaborationPlan, AgentConfig

    plan = CollaborationPlan(
        task="Test",
        strategy=CollaborationStrategy.PARALLEL,
        subtasks=[
            SubTask(id="1", description="Task 1", assigned_to=AgentRole.CODER, dependencies=[]),
            SubTask(id="2", description="Task 2", assigned_to=AgentRole.TESTER, dependencies=[]),
        ],
        agents={
            AgentRole.CODER: AgentConfig(role=AgentRole.CODER),
            AgentRole.TESTER: AgentConfig(role=AgentRole.TESTER),
        },
    )

    executed = []

    async def mock_executor(role: AgentRole, task: str):
        executed.append(role)
        return f"Result from {role.value}"

    results = await orchestrator.execute_plan(plan, mock_executor)

    assert len(results) == 2
    assert len(executed) == 2


@pytest.mark.asyncio
async def test_orchestrator_pipeline():
    """Test pipeline execution."""
    orchestrator = CollaborationOrchestrator()

    plan = await TaskPlanner().create_plan(
        task="Test",
        available_roles=[AgentRole.CODER, AgentRole.REVIEWER],
        strategy=CollaborationStrategy.PIPELINE,
    )

    results_received = []

    async def mock_executor(role: AgentRole, task: str):
        # Check if previous output is included
        if "Previous output:" in task:
            results_received.append("has_previous")
        return f"Output from {role.value}"

    results = await orchestrator.execute_plan(plan, mock_executor)

    # Second task should receive first task's output
    assert len(results_received) > 0


@pytest.mark.asyncio
async def test_orchestrator_with_failure():
    """Test handling task failure."""
    orchestrator = CollaborationOrchestrator()

    plan = await TaskPlanner().create_plan(
        task="Test",
        available_roles=[AgentRole.CODER],
        strategy=CollaborationStrategy.SEQUENTIAL,
    )

    async def failing_executor(role: AgentRole, task: str):
        raise RuntimeError("Task failed")

    results = await orchestrator.execute_plan(plan, failing_executor)

    assert plan.subtasks[0].status == "failed"
    assert plan.subtasks[0].error is not None


def test_result_aggregator_concatenate():
    """Test concatenate aggregation."""
    results = {
        "task1": "Result 1",
        "task2": "Result 2",
        "task3": "Result 3",
    }

    aggregated = ResultAggregator.aggregate(results, strategy="concatenate")

    assert "Result 1" in aggregated
    assert "Result 2" in aggregated
    assert "Result 3" in aggregated


def test_result_aggregator_latest():
    """Test latest result aggregation."""
    results = {
        "task1": "Result 1",
        "task2": "Result 2",
        "task3": None,
    }

    aggregated = ResultAggregator.aggregate(results, strategy="latest")

    assert aggregated == "Result 2"


def test_result_aggregator_with_none_values():
    """Test aggregation with None values."""
    results = {
        "task1": "Result 1",
        "task2": None,
        "task3": "Result 3",
    }

    aggregated = ResultAggregator.aggregate(results, strategy="concatenate")

    assert "Result 1" in aggregated
    assert "Result 3" in aggregated
    assert "None" not in aggregated


@pytest.mark.asyncio
async def test_collaborate_high_level_api():
    """Test high-level collaborate function."""
    executed_roles = []

    async def mock_executor(role: AgentRole, task: str):
        executed_roles.append(role)
        return f"Result from {role.value}"

    result = await collaborate(
        task="Build feature",
        roles=[AgentRole.CODER, AgentRole.TESTER],
        agent_executor=mock_executor,
        strategy=CollaborationStrategy.SEQUENTIAL,
    )

    assert len(executed_roles) == 2
    assert isinstance(result, str)
    assert len(result) > 0


def test_subtask_creation():
    """Test creating subtask."""
    task = SubTask(
        id="test-1",
        description="Test task",
        assigned_to=AgentRole.CODER,
        dependencies=["task-0"],
    )

    assert task.id == "test-1"
    assert task.status == "pending"
    assert task.result is None


def test_agent_config_defaults():
    """Test agent config defaults."""
    from codeharness.collaboration import AgentConfig

    config = AgentConfig(role=AgentRole.CODER)

    assert config.model == "gpt-4o-mini"
    assert config.temperature == 0.7
    assert config.max_tokens == 4000
