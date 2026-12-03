"""Workflow engine for orchestrating complex automation."""
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Coroutine


class NodeType(Enum):
    """Workflow node types."""

    START = "start"
    END = "end"
    TASK = "task"
    CONDITION = "condition"
    LOOP = "loop"
    PARALLEL = "parallel"


@dataclass
class WorkflowNode:
    """A node in the workflow graph."""

    id: str
    type: NodeType
    name: str
    config: dict[str, Any] = field(default_factory=dict)

    # Connections
    next_nodes: list[str] = field(default_factory=list)

    # Condition-specific
    condition: str | None = None
    true_branch: str | None = None
    false_branch: str | None = None

    # Loop-specific
    loop_body: str | None = None
    max_iterations: int = 10


@dataclass
class WorkflowDefinition:
    """Complete workflow definition."""

    name: str
    version: str
    description: str
    nodes: dict[str, WorkflowNode]
    start_node: str
    variables: dict[str, Any] = field(default_factory=dict)


@dataclass
class WorkflowContext:
    """Runtime context for workflow execution."""

    workflow: WorkflowDefinition
    variables: dict[str, Any] = field(default_factory=dict)
    node_results: dict[str, Any] = field(default_factory=dict)
    current_node: str | None = None
    iteration_count: dict[str, int] = field(default_factory=dict)

    def get_variable(self, name: str, default: Any = None) -> Any:
        """Get variable value."""
        return self.variables.get(name, default)

    def set_variable(self, name: str, value: Any) -> None:
        """Set variable value."""
        self.variables[name] = value

    def get_node_result(self, node_id: str) -> Any:
        """Get node execution result."""
        return self.node_results.get(node_id)


