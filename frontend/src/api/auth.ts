import apiClient, { holdLogoutUntil } from './client';
import type { User, UserCreate, Token } from '../types/api';

export const authApi = {
  // Register new user
  register: async (data: UserCreate): Promise<User> => {
    const response = await apiClient.post<User>('/auth/register', data);
    return response.data;
  },

  // Login with email and password
  login: async (email: string, password: string): Promise<Token> => {
    const formData = new URLSearchParams();
    formData.append('username', email);
    formData.append('password', password);

    const response = await apiClient.post<Token>('/auth/login', formData, {
      headers: {
        'Content-Type': 'application/x-www-form-urlencoded',
      },
    });
    return response.data;
  },

  // Get current user
  getCurrentUser: async (): Promise<User> => {
    const response = await apiClient.get<User>('/auth/me');
    return response.data;
  },

  // Change password for the current user. This revokes every existing token,
  // including this one, so store the replacement the server sends back.
  changePassword: async (currentPassword: string, newPassword: string): Promise<void> => {
    const change = apiClient
      .put<Token>('/auth/password', {
        current_password: currentPassword,
        new_password: newPassword,
      })
      .then((response) => {
        localStorage.setItem('access_token', response.data.access_token);
      });
    holdLogoutUntil(change);
    await change;
  },

  // Request a password reset email
  forgotPassword: async (email: string): Promise<void> => {
    await apiClient.post('/auth/forgot-password', { email });
  },

  // Redeem a password reset token
  resetPassword: async (token: string, newPassword: string): Promise<void> => {
    await apiClient.post('/auth/reset-password', { token, new_password: newPassword });
  },
};
