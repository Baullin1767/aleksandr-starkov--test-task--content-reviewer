from dataclasses import dataclass

from fastapi import Header, HTTPException, status


@dataclass(frozen=True)
class CurrentUser:
    user_id: str
    workspace_id: str
    actions: frozenset[str]

    def require_workspace(self, workspace_id: str) -> None:
        if self.workspace_id != workspace_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Workspace header does not match path workspace",
            )

    def require_action(self, action: str) -> None:
        if action not in self.actions:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required action: {action}",
            )


def get_current_user(
    x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    x_workspace_id: str | None = Header(default=None, alias="X-Workspace-Id"),
    x_actions: str | None = Header(default=None, alias="X-Actions"),
) -> CurrentUser:
    if not x_user_id or not x_workspace_id or x_actions is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing auth headers",
        )

    actions = frozenset(action.strip() for action in x_actions.split(",") if action.strip())
    return CurrentUser(user_id=x_user_id, workspace_id=x_workspace_id, actions=actions)

