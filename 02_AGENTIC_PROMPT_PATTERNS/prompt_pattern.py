import asyncio
import json

# Provisional import paths — verify against the official SDK repository
from copilot import CopilotClient
from copilot.session import PermissionHandler

task_prompt = """
Analyze only the repository: https://github.com/lucasamtaylor01/Lorenz80

Return de main points of the repository in JSON format (create the JSON file and include the analysis in it)
"""

async def main():
    client = CopilotClient()
    await client.start()

    try:
        session = await client.create_session(
            on_permission_request=PermissionHandler.approve_all
        )

        response = await session.send_and_wait(task_prompt)

        data = json.loads(response.data.content)

        print(data["analysis_plan"])
    finally:
        await client.stop()

asyncio.run(main())