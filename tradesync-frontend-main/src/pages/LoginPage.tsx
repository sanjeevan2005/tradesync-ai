import { useState } from "react";
import { useAuth } from "@/lib/auth-context";
import { useNavigate } from "react-router-dom";
import { Mail, ArrowRight, Globe, Shield, Zap, Box, BarChart3, Lock, AlertCircle } from "lucide-react";

const features = [
  { icon: Zap, title: "AI-Powered Extraction", desc: "Automated invoice parsing with 99.2% accuracy across 40+ document formats" },
  { icon: Shield, title: "Pre-Clearance Engine", desc: "Validate shipments before they reach customs — reduce delays by 73%" },
  { icon: Globe, title: "Multi-Corridor Support", desc: "Import, export, and domestic trade flows across 120+ countries" },
  { icon: BarChart3, title: "Real-Time Analytics", desc: "Live dashboards with shipment tracking, risk scoring, and compliance monitoring" },
];

const stats = [
  { value: "2.4M+", label: "Shipments processed" },
  { value: "99.2%", label: "Extraction accuracy" },
  { value: "73%", label: "Faster clearance" },
];

const presets = [
  { label: "Client Demo", email: "client.demo@example.com", password: "client123", role: "client" as const },
  { label: "Alpha Exports", email: "alpha.exports@example.com", password: "client123", role: "client" as const },
  { label: "Logistics Agent", email: "logistics.ops@tradesync.local", password: "logistics123", role: "agent" as const },
];

