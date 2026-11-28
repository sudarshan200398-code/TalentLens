import { createContext, ReactNode, useCallback, useContext, useEffect, useState } from "react";
import { AUTH_EXPIRED, authApi, Role, User } from "./api";

interface AuthState {
  user: User | null;
  role: Role;
  checking: boolean;
  expired: boolean;
  signIn: (email: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
}

const AuthCtx = createContext<AuthState>({
  user: null, role: "viewer", checking: true, expired: false, signIn: async () => {}, signOut: async () => {},
});

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(true);
  const [expired, setExpired] = useState(false);

  useEffect(() => {
    authApi.me().then(setUser).catch(() => setUser(null)).finally(() => setChecking(false));
    const onExpired = () => { setUser((u) => { if (u) setExpired(true); return null; }); };
    window.addEventListener(AUTH_EXPIRED, onExpired);
    return () => window.removeEventListener(AUTH_EXPIRED, onExpired);
  }, []);

  const signIn = useCallback(async (email: string, password: string) => {
    const r = await authApi.login(email, password);
    setExpired(false);
    setUser(r.user);
  }, []);

  const signOut = useCallback(async () => {
    try { await authApi.logout(); } finally { setExpired(false); setUser(null); }
  }, []);

  return <AuthCtx.Provider value={{ user, role: user?.role ?? "viewer", checking, expired, signIn, signOut }}>{children}</AuthCtx.Provider>;
}

export const useAuth = () => useContext(AuthCtx);
/** Pages only need the signed-in role; kept as its own hook so RBAC checks read naturally. */
export const useRole = () => { const { role, user } = useAuth(); return { role, user }; };

export const can = {
  write: (r: Role) => r === "recruiter" || r === "hr_admin",
  upload: (r: Role) => r === "recruiter" || r === "hr_admin",
  match: (r: Role) => r !== "viewer",
  approve: (r: Role) => r === "hr_admin",
};
