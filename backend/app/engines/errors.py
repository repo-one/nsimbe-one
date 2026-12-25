"""Error type shared by the AP, AR and contractor engines (and numbering / exchange rates).

Same contract as `engines.ledger.service.JournalError`: the engine raises it, the caller (the API
layer) maps `http_status`, `code`, `message` and `extra` to the error envelope. Every
`DocumentError` is raised before the engine changes anything, so `state_changed` is False and the
caller rolls back. (`state_changed` exists so the two error types read alike; a document engine that
must persist a state change together with an error would set it True, as the ledger does for a
validation rejection.)
"""


class DocumentError(Exception):
    """A refused document action. `state_changed` is True only when a change must be kept."""

    def __init__(
        self,
        code: str,
        message: str,
        http_status: int,
        extra: dict | None = None,
        *,
        state_changed: bool = False,
    ):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
        self.extra = extra or {}
        self.state_changed = state_changed