const LoginPage = () => {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<"client" | "agent">("client");
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [emailFocused, setEmailFocused] = useState(false);
  const [passFocused, setPassFocused] = useState(false);
  const { login } = useAuth();
  const navigate = useNavigate();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!email.trim() || !password.trim()) return;
    setError("");
    setIsLoading(true);
    try {
      await login(email.trim(), password, role);
      navigate(role === "agent" ? "/agent" : "/dashboard");
    } catch (err: any) {
      setError(err.message || "Login failed. Check your credentials.");
    } finally {
      setIsLoading(false);
    }
  };

  const handlePreset = async (preset: typeof presets[0]) => {
    setEmail(preset.email);
    setPassword(preset.password);
    setRole(preset.role);
    setError("");
    setIsLoading(true);
    try {
      await login(preset.email, preset.password, preset.role);
      navigate(preset.role === "agent" ? "/agent" : "/dashboard");
    } catch (err: any) {
      setError(err.message || "Login failed.");
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex">
      {/* Left branded panel */}
      <div className="hidden lg:flex lg:w-[520px] xl:w-[560px] bg-primary flex-col justify-between p-10 relative overflow-hidden">
        <div className="absolute inset-0 opacity-[0.03]" style={{
          backgroundImage: `url("data:image/svg+xml,%3Csvg width='40' height='40' viewBox='0 0 40 40' xmlns='http://www.w3.org/2000/svg'%3E%3Cg fill='%23ffffff' fill-opacity='1'%3E%3Cpath d='M0 0h1v1H0V0zm20 20h1v1h-1V20z'/%3E%3C/g%3E%3C/svg%3E")`,
        }} />

        <div className="relative z-10">
          <div className="flex items-center gap-3 mb-2">
            <div className="h-10 w-10 rounded-xl bg-accent flex items-center justify-center">
              <Box className="h-5 w-5 text-accent-foreground" />
            </div>
            <div>
              <span className="text-lg font-bold text-primary-foreground tracking-tight block">TradeSync AI</span>
              <span className="text-[10px] text-primary-foreground/40 uppercase tracking-[0.2em]">Enterprise Platform</span>
            </div>
          </div>
        </div>

        <div className="relative z-10 space-y-10">
          <div>
            <h2 className="text-[28px] font-display font-bold text-primary-foreground leading-tight mb-4">
              Autonomous Pre-Clearance<br />for Global Trade
            </h2>
            <p className="text-sm text-primary-foreground/50 leading-relaxed max-w-md">
              AI-powered logistics automation that processes invoices, validates shipment data, and accelerates customs pre-clearance — all through email integration.
            </p>
          </div>

          <div className="flex gap-8">
            {stats.map((s) => (
              <div key={s.label}>
                <p className="text-2xl font-bold text-accent">{s.value}</p>
                <p className="text-[11px] text-primary-foreground/40 mt-0.5">{s.label}</p>
              </div>
            ))}
          </div>

          <div className="space-y-4">
            {features.map((f) => (
              <div key={f.title} className="flex gap-4">
                <div className="h-9 w-9 rounded-lg bg-primary-foreground/[0.06] flex items-center justify-center flex-shrink-0 mt-0.5">
                  <f.icon className="h-4 w-4 text-accent" />
                </div>
                <div>
                  <p className="text-sm font-medium text-primary-foreground">{f.title}</p>
                  <p className="text-xs text-primary-foreground/40 mt-0.5 leading-relaxed">{f.desc}</p>
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="relative z-10 flex items-center justify-between">
          <p className="text-[11px] text-primary-foreground/25">
            &copy; 2026 TradeSync AI &middot; Enterprise Logistics Platform
          </p>
          <div className="flex items-center gap-4 text-[11px] text-primary-foreground/25">
            <span>Privacy</span>
            <span>Terms</span>
            <span>Security</span>
          </div>
        </div>
      </div>

      {/* Right form panel */}
      <div className="flex-1 flex items-center justify-center bg-background p-6">
        <div className="w-full max-w-sm">
          <div className="lg:hidden flex items-center gap-3 mb-10 justify-center">
            <div className="h-10 w-10 rounded-xl bg-primary flex items-center justify-center">
              <Box className="h-5 w-5 text-primary-foreground" />
            </div>
            <span className="text-lg font-bold text-foreground tracking-tight">TradeSync AI</span>
          </div>

          <div className="mb-8">
            <h1 className="text-xl font-bold text-foreground tracking-tight">Welcome back</h1>
            <p className="text-sm text-muted-foreground mt-1.5">
              Sign in to your TradeSync AI account
            </p>
          </div>

          {/* Role toggle */}
          <div className="flex gap-2 mb-5">
            <button
              type="button"
              onClick={() => setRole("client")}
              className={`flex-1 py-2 text-sm font-medium rounded-lg border-2 transition-all ${
                role === "client"
                  ? "bg-primary text-primary-foreground border-primary"
                  : "bg-background text-muted-foreground border-border hover:border-foreground/20"
              }`}
            >
              Client
            </button>
            <button
              type="button"
              onClick={() => setRole("agent")}
              className={`flex-1 py-2 text-sm font-medium rounded-lg border-2 transition-all ${
                role === "agent"
                  ? "bg-primary text-primary-foreground border-primary"
                  : "bg-background text-muted-foreground border-border hover:border-foreground/20"
              }`}
            >
              Logistics Agent
            </button>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label htmlFor="email" className="block text-sm font-medium text-foreground mb-1.5">
                Email address
              </label>
              <div className={`relative rounded-lg border-2 transition-all ${emailFocused ? 'border-accent shadow-sm shadow-accent/10' : 'border-input'}`}>
                <Mail className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
                <input
                  id="email"
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  onFocus={() => setEmailFocused(true)}
                  onBlur={() => setEmailFocused(false)}
                  placeholder="you@company.com"
                  className="w-full pl-10 pr-4 py-3 text-sm bg-transparent text-foreground placeholder:text-muted-foreground focus:outline-none rounded-lg"
                  required
                />
              </div>
            </div>

            <div>
              <label htmlFor="password" className="block text-sm font-medium text-foreground mb-1.5">
                Password
              </label>
              <div className={`relative rounded-lg border-2 transition-all ${passFocused ? 'border-accent shadow-sm shadow-accent/10' : 'border-input'}`}>
                <Lock className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
                <input
                  id="password"
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  onFocus={() => setPassFocused(true)}
                  onBlur={() => setPassFocused(false)}
                  placeholder="Enter your password"
                  className="w-full pl-10 pr-4 py-3 text-sm bg-transparent text-foreground placeholder:text-muted-foreground focus:outline-none rounded-lg"
                  required
                />
              </div>
            </div>

            {error && (
              <div className="flex items-center gap-2 p-3 rounded-lg bg-destructive/10 border border-destructive/20">
                <AlertCircle className="h-4 w-4 text-destructive flex-shrink-0" />
                <p className="text-xs text-destructive">{error}</p>
              </div>
            )}

            <button
              type="submit"
              disabled={isLoading}
              className="w-full py-3 px-4 text-sm font-semibold rounded-lg bg-accent text-accent-foreground hover:opacity-90 transition-all flex items-center justify-center gap-2 group shadow-sm disabled:opacity-60"
            >
              {isLoading ? "Signing in..." : "Continue"}
              {!isLoading && <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />}
            </button>
          </form>

          {/* Demo presets */}
          <div className="mt-6">
            <p className="text-xs text-muted-foreground mb-3 text-center">Quick demo access</p>
            <div className="grid grid-cols-3 gap-2">
              {presets.map((p) => (
                <button
                  key={p.email}
                  onClick={() => handlePreset(p)}
                  disabled={isLoading}
                  className="py-2 px-2 text-[11px] font-medium rounded-lg border border-border text-muted-foreground hover:bg-muted hover:text-foreground transition-all disabled:opacity-50"
                >
                  {p.label}
                </button>
              ))}
            </div>
          </div>

          <div className="mt-6 flex items-center justify-center gap-6 text-xs text-muted-foreground">
            <span className="flex items-center gap-1.5">
              <span className="h-1.5 w-1.5 rounded-full bg-success animate-pulse" />
              All systems operational
            </span>
            <span className="text-muted-foreground/50">v2.4.1</span>
          </div>
        </div>
      </div>
    </div>
  );
};

export default LoginPage;
