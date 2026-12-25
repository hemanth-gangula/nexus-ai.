"""The n8n workflows NEXUS AI can start. The server owns the webhook path for
each one, so a caller can't point a trigger at an arbitrary n8n URL.

Each entry matches a template in workflows/n8n/ that listens on this path."""

from dataclasses import dataclass


@dataclass(frozen=True)
class WorkflowDefinition:
    name: str
    path: str
    title: str
    description: str
    template: str


WORKFLOWS: dict[str, WorkflowDefinition] = {
    w.name: w
    for w in (
        WorkflowDefinition(
            name="scheduled_dataset_analysis",
            path="scheduled-dataset-analysis",
            title="Dataset quality check",
            description="Profiles a dataset and reports back if its quality score drops below 70. Also runs daily in n8n.",
            template="scheduled_dataset_analysis.json",
        ),
        WorkflowDefinition(
            name="revenue_threshold_alert",
            path="revenue-alert",
            title="Revenue threshold alert",
            description="Computes the revenue KPI and reports back if it fell more than the set percentage. Also runs every 6 hours in n8n.",
            template="revenue_threshold_alert.json",
        ),
        WorkflowDefinition(
            name="webhook_triggered_task",
            path="nexus-ai-trigger",
            title="Ask the AI agents",
            description="Sends a question to the NEXUS AI agents and returns their answer to n8n.",
            template="webhook_triggered_task.json",
        ),
        WorkflowDefinition(
            name="weekly_report",
            path="weekly-report",
            title="Weekly report",
            description="Generates a PDF report for the dataset and tells members it's ready. Also runs every Monday at 08:00 in n8n.",
            template="weekly_report.json",
        ),
    )
}
