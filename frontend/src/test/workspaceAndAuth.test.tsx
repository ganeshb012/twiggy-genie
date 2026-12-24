import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ProtectedRoute } from "../components/auth/ProtectedRoute";
import { AuthProvider } from "../context/AuthContext";
import { WorkspacePage } from "../pages/WorkspacePage";
import { setStoredToken } from "../lib/apiClient";

const profilePayload = {
  user_id: "u1",
  name: "Meera Nair",
  email: "meera@example.com",
  city: "Bengaluru",
  address: null,
  latitude: null,
  longitude: null,
  diet: "veg",
  allergens: [],
  default_budget: "500.00",
  is_eval: false,
};

describe("Authentication and conversation switching", () => {
  afterEach(() => {
    setStoredToken(null);
    vi.restoreAllMocks();
  });

  it("redirects unauthenticated users from protected workspace to /login", () => {
    setStoredToken(null);
    render(
      <AuthProvider>
        <MemoryRouter initialEntries={["/"]}>
          <Routes>
            <Route path="/login" element={<div>Login Screen</div>} />
            <Route
              path="/"
              element={
                <ProtectedRoute>
                  <div>Secret Workspace</div>
                </ProtectedRoute>
              }
            />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    expect(screen.getByText("Login Screen")).toBeInTheDocument();
  });

  it("loads saved conversations and switches between them", async () => {
    setStoredToken("valid-test-token");
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/api/profile")) {
          return new Response(JSON.stringify(profilePayload), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.includes("/api/conversations?")) {
          return new Response(
            JSON.stringify({
              items: [
                {
                  id: "conv-1",
                  title: "Lunch in Bengaluru",
                  created_at: "2026-12-25T00:00:00Z",
                  updated_at: "2026-12-25T00:00:00Z",
                  message_count: 2,
                },
              ],
              total: 1,
              page: 1,
              page_size: 40,
              total_pages: 1,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        if (url.includes("/api/conversations/conv-1")) {
          return new Response(
            JSON.stringify({
              id: "conv-1",
              title: "Lunch in Bengaluru",
              created_at: "2026-12-25T00:00:00Z",
              updated_at: "2026-12-25T00:00:00Z",
              messages: [
                {
                  id: "m1",
                  sequence_num: 1,
                  role: "user",
                  content: "Show veg south indian",
                  metadata: null,
                  created_at: "2026-12-25T00:00:00Z",
                },
                {
                  id: "m2",
                  sequence_num: 2,
                  role: "assistant",
                  content: "Found two open restaurants.",
                  metadata: null,
                  created_at: "2026-12-25T00:00:05Z",
                },
              ],
              total_messages: 2,
              page: 1,
              page_size: 100,
              total_pages: 1,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        return new Response("Not found", { status: 404 });
      })
    );

    render(
      <AuthProvider>
        <MemoryRouter initialEntries={["/"]}>
          <Routes>
            <Route path="/" element={<WorkspacePage />} />
            <Route path="/conversations/:conversationId" element={<WorkspacePage />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Lunch in Bengaluru")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText("Lunch in Bengaluru"));

    await waitFor(() => {
      expect(screen.getByText("Show veg south indian")).toBeInTheDocument();
      expect(screen.getByText("Found two open restaurants.")).toBeInTheDocument();
    });
  });
});
