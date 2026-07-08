from typing import List, Optional
from fastapi import Header, HTTPException, Path, Depends, status


class UserContext:
    def __init__(self, user_id: str, workspace_id: str, actions: List[str]):
        self.user_id = user_id
        self.workspace_id = workspace_id
        self.actions = actions

    def has_permission(self, action: str) -> bool:
        return action in self.actions


async def get_user_context(
    x_user_id: Optional[str] = Header(None, alias="X-User-Id"),
    x_workspace_id: Optional[str] = Header(None, alias="X-Workspace-Id"),
    x_user_actions: Optional[str] = Header(None, alias="X-User-Actions"),
) -> UserContext:
    """
    Dependency that extracts auth context from custom headers (Auth Stub).
    Returns UserContext if headers are present, else raises HTTP 401.
    """
    if not x_user_id or not x_workspace_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication failed: Missing X-User-Id or X-Workspace-Id headers.",
        )
    
    actions_list = []
    if x_user_actions:
        actions_list = [action.strip() for action in x_user_actions.split(",") if action.strip()]
        
    return UserContext(user_id=x_user_id, workspace_id=x_workspace_id, actions=actions_list)


def require_permission(required_action: str):
    """
    Dependency factory to check both workspace isolation and action permissions.
    """
    async def dependency(
        workspace_id: str = Path(...),
        context: UserContext = Depends(get_user_context),
    ) -> UserContext:
        # Enforce Workspace Isolation
        if context.workspace_id != workspace_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: Data of one workspace is not accessible from another workspace.",
            )
        
        # Enforce Permission Action
        if not context.has_permission(required_action):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Permission denied: Action '{required_action}' is required for this request.",
            )
            
        return context
    
    return dependency
