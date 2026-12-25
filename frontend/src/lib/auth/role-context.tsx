"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import {
  api,
  AuthMeResponse,
  clearStoredToken,
  getStoredToken,
  UserRole,
} from "@/lib/api/client";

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

interface RoleContextValue {
  role: UserRole;
  isAuthenticated: boolean;
  ready: boolean;
  actor: AuthMeResponse | null;
  signIn: (username: string, password: string) => Promise<AuthMeResponse>;
  signOut: () => Promise<void>;
  hasPermission: (perm: string) => boolean;
}

const RoleContext = createContext<RoleContextValue>({
  role: "officer",
  isAuthenticated: false,
  ready: false,
  actor: null,
  signIn: async () => {
    throw new Error("RoleProvider is not mounted");
  },
  signOut: async () => {},
  hasPermission: () => false,
});

export function RoleProvider({ children }: { children: React.ReactNode }) {
  const [role, setRoleState] = useState<UserRole>("officer");
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [ready, setReady] = useState(false);
  const [actor, setActor] = useState<AuthMeResponse | null>(null);

  const resetSession = useCallback(() => {
    clearStoredToken();
    setActor(null);
    setIsAuthenticated(false);
  }, []);

  useEffect(() => {
    let cancelled = false;
    const restore = async () => {
      const token = getStoredToken();
      if (!token) {
        if (!cancelled) setReady(true);
        return;
      }
      try {
        const me = await api.getMe();
        if (cancelled) return;
        setActor(me);
        setRoleState(me.role);
        setIsAuthenticated(true);
      } catch {
        if (!cancelled) resetSession();
      } finally {
        if (!cancelled) setReady(true);
      }
    };
    void restore();

    const onExpired = () => {
      resetSession();
      setReady(true);
    };
    window.addEventListener("starr-auth-expired", onExpired);
    return () => {
      cancelled = true;
      window.removeEventListener("starr-auth-expired", onExpired);
    };
  }, [resetSession]);

  const signIn = async (username: string, password: string): Promise<AuthMeResponse> => {
    const response = await api.login(username, password);
    const me: AuthMeResponse = {
      user_id: response.user_id,
      username: response.username,
      role: response.role,
      tenant_id: response.tenant_id,
      permissions: response.permissions,
    };
    setActor(me);
    setRoleState(me.role);
    setIsAuthenticated(true);
    setReady(true);
    return me;
  };

  const signOut = async () => {
    await api.logout();
    resetSession();
  };

  const hasPermission = useCallback(
    (perm: string): boolean => {
      return actor?.permissions.includes(perm) ?? false;
    },
    [actor]
  );

  return (
    <RoleContext.Provider
      value={{ role, isAuthenticated, ready, actor, signIn, signOut, hasPermission }}
    >
      {children}
    </RoleContext.Provider>
  );
}

export function useRole() {
  return useContext(RoleContext);
}
