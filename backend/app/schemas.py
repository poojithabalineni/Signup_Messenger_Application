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
    totp_code: Optional[str] = Field(default=None, min_length=6, max_length=6, pattern=r"^\d{6}$")
    backup_code: Optional[str] = Field(default=None, min_length=10, max_length=32)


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
    about: Optional[str] = None
    status: str = "offline"
    last_seen: Optional[datetime] = None
    created_at: Optional[datetime] = None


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
    username: Optional[str] = Field(default=None, min_length=3, max_length=30, pattern=r"^[A-Za-z0-9_.-]+$")
    about: Optional[str] = Field(default=None, max_length=300)
    email: Optional[EmailStr] = None

    @field_validator("full_name")
    @classmethod
    def clean_full_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Full name must be at least 2 characters")
        return cleaned


class PrivacySettingsUpdate(BaseModel):
    last_seen_visibility: Optional[Literal["everyone", "contacts", "nobody"]] = None
    online_status_visibility: Optional[Literal["everyone", "contacts", "nobody"]] = None
    profile_picture_visibility: Optional[Literal["everyone", "contacts", "nobody"]] = None
    read_receipts_enabled: Optional[bool] = None


class ConversationPreferenceUpdate(BaseModel):
    wallpaper: Optional[Literal["default", "aurora", "ocean", "sunset", "midnight", "minimal"]] = None
    background_color: Optional[str] = Field(default=None, max_length=32)
    bubble_style: Optional[Literal["rounded", "compact", "classic"]] = None
    font_size: Optional[Literal["small", "medium", "large"]] = None
    notifications_enabled: Optional[bool] = None
    default_message_permissions: Optional[dict[str, bool]] = None


class ForwardMessageRequest(BaseModel):
    target_conversation_id: str


class WorkspaceCreate(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    description: Optional[str] = Field(default=None, max_length=500)


class WorkspaceItemCreate(BaseModel):
    item_type: Literal["document", "link", "note", "milestone"]
    title: str = Field(min_length=1, max_length=160)
    content: Optional[str] = Field(default=None, max_length=10000)
    url: Optional[str] = Field(default=None, max_length=1000)
    source_message_id: Optional[str] = None
    attachment_id: Optional[str] = None
    due_at: Optional[datetime] = None


class WorkspaceItemUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=160)
    content: Optional[str] = Field(default=None, max_length=10000)
    url: Optional[str] = Field(default=None, max_length=1000)
    due_at: Optional[datetime] = None
    status: Optional[Literal["active", "completed", "archived"]] = None


class ProposalCreate(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    description: Optional[str] = Field(default=None, max_length=5000)
    options: list[str] = Field(min_length=2, max_length=10)
    voting_mode: Literal["single", "multi"] = "single"
    is_anonymous: bool = False
    deadline_at: Optional[datetime] = None


class VoteRequest(BaseModel):
    option_ids: list[str] = Field(min_length=1, max_length=10)


class VaultItemCreate(BaseModel):
    item_type: Literal["message", "link", "attachment", "note"]
    title: str = Field(min_length=1, max_length=200)
    content: Optional[str] = Field(default=None, max_length=10000)
    url: Optional[str] = Field(default=None, max_length=1000)
    category: str = Field(default="general", min_length=1, max_length=60)
    tags: list[str] = Field(default_factory=list, max_length=15)
    source_conversation_id: Optional[str] = None
    source_message_id: Optional[str] = None
    attachment_id: Optional[str] = None


class VaultItemUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    content: Optional[str] = Field(default=None, max_length=10000)
    url: Optional[str] = Field(default=None, max_length=1000)
    category: Optional[str] = Field(default=None, min_length=1, max_length=60)
    tags: Optional[list[str]] = Field(default=None, max_length=15)


class InboxSettingsUpdate(BaseModel):
    classification_enabled: Optional[bool] = None
    rules_json: Optional[dict[str, Any]] = None
    muted_categories: Optional[list[Literal["urgent", "important", "personal", "work", "low", "neutral"]]] = None


class MessageCategoryUpdate(BaseModel):
    category: Literal["urgent", "important", "personal", "work", "low", "neutral"]


class OfflineSyncMessageItem(BaseModel):
    client_message_id: str = Field(min_length=1, max_length=100)
    conversation_id: str
    content: str = Field(min_length=1, max_length=10000)
    reply_to: Optional[str] = None


class OfflineSyncRequest(BaseModel):
    messages: list[OfflineSyncMessageItem] = Field(min_length=1, max_length=50)


class TimelineEventCreate(BaseModel):
    event_type: Literal["milestone", "decision", "deadline", "note"] = "milestone"
    title: str = Field(min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=5000)
    event_at: datetime
    source_message_id: Optional[str] = None
    reminder_minutes_before: Optional[int] = Field(default=None, ge=1, le=10080)
    pin_to_chat: bool = True


class TimelineEventUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=5000)
    event_at: Optional[datetime] = None
    reminder_minutes_before: Optional[int] = Field(default=None, ge=0, le=10080)
    status: Optional[Literal["suggested", "confirmed", "due", "started", "completed", "cancelled", "dismissed"]] = None


