from arcadepy.types.shared.authorization_response import AuthorizationResponse


class AuthorizationError(PermissionError):
    def __init__(self, result: AuthorizationResponse):
        self.result = result

    @property
    def message(self):
        return "Authorization required: " + self.result.url

    def __str__(self):
        return self.message
