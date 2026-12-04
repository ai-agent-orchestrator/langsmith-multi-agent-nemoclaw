"""Fixed web-fetch failure codes shared by catalog and worker."""
class WebFetchError(ValueError):
    """Only allowlisted fixed codes may cross a fetch failure boundary."""

    def __init__(self, code: str) -> None:
        self.code = code if code in {"url_not_allowed", "fetch_timeout", "fetch_failed", "fetch_too_large", "fetch_type",
                                    "web_configuration_invalid"} else "fetch_failed"
        super().__init__(self.code)