class SharedThemeUpdate(BaseModel):
    wallpaper: Optional[str] = Field(default=None, max_length=40)
    background_color: Optional[str] = Field(default=None, max_length=32)
    font_family: Optional[str] = Field(default=None, max_length=40)
    bubble_style: Optional[str] = Field(default=None, max_length=30)
    accent_color: Optional[str] = Field(default=None, max_length=32)


class LocationMessageCreate(BaseModel):
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    accuracy: Optional[float] = Field(default=None, ge=0.0)
    label: Optional[str] = Field(default=None, max_length=200)
    is_live: bool = False
    duration_minutes: Optional[int] = Field(default=None, ge=1, le=480)


class LocationMessageUpdate(BaseModel):
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    accuracy: Optional[float] = Field(default=None, ge=0.0)


class CallCreate(BaseModel):
    call_type: Literal["voice", "video"] = "voice"


class AISettingsUpdate(BaseModel):
    ai_enabled: Optional[bool] = None
    smart_replies_enabled: Optional[bool] = None
    summaries_enabled: Optional[bool] = None
    rewrite_enabled: Optional[bool] = None
    assistant_enabled: Optional[bool] = None
    preferred_tone: Optional[Literal["neutral", "friendly", "concise", "professional"]] = None


class SemanticSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=500)
    conversation_id: Optional[str] = None
    limit: int = Field(default=10, ge=1, le=50)


class SmartReplyRequest(BaseModel):
    conversation_id: str
    tone: Literal["neutral", "friendly", "concise", "professional"] = "neutral"


class RewriteRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    tone: Literal["neutral", "friendly", "concise", "professional"] = "professional"


class AssistantQueryRequest(BaseModel):
    query: str = Field(min_length=2, max_length=1000)
    conversation_id: Optional[str] = None


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=2000)
    conversation_id: Optional[str] = None
    source_message_id: Optional[str] = None
    assignee_id: Optional[str] = None
    due_at: Optional[datetime] = None
    reminder_at: Optional[datetime] = None


class TaskUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=2000)
    assignee_id: Optional[str] = None
    due_at: Optional[datetime] = None
    reminder_at: Optional[datetime] = None
    status: Optional[Literal["open", "in_progress", "done"]] = None


class CheckInCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    note: Optional[str] = Field(default=None, max_length=500)
    deadline_at: datetime
    recipient_ids: list[str] = Field(min_length=1, max_length=20)
    location_enabled: bool = False
    location_expires_minutes: int = Field(default=60, ge=5, le=1440)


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


class MessagePermissionPolicy(BaseModel):
    allow_forward: bool = True
    allow_download: bool = True
    allow_save: bool = True
    expires_in_seconds: Optional[int] = Field(default=None, ge=60, le=31536000)


class MessagePermissionUpdate(BaseModel):
    allow_forward: Optional[bool] = None
    allow_download: Optional[bool] = None
    allow_save: Optional[bool] = None
    expires_in_seconds: Optional[int] = Field(default=None, ge=0, le=31536000)


class MessageCreate(BaseModel):
    conversation_id: str
    message_type: str = Field(default="text", pattern=r"^(text|attachment|voice)$")
    content: Optional[str] = Field(default=None, max_length=10000)
    reply_to: Optional[str] = None
    attachment_id: Optional[str] = None
    permissions: Optional[MessagePermissionPolicy] = None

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


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ForgotPasswordVerifyOTPRequest(BaseModel):
    email: EmailStr
    otp: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class ResetPasswordRequest(BaseModel):
    email: EmailStr
    reset_token: str = Field(min_length=16)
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


