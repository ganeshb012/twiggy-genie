import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Loader2 } from "lucide-react";
import { Alert } from "../components/ui/Alert";
import { Button } from "../components/ui/Button";
import { api, ApiError } from "../lib/apiClient";

export function JoinGroupPage() {
  const { token } = useParams<{ token: string }>();
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!token) {
      setError("Invalid group invite link.");
      return;
    }
    let cancelled = false;
    api.groups
      .join(token)
      .then((group) => {
        if (cancelled) return;
        navigate(`/groups/${group.group_id}`, { replace: true });
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(
          err instanceof ApiError
            ? err.message
            : "Could not join this group order. The link may have expired or been revoked."
        );
      });
    return () => {
      cancelled = true;
    };
  }, [navigate, token]);

  return (
    <div className="min-h-screen bg-canvas flex items-center justify-center p-6">
      <div className="w-full max-w-[440px] rounded-xl bg-surface border border-border p-6 space-y-4 text-center shadow-subtle">
        {!error ? (
          <>
            <Loader2 className="h-6 w-6 animate-spin text-forest mx-auto" aria-hidden="true" />
            <h1 className="font-serif text-[24px] text-ink font-normal">
              Joining group order…
            </h1>
            <p className="text-[13.5px] text-ink-secondary">
              Please wait while we connect you to your group session.
            </p>
          </>
        ) : (
          <>
            <Alert variant="error" title="Could not join group">
              {error}
            </Alert>
            <Button variant="secondary" onClick={() => navigate("/")}>
              Back to Twiggy Genie
            </Button>
          </>
        )}
      </div>
    </div>
  );
}
