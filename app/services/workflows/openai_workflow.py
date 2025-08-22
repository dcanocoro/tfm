from typing import Any, Dict, List
from fastapi import HTTPException
from sqlalchemy.orm import Session
from openai import OpenAI
from openai import OpenAIError

from app.user_management.repositories import users as user_repo
from app.user_management.repositories.users import (
    get_user_state,
    patch_user_state,
    log_interaction,
)
from app.user_management.schemas.token import TokenData  # adjust to your actual location

from app.utils.config import settings
from app.schemas.workflow import WorkflowRequest
from app.services.workflows.base import Workflow
from app.utils.logging import get_logger


class OpenAIWorkflow(Workflow):
    """Implementación sencilla que llama al endpoint chat completions."""

    def __init__(self) -> None:
        self.client = OpenAI(api_key=settings.OPENAI_API_KEY)
        self.logger = get_logger(self.__class__.__name__)

    # ---------- no memoru ----------
    def run(self, request: WorkflowRequest) -> dict:
        self.logger.info("Calling OpenAI API")
        response = self.client.chat.completions.create(
            model=request.model,
            messages=[msg.model_dump() for msg in request.messages],
            temperature=request.temperature,
            max_tokens=request.max_tokens,
        )
        self.logger.info("OpenAI API call completed")
        return response.model_dump()

    # ---------- memory ----------
    def run_with_memory(
        self,
        request: WorkflowRequest,
        db: Session,
        current_user: TokenData,
        history_key: str = "chat_history",
        max_history: int = 7,
    ) -> dict:
        """
        Merges the user's persistent chat history,
        stores the new turn, and logs the interaction.

        Parameters
        ----------
        request : WorkflowRequest
            Incoming messages + generation params.
        db : Session
            SQLAlchemy session for repo calls.
        current_user : TokenData
            Authenticated user object (must contain `id` or similar).
        history_key : str, optional
            Key used inside user.state to store chat turns.
        max_history : int, optional
            Maximum number of total turns (user+assistant) to keep.
        """

        try:
            # 1. Retrieve existing history (or empty list)
            user_state: Dict[str, Any] = get_user_state(db, current_user.id)
            history: List[Dict[str, str]] = user_state.get(history_key, [])

            # 2. Build full context for the LLM
            new_messages = [m.model_dump() for m in request.messages]
            combined_messages = history + new_messages

            # Optional pruning so history doesn't grow unbounded
            if len(combined_messages) > max_history:
                combined_messages = combined_messages[-max_history:]

            # 3. Call OpenAI with memory-augmented prompt
            self.logger.info("Calling OpenAI API with memory (user_id=%s)", current_user.id)
            response = self.client.chat.completions.create(
                model=request.model,
                messages=combined_messages,
                temperature=request.temperature,
                max_completion_tokens=request.max_tokens,
            )
            self.logger.info("OpenAI API call completed (user_id=%s)", current_user.id)

            # 4. Append assistant reply to history
            assistant_msg = response.choices[0].message
            combined_messages.append(
                {"role": assistant_msg.role, "content": assistant_msg.content}
            )

            # 5. Persist updated history in user state
            patch_user_state(db, current_user.id, {history_key: combined_messages})

            # 6. Log user ↔ assistant turn
            last_user_input = new_messages[-1]["content"] if new_messages else ""
            log_interaction(
                db,
                user_id=current_user.id,
                user_input=last_user_input,
                llm_output=assistant_msg.content,
                metadata={"model": request.model},
            )

            return response.model_dump()

        except HTTPException:
            # Repo helpers already raised an appropriate HTTP error
            raise

        except (OpenAIError, Exception) as e:
            # Any unexpected issue: log & surface 500
            self.logger.exception("run_with_memory failed: %s", str(e))
            raise HTTPException(
                status_code=500,
                detail="Error while executing OpenAI workflow with memory",
            ) from e