class RecoveryInitiateRequest(BaseModel):
    identifier: str = Field(min_length=1, max_length=255)


class RecoveryVerifyRequest(BaseModel):
    recovery_id: str = Field(min_length=10)
    email_code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")
    security_answer: Optional[str] = Field(default=None, max_length=255)
    recovery_code: Optional[str] = Field(default=None, max_length=32)

    @model_validator(mode="after")
    def has_second_factor(self):
        if not (self.security_answer and self.security_answer.strip()) and not (self.recovery_code and self.recovery_code.strip()):
            raise ValueError("Please provide either your security answer or a backup recovery code")
        return self


class RecoveryCompleteRequest(BaseModel):
    recovery_token: str = Field(min_length=16)
    new_password: Optional[str] = Field(default=None, min_length=8, max_length=128)
    confirm_password: Optional[str] = None
    unlock_only: bool = False

    @model_validator(mode="after")
    def validate_password_choice(self):
        if not self.unlock_only:
            if not self.new_password:
                raise ValueError("new_password is required unless unlock_only is true")
            _validate_strong_password(self.new_password)
            if self.new_password != self.confirm_password:
                raise ValueError("confirm_password must match new_password")
        return self


class DisappearingMessagesUpdate(BaseModel):
    duration_seconds: Optional[int] = Field(default=None, ge=0, le=31536000)
    custom_value: Optional[int] = Field(default=None, ge=1, le=36500)
    custom_unit: Optional[Literal["minutes", "hours", "days"]] = None

    @model_validator(mode="after")
    def resolve_duration(self):
        if self.custom_value is not None and self.custom_unit is not None:
            multipliers = {"minutes": 60, "hours": 3600, "days": 86400}
            computed = self.custom_value * multipliers[self.custom_unit]
            if computed < 60 or computed > 31536000:
                raise ValueError("Custom disappearing duration must be between 1 minute and 365 days")
            self.duration_seconds = computed
        elif self.duration_seconds is not None and self.duration_seconds > 0 and self.duration_seconds < 60:
            raise ValueError("Disappearing message duration must be at least 60 seconds (1 minute) or 0 to turn off")
        return self


class ScheduledMessageCreate(BaseModel):
    conversation_id: str
    content: str = Field(min_length=1, max_length=10000)
    scheduled_for: datetime
    timezone_name: str = Field(default="Asia/Kolkata", min_length=1, max_length=64)
    reply_to: Optional[str] = None

    @field_validator("content")
    @classmethod
    def non_blank_content(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Scheduled message content cannot be blank")
        return cleaned


class ScheduledMessageUpdate(BaseModel):
    content: Optional[str] = Field(default=None, min_length=1, max_length=10000)
    scheduled_for: Optional[datetime] = None
    timezone_name: Optional[str] = Field(default=None, min_length=1, max_length=64)

    @field_validator("content")
    @classmethod
    def non_blank_content(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Scheduled message content cannot be blank")
        return cleaned


class PhoneSendRequest(BaseModel):
    country_code: str = Field(default="+91", pattern=r"^\+[1-9]\d{0,3}$")
    phone: str = Field(min_length=6, max_length=20)


class PhoneVerifyRequest(BaseModel):
    country_code: str = Field(default="+91", pattern=r"^\+[1-9]\d{0,3}$")
    phone: str = Field(min_length=6, max_length=20)
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class MagicLinkSendRequest(BaseModel):
    email: EmailStr


class MagicLinkVerifyRequest(BaseModel):
    token: str = Field(min_length=32, max_length=256)


class EmailLoginVerifyRequest(BaseModel):
    email: EmailStr
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class OAuthExchangeRequest(BaseModel):
    ticket: str = Field(min_length=20, max_length=256)


class PasskeyRegisterStartRequest(BaseModel):
    name: str = Field(default="Passkey", min_length=1, max_length=100)


class PasskeyCompleteRequest(BaseModel):
    challenge_id: str = Field(min_length=10, max_length=128)
    credential: dict[str, Any]


class PasskeyLoginStartRequest(BaseModel):
    email_or_username: Optional[str] = Field(default=None, min_length=1, max_length=255)


class TotpSetupVerifyRequest(BaseModel):
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class TotpVerifyRequest(BaseModel):
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class TotpDisableRequest(BaseModel):
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class ProviderLinkRequest(BaseModel):
    ticket: str = Field(min_length=20, max_length=256)
