"use client";

import { createContext, useContext, useEffect, useState } from "react";
import { api, AuthMeResponse, setActiveClientRole, UserRole } from "@/lib/api/client";

export const ROLE_LABELS: Record<UserRole, string> = {
  officer: "Claims Officer",
  senior_reviewer: "Senior Reviewer",
  ops_manager: "Operations Manager",
  integration_admin: "Integration Admin",
  auditor: "Compliance Auditor",
};

export const ROLE_DEFAULT_ROUTE: Record<UserRole, string> = {
  officer: "/dashboard",
  senior_reviewer: "/dashboard",
  ops_manager: "/dashboard",
  integration_admin: "/settings/integrations",
  auditor: "/audit",
};

const DEFAULT_PERMS: Record<UserRole, string[]> = {
  officer: ["claims:read", "claims:create", "claims:decide", "fraud:review", "policies:read"],
  senior_reviewer: [
    "claims:read",
    "claims:create",
    "claims:decide",
    "claims:override",
    "fraud:review",
    "audit:read",
    "policies:read",
  ],
  ops_manager: ["claims:read", "claims:create", "metrics:read", "audit:read", "policies:read"],
  integration_admin: ["soap:read", "soap:retry", "metrics:read"],
  auditor: ["claims:read", "audit:read", "policies:read", "metrics:read"],
};

interface RoleContextValue {
  role: UserRole;
  isAuthenticated: boolean;
  ready: boolean;
  actor: AuthMeResponse | null;
  signInAs: (role: UserRole) => void;
  signOut: () => void;
  hasPermission: (perm: string) => boolean;
}

const RoleContext = createContext<RoleContextValue>({
  role: "officer",
  isAuthenticated: false,
  ready: false,
  actor: null,
  signInAs: () => {},
  signOut: () => {},
  hasPermission: () => false,
});

export function RoleProvider({ children }: { children: React.ReactNode }) {
  const [role, setRoleState] = useState<UserRole>("officer");
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [ready, setReady] = useState(false);
  const [actor, setActor] = useState<AuthMeResponse | null>(null);

  useEffect(() => {
    const saved = window.sessionStorage.getItem("starr_role") as UserRole | null;
    if (saved && saved in ROLE_LABELS) {
      setActiveClientRole(saved);
      setRoleState(saved);
      setIsAuthenticated(true);
    }
    setReady(true);
  }, []);

  useEffect(() => {
    if (!isAuthenticated) return;
    setActiveClientRole(role);
    api
      .getMe()
      .then(setActor)
      .catch(() =>
        setActor({
          user_id: `usr-${role}`,
          username: role,
          role,
          tenant_id: "starr-default",
          permissions: DEFAULT_PERMS[role],
        })
      );
  }, [role, isAuthenticated]);

  const signInAs = (next: UserRole) => {
    setActiveClientRole(next);
    setRoleState(next);
    setIsAuthenticated(true);
    window.sessionStorage.setItem("starr_role", next);
  };

  const signOut = () => {
    setIsAuthenticated(false);
    setActor(null);
    window.sessionStorage.removeItem("starr_role");
  };

  const hasPermission = (perm: string) => {
    const perms = actor?.permissions ?? DEFAULT_PERMS[role];
    return perms.includes(perm);
  };

  return (
    <RoleContext.Provider
      value={{ role, isAuthenticated, ready, actor, signInAs, signOut, hasPermission }}
    >
      {children}
    </RoleContext.Provider>
  );
}

export function useRole() {
  return useContext(RoleContext);
}
