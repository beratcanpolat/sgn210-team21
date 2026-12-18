class APIError(Exception):
    def __init__(self, code: str, status_code: int, *, fields: list[dict] | None = None, retry_after: int | None = None):
        super().__init__(code)
        self.code = code
        self.status_code = status_code
        self.fields = fields or []
        self.retry_after = retry_after
