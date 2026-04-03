import React, { createContext, useContext, useState, useEffect } from "react";
import { apiLogin, apiGetMe, type PortalUser } from "./api";

type UserRole = "client" | "agent" | null;

interface AuthState {
  email: string | null;
  role: UserRole;
  displayName: string | null;
  token: string | null;
  loading: boolean;
  login: (email: string, password: string, role: "client" | "agent") => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthState>({
  email: null,
  role: null,
  displayName: null,
  token: null,
  loading: true,
  login: async () => {},
  logout: () => {},
});

export const useAuth = () => useContext(AuthContext);

function mapBackendRole(role: string): "client" | "agent" {
  return role === "logistics" ? "agent" : "client";
}

function mapFrontendRole(role: "client" | "agent"): string {
  return role === "agent" ? "logistics" : "client";
}

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [email, setEmail] = useState<string | null>(null);
  const [role, setRole] = useState<UserRole>(null);
  const [displayName, setDisplayName] = useState<string | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  // Restore session from localStorage on mount
  useEffect(() => {
    const savedToken = localStorage.getItem("tradesync_token");
    const savedUser = localStorage.getItem("tradesync_user");

    if (savedToken && savedUser) {
      try {
        const user: PortalUser = JSON.parse(savedUser);
        setToken(savedToken);
        setEmail(user.sender_email);
        setRole(mapBackendRole(user.role));
        setDisplayName(user.display_name);

        // Verify token is still valid
        apiGetMe()
          .then((res) => {
            setEmail(res.user.sender_email);
            setRole(mapBackendRole(res.user.role));
            setDisplayName(res.user.display_name);
          })
          .catch(() => {
            // Token expired, clear session
            localStorage.removeItem("tradesync_token");
            localStorage.removeItem("tradesync_user");
            setToken(null);
            setEmail(null);
            setRole(null);
            setDisplayName(null);
          })
          .finally(() => setLoading(false));
      } catch {
        localStorage.removeItem("tradesync_token");
        localStorage.removeItem("tradesync_user");
        setLoading(false);
      }
    } else {
      setLoading(false);
    }
  }, []);

  const login = async (e: string, password: string, frontendRole: "client" | "agent") => {
    const backendRole = mapFrontendRole(frontendRole);
    const res = await apiLogin(e, password, backendRole);
    localStorage.setItem("tradesync_token", res.token);
    localStorage.setItem("tradesync_user", JSON.stringify(res.user));
    setToken(res.token);
    setEmail(res.user.sender_email);
    setRole(mapBackendRole(res.user.role));
    setDisplayName(res.user.display_name);
  };

  const logout = () => {
    localStorage.removeItem("tradesync_token");
    localStorage.removeItem("tradesync_user");
    setToken(null);
    setEmail(null);
    setRole(null);
    setDisplayName(null);
  };

  return (
    <AuthContext.Provider value={{ email, role, displayName, token, loading, login, logout }}>
      {children}
    </AuthContext.Provider>
  );
};
