import { createContext, ReactNode, useCallback, useContext, useEffect, useState } from "react";
import { api, tokenStore, type User } from "./api";

interface AuthState {
  user: User | null;
  ready: boolean;
  login: (username: string, password: string) => Promise<void>;
  register: (username: string, password: string, email: string) => Promise<void>;
  logout: () => void;
  setUser: (u: User) => void;
  changePassword: (current: string, next: string) => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);

  const logout = useCallback(() => {
    tokenStore.set(null);
    setUser(null);
  }, []);

  useEffect(() => {
    // 重新整理頁面時，用保存的 token 取回使用者
    if (tokenStore.get()) {
      api.me().then(setUser).catch(logout).finally(() => setReady(true));
    } else {
      setReady(true);
    }
    const onLogout = () => setUser(null);
    window.addEventListener("auth:logout", onLogout);
    return () => window.removeEventListener("auth:logout", onLogout);
  }, [logout]);

  const login = async (username: string, password: string) => {
    const res = await api.login(username, password);
    tokenStore.set(res.access_token);
    setUser(res.user);
  };

  const register = async (username: string, password: string, email: string) => {
    const res = await api.register(username, password, email);
    tokenStore.set(res.access_token);
    setUser(res.user);
  };

  // 改密碼後舊 token 全部失效：換成回傳的新 token，目前的裝置維持登入
  const changePassword = async (current: string, next: string) => {
    const res = await api.changePassword(current, next);
    tokenStore.set(res.access_token);
    setUser(res.user);
  };

  return (
    <AuthContext.Provider value={{ user, ready, login, register, logout, setUser, changePassword }}>{children}</AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
