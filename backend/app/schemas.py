import re
from datetime import datetime
from typing import Any, Literal, Optional
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


class ErrorDetail(BaseModel):
    code: str = Field(..., example="VALIDATION_ERROR")
    message: str


class ErrorResponse(BaseModel):
    detail: ErrorDetail


def _validate_strong_password(password: str) -> str:
    if len(password) < 8 or len(password) > 128:
        raise ValueError("Password must be between 8 and 128 characters")
    if not re.search(r"[A-Z]", password):
        raise ValueError("Password must contain at least one uppercase letter")
    if not re.search(r"[a-z]", password):
        raise ValueError("Password must contain at least one lowercase letter")
    if not re.search(r"\d", password):
        raise ValueError("Password must contain at least one number")
    if not re.search(r"[^A-Za-z0-9]", password):
        raise ValueError("Password must contain at least one special character")
    return password


class SendOTPRequest(BaseModel):
    email: EmailStr


class VerifyOTPRequest(BaseModel):
    email: EmailStr
    otp: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class OTPResponse(BaseModel):
    message: str
    email: EmailStr
    expires_in_seconds: Optional[int] = None
    resend_cooldown_seconds: Optional[int] = None
    verified: Optional[bool] = None


class UsernameCheckResponse(BaseModel):
    username: str
    available: bool
    message: str


class RegisterRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "first_name": "Poojitha",
                "last_name": "Balineni",
                "username": "poojitha123",
                "email": "poojitha@example.com",
                "password": "SecurePass123!",
                "confirm_password": "SecurePass123!",
                "security_question": "What was the name of your first pet?",
                "security_answer": "Buddy",
            }
        }
    )
    first_name: str = Field(min_length=1, max_length=50)
    last_name: str = Field(min_length=1, max_length=50)
    username: str = Field(min_length=3, max_length=30, pattern=r"^[A-Za-z0-9_.-]+$")
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    confirm_password: str
    security_question: str = Field(min_length=5, max_length=255)
    security_answer: str = Field(min_length=1, max_length=255)

    @field_validator("first_name", "last_name", "security_question", "security_answer")
    @classmethod
    def non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank")
        return cleaned

    @field_validator("password")
    @classmethod
    def strong_password(cls, value: str) -> str:
        return _validate_strong_password(value)

    @model_validator(mode="after")
    def passwords_match(self):
        if self.password != self.confirm_password:
            raise ValueError("confirm_password must match password")
        return self


class LoginRequest(BaseModel):
    model_config = ConfigDict(json_schema_extra={"example": {"email_or_username": "poojitha123", "password": "SecurePass123!"}})
    email_or_username: str = Field(min_length=1)
    password: str = Field(min_length=1)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=20)


class LogoutRequest(BaseModel):
    refresh_token: str = Field(min_length=20)


class UserPublic(BaseModel):
    id: str
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    full_name: str
    username: str
    email: Optional[EmailStr] = None
    profile_picture: Optional[str] = None
    status: str = "offline"
    last_seen: Optional[datetime] = None


class AuthResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserPublic


class RegisterResponse(BaseModel):
    message: str
    user: UserPublic


class UpdateProfileRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=100)
    email: Optional[EmailStr] = None


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)
    confirm_password: str

    @field_validator("new_password")
    @classmethod
    def strong_password(cls, value: str) -> str:
        return _validate_strong_password(value)

    @model_validator(mode="after")
    def passwords_match(self):
        if self.new_password != self.confirm_password:
            raise ValueError("confirm_password must match new_password")
        return self


class ConversationCreate(BaseModel):
    participant_id: str


class ConversationResponse(BaseModel):
    id: str
    conversation_type: str
    participants: list[str]
    group_name: Optional[str] = None
    latest_message: Optional[Any] = None
    unread_count: int = 0
    created_at: datetime


class MessageCreate(BaseModel):
    conversation_id: str
    message_type: str = Field(default="text", pattern=r"^(text|attachment)$")
    content: Optional[str] = Field(default=None, max_length=10000)
    reply_to: Optional[str] = None
    attachment_id: Optional[str] = None

    @model_validator(mode="after")
    def text_content(self):
        if self.message_type == "text" and not (self.content and self.content.strip()):
            raise ValueError("content is required for text messages")
        return self


class MessageUpdate(BaseModel):
    content: str = Field(min_length=1, max_length=10000)


class MessageDeleteRequest(BaseModel):
    delete_type: Literal["for_me", "for_everyone"]


class MessageReactionCreate(BaseModel):
    emoji: str = Field(pattern=r"^(❤️|😂|👍|🔥|😮|😢|👏|😍)$")


class GroupCreate(BaseModel):
    group_name: str = Field(min_length=2, max_length=100)
    description: Optional[str] = Field(default=None, max_length=500)
    member_ids: list[str] = Field(default_factory=list)


class GroupUpdate(BaseModel):
    group_name: Optional[str] = Field(default=None, min_length=2, max_length=100)
    description: Optional[str] = Field(default=None, max_length=500)


class MemberRequest(BaseModel):
    user_id: str
