from typing import Protocol


class RunPendingActionsPort(Protocol):
    def run_next(self) -> bool:
        """Try the next due action and store its outcome. False if no action was due."""
        ...
