"""Integration tests for repository context passed to the AI reviewer."""

import asyncio
from unittest.mock import AsyncMock

from app.models.review import ReviewResult
from app.services.review_service import ReviewService


def test_related_changed_file_context_reaches_ollama():
    """Related changed-file content should reach the Ollama review call."""

    async def run_test():
        client = AsyncMock()
        client.review_code.return_value = ReviewResult(
            summary="Reviewed source file.",
            overall_quality="ACCEPTABLE",
            strengths=[],
            areas_to_improve=[],
            findings=[],
            additional_suggestions=[],
        )

        service = ReviewService(ollama_client=client)

        files = [
            {
                "path": "app/api/orders.py",
                "status": "modified",
                "additions": 3,
                "deletions": 1,
                "changes": 4,
                "patch": None,
                "content": (
                    "from app.services.order_service import OrderService\n\n"
                    "def create_order():\n"
                    "    service = OrderService()\n"
                    "    return service.create()\n"
                ),
            },
            {
                "path": "app/services/order_service.py",
                "status": "modified",
                "additions": 5,
                "deletions": 2,
                "changes": 7,
                "patch": None,
                "content": (
                    "class OrderService:\n"
                    "    def create(self):\n"
                    "        # Related implementation for repository context\n"
                    "        return {'status': 'created'}\n"
                ),
            },
        ]

        await service.review_commit_files(files)

        assert client.review_code.await_count == 2

        orders_call = next(
            call
            for call in client.review_code.await_args_list
            if call.kwargs["file_path"] == "app/api/orders.py"
        )

        context = orders_call.kwargs["context"]

        assert "Related repository files (context only)" in context
        assert "app/services/order_service.py" in context
        assert "Related implementation for repository context" in context

    asyncio.run(run_test())
