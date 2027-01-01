import api from "./api";
import type {
  AuthResponse,
  LoginRequest,
  LogoutRequest,
  OTPResponse,
  RefreshRequest,
  RegisterRequest,
  RegisterResponse,
  SendOTPRequest,
  UsernameCheckResponse,
  VerifyOTPRequest,
} from "../types/auth";

export const authService = {
  async sendPhoneOtp(payload: { country_code: string; phone: string }) {
    const { data } = await api.post("/auth/phone/send", payload);
    return data;
  },
  async verifyPhoneOtp(payload: { country_code: string; phone: string; code: string }) {
    const { data } = await api.post("/auth/phone/verify", payload);
    return data;
  },
  async linkPhone(payload: { country_code: string; phone: string; code: string }) {
    const { data } = await api.post("/auth/phone/link", payload);
    return data;
  },
  async checkUsername(username: string): Promise<UsernameCheckResponse> {
    const { data } = await api.get<UsernameCheckResponse>("/auth/check-username", {
      params: { username },
    });
    return data;
  },

  async sendOtp(payload: SendOTPRequest): Promise<OTPResponse> {
    const { data } = await api.post<OTPResponse>("/auth/send-otp", payload);
    return data;
  },

  async verifyOtp(payload: VerifyOTPRequest): Promise<OTPResponse> {
    const { data } = await api.post<OTPResponse>("/auth/verify-otp", payload);
    return data;
  },

  async register(payload: RegisterRequest): Promise<RegisterResponse> {
    const { data } = await api.post<RegisterResponse>("/auth/register", payload);
    return data;
  },

  async login(payload: LoginRequest): Promise<AuthResponse> {
    const { data } = await api.post<AuthResponse>("/auth/login", payload);
    return data;
  },

  async refresh(
    payload: RefreshRequest
  ): Promise<{ access_token: string; token_type: string; expires_in: number }> {
    const { data } = await api.post("/auth/refresh", payload);
    return data;
  },

  async logout(payload: LogoutRequest): Promise<{ message: string }> {
    const { data } = await api.post<{ message: string }>("/auth/logout", payload);
    return data;
  },

  async forgotPassword(email: string) {
    const { data } = await api.post("/auth/forgot-password", { email });
    return data;
  },

  async verifyForgotPasswordOtp(email: string, otp: string) {
    const { data } = await api.post("/auth/forgot-password/verify-otp", { email, otp });
    return data;
  },

  async resetPassword(payload: {
    email: string;
    reset_token: string;
    new_password: string;
    confirm_password: string;
  }) {
    const { data } = await api.post("/auth/reset-password", payload);
    return data;
  },

  async initiateRecovery(identifier: string) {
    const { data } = await api.post("/auth/recovery/initiate", { identifier });
    return data;
  },

  async verifyRecovery(payload: {
    recovery_id: string;
    email_code: string;
    security_answer?: string;
    recovery_code?: string;
  }) {
    const { data } = await api.post("/auth/recovery/verify", payload);
    return data;
  },

  async completeRecovery(payload: {
    recovery_token: string;
    new_password?: string;
    confirm_password?: string;
    unlock_only?: boolean;
  }) {
    const { data } = await api.post("/auth/recovery/complete", payload);
    return data;
  },
};
