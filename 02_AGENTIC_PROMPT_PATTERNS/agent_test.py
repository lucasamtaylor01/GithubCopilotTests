"""
first_agent.py — Build a Task Analysis Agent (completed reference solution)

Requires:
    Python 3.11+
    pip install github-copilot-sdk==1.0.14

Auth (any one of these):
    copilot login
    export COPILOT_GITHUB_TOKEN=<token>   # or GH_TOKEN / GITHUB_TOKEN
    gh auth login

Run:
    python first_agent.py
"""

import asyncio
import json
from copilot import CopilotClient
from copilot.session import PermissionHandler


REPOSITORY_DESCRIPTION = """
A web application for internal project tracking. The frontend is React with
TypeScript. The backend is a FastAPI service backed by PostgreSQL, with Docker
Compose used for local development. The backend exposes REST endpoints for
projects, tasks, and user assignments. The frontend includes dashboards for
task status, ownership, and sprint planning.
""".strip()

REQUIRED_ARRAY_FIELDS = (
    "analysis_plan",
    "technology_stack",
    "unknowns",
    "recommendations",
)


def build_prompt(repo_description: str) -> str:
    """Scoped task prompt: input boundary + response contract + JSON-only rule."""
    return f"""
Analyze only the repository description below. Do not claim to inspect files,
services, or repository contents that were not provided.

Repository description:
{repo_description}

Return STRICT JSON only (no markdown, no code fences, no commentary before or
after) with exactly these keys:
- analysis_plan
- architecture_overview
- technology_stack
- unknowns
- recommendations

Rules:
- analysis_plan must be an array of short, specific steps describing how you
  analyzed THIS description. Do not return generic steps such as
  "analyze the repository".
- architecture_overview must be a non-empty string.
- technology_stack must be an array of strings, drawn only from technologies
  named in the description.
- unknowns must be an array of strings. If a detail is not specified in the
  repository description, list it explicitly here. Do not assume or infer
  values that were not provided.
- recommendations must be an array of strings.

Return only JSON. Do not include markdown fences or surrounding commentary.
""".strip()


def validate_report(payload: object) -> list[str]:
    """Type validation, not key-presence validation. Returns a list of failures."""
    errors: list[str] = []

    if not isinstance(payload, dict):
        return ["Response JSON must be an object."]

    overview = payload.get("architecture_overview")
    if not isinstance(overview, str) or not overview.strip():
        errors.append("architecture_overview is missing or not a non-empty string.")

    for field in REQUIRED_ARRAY_FIELDS:
        value = payload.get(field)
        if not isinstance(value, list):
            errors.append(f"{field} is missing or not an array.")
        elif not all(isinstance(item, str) for item in value):
            errors.append(f"{field} must contain only strings.")

    plan = payload.get("analysis_plan")
    if isinstance(plan, list) and len(plan) == 0:
        errors.append("analysis_plan is an empty array; it must list the steps used.")

    return errors


def print_report(parsed: dict) -> None:
    print("\nPLAN")
    for step in parsed["analysis_plan"]:
        print(f"  {step}")

    print("\nREPORT")
    print(f"  architecture_overview: {parsed['architecture_overview']}")
    print(f"  technology_stack: {json.dumps(parsed['technology_stack'])}")
    print(f"  unknowns: {json.dumps(parsed['unknowns'])}")
    print(f"  recommendations: {json.dumps(parsed['recommendations'])}")


async def main() -> None:
    prompt = build_prompt(REPOSITORY_DESCRIPTION)

    client = CopilotClient()
    await client.start()

    try:
        # Permission handling is configured AT session creation.
        session = await client.create_session(
            on_permission_request=PermissionHandler.approve_all,
        )
        print("Session created. Sending scoped repository prompt...")

        response = await session.send_and_wait(prompt)

        # send_and_wait can return None if the session goes idle with no message.
        raw_content = getattr(getattr(response, "data", None), "content", None)
        if not isinstance(raw_content, str) or not raw_content.strip():
            print("Response did not include assistant content. "
                  "Check the model value, client.start(), and authentication.")
            return

        try:
            parsed = json.loads(raw_content)
        except json.JSONDecodeError as error:
            print(f"JSON parse failed: {error}")
            print("The model returned content that was not valid JSON. "
                  "Tighten the prompt — do not patch the parser.")
            return

        errors = validate_report(parsed)
        if errors:
            print("Validation failed. Report was NOT passed downstream:")
            for message in errors:
                print(f"  - {message}")
            return

        print_report(parsed)

    finally:
        await client.stop()


if __name__ == "__main__":
    asyncio.run(main())
