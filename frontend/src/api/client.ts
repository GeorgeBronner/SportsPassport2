import axios from 'axios';

// Admin imports and syncs run for minutes; everything else should fail fast
// rather than leave the UI spinning on a backend that has stopped answering.
export const DEFAULT_TIMEOUT_MS = 30_000;
export const LONG_TIMEOUT_MS = 10 * 60_000;

// Create axios instance with base configuration
const apiClient = axios.create({
  baseURL: '/api',
  timeout: DEFAULT_TIMEOUT_MS,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Request interceptor to add JWT token
apiClient.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('access_token');
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => {
    return Promise.reject(error);
  }
);

// A 401 for bad credentials or a wrong current password is an expected outcome
// the calling component handles, not a reason to log out and redirect. Any
// other 401 from the change-password endpoint means the session was revoked.
const isCredentialError = (url: string, detail: unknown) =>
  url.includes('/auth/login') ||
  (url.includes('/auth/password') && detail === 'Current password is incorrect');

// While a password change is in flight, the server may already have revoked the
// current token without the replacement having arrived. A 401 on any other
// request waits for it before deciding whether the session is really over.
let passwordChange: Promise<unknown> = Promise.resolve();
export const holdLogoutUntil = (change: Promise<unknown>) => {
  passwordChange = change.catch(() => {});
};

// Response interceptor for error handling
apiClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    const url = error.config?.url || '';
    if (error.response?.status === 401 && !url.includes('/auth/password')) {
      await passwordChange;
    }
    // A late 401 for a token that has since been replaced (a password change
    // issues a new one) must not throw away the replacement.
    const token = localStorage.getItem('access_token');
    const isStale = token !== null && error.config?.headers?.Authorization !== `Bearer ${token}`;
    if (
      error.response?.status === 401 &&
      !isStale &&
      !isCredentialError(url, error.response.data?.detail)
    ) {
      // Token expired or invalid, clear storage and redirect to login
      localStorage.removeItem('access_token');
      localStorage.removeItem('user');
      window.location.href = '/login';
    }
    return Promise.reject(error);
  }
);

export default apiClient;
