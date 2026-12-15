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
};
