import { Navigate, useLocation } from "react-router-dom";
import type { ReactNode } from "react";
import { useAuth } from "../../context/AuthContext";
import { BrandMark } from "../ui/BrandMark";

export function ProtectedRoute({ children }: { children: ReactNode }) {
  const { isAuthenticated, isInitializing } = useAuth();
  const location = useLocation();

  if (isInitializing) {
    return (
      <div className="min-h-screen bg-canvas flex flex-col items-center justify-center gap-4 px-4">
        <BrandMark />
        <p className="text-[13px] text-ink-secondary">Restoring your workspace…</p>
      </div>
    );
  }

  if (!isAuthenticated) {
    const isGroupInvite = /^\/groups\/join\/[^/]+$/.test(location.pathname);
    return (
      <Navigate
        to="/login"
        state={isGroupInvite ? { from: location } : undefined}
        replace
      />
    );
  }

  return <>{children}</>;
}
