export interface UserPublic {
  id: string;
  first_name?: string | null;
  last_name?: string | null;
  full_name: string;
  username: string;
  email?: string | null;
  profile_picture?: string | null;
  status: string;
  last_seen?: string | null;
}

export interface UsernameCheckResponse {
  username: string;
  available: boolean;
  message: string;
}

export interface SendOTPRequest {
  email: string;
}

export interface VerifyOTPRequest {
  email: string;
  otp: string;
}

export interface OTPResponse {
  message: string;
  email: string;
  expires_in_seconds?: number;
  resend_cooldown_seconds?: number;
  verified?: boolean;
}

export interface RegisterRequest {
  first_name: string;
  last_name: string;
  username: string;
  email: string;
  password: string;
  confirm_password: string;
  security_question: string;
  security_answer: string;
}

export interface RegisterResponse {
  message: string;
  user: UserPublic;
}

export interface LoginRequest {
  email_or_username: string;
  password: string;
  totp_code?: string;
  backup_code?: string;
}

export interface AuthResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
  user: UserPublic;
}

export interface RefreshRequest {
  refresh_token: string;
}

export interface LogoutRequest {
  refresh_token: string;
}

export interface BackendErrorDetail {
  code?: string;
  message?: string;
}

export interface ValidationErrorItem {
  loc?: Array<string | number>;
  msg?: string;
  type?: string;
}

export interface BackendErrorResponse {
  detail?: string | BackendErrorDetail | ValidationErrorItem[];
}
