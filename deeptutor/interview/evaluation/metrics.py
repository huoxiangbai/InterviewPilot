"""Metric names and explicit formulas for the minimum evaluation suite."""

METRIC_DEFINITIONS = {
    "tool_selection_accuracy": "correct tool decisions / all labeled tool decisions",
    "unnecessary_tool_call_rate": "unneeded tool calls / all tool calls",
    "rag_retrieval_hit_rate": "queries with relevant evidence / queries requiring retrieval",
    "grounded_answer_rate": "supported material claims / material claims in grounded tasks",
    "memory_extraction_precision": "accepted durable memories / all accepted memories",
    "interview_evaluation_consistency": "rubric-compatible repeated judgments / repeated judgments",
    "workflow_completion_rate": "sessions reaching COMPLETED / sessions started",
    "ttft": "time from request acceptance to first content event",
    "end_to_end_latency": "time from request acceptance to terminal result event",
    "token_usage": "input and output tokens grouped by workflow stage",
}

__all__ = ["METRIC_DEFINITIONS"]
