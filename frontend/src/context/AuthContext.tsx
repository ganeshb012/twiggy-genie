import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import {
  api,
  ApiError,
  getStoredToken,
  setStoredToken,
  setUnauthorizedHandler,
} from "../lib/apiClient";
import type {
  LoginRequest,
  ProfileResponse,
  ProfileUpdateRequest,
  RegisterRequest,
} from "../types/api";

interface AuthContextValue {
  token: string | null;
  profile: ProfileResponse | null;
  isAuthenticated: boolean;
  isInitializing: boolean;
  sessionExpired: boolean;
  clearSessionExpired: () => void;
  login: (payload: LoginRequest) => Promise<ProfileResponse>;
  register: (payload: RegisterRequest) => Promise<ProfileResponse>;
  logout: () => void;
  refreshProfile: () => Promise<ProfileResponse>;
  updateProfile: (payload: ProfileUpdateRequest) => Promise<ProfileResponse>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() => getStoredToken());
  const [profile, setProfile] = useState<ProfileResponse | null>(null);
  const [isInitializing, setIsInitializing] = useState<boolean>(() =>
    Boolean(getStoredToken())
  );
  const [sessionExpired, setSessionExpired] = useState(false);

  const handleSessionExpiry = useCallback(() => {
    setStoredToken(null);
    setToken(null);
    setProfile(null);
    setSessionExpired(true);
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(handleSessionExpiry);
    return () => setUnauthorizedHandler(null);
  }, [handleSessionExpiry]);

  useEffect(() => {
    let active = true;
    const initialToken = getStoredToken();
    if (!initialToken) {
      setIsInitializing(false);
      return;
    }

    api.profile
      .get()
      .then((loadedProfile) => {
        if (!active) return;
        setProfile(loadedProfile);
        setToken(initialToken);
      })
      .catch((error: unknown) => {
        if (!active) return;
        if (error instanceof ApiError && error.status === 401) {
          handleSessionExpiry();
        } else {
          // Keep token if network is temporarily unreachable; user can retry
          setProfile(null);
        }
      })
      .finally(() => {
        if (active) {
          setIsInitializing(false);
        }
      });

    return () => {
      active = false;
    };
  }, [handleSessionExpiry]);

  const login = useCallback(async (payload: LoginRequest) => {
    const response = await api.auth.login(payload);
    setStoredToken(response.access_token);
    setToken(response.access_token);
    setProfile(response.profile);
    setSessionExpired(false);
    return response.profile;
  }, []);

  const register = useCallback(async (payload: RegisterRequest) => {
    const response = await api.auth.register(payload);
    setStoredToken(response.access_token);
    setToken(response.access_token);
    setProfile(response.profile);
    setSessionExpired(false);
    return response.profile;
  }, []);

  const logout = useCallback(() => {
    setStoredToken(null);
    setToken(null);
    setProfile(null);
    setSessionExpired(false);
  }, []);

  const refreshProfile = useCallback(async () => {
    const loaded = await api.profile.get();
    setProfile(loaded);
    return loaded;
  }, []);

  const updateProfile = useCallback(async (payload: ProfileUpdateRequest) => {
    const updated = await api.profile.update(payload);
    setProfile(updated);
    return updated;
  }, []);

  const clearSessionExpired = useCallback(() => {
    setSessionExpired(false);
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      token,
      profile,
      isAuthenticated: Boolean(token && profile),
      isInitializing,
      sessionExpired,
      clearSessionExpired,
      login,
      register,
      logout,
      refreshProfile,
      updateProfile,
    }),
    [
      token,
      profile,
      isInitializing,
      sessionExpired,
      clearSessionExpired,
      login,
      register,
      logout,
      refreshProfile,
      updateProfile,
    ]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within an AuthProvider.");
  }
  return ctx;
}
