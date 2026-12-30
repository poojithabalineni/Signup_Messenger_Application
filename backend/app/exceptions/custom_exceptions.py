from typing import Optional


class AppBaseException(Exception):
    """Base class for all domain-specific application exceptions."""

    def __init__(
        self,
        message: str,
        code: str = "APPLICATION_ERROR",
        status_code: int = 400,
        headers: Optional[dict[str, str]] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.headers = headers


class UserAlreadyExistsError(AppBaseException):
    def __init__(self, message: str = "An account with this email or username already exists", code: str = "DUPLICATE_ACCOUNT") -> None:
        super().__init__(message=message, code=code, status_code=400)


class UserNotFoundError(AppBaseException):
    def __init__(self, message: str = "User not found", code: str = "USER_NOT_FOUND") -> None:
        super().__init__(message=message, code=code, status_code=404)


class InvalidCredentialsError(AppBaseException):
    def __init__(self, message: str = "Invalid email/username or password", code: str = "INVALID_CREDENTIALS") -> None:
        super().__init__(message=message, code=code, status_code=401)


class InvalidTokenError(AppBaseException):
    def __init__(self, message: str = "Access token is invalid or expired", code: str = "INVALID_TOKEN") -> None:
        super().__init__(message=message, code=code, status_code=401)


class TokenExpiredError(AppBaseException):
    def __init__(self, message: str = "Token has expired", code: str = "TOKEN_EXPIRED") -> None:
        super().__init__(message=message, code=code, status_code=401)


class ConversationNotFoundError(AppBaseException):
    def __init__(self, message: str = "Conversation not found", code: str = "CONVERSATION_NOT_FOUND") -> None:
        super().__init__(message=message, code=code, status_code=404)


class UnauthorizedConversationAccessError(AppBaseException):
    def __init__(self, message: str = "You are not a participant in this conversation", code: str = "FORBIDDEN") -> None:
        super().__init__(message=message, code=code, status_code=403)


class MessageNotFoundError(AppBaseException):
    def __init__(self, message: str = "Message not found", code: str = "MESSAGE_NOT_FOUND") -> None:
        super().__init__(message=message, code=code, status_code=404)


class AttachmentUploadError(AppBaseException):
    def __init__(self, message: str = "Attachment upload failed", code: str = "ATTACHMENT_UPLOAD_ERROR", status_code: int = 400) -> None:
        super().__init__(message=message, code=code, status_code=status_code)


class InvalidFileTypeError(AttachmentUploadError):
    def __init__(self, message: str = "This file type is not allowed", code: str = "UNSUPPORTED_FILE") -> None:
        super().__init__(message=message, code=code, status_code=400)


class FileSizeExceededError(AttachmentUploadError):
    def __init__(self, message: str = "File exceeds the configured upload limit", code: str = "FILE_TOO_LARGE") -> None:
        super().__init__(message=message, code=code, status_code=413)


class EmailDeliveryError(AppBaseException):
    def __init__(
        self,
        message: str = "Failed to deliver email via SMTP. Please check your email address or SMTP configuration.",
        code: str = "EMAIL_DELIVERY_FAILED",
        status_code: int = 502,
    ) -> None:
        super().__init__(message=message, code=code, status_code=status_code)


class DatabaseUnavailableError(AppBaseException):
    def __init__(
        self,
        message: str = "Database service is temporarily unavailable. Please try again shortly.",
        code: str = "DATABASE_UNAVAILABLE",
    ) -> None:
        super().__init__(message=message, code=code, status_code=503)
