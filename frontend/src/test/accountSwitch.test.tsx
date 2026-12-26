import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { getSafeRedirectPath } from "../lib/formInputs";
import { ProtectedRoute } from "../components/auth/ProtectedRoute";
import { LoginPage } from "../pages/LoginPage";

let mockAuthState = {
  isAuthenticated: false,
  isInitializing: false,
  sessionExpired: false,
  clearSessionExpired: vi.fn(),
  login: vi.fn(),
  register: vi.fn(),
};

vi.mock("../context/AuthContext", () => ({
  useAuth: () => mockAuthState,
}));

function LocationEcho({ label }: { label: string }) {
  const loc = useLocation();
  return <div data-testid={label}>{loc.pathname}</div>;
}

describe("getSafeRedirectPath account-switching protection", () => {
  it("allows only group invitation links and resets old conversations/private routes to /", () => {
    expect(getSafeRedirectPath({ from: { pathname: "/groups/join/tok_123" } })).toBe(
      "/groups/join/tok_123"
    );
    expect(getSafeRedirectPath({ from: { pathname: "/conversations/conv-user-a" } })).toBe("/");
    expect(getSafeRedirectPath({ from: { pathname: "/orders" } })).toBe("/");
    expect(getSafeRedirectPath({ from: { pathname: "/profile" } })).toBe("/");
    expect(getSafeRedirectPath({ from: { pathname: "/groups/g-123" } })).toBe("/");
    expect(getSafeRedirectPath({ from: { pathname: "//evil.com" } })).toBe("/");
    expect(getSafeRedirectPath({ from: { pathname: "https://evil.com" } })).toBe("/");
  });
});

describe("ProtectedRoute & LoginPage account switching", () => {
  beforeEach(() => {
    mockAuthState = {
      isAuthenticated: false,
      isInitializing: false,
      sessionExpired: false,
      clearSessionExpired: vi.fn(),
      login: vi.fn().mockImplementation(async () => {
        mockAuthState.isAuthenticated = true;
      }),
      register: vi.fn(),
    };
  });

  it("drops previous user's /conversations/:id on logout/login and lands on /", async () => {
    render(
      <MemoryRouter initialEntries={["/conversations/conv-user-a"]}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route
            path="/"
            element={
              <ProtectedRoute>
                <LocationEcho label="welcome" />
              </ProtectedRoute>
            }
          />
          <Route
            path="/conversations/:conversationId"
            element={
              <ProtectedRoute>
                <LocationEcho label="conv" />
              </ProtectedRoute>
            }
          />
        </Routes>
      </MemoryRouter>
    );

    // Unauthenticated access to previous user's conversation redirects to /login
    expect(screen.getByRole("heading", { name: /sign in/i })).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/email address/i), {
      target: { value: "userb@example.com" },
    });
    fireEvent.change(screen.getByLabelText(/^password/i), {
      target: { value: "TestPass#12345" },
    });
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));

    await waitFor(() => expect(mockAuthState.login).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.getByTestId("welcome")).toHaveTextContent("/"));
    expect(screen.queryByTestId("conv")).not.toBeInTheDocument();
  });

  it("preserves valid conversation navigation for an already authenticated user", () => {
    mockAuthState.isAuthenticated = true;

    render(
      <MemoryRouter initialEntries={["/conversations/conv-user-b"]}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route
            path="/conversations/:conversationId"
            element={
              <ProtectedRoute>
                <LocationEcho label="conv" />
              </ProtectedRoute>
            }
          />
        </Routes>
      </MemoryRouter>
    );

    expect(screen.getByTestId("conv")).toHaveTextContent("/conversations/conv-user-b");
  });

  it("preserves /groups/join/:token invite redirect through login", async () => {
    render(
      <MemoryRouter initialEntries={["/groups/join/tok_invite_xyz"]}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route
            path="/"
            element={
              <ProtectedRoute>
                <LocationEcho label="welcome" />
              </ProtectedRoute>
            }
          />
          <Route
            path="/groups/join/:token"
            element={
              <ProtectedRoute>
                <LocationEcho label="invite" />
              </ProtectedRoute>
            }
          />
        </Routes>
      </MemoryRouter>
    );

    expect(screen.getByRole("heading", { name: /sign in/i })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/email address/i), {
      target: { value: "friend@example.com" },
    });
    fireEvent.change(screen.getByLabelText(/^password/i), {
      target: { value: "TestPass#12345" },
    });
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));

    await waitFor(() => expect(mockAuthState.login).toHaveBeenCalledTimes(1));
    await waitFor(() =>
      expect(screen.getByTestId("invite")).toHaveTextContent("/groups/join/tok_invite_xyz")
    );
  });
});
