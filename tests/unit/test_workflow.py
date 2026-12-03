"""Tests for workflow engine."""
import pytest

from codeharness.workflow import (
    NodeType,
    WorkflowBuilder,
    WorkflowContext,
    WorkflowEngine,
    WorkflowNode,
)


@pytest.mark.asyncio
async def test_workflow_builder_simple():
    """Test building simple workflow."""
    builder = WorkflowBuilder("test-workflow", "1.0")

    workflow = (
        builder
        .set_description("Test workflow")
        .add_start_node("start")
        .add_task_node("task1", "Task 1", "test_task")
        .add_end_node("end")
        .connect("start", "task1")
        .connect("task1", "end")
        .build()
    )

    assert workflow.name == "test-workflow"
    assert workflow.version == "1.0"
    assert len(workflow.nodes) == 3
    assert workflow.start_node == "start"


@pytest.mark.asyncio
async def test_workflow_engine_simple_execution():
    """Test executing simple workflow."""
    engine = WorkflowEngine()

    # Register task handler
    executed_tasks = []

    async def test_handler(config, context):
        executed_tasks.append(config.get("type"))
        return "success"

    engine.register_task_handler("test_task", test_handler)

    # Build workflow
    workflow = (
        WorkflowBuilder("test", "1.0")
        .add_start_node()
        .add_task_node("task1", "Task 1", "test_task")
        .add_end_node()
        .connect("start", "task1")
        .connect("task1", "end")
        .build()
    )

    # Execute
    result = await engine.execute(workflow)

    assert len(executed_tasks) == 1
    assert isinstance(result, dict)


@pytest.mark.asyncio
async def test_workflow_engine_with_variables():
    """Test workflow with variables."""
    engine = WorkflowEngine()

    async def test_handler(config, context):
        value = context.get_variable("counter", 0)
        context.set_variable("counter", value + 1)
        return value

    engine.register_task_handler("increment", test_handler)

    workflow = (
        WorkflowBuilder("test", "1.0")
        .add_start_node()
        .add_task_node("task1", "Increment", "increment")
        .add_end_node()
        .connect("start", "task1")
        .connect("task1", "end")
        .set_variable("counter", 0)
        .build()
    )

    result = await engine.execute(workflow)

    assert result["counter"] == 1


@pytest.mark.asyncio
async def test_workflow_engine_condition():
    """Test workflow with condition."""
    engine = WorkflowEngine()

    executed = []

    async def true_handler(config, context):
        executed.append("true_branch")
        return "true"

    async def false_handler(config, context):
        executed.append("false_branch")
        return "false"

    engine.register_task_handler("true_task", true_handler)
    engine.register_task_handler("false_task", false_handler)

    workflow = (
        WorkflowBuilder("test", "1.0")
        .add_start_node()
        .add_condition_node("cond", "Check", "variables.get('flag', False)", "true_task", "false_task")
        .add_task_node("true_task", "True", "true_task")
        .add_task_node("false_task", "False", "false_task")
        .add_end_node()
        .connect("start", "cond")
        .connect("true_task", "end")
        .connect("false_task", "end")
        .set_variable("flag", True)
        .build()
    )

    result = await engine.execute(workflow)

    assert "true_branch" in executed


@pytest.mark.asyncio
async def test_workflow_context_variables():
    """Test workflow context variable management."""
    from codeharness.workflow import WorkflowDefinition

    workflow = WorkflowDefinition(
        name="test",
        version="1.0",
        description="Test",
        nodes={},
        start_node="start",
        variables={"initial": 100},
    )

    context = WorkflowContext(workflow=workflow, variables=workflow.variables.copy())

    # Initial variables should be copied
    assert context.get_variable("initial") == 100

    # Set new variable
    context.set_variable("new", 200)
    assert context.get_variable("new") == 200

    # Get with default
    assert context.get_variable("missing", "default") == "default"


def test_workflow_builder_validates_start_node():
    """Test that builder validates start node."""
    builder = WorkflowBuilder("test", "1.0")

    # Build without start node should fail
    with pytest.raises(ValueError, match="start node"):
        builder.build()


def test_workflow_node_creation():
    """Test creating workflow node."""
    node = WorkflowNode(
        id="test-node",
        type=NodeType.TASK,
        name="Test Task",
        config={"type": "test"},
    )

    assert node.id == "test-node"
    assert node.type == NodeType.TASK
    assert len(node.next_nodes) == 0


def test_workflow_builder_connections():
    """Test connecting nodes."""
    builder = WorkflowBuilder("test", "1.0")

    workflow = (
        builder
        .add_start_node("start")
        .add_task_node("task1", "Task 1", "test")
        .add_task_node("task2", "Task 2", "test")
        .add_end_node("end")
        .connect("start", "task1")
        .connect("task1", "task2")
        .connect("task2", "end")
        .build()
    )

    # Check connections
    assert "task1" in workflow.nodes["start"].next_nodes
    assert "task2" in workflow.nodes["task1"].next_nodes
    assert "end" in workflow.nodes["task2"].next_nodes


@pytest.mark.asyncio
async def test_workflow_engine_sequential_tasks():
    """Test executing multiple tasks sequentially."""
    engine = WorkflowEngine()

    execution_order = []

    async def handler(config, context):
        task_name = config.get("name")
        execution_order.append(task_name)
        return task_name

    engine.register_task_handler("seq_task", handler)

    workflow = (
        WorkflowBuilder("test", "1.0")
        .add_start_node()
        .add_task_node("task1", "Task 1", "seq_task", {"name": "first"})
        .add_task_node("task2", "Task 2", "seq_task", {"name": "second"})
        .add_task_node("task3", "Task 3", "seq_task", {"name": "third"})
        .add_end_node()
        .connect("start", "task1")
        .connect("task1", "task2")
        .connect("task2", "task3")
        .connect("task3", "end")
        .build()
    )

    await engine.execute(workflow)

    assert execution_order == ["first", "second", "third"]


@pytest.mark.asyncio
async def test_workflow_engine_no_handler():
    """Test error when task handler not registered."""
    engine = WorkflowEngine()

    workflow = (
        WorkflowBuilder("test", "1.0")
        .add_start_node()
        .add_task_node("task1", "Task 1", "unknown_task")
        .add_end_node()
        .connect("start", "task1")
        .connect("task1", "end")
        .build()
    )

    with pytest.raises(ValueError, match="No handler"):
        await engine.execute(workflow)


def test_workflow_definition_creation():
    """Test creating workflow definition."""
    from codeharness.workflow import WorkflowDefinition

    definition = WorkflowDefinition(
        name="test-workflow",
        version="1.0.0",
        description="Test workflow",
        nodes={},
        start_node="start",
        variables={"key": "value"},
    )

    assert definition.name == "test-workflow"
    assert definition.version == "1.0.0"
    assert definition.variables["key"] == "value"
