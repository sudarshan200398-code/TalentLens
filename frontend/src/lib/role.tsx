import { createContext, useContext, useState, ReactNode } from "react";
import { Role, getApiRole, setApiRole } from "./api";

const RoleCtx = createContext<{ role: Role; setRole: (r: Role) => void }>({ role: "recruiter", setRole: () => {} });

export function RoleProvider({ children }: { children: ReactNode }) {
  const [role, setRoleState] = useState<Role>(getApiRole());
  const setRole = (r: Role) => { setApiRole(r); setRoleState(r); };
  return <RoleCtx.Provider value={{ role, setRole }}>{children}</RoleCtx.Provider>;
}
export const useRole = () => useContext(RoleCtx);

export const can = {
  write: (r: Role) => r === "recruiter" || r === "hr_admin",
  upload: (r: Role) => r === "recruiter" || r === "hr_admin",
  match: (r: Role) => r !== "viewer",
  approve: (r: Role) => r === "hr_admin",
};