class WorkflowEngine:
    """
    Executes workflow definitions.

    Handles control flow, conditions, loops, and parallel execution.
    """

    def __init__(self):
        """Initialize engine."""
        self.task_handlers: dict[str, Callable] = {}

    def register_task_handler(
        self,
        task_type: str,
        handler: Callable[[dict[str, Any], WorkflowContext], Coroutine[Any, Any, Any]],
    ) -> None:
        """
        Register handler for task type.

        Args:
            task_type: Task type identifier
            handler: Async function to execute task
        """
        self.task_handlers[task_type] = handler

    async def execute(
        self,
        workflow: WorkflowDefinition,
        initial_variables: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Execute workflow.

        Args:
            workflow: Workflow definition
            initial_variables: Initial variable values

        Returns:
            Final workflow variables
        """
        # Create context
        context = WorkflowContext(
            workflow=workflow,
            variables={**workflow.variables, **(initial_variables or {})},
        )

        # Start execution from start node
        context.current_node = workflow.start_node

        # Execute nodes
        while context.current_node:
            node = workflow.nodes.get(context.current_node)

            if not node:
                break

            if node.type == NodeType.END:
                break

            # Execute node
            await self._execute_node(node, context)

            # Determine next node
            context.current_node = self._get_next_node(node, context)

        return context.variables

    async def _execute_node(self, node: WorkflowNode, context: WorkflowContext) -> None:
        """Execute a single node."""
        if node.type == NodeType.TASK:
            await self._execute_task(node, context)
        elif node.type == NodeType.CONDITION:
            await self._execute_condition(node, context)
        elif node.type == NodeType.LOOP:
            await self._execute_loop(node, context)
        elif node.type == NodeType.PARALLEL:
            await self._execute_parallel(node, context)

    async def _execute_task(self, node: WorkflowNode, context: WorkflowContext) -> None:
        """Execute task node."""
        task_type = node.config.get("type", "default")

        handler = self.task_handlers.get(task_type)
        if not handler:
            raise ValueError(f"No handler for task type: {task_type}")

        result = await handler(node.config, context)
        context.node_results[node.id] = result

    async def _execute_condition(self, node: WorkflowNode, context: WorkflowContext) -> None:
        """Execute condition node."""
        # Simple condition evaluation
        # In real implementation, would use safe expression evaluator
        if node.condition:
            # Evaluate condition (simplified)
            result = eval(node.condition, {"context": context, "variables": context.variables})
            context.node_results[node.id] = result

    async def _execute_loop(self, node: WorkflowNode, context: WorkflowContext) -> None:
        """Execute loop node."""
        if node.id not in context.iteration_count:
            context.iteration_count[node.id] = 0

        # Check max iterations
        if context.iteration_count[node.id] >= node.max_iterations:
            return

        context.iteration_count[node.id] += 1

        # Execute loop body
        if node.loop_body:
            body_node = context.workflow.nodes.get(node.loop_body)
            if body_node:
                await self._execute_node(body_node, context)

    async def _execute_parallel(self, node: WorkflowNode, context: WorkflowContext) -> None:
        """Execute parallel branches."""
        import asyncio

        # Execute all next nodes in parallel
        tasks = []
        for next_id in node.next_nodes:
            next_node = context.workflow.nodes.get(next_id)
            if next_node:
                tasks.append(self._execute_node(next_node, context))

        await asyncio.gather(*tasks)

    def _get_next_node(self, node: WorkflowNode, context: WorkflowContext) -> str | None:
        """Determine next node to execute."""
        if node.type == NodeType.CONDITION:
            # Branch based on condition result
            result = context.node_results.get(node.id, False)
            if result and node.true_branch:
                return node.true_branch
            elif not result and node.false_branch:
                return node.false_branch

        elif node.type == NodeType.LOOP:
            # Check if should continue looping
            if context.iteration_count.get(node.id, 0) < node.max_iterations:
                return node.loop_body

        # Default: return first next node
        if node.next_nodes:
            return node.next_nodes[0]

        return None


class WorkflowBuilder:
    """Builder for constructing workflows."""

    def __init__(self, name: str, version: str = "1.0"):
        """
        Initialize builder.

        Args:
            name: Workflow name
            version: Workflow version
        """
        self.name = name
        self.version = version
        self.description = ""
        self.nodes: dict[str, WorkflowNode] = {}
        self.start_node_id: str | None = None
        self.variables: dict[str, Any] = {}

    def set_description(self, description: str) -> "WorkflowBuilder":
        """Set workflow description."""
        self.description = description
        return self

    def add_start_node(self, node_id: str = "start") -> "WorkflowBuilder":
        """Add start node."""
        node = WorkflowNode(
            id=node_id,
            type=NodeType.START,
            name="Start",
        )
        self.nodes[node_id] = node
        self.start_node_id = node_id
        return self

    def add_task_node(
        self,
        node_id: str,
        name: str,
        task_type: str,
        config: dict[str, Any] | None = None,
    ) -> "WorkflowBuilder":
        """Add task node."""
        node = WorkflowNode(
            id=node_id,
            type=NodeType.TASK,
            name=name,
            config={**{"type": task_type}, **(config or {})},
        )
        self.nodes[node_id] = node
        return self

    def add_condition_node(
        self,
        node_id: str,
        name: str,
        condition: str,
        true_branch: str,
        false_branch: str,
    ) -> "WorkflowBuilder":
        """Add condition node."""
        node = WorkflowNode(
            id=node_id,
            type=NodeType.CONDITION,
            name=name,
            condition=condition,
            true_branch=true_branch,
            false_branch=false_branch,
        )
        self.nodes[node_id] = node
        return self

    def add_end_node(self, node_id: str = "end") -> "WorkflowBuilder":
        """Add end node."""
        node = WorkflowNode(
            id=node_id,
            type=NodeType.END,
            name="End",
        )
        self.nodes[node_id] = node
        return self

    def connect(self, from_node: str, to_node: str) -> "WorkflowBuilder":
        """Connect two nodes."""
        if from_node in self.nodes:
            self.nodes[from_node].next_nodes.append(to_node)
        return self

    def set_variable(self, name: str, value: Any) -> "WorkflowBuilder":
        """Set initial variable."""
        self.variables[name] = value
        return self

    def build(self) -> WorkflowDefinition:
        """Build workflow definition."""
        if not self.start_node_id:
            raise ValueError("Workflow must have a start node")

        return WorkflowDefinition(
            name=self.name,
            version=self.version,
            description=self.description,
            nodes=self.nodes,
            start_node=self.start_node_id,
            variables=self.variables,
        )
