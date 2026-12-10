import { useState, useRef, useEffect, useMemo, useCallback } from "react";
import {
  LayoutDashboard, Bot, Users, TrendingUp, Package, FileText,
  UserCheck, BarChart3, Settings, LogOut, Bell, Search, ChevronDown,
  ArrowUpRight, ArrowDownRight, Plus, Send, Mic, Paperclip, Star,
  Download, Eye, EyeOff, Edit2, Trash2, Filter, Calendar, RefreshCw,
  ShoppingCart, DollarSign, Activity, AlertTriangle, CheckCircle,
  Clock, Mail, Phone, MapPin, Shield, Key, CreditCard, Zap,
  BarChart2, PieChart, Map, Upload, X, ChevronRight, ChevronLeft,
  Menu, Briefcase, Award, Target, Globe, Cpu, Database, Lock,
  Layers, Sliders, Moon, Sun, BookOpen, HelpCircle, ExternalLink,
  Building2, Tag, Truck, RotateCcw, MessageSquare, Sparkles,
  TrendingDown, Home, Info, Grid, List, MoreHorizontal, Check,
  Volume2, Code, Palette, Type, Square, Circle, Loader2
} from "lucide-react";
import {
  LineChart, Line, AreaChart, Area, BarChart, Bar, PieChart as RePieChart, Pie, Cell,
  XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer
} from "recharts";

import {
  api,
  Customer,
  Employee,
  Product,
  Invoice,
  DashboardStats,
  DashboardInsight,
  DashboardActivity,
  BusinessHealthData,
  ActionItem,
  ActionCenterData,
  ActionPriority,
  ActionCategory,
  SalesOverview,
  SalesForecastResult,
  ReportData,
  ProfitProduct,
  ChurnPredictionResult,
  InventoryForecastResult,
  UserSession,
  UserSettings,
  UserSettingsUpdatePayload,
  isChurnPredictionAvailable,
  isInventoryForecastAvailable,
} from "./services/api";

function getInitials(name?: string): string {
  if (!name || !name.trim()) return "U";
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 1) {
    return parts[0].length > 1 ? parts[0].slice(0, 2).toUpperCase() : parts[0].toUpperCase();
  }
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

// ─── Shared SVG Gradient Defs ──────────────────────────────────────────────────

function GradientDefs() {
  return (
    <svg width={0} height={0} style={{ position: "absolute" }}>
      <defs>
        <linearGradient id="hero-grad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="5%" stopColor="#4f46e5" stopOpacity={0.2} />
          <stop offset="95%" stopColor="#4f46e5" stopOpacity={0} />
        </linearGradient>
        <linearGradient id="dash-rev" x1="0" y1="0" x2="0" y2="1">
          <stop offset="5%" stopColor="#4f46e5" stopOpacity={0.15} />
          <stop offset="95%" stopColor="#4f46e5" stopOpacity={0} />
        </linearGradient>
        <linearGradient id="dash-exp" x1="0" y1="0" x2="0" y2="1">
          <stop offset="5%" stopColor="#8b5cf6" stopOpacity={0.1} />
          <stop offset="95%" stopColor="#8b5cf6" stopOpacity={0} />
        </linearGradient>
        <linearGradient id="sales-gr1" x1="0" y1="0" x2="0" y2="1">
          <stop offset="5%" stopColor="#4f46e5" stopOpacity={0.2} />
          <stop offset="95%" stopColor="#4f46e5" stopOpacity={0} />
        </linearGradient>
        <linearGradient id="reports-rg" x1="0" y1="0" x2="0" y2="1">
          <stop offset="5%" stopColor="#4f46e5" stopOpacity={0.15} />
          <stop offset="95%" stopColor="#4f46e5" stopOpacity={0} />
        </linearGradient>
        <linearGradient id="design-ds1" x1="0" y1="0" x2="0" y2="1">
          <stop offset="5%" stopColor="#4f46e5" stopOpacity={0.2} />
          <stop offset="95%" stopColor="#4f46e5" stopOpacity={0} />
        </linearGradient>
        <linearGradient id="profit-rev" x1="0" y1="0" x2="0" y2="1">
          <stop offset="5%" stopColor="#4f46e5" stopOpacity={0.25} />
          <stop offset="95%" stopColor="#4f46e5" stopOpacity={0} />
        </linearGradient>
        <linearGradient id="profit-pft" x1="0" y1="0" x2="0" y2="1">
          <stop offset="5%" stopColor="#10b981" stopOpacity={0.25} />
          <stop offset="95%" stopColor="#10b981" stopOpacity={0} />
        </linearGradient>
        <linearGradient id="profit-cost" x1="0" y1="0" x2="0" y2="1">
          <stop offset="5%" stopColor="#f59e0b" stopOpacity={0.2} />
          <stop offset="95%" stopColor="#f59e0b" stopOpacity={0} />
        </linearGradient>
      </defs>
    </svg>
  );
}

// ─── Types ──────────────────────────────────────────────────────────────────

type Page =
  | "landing" | "login" | "signup" | "not-found"
  | "dashboard" | "business-health" | "action-center" | "copilot" | "customers" | "sales"
  | "inventory" | "invoices" | "employees" | "reports"
  | "notifications" | "settings" | "profile" | "pricing"
  | "design-system" | "profit";

const PAGE_TO_PATH: Record<Page, string> = {
  landing: "/",
  login: "/login",
  signup: "/signup",
  "not-found": "/404",
  dashboard: "/dashboard",
  "business-health": "/business-health",
  "action-center": "/action-center",
  copilot: "/copilot",
  customers: "/customers",
  sales: "/sales",
  inventory: "/inventory",
  invoices: "/invoices",
  employees: "/employees",
  reports: "/reports",
  notifications: "/notifications",
  settings: "/settings",
  profile: "/profile",
  pricing: "/pricing",
  "design-system": "/design-system",
  profit: "/profit",
};

const PATH_TO_PAGE: Record<string, Page> = Object.entries(PAGE_TO_PATH).reduce(
  (acc, [pageKey, routePath]) => {
    acc[routePath] = pageKey as Page;
    return acc;
  },
  {} as Record<string, Page>
);

function normalizePathname(rawPathname: string): string {
  const cleaned = (rawPathname || "/").trim() || "/";
  if (cleaned.length > 1 && cleaned.endsWith("/")) {
    return cleaned.slice(0, -1).toLowerCase();
  }
  return cleaned.toLowerCase();
}

function resolvePageFromPathname(rawPathname: string): Page {
  const norm = normalizePathname(rawPathname);
  if (norm in PATH_TO_PAGE) {
    return PATH_TO_PAGE[norm];
  }
  return "not-found";
}

function isSystemDarkPreferred(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return false;
  return window.matchMedia("(prefers-color-scheme: dark)").matches;
}

function applyAppearanceToDocument(
  theme: "light" | "dark" | "system" = "light",
  accentColor: string = "#4f46e5",
  compactMode: boolean = false
) {
  if (typeof document === "undefined") return;
  const rootEl = document.documentElement;
  const useDark = theme === "dark" || (theme === "system" && isSystemDarkPreferred());
  rootEl.classList.toggle("dark", useDark);
  rootEl.style.colorScheme = useDark ? "dark" : "light";
  rootEl.style.setProperty("--primary", accentColor || "#4f46e5");
  rootEl.style.setProperty("--ring", accentColor || "#4f46e5");
  if (compactMode) {
    rootEl.setAttribute("data-compact", "true");
  } else {
    rootEl.removeAttribute("data-compact");
  }
}

function AccessibleModal({
  isOpen,
  onClose,
  labelledBy,
  maxWidthClass = "max-w-md",
  children,
}: {
  isOpen: boolean;
  onClose: () => void;
  labelledBy: string;
  maxWidthClass?: string;
  children: React.ReactNode;
}) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!isOpen) return;
    previousFocusRef.current = document.activeElement as HTMLElement | null;

    const focusTimer = window.setTimeout(() => {
      const container = dialogRef.current;
      if (!container) return;
      const focusable = container.querySelectorAll<HTMLElement>(
        'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
      );
      if (focusable.length > 0) {
        focusable[0].focus();
      } else {
        container.focus();
      }
    }, 0);

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        onClose();
        return;
      }
      if (e.key === "Tab" && dialogRef.current) {
        const focusable = Array.from(
          dialogRef.current.querySelectorAll<HTMLElement>(
            'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
          )
        );
        if (focusable.length === 0) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };

    document.addEventListener("keydown", handleKeyDown);
    return () => {
      window.clearTimeout(focusTimer);
      document.removeEventListener("keydown", handleKeyDown);
      if (previousFocusRef.current && typeof previousFocusRef.current.focus === "function") {
        previousFocusRef.current.focus();
      }
    };
  }, [isOpen, onClose]);

  if (!isOpen) return null;
  return (
    <div
      className="fixed inset-0 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4 z-50 overflow-y-auto overscroll-contain"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={labelledBy}
        tabIndex={-1}
        className={`bg-white rounded-2xl p-6 w-full ${maxWidthClass} shadow-2xl border border-slate-100 space-y-4 my-auto max-h-[90vh] overflow-y-auto overscroll-contain`}
      >
        {children}
      </div>
    </div>
  );
}

// ─── Initial Dynamic Defaults ────────────────────────────────────────────────

const initialRevenueData: Array<{ month: string; revenue: number; expenses: number; profit: number }> = [];
const initialDailyData: Array<{ day: string; sales: number; orders: number }> = [];
const initialCustomerGrowth: Array<{ month: string; new: number; returning: number }> = [];
const initialProductPieData: Array<{ name: string; value: number; color: string }> = [];

const emptyNotifications: Array<{ id: number; type: string; title: string; desc: string; time: string; read: boolean }> = [];

const chatHistory: Array<{ id: number; title: string; time: string }> = [];

const suggestedPrompts = [
  "Show today's revenue breakdown",
  "Predict customer churn risks",
  "Which products need restocking?",
  "Show employee team performance",
  "Summarize active invoices"
];

// ─── Shared Components ───────────────────────────────────────────────────────

function Badge({ label, variant = "default" }: { label: string; variant?: "default" | "success" | "warning" | "danger" | "info" | "purple" }) {
  const variants = {
    default: "bg-slate-100 text-slate-600",
    success: "bg-emerald-50 text-emerald-700",
    warning: "bg-amber-50 text-amber-700",
    danger: "bg-red-50 text-red-600",
    info: "bg-blue-50 text-blue-700",
    purple: "bg-violet-50 text-violet-700",
  };
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded-md text-xs font-medium ${variants[variant] || variants.default}`}>
      {label}
    </span>
  );
}

function KPICard({ title, value, change, icon: Icon, color, prefix = "" }: {
  title: string; value: string; change: string; icon: any; color: string; prefix?: string;
}) {
  const isPositive = change.startsWith("+");
  return (
    <div className="bg-white rounded-2xl p-5 border border-slate-100 shadow-sm hover:shadow-md transition-shadow">
      <div className="flex items-start justify-between mb-4">
        <div className={`w-10 h-10 rounded-xl flex items-center justify-center ${color}`}>
          <Icon size={18} className="text-white" />
        </div>
        <span className={`flex items-center gap-1 text-xs font-semibold ${isPositive ? "text-emerald-600" : "text-red-500"}`}>
          {isPositive ? <ArrowUpRight size={14} /> : <ArrowDownRight size={14} />}
          {change}
        </span>
      </div>
      <p className="text-2xl font-bold text-slate-800 mb-1">{prefix}{value}</p>
      <p className="text-xs text-slate-500">{title}</p>
    </div>
  );
}

function GradientButton({ children, onClick, size = "md", variant = "primary", className = "", disabled = false, type }: {
  children: React.ReactNode; onClick?: () => void; size?: "sm" | "md" | "lg"; variant?: "primary" | "secondary" | "outline" | "ghost"; className?: string; disabled?: boolean; type?: "button" | "submit" | "reset";
}) {
  const sizes = { sm: "px-3 py-1.5 text-sm", md: "px-4 py-2 text-sm", lg: "px-6 py-3 text-base" };
  const variants = {
    primary: "bg-gradient-to-r from-indigo-500 to-violet-600 text-white hover:from-indigo-600 hover:to-violet-700 shadow-sm shadow-indigo-200",
    secondary: "bg-slate-100 text-slate-700 hover:bg-slate-200",
    outline: "border border-slate-200 text-slate-700 hover:bg-slate-50",
    ghost: "text-slate-600 hover:bg-slate-100",
  };
  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled}
      className={`inline-flex items-center gap-2 font-medium rounded-xl transition-all disabled:opacity-50 disabled:cursor-not-allowed ${sizes[size]} ${variants[variant]} ${className}`}
    >
      {children}
    </button>
  );
}

function SearchBar({ value, onChange, onKeyDown, placeholder = "Search..." }: { value?: string; onChange?: (val: string) => void; onKeyDown?: (e: React.KeyboardEvent<HTMLInputElement>) => void; placeholder?: string }) {
  return (
    <div className="relative flex-1 sm:flex-none min-w-0">
      <Search size={15} aria-hidden="true" className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
      <input
        value={value || ""}
        onChange={e => onChange && onChange(e.target.value)}
        onKeyDown={onKeyDown}
        aria-label={placeholder}
        className="pl-9 pr-4 py-2 bg-slate-50 border border-slate-200 rounded-xl text-sm text-slate-700 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 focus:border-indigo-300 w-full sm:w-56 md:w-64 min-w-0 transition-all"
        placeholder={placeholder}
      />
    </div>
  );
}

function StatusBadge({ status }: { status: string }) {
  const map: Record<string, string> = {
    Active: "bg-emerald-50 text-emerald-700",
    Inactive: "bg-slate-100 text-slate-500",
    "At Risk": "bg-amber-50 text-amber-700",
    "In Stock": "bg-emerald-50 text-emerald-700",
    "Low Stock": "bg-amber-50 text-amber-700",
    Critical: "bg-red-50 text-red-600",
    "Out of Stock": "bg-red-50 text-red-600",
    Paid: "bg-emerald-50 text-emerald-700",
    Pending: "bg-amber-50 text-amber-700",
    Overdue: "bg-red-50 text-red-600",
    Draft: "bg-slate-100 text-slate-500",
    "On Leave": "bg-blue-50 text-blue-600",
  };
  return (
    <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium ${map[status] || "bg-slate-100 text-slate-600"}`}>
      {status}
    </span>
  );
}

function ErrorBanner({
  message,
  onRetry,
  onDismiss,
}: {
  message?: string | null;
  onRetry?: () => void;
  onDismiss?: () => void;
}) {
  if (!message) return null;
  const lower = message.toLowerCase();
  const isNetworkHint = lower.includes("connect") || lower.includes("timed out") || lower.includes("unavailable");
  return (
    <div role="alert" className="flex items-center justify-between p-4 bg-rose-50 border border-rose-200 rounded-2xl text-rose-800 text-sm mb-4 shadow-sm">
      <div className="flex items-center gap-3">
        <AlertTriangle size={18} className="text-rose-500 shrink-0" />
        <div>
          <p className="font-medium">{message}</p>
          {isNetworkHint && (
            <p className="text-xs text-rose-600 mt-0.5">Please check your network connection or backend service status.</p>
          )}
        </div>
      </div>
      <div className="flex items-center gap-2 shrink-0 ml-4">
        {onRetry && (
          <button
            onClick={onRetry}
            className="flex items-center gap-1.5 px-3 py-1.5 bg-rose-600 hover:bg-rose-700 text-white rounded-xl text-xs font-semibold shadow-sm transition-colors cursor-pointer"
          >
            <RefreshCw size={12} />
            Retry
          </button>
        )}
        {onDismiss && (
          <button
            onClick={onDismiss}
            aria-label="Dismiss error"
            className="p-1.5 rounded-lg text-rose-500 hover:bg-rose-100 transition-colors cursor-pointer"
          >
            <X size={14} />
          </button>
        )}
      </div>
    </div>
  );
}

function SkeletonKPI() {
  return (
    <div className="bg-white rounded-2xl border border-slate-100 p-5 shadow-sm animate-pulse">
      <div className="flex items-center justify-between mb-4">
        <div className="w-10 h-10 rounded-xl bg-slate-100" />
        <div className="w-12 h-5 rounded-lg bg-slate-100" />
      </div>
      <div className="w-24 h-4 bg-slate-100 rounded mb-2" />
      <div className="w-32 h-7 bg-slate-200 rounded" />
    </div>
  );
}

function SkeletonChart() {
  return (
    <div className="bg-white rounded-2xl border border-slate-100 p-6 shadow-sm animate-pulse">
      <div className="flex items-center justify-between mb-6">
        <div className="w-36 h-5 bg-slate-200 rounded" />
        <div className="w-20 h-4 bg-slate-100 rounded" />
      </div>
      <div className="w-full h-56 bg-slate-100 rounded-xl flex items-end p-4 gap-2">
        <div className="flex-1 bg-slate-200 rounded h-1/2" />
        <div className="flex-1 bg-slate-200 rounded h-3/4" />
        <div className="flex-1 bg-slate-200 rounded h-2/3" />
        <div className="flex-1 bg-slate-200 rounded h-full" />
        <div className="flex-1 bg-slate-200 rounded h-4/5" />
      </div>
    </div>
  );
}

function SkeletonTable({ rows = 5 }: { rows?: number }) {
  return (
    <div className="bg-white rounded-2xl border border-slate-100 shadow-sm overflow-hidden animate-pulse">
      <div className="p-4 border-b border-slate-100 flex items-center justify-between">
        <div className="w-48 h-6 bg-slate-200 rounded" />
        <div className="w-24 h-6 bg-slate-100 rounded" />
      </div>
      <div className="divide-y divide-slate-100">
        {Array.from({ length: rows }).map((_, i) => (
          <div key={i} className="p-4 flex items-center justify-between gap-4">
            <div className="w-1/4 h-4 bg-slate-200 rounded" />
            <div className="w-1/4 h-4 bg-slate-100 rounded" />
            <div className="w-1/6 h-4 bg-slate-100 rounded" />
            <div className="w-16 h-4 bg-slate-200 rounded" />
          </div>
        ))}
      </div>
    </div>
  );
}

function NotFoundPage({
  onNavigateHome,
  onNavigateLogin,
  isAuthenticated = true,
  hasBannerH1 = false,
}: {
  onNavigateHome: () => void;
  onNavigateLogin?: () => void;
  isAuthenticated?: boolean;
  hasBannerH1?: boolean;
}) {
  return (
    <div className="min-h-[70vh] flex flex-col items-center justify-center text-center p-6 sm:p-8">
      <div className="w-20 h-20 rounded-3xl bg-indigo-50 border border-indigo-100 flex items-center justify-center text-indigo-600 mb-6 shadow-sm">
        <AlertTriangle size={40} aria-hidden="true" />
      </div>
      {hasBannerH1 ? (
        <p className="text-4xl font-extrabold text-slate-900 tracking-tight mb-2">404</p>
      ) : (
        <h1 className="text-4xl font-extrabold text-slate-900 tracking-tight mb-2">404</h1>
      )}
      <h2 className="text-xl font-bold text-slate-800 mb-2">Page Not Found</h2>
      <p className="text-sm text-slate-500 max-w-md mb-8 leading-relaxed">
        {isAuthenticated
          ? "The page or view you are looking for does not exist or has been moved. You can return safely to the business operations dashboard."
          : "The page you requested does not exist. You can return to the home page or sign in to access your workspace."}
      </p>
      <div className="flex flex-wrap items-center justify-center gap-3">
        <button
          type="button"
          onClick={onNavigateHome}
          className="flex items-center gap-2 px-5 py-2.5 bg-gradient-to-r from-indigo-500 to-violet-600 hover:from-indigo-600 hover:to-violet-700 text-white rounded-xl text-sm font-semibold shadow-md shadow-indigo-500/20 transition-all cursor-pointer"
        >
          <Home size={16} aria-hidden="true" />
          {isAuthenticated ? "Back to Dashboard" : "Back to Home"}
        </button>
        {!isAuthenticated && onNavigateLogin && (
          <button
            type="button"
            onClick={onNavigateLogin}
            className="flex items-center gap-2 px-5 py-2.5 bg-white border border-slate-200 text-slate-700 hover:bg-slate-50 rounded-xl text-sm font-semibold transition-all cursor-pointer"
          >
            Sign In
          </button>
        )}
      </div>
    </div>
  );
}

// ─── Layout Components ────────────────────────────────────────────────────────

const NAV_ITEMS = [
  { id: "dashboard", label: "Dashboard", icon: LayoutDashboard },
  { id: "business-health", label: "AI Business Health", icon: Activity },
  { id: "action-center", label: "AI Action Center", icon: Zap },
  { id: "copilot", label: "AI Copilot", icon: Bot },
  { id: "sales", label: "Sales Analytics", icon: TrendingUp },
  { id: "inventory", label: "Inventory", icon: Package },
  { id: "customers", label: "Customers", icon: Users },
  { id: "invoices", label: "Invoices", icon: FileText },
  { id: "employees", label: "Employees", icon: UserCheck },
  { id: "profit", label: "Profit Analyzer", icon: PieChart },
  { id: "reports", label: "Reports", icon: BarChart3 },
];

function Sidebar({ page, setPage, collapsed, setCollapsed, user, onLogout }: {
  page: Page; setPage: (p: Page) => void; collapsed: boolean; setCollapsed: (c: boolean) => void; user: UserSession | null; onLogout: () => void;
}) {
  return (
    <aside className={`flex flex-col h-screen bg-slate-900 transition-all duration-300 ${collapsed ? "w-16" : "w-60"} shrink-0`}>
      {/* Logo */}
      <div className="flex items-center gap-3 px-4 py-5 border-b border-white/10">
        <div className="w-8 h-8 rounded-xl bg-gradient-to-br from-indigo-400 to-violet-500 flex items-center justify-center shrink-0">
          <Cpu size={16} className="text-white" />
        </div>
        {!collapsed && (
          <div className="min-w-0">
            <p className="text-white font-semibold text-sm leading-tight truncate">AI BizOps</p>
            <p className="text-slate-400 text-xs truncate">Copilot</p>
          </div>
        )}
        <button
          type="button"
          onClick={() => setCollapsed(!collapsed)}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          className="ml-auto text-slate-400 hover:text-white transition-colors shrink-0"
        >
          {collapsed ? <ChevronRight size={14} aria-hidden="true" /> : <ChevronLeft size={14} aria-hidden="true" />}
        </button>
      </div>

      {/* Business selector */}
      {!collapsed && (
        <div className="px-3 py-3 border-b border-white/10">
          <button
            type="button"
            onClick={() => setPage("settings")}
            title="Open Workspace Settings"
            aria-label={`Workspace settings for ${user?.company || "Operations Workspace"}`}
            className="w-full flex items-center gap-2 px-3 py-2 rounded-xl bg-white/5 hover:bg-white/10 transition-colors"
          >
            <Building2 size={14} aria-hidden="true" className="text-slate-400 shrink-0" />
            <span className="text-slate-300 text-xs font-medium truncate flex-1 text-left">{user?.company || "Operations Workspace"}</span>
            <ChevronDown size={12} aria-hidden="true" className="text-slate-400 shrink-0" />
          </button>
        </div>
      )}

      {/* Nav items */}
      <nav className="flex-1 px-2 py-3 space-y-0.5 overflow-y-auto">
        {NAV_ITEMS.map(({ id, label, icon: Icon }) => {
          const active = page === id;
          return (
            <button
              key={id}
              onClick={() => setPage(id as Page)}
              className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm font-medium transition-all ${active
                ? "bg-gradient-to-r from-indigo-500/20 to-violet-500/10 text-indigo-300 border border-indigo-500/20"
                : "text-slate-400 hover:bg-white/5 hover:text-slate-200"
                }`}
            >
              <Icon size={16} className={`shrink-0 ${active ? "text-indigo-400" : ""}`} />
              {!collapsed && <span className="truncate">{label}</span>}
            </button>
          );
        })}
      </nav>

      {/* Bottom nav */}
      <div className="px-2 py-3 border-t border-white/10 space-y-0.5">
        {[
          { id: "notifications", label: "Notifications", icon: Bell },
          { id: "settings", label: "Settings", icon: Settings },
          { id: "profile", label: "Profile", icon: Users },
        ].map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            onClick={() => setPage(id as Page)}
            className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm font-medium transition-all ${page === id ? "bg-white/10 text-white" : "text-slate-400 hover:bg-white/5 hover:text-slate-200"
              }`}
          >
            <Icon size={16} className="shrink-0" />
            {!collapsed && <span className="truncate">{label}</span>}
          </button>
        ))}
        <button
          onClick={onLogout}
          className="w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm font-medium text-slate-400 hover:bg-red-500/10 hover:text-red-400 transition-all"
        >
          <LogOut size={16} className="shrink-0" />
          {!collapsed && <span>Logout</span>}
        </button>
      </div>
    </aside>
  );
}

function TopBar({ page, setPage, user, onToggleSidebar }: { page: Page; setPage: (p: Page) => void; user: UserSession | null; onToggleSidebar?: () => void }) {
  const [globalSearch, setGlobalSearch] = useState("");
  const [searchResults, setSearchResults] = useState<{
    query: string;
    total: number;
    results: {
      customers: any[];
      products: any[];
      invoices: any[];
      employees: any[];
    };
  } | null>(null);
  const [isSearching, setIsSearching] = useState(false);
  const [isOpen, setIsOpen] = useState(false);
  const [unreadNotifs, setUnreadNotifs] = useState(0);
  const searchContainerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let active = true;
    const refreshNotifs = () => {
      api.getNotifications()
        .then(items => {
          if (active) setUnreadNotifs((items || []).filter(i => !i.read).length);
        })
        .catch(() => { });
    };
    if (page !== "notifications") {
      refreshNotifs();
    }
    const onSync = (ev: Event) => {
      const ce = ev as CustomEvent<{ unread?: number }>;
      if (typeof ce?.detail?.unread === "number") {
        setUnreadNotifs(ce.detail.unread);
      } else {
        if (page !== "notifications") {
      refreshNotifs();
    }
      }
    };
    window.addEventListener("bizops_notifications_updated", onSync);
    return () => {
      active = false;
      window.removeEventListener("bizops_notifications_updated", onSync);
    };
  }, [page]);

  const labels: Record<string, string> = {
    dashboard: "Dashboard", "business-health": "AI Business Health", "action-center": "AI Action Center", copilot: "AI Copilot", customers: "Customers",
    sales: "Sales Analytics", inventory: "Inventory", invoices: "Invoices",
    employees: "Employees", reports: "Reports", notifications: "Notifications",
    settings: "Settings", profile: "Profile", pricing: "Pricing & Billing",
    "design-system": "Design System", profit: "Profit Analyzer", "not-found": "Page Not Found",
  };

  // Close search dropdown on outside click
  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (searchContainerRef.current && !searchContainerRef.current.contains(event.target as Node)) {
        setIsOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  // Debounced search querying database records
  useEffect(() => {
    const q = globalSearch.trim();
    if (!q) {
      setSearchResults(null);
      setIsOpen(false);
      setIsSearching(false);
      return;
    }

    setIsSearching(true);
    const timer = setTimeout(async () => {
      try {
        const res = await api.globalSearch(q);
        setSearchResults(res);
        setIsOpen(true);
      } catch (err) {
        console.error("Global search error:", err);
      } finally {
        setIsSearching(false);
      }
    }, 200);

    return () => clearTimeout(timer);
  }, [globalSearch]);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Escape") {
      setIsOpen(false);
    } else if (e.key === "Enter") {
      if (searchResults && searchResults.total > 0) {
        if (searchResults.results.customers.length > 0) setPage("customers");
        else if (searchResults.results.products.length > 0) setPage("inventory");
        else if (searchResults.results.invoices.length > 0) setPage("invoices");
        else if (searchResults.results.employees.length > 0) setPage("employees");
        setIsOpen(false);
      } else if (globalSearch.trim()) {
        const q = globalSearch.trim().toLowerCase();
        if (q.includes("cust")) setPage("customers");
        else if (q.includes("sale") || q.includes("rev")) setPage("sales");
        else if (q.includes("inv") || q.includes("bill")) setPage("invoices");
        else if (q.includes("item") || q.includes("stock") || q.includes("prod")) setPage("inventory");
        else if (q.includes("emp") || q.includes("staff") || q.includes("hr")) setPage("employees");
        else if (q.includes("rep")) setPage("reports");
        else if (q.includes("prof") || q.includes("cost") || q.includes("margin")) setPage("profit");
        else if (q.includes("act") || q.includes("task")) setPage("action-center");
        else if (q.includes("health")) setPage("business-health");
        else if (q.includes("notif")) setPage("notifications");
        else if (q.includes("set") || q.includes("pref")) setPage("settings");
        else if (q.includes("price") || q.includes("plan")) setPage("pricing");
        else setPage("copilot");
        setIsOpen(false);
      }
    }
  };

  const handleSelectResult = (targetPage: Page) => {
    setPage(targetPage);
    setIsOpen(false);
  };

  return (
    <header className="min-h-14 bg-white border-b border-slate-100 flex items-center px-2.5 sm:px-6 gap-2 sm:gap-3 shrink-0">
      {onToggleSidebar && (
        <button
          type="button"
          onClick={onToggleSidebar}
          className="md:hidden p-1.5 rounded-xl border border-slate-200 text-slate-500 hover:bg-slate-50 shrink-0"
          title="Toggle Navigation Menu"
          aria-label="Toggle Navigation Menu"
        >
          <Menu size={16} aria-hidden="true" />
        </button>
      )}
      <h1 className="font-semibold text-slate-800 text-xs sm:text-sm shrink-0 whitespace-nowrap max-w-[115px] sm:max-w-[200px] lg:max-w-none truncate">
        {labels[page] || page}
      </h1>

      <div className="flex-1 min-w-0" />

      {/* Global Search with Live Database Query Results */}
      <div className="relative min-w-0 shrink w-[112px] min-[390px]:w-36 sm:w-52 md:w-44 lg:w-64 xl:w-72" ref={searchContainerRef}>
        <div className="relative">
          <Search size={14} aria-hidden="true" className="absolute left-2.5 sm:left-3 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            value={globalSearch}
            onChange={(e) => setGlobalSearch(e.target.value)}
            onFocus={() => { if (globalSearch.trim()) setIsOpen(true); }}
            onKeyDown={handleKeyDown}
            aria-label="Global workspace search"
            className="pl-8 sm:pl-9 pr-7 sm:pr-8 py-1.5 sm:py-2 bg-slate-50 border border-slate-200 rounded-xl text-xs sm:text-sm text-slate-700 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 focus:border-indigo-300 w-full transition-all"
            placeholder="Search customers, products, invoices..."
          />
          {isSearching ? (
            <Loader2 size={13} aria-hidden="true" className="absolute right-2.5 top-1/2 -translate-y-1/2 animate-spin text-indigo-500" />
          ) : globalSearch ? (
            <button
              type="button"
              onClick={() => { setGlobalSearch(""); setIsOpen(false); }}
              aria-label="Clear global search"
              className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600"
            >
              <X size={13} aria-hidden="true" />
            </button>
          ) : null}
        </div>

        {/* Floating Search Results Dropdown */}
        {isOpen && globalSearch.trim().length > 0 && (
          <div className="absolute top-full right-0 mt-2 w-[min(22rem,calc(100vw-1rem))] sm:w-96 bg-white border border-slate-200 rounded-2xl shadow-2xl z-50 overflow-hidden max-h-[460px] overflow-y-auto divide-y divide-slate-100">
            {isSearching && !searchResults ? (
              <div className="p-6 flex items-center justify-center gap-2 text-xs text-slate-500">
                <Loader2 size={14} className="animate-spin text-indigo-500" /> Searching your records...
              </div>
            ) : searchResults?.total === 0 ? (
              <div className="p-6 text-center text-slate-500 text-xs">
                <Search size={22} className="mx-auto text-slate-300 mb-2" />
                <p className="font-semibold text-slate-700">No results found for "{globalSearch}"</p>
                <p className="text-[11px] text-slate-400 mt-1">Try searching by customer name, SKU, invoice #, or employee role.</p>
              </div>
            ) : (
              <div className="divide-y divide-slate-100">
                {/* Search Meta Header */}
                <div className="px-3.5 py-2 bg-slate-50/70 flex items-center justify-between text-[11px] font-medium text-slate-500">
                  <span>Found {searchResults?.total} match{searchResults?.total === 1 ? "" : "es"}</span>
                  <span className="text-[10px] text-slate-400">Esc to close • Enter to select</span>
                </div>

                {/* Customers */}
                {searchResults?.results.customers && searchResults.results.customers.length > 0 && (
                  <div className="p-2">
                    <div className="px-2 py-1 text-[10px] font-bold uppercase tracking-wider text-indigo-600 flex items-center gap-1.5">
                      <Users size={11} /> Customers ({searchResults.results.customers.length})
                    </div>
                    {searchResults.results.customers.map((c) => (
                      <button
                        type="button"
                        key={`c-${c.id}`}
                        onClick={() => handleSelectResult("customers")}
                        className="w-full text-left px-2.5 py-2 hover:bg-indigo-50/50 rounded-xl cursor-pointer flex items-center justify-between transition-colors group"
                      >
                        <div className="min-w-0 pr-2">
                          <p className="text-xs font-semibold text-slate-800 truncate group-hover:text-indigo-600">{c.name}</p>
                          <p className="text-[11px] text-slate-500 truncate">{c.company || "Individual"} • {c.email || c.phone || "No contact"}</p>
                        </div>
                        <StatusBadge status={c.status || "Active"} />
                      </button>
                    ))}
                  </div>
                )}

                {/* Products */}
                {searchResults?.results.products && searchResults.results.products.length > 0 && (
                  <div className="p-2">
                    <div className="px-2 py-1 text-[10px] font-bold uppercase tracking-wider text-purple-600 flex items-center gap-1.5">
                      <Package size={11} /> Products & Stock ({searchResults.results.products.length})
                    </div>
                    {searchResults.results.products.map((p) => (
                      <button
                        type="button"
                        key={`p-${p.id}`}
                        onClick={() => handleSelectResult("inventory")}
                        className="w-full text-left px-2.5 py-2 hover:bg-purple-50/50 rounded-xl cursor-pointer flex items-center justify-between transition-colors group"
                      >
                        <div className="min-w-0 pr-2">
                          <p className="text-xs font-semibold text-slate-800 truncate group-hover:text-purple-600">{p.name}</p>
                          <p className="text-[11px] text-slate-500 truncate">SKU: {p.sku} • Stock: {p.stock} units</p>
                        </div>
                        <span className="text-xs font-semibold text-slate-700 shrink-0">₹{Number(p.price || 0).toLocaleString()}</span>
                      </button>
                    ))}
                  </div>
                )}

                {/* Invoices */}
                {searchResults?.results.invoices && searchResults.results.invoices.length > 0 && (
                  <div className="p-2">
                    <div className="px-2 py-1 text-[10px] font-bold uppercase tracking-wider text-emerald-600 flex items-center gap-1.5">
                      <FileText size={11} /> Invoices ({searchResults.results.invoices.length})
                    </div>
                    {searchResults.results.invoices.map((inv) => (
                      <button
                        type="button"
                        key={`inv-${inv.id}`}
                        onClick={() => handleSelectResult("invoices")}
                        className="w-full text-left px-2.5 py-2 hover:bg-emerald-50/50 rounded-xl cursor-pointer flex items-center justify-between transition-colors group"
                      >
                        <div className="min-w-0 pr-2">
                          <p className="text-xs font-semibold text-slate-800 truncate group-hover:text-emerald-600">{inv.invoice_number || inv.id}</p>
                          <p className="text-[11px] text-slate-500 truncate">Client: {inv.client} • Due: {inv.due || "N/A"}</p>
                        </div>
                        <div className="text-right shrink-0">
                          <p className="text-xs font-bold text-slate-800">{inv.amount}</p>
                          <StatusBadge status={inv.status || "Pending"} />
                        </div>
                      </button>
                    ))}
                  </div>
                )}

                {/* Employees */}
                {searchResults?.results.employees && searchResults.results.employees.length > 0 && (
                  <div className="p-2">
                    <div className="px-2 py-1 text-[10px] font-bold uppercase tracking-wider text-amber-600 flex items-center gap-1.5">
                      <Briefcase size={11} /> Employees ({searchResults.results.employees.length})
                    </div>
                    {searchResults.results.employees.map((emp) => (
                      <button
                        type="button"
                        key={`emp-${emp.id}`}
                        onClick={() => handleSelectResult("employees")}
                        className="w-full text-left px-2.5 py-2 hover:bg-amber-50/50 rounded-xl cursor-pointer flex items-center justify-between transition-colors group"
                      >
                        <div className="min-w-0 pr-2">
                          <p className="text-xs font-semibold text-slate-800 truncate group-hover:text-amber-600">{emp.name}</p>
                          <p className="text-[11px] text-slate-500 truncate">{emp.role} • {emp.department}</p>
                        </div>
                        <StatusBadge status={emp.status || "Active"} />
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>
      <button
        type="button"
        aria-label={unreadNotifs > 0 ? `Notifications (${unreadNotifs} unread)` : "Notifications"}
        className="relative w-8 h-8 rounded-xl border border-slate-200 flex items-center justify-center text-slate-500 hover:bg-slate-50 shrink-0"
        onClick={() => setPage("notifications")}
      >
        <Bell size={15} aria-hidden="true" />
        {unreadNotifs > 0 && (
          <span
            data-testid="unread-notif-badge"
            className="absolute -top-1 -right-1 min-w-[16px] h-4 px-1 bg-red-500 text-white text-[10px] font-bold rounded-full flex items-center justify-center leading-none"
          >
            {unreadNotifs > 99 ? "99+" : unreadNotifs}
          </span>
        )}
      </button>
      <button
        type="button"
        onClick={() => setPage("profile")}
        aria-label={`Open profile for ${user?.name || "User"}`}
        className="flex items-center gap-1.5 sm:gap-2 px-1.5 sm:px-2 py-1 rounded-xl hover:bg-slate-50 transition-colors shrink-0"
      >
        <div className="w-7 h-7 rounded-full bg-gradient-to-br from-indigo-400 to-violet-500 flex items-center justify-center text-white text-xs font-semibold shrink-0">
          {getInitials(user?.name)}
        </div>
        <span className="text-sm font-medium text-slate-700 hidden sm:inline max-w-[110px] truncate">{user?.name || "User"}</span>
        <ChevronDown size={13} aria-hidden="true" className="text-slate-400 hidden sm:inline" />
      </button>
    </header>
  );
}

function AppLayout({ page, setPage, user, onLogout, children }: { page: Page; setPage: (p: Page) => void; user: UserSession | null; onLogout: () => void; children: React.ReactNode }) {
  const [collapsed, setCollapsed] = useState(false);
  const [isMobileOpen, setIsMobileOpen] = useState(false);

  useEffect(() => {
    if (!isMobileOpen) return;
    const onEsc = (e: KeyboardEvent) => {
      if (e.key === "Escape") setIsMobileOpen(false);
    };
    document.addEventListener("keydown", onEsc);
    return () => document.removeEventListener("keydown", onEsc);
  }, [isMobileOpen]);

  return (
    <div className="flex h-screen bg-slate-50 overflow-hidden" style={{ fontFamily: "'Inter', sans-serif" }}>
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-[100] focus:px-4 focus:py-2 focus:bg-indigo-600 focus:text-white focus:rounded-xl focus:text-xs focus:font-semibold focus:shadow-lg"
      >
        Skip to main content
      </a>
      {/* Mobile backdrop */}
      {isMobileOpen && (
        <div
          aria-hidden="true"
          className="fixed inset-0 bg-slate-900/60 z-40 md:hidden backdrop-blur-xs transition-opacity"
          onClick={() => setIsMobileOpen(false)}
        />
      )}
      {/* Sidebar (desktop + mobile drawer) */}
      <div className={`fixed inset-y-0 left-0 z-50 transform md:relative md:translate-x-0 transition-transform duration-300 ease-in-out ${isMobileOpen ? "translate-x-0" : "-translate-x-full md:translate-x-0"}`}>
        <Sidebar
          page={page}
          setPage={(p) => {
            setPage(p);
            setIsMobileOpen(false);
          }}
          collapsed={collapsed}
          setCollapsed={setCollapsed}
          user={user}
          onLogout={onLogout}
        />
      </div>
      <div className="flex flex-col flex-1 min-w-0 overflow-hidden">
        <TopBar
          page={page}
          setPage={setPage}
          user={user}
          onToggleSidebar={() => setIsMobileOpen(!isMobileOpen)}
        />
        <main id="main-content" tabIndex={-1} className="flex-1 overflow-y-auto overflow-x-hidden p-3 sm:p-6">
          {children}
        </main>
      </div>
    </div>
  );
}


// ─── Landing Page ─────────────────────────────────────────────────────────────

function LandingPage({ setPage }: { setPage: (p: Page) => void }) {
  const [openFaq, setOpenFaq] = useState<number | null>(0);
  const [infoModal, setInfoModal] = useState<{ title: string; body: string } | null>(null);

  const features = [
    { icon: Bot, title: "AI-Powered Insights", desc: "Get real-time business intelligence with natural language queries. Ask anything about your operations.", color: "from-indigo-500 to-indigo-600" },
    { icon: TrendingUp, title: "Sales Forecasting", desc: "Predict next month's revenue with 94% accuracy using our advanced ML models trained on your data.", color: "from-violet-500 to-violet-600" },
    { icon: Package, title: "Smart Inventory", desc: "Automatic reorder alerts and demand prediction. Never run out of stock or overstock again.", color: "from-cyan-500 to-cyan-600" },
    { icon: Users, title: "Customer Intelligence", desc: "Identify at-risk customers before they churn. AI-driven outreach recommendations and LTV analysis.", color: "from-emerald-500 to-emerald-600" },
    { icon: FileText, title: "Invoice Automation", desc: "Generate, send, and track invoices in seconds. AI extracts data and fills forms automatically.", color: "from-amber-500 to-amber-600" },
    { icon: UserCheck, title: "HR & Payroll", desc: "Manage employees, track attendance, and automate payroll. AI flags anomalies and suggests optimizations.", color: "from-rose-500 to-rose-600" },
  ];

  const testimonials = [
    { name: "Sarah Mitchell", role: "CEO, TechCorp Inc.", text: "AI BizOps replaced 3 separate tools. Our operations team saves 20+ hours a week. The AI insights are genuinely useful, not just dashboard fluff.", avatar: "SM" },
    { name: "James Rodriguez", role: "Founder, BuildFast Co.", text: "The inventory AI caught a stockout risk we completely missed. Saved us from losing our biggest client. Worth every penny of the Pro plan.", avatar: "JR" },
    { name: "Emily Chen", role: "COO, Nexa Labs", text: "Best operations platform we've used. The chat interface is like having a business analyst on call 24/7. Onboarding took less than a day.", avatar: "EC" },
  ];

  const faqs = [
    { q: "How does the AI Copilot work?", a: "The AI Copilot connects to all your business data and lets you ask questions in plain English. It uses machine learning models and tenant-isolated database queries to provide accurate, actionable answers." },
    { q: "How long does onboarding take?", a: "You can register an independent workspace in seconds and start adding customers, products, employees, and invoices immediately." },
    { q: "Is my data secure?", a: "Yes. Sessions use HttpOnly cookies with CSRF token verification, bcrypt password hashing, and strict multi-tenant data isolation." },
    { q: "Can I export reports and invoices?", a: "Yes. Genuine multi-page PDF reports, sanitized CSV spreadsheets, and PDF customer invoices are built in." },
    { q: "Do you support multiple businesses?", a: "Each registered account operates inside an isolated workspace tenant with independent customers, catalog SKUs, invoices, and settings." },
  ];

  const handleInfoLink = (topic: string) => {
    const descriptions: Record<string, string> = {
      Pricing: "All core business modules, ML churn & demand analytics, and PDF/CSV reporting are included with your private workspace deployment.",
      Docs: "Explore the Features, Customers, and FAQ sections below, or sign in to interact with the AI Copilot directly.",
      Changelog: "Includes multi-tenant SQL isolation, HttpOnly session security, server-side invoice concurrency locking, and persistent workspace settings.",
      Roadmap: "Current production focus prioritizes multi-tenant reliability, accurate financial ledgers, and responsive accessibility.",
      About: "AI BizOps Copilot unifies CRM, inventory tracking, billing, HR operations, and predictive machine learning analytics.",
      Blog: "Operational playbooks covering inventory reorder thresholds, churn early-warning telemetry, and accounts receivable governance.",
      Careers: "Contact your workspace administrator for deployment team opportunities.",
      Press: "AI Business Operations Copilot release updates and product documentation.",
      Privacy: "Business data is tenant-isolated at the database layer. Session identifiers reside strictly in HttpOnly cookies and are never stored in browser localStorage.",
      Terms: "Authorized workspace users are responsible for maintaining account credentials and reviewing financial invoice entries prior to distribution.",
      Security: "Enforces bcrypt password hashing, strict CSRF token headers, idle/absolute session expiry, and CWE-1236 CSV sanitization.",
      GDPR: "Tenant data deletion cascades cleanly across linked records while enforcing relational invoice integrity.",
    };
    setInfoModal({
      title: topic,
      body: descriptions[topic] || `${topic} details are available through your workspace administrator.`,
    });
  };

  return (
    <div style={{ fontFamily: "'Inter', sans-serif" }} className="min-h-screen bg-white overflow-x-hidden">
      {/* Navbar */}
      <nav aria-label="Primary navigation" className="sticky top-0 z-50 bg-white/80 backdrop-blur-xl border-b border-slate-100">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-4 sm:gap-8">
          <button
            type="button"
            onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })}
            className="flex items-center gap-2.5 text-left shrink-0 cursor-pointer"
          >
            <div className="w-8 h-8 rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 flex items-center justify-center">
              <Cpu size={16} aria-hidden="true" className="text-white" />
            </div>
            <span className="font-bold text-slate-800 whitespace-nowrap">AI BizOps</span>
          </button>
          <div className="hidden md:flex items-center gap-6 flex-1">
            <a href="#features" className="text-sm text-slate-500 hover:text-slate-800 transition-colors">Features</a>
            <button type="button" onClick={() => handleInfoLink("Pricing")} className="text-sm text-slate-500 hover:text-slate-800 transition-colors cursor-pointer">Pricing</button>
            <a href="#customers" className="text-sm text-slate-500 hover:text-slate-800 transition-colors">Customers</a>
            <a href="#faq" className="text-sm text-slate-500 hover:text-slate-800 transition-colors">FAQ &amp; Docs</a>
          </div>
          <div className="flex items-center gap-2 sm:gap-3 shrink-0">
            <button type="button" onClick={() => setPage("login")} className="text-xs sm:text-sm font-medium text-slate-600 hover:text-slate-800 px-3 sm:px-4 py-2 whitespace-nowrap cursor-pointer">Sign in</button>
            <button type="button" onClick={() => setPage("signup")} className="text-xs sm:text-sm font-semibold bg-gradient-to-r from-indigo-500 to-violet-600 text-white px-3.5 sm:px-5 py-2 rounded-xl hover:from-indigo-600 hover:to-violet-700 transition-all shadow-sm shadow-indigo-200 whitespace-nowrap cursor-pointer">
              Get Started Free
            </button>
          </div>
        </div>
      </nav>

      {/* Hero */}
      <section className="relative overflow-hidden pt-16 sm:pt-20 pb-20 sm:pb-24">
        <div className="absolute inset-0 bg-gradient-to-br from-indigo-50 via-white to-violet-50" />
        <div className="absolute top-0 left-1/2 -translate-x-1/2 w-[min(800px,100vw)] h-[400px] bg-gradient-to-r from-indigo-400/20 to-violet-400/20 blur-3xl rounded-full" />
        <div className="relative max-w-6xl mx-auto px-4 sm:px-6 text-center">
          <h1 className="text-3xl sm:text-5xl md:text-6xl font-extrabold text-slate-900 leading-tight mb-6 tracking-tight">
            Your AI Employee for<br />
            <span className="bg-gradient-to-r from-indigo-500 to-violet-600 bg-clip-text text-transparent">Business Operations</span>
          </h1>
          <p className="text-base sm:text-xl text-slate-500 max-w-2xl mx-auto mb-10 leading-relaxed">
            Automate invoicing, manage inventory, predict sales, and get AI-powered insights — all in one platform built for growing businesses.
          </p>
          <div className="flex flex-col sm:flex-row items-center justify-center gap-4 mb-16">
            <button type="button" onClick={() => setPage("signup")} className="w-full sm:w-auto flex items-center justify-center gap-2 px-8 py-4 bg-gradient-to-r from-indigo-500 to-violet-600 text-white font-semibold rounded-2xl hover:from-indigo-600 hover:to-violet-700 transition-all shadow-lg shadow-indigo-200 text-base cursor-pointer">
              Get Started Free
              <ArrowUpRight size={18} aria-hidden="true" />
            </button>
            <button type="button" onClick={() => setPage("login")} className="w-full sm:w-auto flex items-center justify-center gap-2 px-8 py-4 bg-white border border-slate-200 text-slate-700 font-semibold rounded-2xl hover:bg-slate-50 transition-all text-base cursor-pointer">
              Sign In
            </button>
          </div>
        </div>
      </section>

      {/* Features */}
      <section id="features" className="py-20 sm:py-24 bg-white">
        <div className="max-w-6xl mx-auto px-4 sm:px-6">
          <div className="text-center mb-16">
            <Badge label="Features" variant="info" />
            <h2 className="text-3xl sm:text-4xl font-extrabold text-slate-900 mt-4 mb-4">Everything you need to run smarter</h2>
            <p className="text-base sm:text-lg text-slate-500 max-w-xl mx-auto">One platform that replaces five tools and adds AI intelligence on top.</p>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
            {features.map(({ icon: Icon, title, desc, color }) => (
              <div key={title} className="group p-6 rounded-2xl border border-slate-100 hover:border-indigo-100 hover:shadow-lg hover:shadow-indigo-50 transition-all bg-white">
                <div className={`w-12 h-12 rounded-2xl bg-gradient-to-br ${color} flex items-center justify-center mb-5`}>
                  <Icon size={22} aria-hidden="true" className="text-white" />
                </div>
                <h3 className="text-base font-semibold text-slate-800 mb-2">{title}</h3>
                <p className="text-sm text-slate-500 leading-relaxed">{desc}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Testimonials */}
      <section id="customers" className="py-20 sm:py-24 bg-slate-50">
        <div className="max-w-6xl mx-auto px-4 sm:px-6">
          <div className="text-center mb-16">
            <Badge label="Testimonials" variant="purple" />
            <h2 className="text-3xl sm:text-4xl font-extrabold text-slate-900 mt-4 mb-4">Trusted by 2,400+ businesses</h2>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
            {testimonials.map(({ name, role, text, avatar }) => (
              <div key={name} className="bg-white rounded-2xl p-6 border border-slate-100 shadow-sm">
                <div className="flex gap-1 mb-4" aria-label="5 out of 5 stars">
                  {Array.from({ length: 5 }).map((_, i) => (
                    <Star key={i} size={14} aria-hidden="true" className="text-amber-400 fill-amber-400" />
                  ))}
                </div>
                <p className="text-sm text-slate-600 leading-relaxed mb-6">&ldquo;{text}&rdquo;</p>
                <div className="flex items-center gap-3">
                  <div className="w-9 h-9 rounded-full bg-gradient-to-br from-indigo-400 to-violet-500 flex items-center justify-center text-white text-xs font-bold shrink-0">
                    {avatar}
                  </div>
                  <div className="min-w-0">
                    <p className="text-sm font-semibold text-slate-800 truncate">{name}</p>
                    <p className="text-xs text-slate-500 truncate">{role}</p>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* FAQ */}
      <section id="faq" className="py-20 sm:py-24 bg-slate-50">
        <div className="max-w-2xl mx-auto px-4 sm:px-6">
          <div className="text-center mb-12">
            <h2 className="text-3xl font-extrabold text-slate-900">Frequently Asked Questions</h2>
          </div>
          <div className="space-y-3">
            {faqs.map(({ q, a }, i) => (
              <div key={i} className="bg-white rounded-2xl border border-slate-100 overflow-hidden">
                <button
                  type="button"
                  aria-expanded={openFaq === i}
                  onClick={() => setOpenFaq(openFaq === i ? null : i)}
                  className="w-full flex items-center justify-between px-5 py-4 text-left cursor-pointer"
                >
                  <span className="text-sm font-semibold text-slate-800">{q}</span>
                  <ChevronDown size={15} aria-hidden="true" className={`text-slate-400 transition-transform ${openFaq === i ? "rotate-180" : ""}`} />
                </button>
                {openFaq === i && (
                  <div className="px-5 pb-4">
                    <p className="text-sm text-slate-500 leading-relaxed">{a}</p>
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="bg-slate-900 text-slate-400 py-16">
        <div className="max-w-6xl mx-auto px-4 sm:px-6">
          <div className="grid grid-cols-2 md:grid-cols-5 gap-8 mb-12">
            <div className="col-span-2">
              <div className="flex items-center gap-2 mb-4">
                <div className="w-7 h-7 rounded-lg bg-gradient-to-br from-indigo-400 to-violet-500 flex items-center justify-center">
                  <Cpu size={14} aria-hidden="true" className="text-white" />
                </div>
                <span className="text-white font-bold">AI BizOps</span>
              </div>
              <p className="text-sm text-slate-500 leading-relaxed max-w-xs">
                The AI-powered operations platform for ambitious small and medium businesses.
              </p>
            </div>
            {[
              { title: "Product", links: ["Features", "Pricing", "Changelog", "Roadmap"] },
              { title: "Company", links: ["About", "Blog", "Careers", "Press"] },
              { title: "Legal", links: ["Privacy", "Terms", "Security", "GDPR"] },
            ].map(({ title, links }) => (
              <div key={title}>
                <h3 className="text-xs font-semibold text-slate-200 uppercase tracking-wider mb-4">{title}</h3>
                <ul className="space-y-2">
                  {links.map(l => (
                    <li key={l}>
                      {l === "Features" ? (
                        <a href="#features" className="text-sm hover:text-white transition-colors">{l}</a>
                      ) : (
                        <button
                          type="button"
                          onClick={() => handleInfoLink(l)}
                          className="text-sm hover:text-white transition-colors text-left cursor-pointer"
                        >
                          {l}
                        </button>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
          <div className="border-t border-white/10 pt-8 flex flex-col md:flex-row items-center justify-between gap-4">
            <p className="text-xs">© 2026 AI BizOps Copilot. All rights reserved.</p>
          </div>
        </div>
      </footer>

      <AccessibleModal
        isOpen={Boolean(infoModal)}
        onClose={() => setInfoModal(null)}
        labelledBy="landing-info-modal-title"
      >
        <div className="flex items-center justify-between border-b border-slate-100 pb-3">
          <h3 id="landing-info-modal-title" className="text-sm font-bold text-slate-800">{infoModal?.title}</h3>
          <button
            type="button"
            onClick={() => setInfoModal(null)}
            aria-label="Close information dialog"
            className="text-slate-400 hover:text-slate-600 p-1 rounded-lg"
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>
        <p className="text-sm text-slate-600 leading-relaxed">{infoModal?.body}</p>
        <div className="flex justify-end gap-2 pt-2">
          <button
            type="button"
            onClick={() => setInfoModal(null)}
            className="px-4 py-2 rounded-xl text-xs font-medium bg-slate-100 text-slate-700 hover:bg-slate-200"
          >
            Close
          </button>
          <button
            type="button"
            onClick={() => { setInfoModal(null); setPage("signup"); }}
            className="px-4 py-2 rounded-xl text-xs font-semibold bg-gradient-to-r from-indigo-500 to-violet-600 text-white"
          >
            Create Workspace
          </button>
        </div>
      </AccessibleModal>
    </div>
  );
}

// ─── Login Page ───────────────────────────────────────────────────────────────

function LoginPage({
  setPage,
  onLoginSuccess,
  initialNotice,
  initialEmail = "",
}: {
  setPage: (p: Page) => void;
  onLoginSuccess: (u: UserSession) => void;
  initialNotice?: string | null;
  initialEmail?: string;
}) {
  const [email, setEmail] = useState(() => {
    try {
      return initialEmail || localStorage.getItem("bizops_remembered_email") || "";
    } catch {
      return initialEmail || "";
    }
  });
  const [pass, setPass] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [remember, setRemember] = useState(() => {
    try {
      return !!localStorage.getItem("bizops_remembered_email");
    } catch {
      return false;
    }
  });
  const [loading, setLoading] = useState(false);
  const [checkingServer, setCheckingServer] = useState(false);
  const [serverStatus, setServerStatus] = useState<"checking" | "online" | "offline">("checking");
  const [isConnectionError, setIsConnectionError] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(initialNotice || null);

  useEffect(() => {
    if (initialNotice) {
      setSuccessMsg(initialNotice);
    }
    if (initialEmail) {
      setEmail(initialEmail);
    }
  }, [initialNotice, initialEmail]);

  const checkServerStatus = async () => {
    setCheckingServer(true);
    try {
      const res = await api.checkHealth();
      api.getCsrfToken().catch(() => {});
      if (res && res.status === "healthy") {
        setServerStatus("online");
        if (isConnectionError) {
          setErrorMsg(null);
          setIsConnectionError(false);
        }
      } else {
        setServerStatus("offline");
      }
    } catch {
      setServerStatus("offline");
    } finally {
      setCheckingServer(false);
    }
  };

  useEffect(() => {
    checkServerStatus();
  }, []);

  const handleLogin = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    const cleanEmail = email.trim().toLowerCase();
    const loginPassword = pass;

    // Real email format validation
    const emailRegex = /^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$/;
    if (!cleanEmail) {
      setErrorMsg("Please enter your email address.");
      return;
    }
    if (!emailRegex.test(cleanEmail)) {
      setErrorMsg("Please enter a valid email address (e.g. name@company.com).");
      return;
    }
    if (!loginPassword) {
      setErrorMsg("Please enter your password.");
      return;
    }

    setLoading(true);
    setErrorMsg(null);
    setIsConnectionError(false);
    try {
      const res = await api.loginUser({ email: cleanEmail, password: loginPassword });
      const user = res?.user || (res?.email ? { id: res.id, name: res.name, email: res.email, company: res.company, biz_type: res.biz_type } : null);
      if (user) {
        setServerStatus("online");
        if (remember) {
          try {
            localStorage.setItem("bizops_remembered_email", cleanEmail);
          } catch {}
        } else {
          try {
            localStorage.removeItem("bizops_remembered_email");
          } catch {}
        }
        onLoginSuccess(user);
        return;
      } else {
        setErrorMsg("Invalid email or password.");
      }
    } catch (err: any) {
      const msg = err?.message || "";
      if (
        msg.includes("Failed to fetch") ||
        msg.includes("NetworkError") ||
        err.name === "TypeError" ||
        msg.includes("Unable to connect") ||
        msg.includes("unreachable") ||
        msg.includes("502") ||
        msg.includes("504") ||
        msg.includes("proxy error") ||
        msg.includes("ECONNREFUSED") ||
        msg.includes("ECONNRESET")
      ) {
        setServerStatus("offline");
        setIsConnectionError(true);
        setErrorMsg("Unable to connect to the backend server. Please check your connection and try again.");
      } else {
        setIsConnectionError(false);
        const displayMsg =
          msg === "Internal Server Error" || msg === "An internal server error occurred. Please try again."
            ? "An unexpected server error occurred while processing your sign-in. Please try again."
            : (msg || "Failed to sign in. Please verify your credentials.");
        setErrorMsg(displayMsg);
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-900 via-indigo-950 to-slate-900 flex items-center justify-center p-6" style={{ fontFamily: "'Inter', sans-serif" }}>
      <div className="absolute inset-0 overflow-hidden pointer-events-none">
        <div className="absolute top-1/4 left-1/4 w-96 h-96 bg-indigo-500/10 rounded-full blur-3xl" />
        <div className="absolute bottom-1/4 right-1/4 w-96 h-96 bg-violet-500/10 rounded-full blur-3xl" />
      </div>
      <div className="relative w-full max-w-md">
        <div className="text-center mb-6">
          <button
            type="button"
            onClick={() => setPage("landing")}
            className="inline-flex items-center gap-2.5 mb-4 cursor-pointer"
            aria-label="Return to AI BizOps home"
          >
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-indigo-400 to-violet-500 flex items-center justify-center shadow-lg shadow-indigo-500/25">
              <Cpu size={20} aria-hidden="true" className="text-white" />
            </div>
            <span className="text-white font-bold text-xl tracking-tight">AI BizOps</span>
          </button>
          <h1 className="text-2xl font-bold text-white mb-2">Welcome back</h1>
          <p className="text-slate-400 text-sm">Sign in with your email and password</p>
        </div>

        <div className="bg-white/5 backdrop-blur-xl border border-white/10 rounded-2xl p-8 shadow-2xl">
          {successMsg && (
            <div className="mb-5 px-4 py-3 bg-emerald-500/15 border border-emerald-500/30 rounded-xl flex items-center gap-2.5 text-emerald-300 text-xs">
              <CheckCircle size={15} className="text-emerald-400 shrink-0" />
              <span>{successMsg}</span>
            </div>
          )}

          {errorMsg && (
            <div className="mb-5 p-4 bg-red-500/15 border border-red-500/30 rounded-xl text-red-300 text-xs space-y-3">
              <div className="flex items-start gap-2.5">
                <AlertTriangle size={16} className="text-red-400 shrink-0 mt-0.5" />
                <div className="space-y-1">
                  <p className="font-semibold text-red-200">
                    {isConnectionError ? "Unable to connect to server" : "Sign In Notice"}
                  </p>
                  <p className="text-red-300/90 leading-relaxed">{errorMsg}</p>
                </div>
              </div>

              {isConnectionError && (
                <div className="pt-2 border-t border-red-500/20 flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={async () => {
                      await checkServerStatus();
                      if (email && pass) handleLogin();
                    }}
                    className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white/10 hover:bg-white/15 text-white text-xs font-medium transition-colors"
                  >
                    <RefreshCw size={12} className={checkingServer || loading ? "animate-spin" : ""} />
                    Retry Connection
                  </button>
                </div>
              )}
            </div>
          )}

          <form onSubmit={handleLogin} className="space-y-4">
            <div>
              <label htmlFor="login-email" className="block text-xs font-medium text-slate-300 mb-1.5">Email Address <span className="text-red-400">*</span></label>
              <input
                id="login-email"
                value={email}
                onChange={e => { setEmail(e.target.value); setErrorMsg(null); setSuccessMsg(null); setIsConnectionError(false); }}
                type="email"
                autoComplete="email"
                spellCheck={false}
                placeholder="you@company.com"
                className="w-full bg-white/5 border border-white/10 rounded-xl px-4 py-2.5 text-white placeholder-slate-500 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500/50 focus:border-indigo-500/30"
              />
            </div>
            <div>
              <div className="flex items-center justify-between mb-1.5">
                <label htmlFor="login-password" className="text-xs font-medium text-slate-300">Password <span className="text-red-400">*</span></label>
                <button
                  type="button"
                  onClick={() => setErrorMsg("Please contact your administrator to reset your account password.")}
                  className="text-xs text-indigo-400 hover:text-indigo-300 cursor-pointer"
                >
                  Forgot password?
                </button>
              </div>
              <div className="relative">
                <input
                  id="login-password"
                  value={pass}
                  onChange={e => { setPass(e.target.value); setErrorMsg(null); setIsConnectionError(false); }}
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  placeholder="Enter your password"
                  className="w-full bg-white/5 border border-white/10 rounded-xl pl-4 pr-10 py-2.5 text-white placeholder-slate-500 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500/50 focus:border-indigo-500/30"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword(!showPassword)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-200 transition-colors"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                >
                  {showPassword ? <EyeOff size={16} aria-hidden="true" /> : <Eye size={16} aria-hidden="true" />}
                </button>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <input
                type="checkbox"
                id="remember"
                checked={remember}
                onChange={e => setRemember(e.target.checked)}
                className="w-4 h-4 rounded border-white/20 accent-indigo-500"
              />
              <label htmlFor="remember" className="text-sm text-slate-400">Remember my email</label>
            </div>

            <button
              type="submit"
              disabled={!email.trim() || !pass || loading}
              className="w-full mt-6 py-3 bg-gradient-to-r from-indigo-500 to-violet-600 text-white font-semibold rounded-xl hover:from-indigo-600 hover:to-violet-700 transition-all shadow-lg shadow-indigo-900/50 disabled:opacity-40 disabled:cursor-not-allowed flex items-center justify-center gap-2"
            >
              {loading ? <Loader2 size={16} className="animate-spin" /> : "Sign In"}
            </button>
          </form>

          <p className="text-center text-sm text-slate-500 mt-5">
            Don&apos;t have an account?{" "}
            <button onClick={() => setPage("signup")} className="text-indigo-400 hover:text-indigo-300 font-medium">
              Create Account
            </button>
          </p>
        </div>
      </div>
    </div>
  );
}



// ─── Signup Page ──────────────────────────────────────────────────────────────

function SignUpPage({
  setPage,
  onRegistered,
}: {
  setPage: (p: Page) => void;
  onRegistered?: (email: string) => void;
}) {
  const [fullName, setFullName] = useState("");
  const [company, setCompany] = useState("");
  const [bizType, setBizType] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [agreed, setAgreed] = useState(false);
  const [legalDoc, setLegalDoc] = useState<"terms" | "privacy" | null>(null);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const businessTypes = ["Select business type", "E-commerce", "Retail", "SaaS", "Consulting", "Manufacturing", "Healthcare", "Food & Beverage", "Logistics", "Real Estate", "Other"];

  const handleRegister = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    setErrorMsg(null);
    setSuccessMsg(null);

    const cleanName = fullName.trim();
    const cleanCompany = company.trim();
    const cleanBiz = bizType.trim();
    const cleanEmail = email.trim().toLowerCase();

    if (!cleanName) {
      setErrorMsg("Full name is required.");
      return;
    }
    if (!cleanEmail) {
      setErrorMsg("Email address is required.");
      return;
    }

    const emailRegex = /^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$/;
    if (!emailRegex.test(cleanEmail)) {
      setErrorMsg("Please enter a valid email address (e.g. you@company.com).");
      return;
    }

    if (!password) {
      setErrorMsg("Password is required.");
      return;
    }
    if (password.length < 12) {
      setErrorMsg("Password must be at least 12 characters long.");
      return;
    }
    const pwdLower = password.toLowerCase();
    const emailLocal = cleanEmail.split("@")[0].toLowerCase();
    if (emailLocal.length >= 3 && pwdLower.includes(emailLocal)) {
      setErrorMsg("Password must not contain your email address or username.");
      return;
    }
    const commonWeak = ["password123", "password1234", "password12345", "123456789012", "qwerty123456", "admin1234567", "welcome12345", "123456"];
    if (commonWeak.some(w => pwdLower === w || pwdLower.startsWith(w))) {
      setErrorMsg("Password is too common or easily guessed. Please choose a more secure password.");
      return;
    }
    if (password !== confirm) {
      setErrorMsg("Passwords do not match.");
      return;
    }
    if (!agreed) {
      setErrorMsg("You must agree to the Terms of Service.");
      return;
    }

    setLoading(true);
    try {
      const res = await api.registerUser({
        name: cleanName,
        email: cleanEmail,
        password,
        company: cleanCompany || `${cleanName}'s Business`,
        biz_type: cleanBiz || "General Business",
      });

      if (res?.status === "success" || res?.user) {
        setSuccessMsg("Account created successfully. Redirecting to sign in...");
        setTimeout(() => {
          if (onRegistered) {
            onRegistered(cleanEmail);
          } else {
            setPage("login");
          }
        }, 1200);
      } else {
        setErrorMsg("Failed to create account. Please try again.");
      }
    } catch (err: any) {
      const msg = err?.message || "";
      if (
        msg.includes("Failed to fetch") ||
        msg.includes("NetworkError") ||
        err.name === "TypeError" ||
        msg.includes("Unable to connect") ||
        msg.includes("unreachable")
      ) {
        setErrorMsg("Unable to connect to the backend server. Please check your connection and try again.");
      } else if (msg.includes("already exists")) {
        setErrorMsg("An account with this email already exists. Please sign in.");
      } else {
        setErrorMsg(msg || "Failed to create account. Please try again.");
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-900 via-indigo-950 to-slate-900 flex items-center justify-center p-6" style={{ fontFamily: "'Inter', sans-serif" }}>
      <div className="absolute inset-0 overflow-hidden">
        <div className="absolute top-1/3 left-1/3 w-96 h-96 bg-violet-500/10 rounded-full blur-3xl" />
        <div className="absolute bottom-1/4 right-1/4 w-72 h-72 bg-indigo-500/10 rounded-full blur-3xl" />
      </div>

      <div className="relative w-full max-w-lg">
        {/* Brand Header */}
        <div className="text-center mb-8">
          <button
            type="button"
            onClick={() => setPage("landing")}
            className="inline-flex items-center gap-2.5 mb-4 cursor-pointer"
            aria-label="Return to AI BizOps home"
          >
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-indigo-400 to-violet-500 flex items-center justify-center shadow-lg shadow-indigo-500/30">
              <Cpu size={20} aria-hidden="true" className="text-white" />
            </div>
            <span className="text-white font-bold text-xl tracking-tight">AI BizOps</span>
          </button>
          <h1 className="text-2xl font-bold text-white mb-2">Create your account</h1>
          <p className="text-slate-400 text-sm">Start automating your business operations in minutes</p>
        </div>

        {/* Card */}
        <div className="bg-white/5 backdrop-blur-xl border border-white/10 rounded-2xl p-6 sm:p-8 shadow-2xl">
          {successMsg && (
            <div role="status" aria-live="polite" className="mb-5 px-4 py-3 bg-emerald-500/15 border border-emerald-500/30 rounded-xl flex items-center gap-2.5 text-emerald-300 text-xs animate-in fade-in">
              <CheckCircle size={15} aria-hidden="true" className="text-emerald-400 shrink-0" />
              <span>{successMsg}</span>
            </div>
          )}

          {errorMsg && (
            <div role="alert" className="mb-5 px-4 py-3 bg-red-500/15 border border-red-500/30 rounded-xl flex items-center gap-2.5 text-red-300 text-xs animate-in fade-in">
              <AlertTriangle size={15} aria-hidden="true" className="text-red-400 shrink-0" />
              <span>{errorMsg}</span>
            </div>
          )}

          <form onSubmit={handleRegister} className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label htmlFor="signup-fullname" className="block text-xs font-medium text-slate-300 mb-1.5">Full Name <span className="text-red-400">*</span></label>
                <input
                  id="signup-fullname"
                  value={fullName}
                  onChange={e => { setFullName(e.target.value); setErrorMsg(null); }}
                  type="text"
                  placeholder="Enter your full name"
                  autoComplete="name"
                  className="w-full bg-white/5 border border-white/10 rounded-xl px-4 py-2.5 text-white placeholder-slate-500 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500/50 focus:border-indigo-500/30"
                />
              </div>
              <div>
                <label htmlFor="signup-company" className="block text-xs font-medium text-slate-300 mb-1.5">Company Name</label>
                <input
                  id="signup-company"
                  value={company}
                  onChange={e => { setCompany(e.target.value); setErrorMsg(null); }}
                  type="text"
                  placeholder="Your company name"
                  autoComplete="organization"
                  className="w-full bg-white/5 border border-white/10 rounded-xl px-4 py-2.5 text-white placeholder-slate-500 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500/50 focus:border-indigo-500/30"
                />
              </div>
            </div>

            <div>
              <label htmlFor="signup-biztype" className="block text-xs font-medium text-slate-300 mb-1.5">Business Type</label>
              <select
                id="signup-biztype"
                value={bizType}
                onChange={e => { setBizType(e.target.value); setErrorMsg(null); }}
                className="w-full bg-slate-800 border border-white/10 rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500/50 focus:border-indigo-500/30 appearance-none text-white"
                style={{ color: bizType ? "#fff" : "#64748b" }}
              >
                {businessTypes.map(t => (
                  <option key={t} value={t === "Select business type" ? "" : t} className="text-slate-900 bg-white">
                    {t}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="signup-email" className="block text-xs font-medium text-slate-300 mb-1.5">Work Email <span className="text-red-400">*</span></label>
              <input
                id="signup-email"
                value={email}
                onChange={e => { setEmail(e.target.value); setErrorMsg(null); }}
                type="email"
                autoComplete="email"
                spellCheck={false}
                placeholder="you@company.com"
                className="w-full bg-white/5 border border-white/10 rounded-xl px-4 py-2.5 text-white placeholder-slate-500 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500/50 focus:border-indigo-500/30"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label htmlFor="signup-password" className="block text-xs font-medium text-slate-300 mb-1.5">Password <span className="text-red-400">*</span></label>
                <div className="relative">
                  <input
                    id="signup-password"
                    value={password}
                    onChange={e => { setPassword(e.target.value); setErrorMsg(null); }}
                    type={showPassword ? "text" : "password"}
                    autoComplete="new-password"
                    placeholder="Min. 12 characters"
                    className="w-full bg-white/5 border border-white/10 rounded-xl pl-4 pr-10 py-2.5 text-white placeholder-slate-500 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500/50 focus:border-indigo-500/30"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword(!showPassword)}
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-200 transition-colors"
                    aria-label={showPassword ? "Hide password" : "Show password"}
                  >
                    {showPassword ? <EyeOff size={16} aria-hidden="true" /> : <Eye size={16} aria-hidden="true" />}
                  </button>
                </div>
                <div className="mt-1.5 space-y-1">
                  <div className="flex items-center gap-1.5 text-[11px]">
                    <span className={`w-1.5 h-1.5 rounded-full ${password.length >= 12 ? "bg-emerald-400" : "bg-slate-600"}`} />
                    <span className={password.length >= 12 ? "text-emerald-400 font-medium" : "text-slate-400"}>
                      At least 12 characters (passphrases welcome)
                    </span>
                  </div>
                  <div className="flex items-center gap-1.5 text-[11px]">
                    <span className={`w-1.5 h-1.5 rounded-full ${password && !password.toLowerCase().includes("password") && !password.toLowerCase().includes("123456") ? "bg-emerald-400" : "bg-slate-600"}`} />
                    <span className="text-slate-400">
                      Avoid common passwords, email, or your name
                    </span>
                  </div>
                </div>
              </div>

              <div>
                <label htmlFor="signup-confirm" className="block text-xs font-medium text-slate-300 mb-1.5">Confirm Password <span className="text-red-400">*</span></label>
                <div className="relative">
                  <input
                    id="signup-confirm"
                    value={confirm}
                    onChange={e => { setConfirm(e.target.value); setErrorMsg(null); }}
                    type={showConfirm ? "text" : "password"}
                    autoComplete="new-password"
                    placeholder="Repeat password"
                    className={`w-full bg-white/5 border rounded-xl pl-4 pr-10 py-2.5 text-white placeholder-slate-500 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500/50 ${confirm && confirm !== password ? "border-red-500/50" : "border-white/10 focus:border-indigo-500/30"}`}
                  />
                  <button
                    type="button"
                    onClick={() => setShowConfirm(!showConfirm)}
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-200 transition-colors"
                    aria-label={showConfirm ? "Hide confirm password" : "Show confirm password"}
                  >
                    {showConfirm ? <EyeOff size={16} aria-hidden="true" /> : <Eye size={16} aria-hidden="true" />}
                  </button>
                </div>
                {confirm && confirm !== password && (
                  <p className="text-xs text-red-400 mt-1">Passwords do not match</p>
                )}
              </div>
            </div>

            <div className="flex items-start gap-2.5 pt-1">
              <input
                type="checkbox"
                id="agree"
                checked={agreed}
                onChange={e => { setAgreed(e.target.checked); setErrorMsg(null); }}
                className="w-4 h-4 mt-0.5 rounded border-white/20 accent-indigo-500 shrink-0"
              />
              <label htmlFor="agree" className="text-xs text-slate-400 leading-relaxed">
                I agree to the{" "}
                <button type="button" onClick={() => setLegalDoc("terms")} className="text-indigo-400 hover:text-indigo-300 underline cursor-pointer">Terms of Service</button>{" "}
                and{" "}
                <button type="button" onClick={() => setLegalDoc("privacy")} className="text-indigo-400 hover:text-indigo-300 underline cursor-pointer">Privacy Policy</button>
              </label>
            </div>

            <button
              type="submit"
              disabled={!fullName.trim() || !email.trim() || !password || password.length < 12 || password !== confirm || !agreed || loading || !!successMsg}
              className="w-full mt-5 py-3 bg-gradient-to-r from-indigo-500 to-violet-600 text-white font-semibold rounded-xl hover:from-indigo-600 hover:to-violet-700 transition-all shadow-lg shadow-indigo-900/50 disabled:opacity-40 disabled:cursor-not-allowed flex items-center justify-center gap-2"
            >
              {loading ? (
                <>
                  <Loader2 size={16} className="animate-spin" />
                  <span>Creating Account...</span>
                </>
              ) : (
                <span>Create Account</span>
              )}
            </button>
          </form>

          <p className="text-center text-sm text-slate-500 mt-5">
            Already have an account?{" "}
            <button type="button" onClick={() => setPage("login")} className="text-indigo-400 hover:text-indigo-300 font-medium cursor-pointer">Sign in</button>
          </p>
        </div>
      </div>

      <AccessibleModal
        isOpen={Boolean(legalDoc)}
        onClose={() => setLegalDoc(null)}
        labelledBy="signup-legal-title"
      >
        <div className="flex items-center justify-between border-b border-slate-100 pb-3">
          <h3 id="signup-legal-title" className="text-sm font-bold text-slate-800">
            {legalDoc === "terms" ? "Terms of Service" : "Privacy Policy"}
          </h3>
          <button
            type="button"
            onClick={() => setLegalDoc(null)}
            aria-label="Close legal dialog"
            className="text-slate-400 hover:text-slate-600 p-1 rounded-lg"
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>
        <p className="text-xs text-slate-600 leading-relaxed">
          {legalDoc === "terms"
            ? "Accounts created on AI Business Operations Copilot receive an isolated workspace tenant. Users agree to maintain strong passphrases (minimum 12 characters) and verify all generated financial records."
            : "Your customer, inventory, invoice, employee, and settings data remain strictly scoped to your tenant account and protected with HttpOnly session cookies and CSRF tokens."}
        </p>
        <div className="flex justify-end pt-2">
          <button
            type="button"
            onClick={() => setLegalDoc(null)}
            className="px-4 py-2 rounded-xl text-xs font-semibold bg-indigo-600 text-white hover:bg-indigo-700"
          >
            Done
          </button>
        </div>
      </AccessibleModal>
    </div>
  );
}


// ─── Dashboard Page ───────────────────────────────────────────────────────────

function DashboardPage({ setPage, user }: { setPage: (p: Page) => void; user: UserSession | null }) {
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [insights, setInsights] = useState<DashboardInsight[]>([]);
  const [activity, setActivity] = useState<DashboardActivity[]>([]);
  const [salesOverview, setSalesOverview] = useState<SalesOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [dashboardError, setDashboardError] = useState<string | null>(null);
  const [revenueMonthFilter, setRevenueMonthFilter] = useState<string>("Full Year");

  const loadDashboard = async () => {
    try {
      const [statsData, insightsData, activityData, salesData] = await Promise.all([
        api.getDashboardStats().catch(() => null),
        api.getDashboardInsights().catch(() => []),
        api.getDashboardActivity().catch(() => []),
        api.getSalesOverview().catch(() => null),
      ]);
      if (statsData) setStats(statsData);
      if (insightsData.length > 0) setInsights(insightsData);
      if (activityData.length > 0) setActivity(activityData);
      if (salesData) setSalesOverview(salesData);
    } catch (err: any) {
      setDashboardError(err?.message || "Failed to load dashboard data.");
    } finally {
      setLoading(false);
      setIsRefreshing(false);
    }
  };

  useEffect(() => {
    loadDashboard();
  }, []);

  const handleRefresh = async () => {
    setIsRefreshing(true);
    setDashboardError(null);
    await loadDashboard();
  };

  const kpis = stats?.kpis || {
    today_revenue: "₹0", today_revenue_change: "0%",
    monthly_revenue: "₹0", monthly_revenue_change: "0%",
    active_customers: "0", active_customers_change: "0%",
    pending_orders: "0", pending_orders_change: "0",
    inventory_health: "0%", inventory_health_change: "No products",
    business_health: "0/100",
    business_health_change: "New Workspace"
  };

  const allMonthlyData = salesOverview?.monthly || [];
  const currentRevenueData = revenueMonthFilter === "Full Year"
    ? allMonthlyData
    : allMonthlyData.filter((d) => String(d.month || "").toLowerCase() === revenueMonthFilter.toLowerCase());
  const currentCategoryData = salesOverview?.product_categories || [];
  const currentGrowthData = salesOverview?.customer_growth || [];

  const lowStockItems = stats?.low_stock_alerts || [];

  if (loading) {
    return (
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <div className="w-56 h-8 bg-slate-200 rounded-xl animate-pulse" />
          <div className="w-24 h-8 bg-slate-200 rounded-xl animate-pulse" />
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-4">
          {Array.from({ length: 6 }).map((_, i) => (
            <SkeletonKPI key={i} />
          ))}
        </div>
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
          <div className="lg:col-span-2">
            <SkeletonChart />
          </div>
          <div className="lg:col-span-1">
            <SkeletonChart />
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Welcome Banner */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-lg sm:text-xl font-bold text-slate-800 truncate">Welcome back, {user?.name || "User"} 👋</h2>
          <p className="text-xs text-slate-500 mt-0.5">Here is your business operations overview for today.</p>
        </div>
        <button
          type="button"
          onClick={handleRefresh}
          disabled={isRefreshing}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-200 bg-white text-slate-600 hover:bg-slate-50 text-xs font-medium shadow-2xs transition-colors disabled:opacity-50 cursor-pointer shrink-0"
          title="Refresh Dashboard"
        >
          <RefreshCw size={13} aria-hidden="true" className={isRefreshing ? "animate-spin text-indigo-500" : ""} />
          <span>{isRefreshing ? "Refreshing..." : "Refresh"}</span>
        </button>
      </div>

      <ErrorBanner message={dashboardError} onRetry={handleRefresh} />

      {/* KPI row */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-4">
        {[
          { title: "Today's Revenue", value: kpis.today_revenue, change: kpis.today_revenue_change, icon: DollarSign, color: "bg-indigo-500" },
          { title: "Monthly Revenue", value: kpis.monthly_revenue, change: kpis.monthly_revenue_change, icon: TrendingUp, color: "bg-violet-500" },
          { title: "Active Customers", value: kpis.active_customers, change: kpis.active_customers_change, icon: Users, color: "bg-cyan-500" },
          { title: "Pending Orders", value: kpis.pending_orders, change: kpis.pending_orders_change, icon: ShoppingCart, color: "bg-amber-500" },
          { title: "Inventory Health", value: kpis.inventory_health, change: kpis.inventory_health_change, icon: Package, color: "bg-rose-500" },
          { title: "Business Health", value: kpis.business_health, change: kpis.business_health_change, icon: Activity, color: "bg-emerald-500" },
        ].map(card => <KPICard key={card.title} {...card} />)}
      </div>

      {/* Charts row */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <div className="lg:col-span-2 bg-white rounded-2xl p-5 border border-slate-100 shadow-sm min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-5">
            <div>
              <h2 className="text-sm font-semibold text-slate-800">Revenue Overview</h2>
              <p className="text-xs text-slate-400 mt-0.5">Revenue vs Expenses ({revenueMonthFilter === "Full Year" ? `Year ${new Date().getFullYear()}` : revenueMonthFilter})</p>
            </div>
            <select
              aria-label="Filter revenue overview by month"
              value={revenueMonthFilter}
              onChange={(e) => setRevenueMonthFilter(e.target.value)}
              className="text-xs border border-slate-200 rounded-lg px-3 py-1.5 text-slate-600 bg-white"
            >
              <option value="Full Year">Full Year {new Date().getFullYear()}</option>
              {["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"].map(m => (
                <option key={m} value={m}>{m}</option>
              ))}
            </select>
          </div>
          {currentRevenueData.some((d: any) => (d.revenue || 0) > 0 || (d.expenses || 0) > 0) ? (
            <ResponsiveContainer width="100%" height={220}>
              <AreaChart data={currentRevenueData}>
                <CartesianGrid key="cg" strokeDasharray="3 3" stroke="#f1f5f9" />
                <XAxis key="x" dataKey="month" tick={{ fontSize: 11, fill: "#94a3b8" }} axisLine={false} tickLine={false} />
                <YAxis key="y" tick={{ fontSize: 11, fill: "#94a3b8" }} axisLine={false} tickLine={false} tickFormatter={v => `₹${v / 1000}k`} />
                <Tooltip key="tt" formatter={(v: any) => [`₹${v.toLocaleString()}`, ""]} contentStyle={{ fontSize: 12, borderRadius: 10, border: "1px solid #e2e8f0" }} />
                <Legend key="lg" wrapperStyle={{ fontSize: 11 }} />
                <Area key="revenue" type="monotone" dataKey="revenue" name="Revenue" stroke="#4f46e5" strokeWidth={2.5} fill="url(#dash-rev)" dot={false} />
                <Area key="expenses" type="monotone" dataKey="expenses" name="Expenses" stroke="#8b5cf6" strokeWidth={2} fill="url(#dash-exp)" dot={false} />
              </AreaChart>
            </ResponsiveContainer>
          ) : (
            <div className="h-56 flex flex-col items-center justify-center text-center text-slate-400">
              <TrendingUp size={32} className="text-slate-300 mb-2" />
              <p className="text-xs font-semibold text-slate-600">No revenue data recorded</p>
              <p className="text-[11px] text-slate-400 mt-0.5">Create your first invoice to generate revenue trends.</p>
            </div>
          )}
        </div>
        <div className="bg-white rounded-2xl p-5 border border-slate-100 shadow-sm flex flex-col justify-between">
          <h2 className="text-sm font-semibold text-slate-800 mb-1">Sales by Category</h2>
          <p className="text-xs text-slate-400 mb-4">Current distribution</p>
          {currentCategoryData.length > 0 ? (
            <>
              <ResponsiveContainer width="100%" height={160}>
                <RePieChart>
                  <Pie key="pie" data={currentCategoryData} cx="50%" cy="50%" innerRadius={45} outerRadius={70} paddingAngle={3} dataKey="value">
                    {currentCategoryData.map((e, i) => <Cell key={`dash-pie-${i}`} fill={e.color} />)}
                  </Pie>
                  <Tooltip key="tt" formatter={(v: any) => [`${v}%`, ""]} contentStyle={{ fontSize: 11, borderRadius: 8 }} />
                </RePieChart>
              </ResponsiveContainer>
              <div className="space-y-2 mt-2">
                {currentCategoryData.map(({ name, value, color }) => (
                  <div key={name} className="flex items-center justify-between text-xs">
                    <div className="flex items-center gap-2">
                      <div className="w-2 h-2 rounded-full" style={{ background: color }} />
                      <span className="text-slate-600">{name}</span>
                    </div>
                    <span className="font-semibold text-slate-700">{value}%</span>
                  </div>
                ))}
              </div>
            </>
          ) : (
            <div className="flex-1 flex flex-col items-center justify-center py-6 text-center text-slate-400">
              <Package size={28} className="mx-auto mb-2 text-slate-300" />
              <p className="text-xs font-medium text-slate-600">No product sales yet</p>
              <p className="text-[11px] text-slate-400 mt-0.5">Recorded invoice sales will categorize automatically.</p>
            </div>
          )}
        </div>
      </div>

      {/* Bottom row */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        {/* AI Insights */}
        <div className="bg-gradient-to-br from-indigo-50 to-violet-50 rounded-2xl p-5 border border-indigo-100">
          <div className="flex items-center gap-2 mb-4">
            <div className="w-7 h-7 rounded-lg bg-gradient-to-br from-indigo-500 to-violet-600 flex items-center justify-center">
              <Sparkles size={14} className="text-white" />
            </div>
            <h2 className="text-sm font-semibold text-slate-800">AI Insights</h2>
          </div>
          <div className="space-y-3">
            {insights.length > 0 ? (
              insights.map(({ text, type }, i) => {
                const colors: Record<string, string> = {
                  positive: "text-emerald-700 bg-emerald-50 border-emerald-200",
                  warning: "text-amber-700 bg-amber-50 border-amber-200",
                  danger: "text-red-600 bg-red-50 border-red-200",
                  info: "text-indigo-700 bg-indigo-50 border-indigo-200"
                };
                return (
                  <div key={i} className={`text-xs p-3 rounded-xl border ${colors[type] || colors.info} leading-relaxed`}>
                    {text}
                  </div>
                );
              })
            ) : (
              <div className="text-xs p-4 rounded-xl border border-indigo-200 bg-white/70 text-slate-500 text-center">
                <Sparkles size={20} className="mx-auto mb-2 text-indigo-400" />
                Add your business records to unlock automated AI insights.
              </div>
            )}
          </div>
        </div>

        {/* Recent Activity */}
        <div className="bg-white rounded-2xl p-5 border border-slate-100 shadow-sm">
          <h2 className="text-sm font-semibold text-slate-800 mb-4">Recent Activity</h2>
          <div className="space-y-4">
            {activity.length > 0 ? (
              activity.map(({ text, time, color }, i) => (
                <div key={i} className="flex items-start gap-3">
                  <div className="w-7 h-7 rounded-full bg-slate-50 flex items-center justify-center shrink-0">
                    <Activity size={13} className={color} />
                  </div>
                  <div className="min-w-0">
                    <p className="text-xs text-slate-700 leading-relaxed">{text}</p>
                    <p className="text-xs text-slate-400 mt-0.5">{time}</p>
                  </div>
                </div>
              ))
            ) : (
              <div className="py-6 text-center text-slate-400">
                <Activity size={22} className="mx-auto mb-2 text-slate-300" />
                <p className="text-xs">No recent activity recorded.</p>
                <p className="text-[11px] text-slate-400 mt-0.5">Actions you take will be logged here.</p>
              </div>
            )}
          </div>
        </div>

        {/* Quick Actions + Low Stock */}
        <div className="space-y-4">
          <div className="bg-white rounded-2xl p-5 border border-slate-100 shadow-sm">
            <h2 className="text-sm font-semibold text-slate-800 mb-3">Quick Actions</h2>
            <div className="grid grid-cols-3 gap-2">
              {[
                { label: "Invoice", icon: FileText, onClick: () => setPage("invoices") },
                { label: "AI Report", icon: Bot, onClick: () => setPage("copilot") },
                { label: "Add Customer", icon: Users, onClick: () => setPage("customers") },
              ].map(({ label, icon: Icon, onClick }) => (
                <button key={label} onClick={onClick} className="flex flex-col items-center gap-2 p-3 rounded-xl bg-slate-50 hover:bg-indigo-50 hover:text-indigo-600 transition-colors group">
                  <Icon size={18} className="text-slate-400 group-hover:text-indigo-500" />
                  <span className="text-xs font-medium text-slate-600 group-hover:text-indigo-600">{label}</span>
                </button>
              ))}
            </div>
          </div>
          <div className="bg-white rounded-2xl p-5 border border-slate-100 shadow-sm">
            <div className="flex items-center justify-between mb-3">
              <h2 className="text-sm font-semibold text-slate-800">Low Stock Alerts</h2>
              <AlertTriangle size={14} className="text-amber-500" />
            </div>
            <div className="space-y-2.5">
              {lowStockItems.map((p) => {
                const max = p.reorder || 25;
                const stock = p.stock;
                return (
                  <div key={p.name}>
                    <div className="flex justify-between text-xs mb-1">
                      <span className="text-slate-600 truncate">{p.name}</span>
                      <span className={`font-semibold ${stock === 0 ? "text-red-500" : "text-amber-600"}`}>{stock}/{max}</span>
                    </div>
                    <div className="h-1.5 bg-slate-100 rounded-full overflow-hidden">
                      <div
                        className={`h-full rounded-full ${stock === 0 ? "bg-red-500" : stock / max < 0.3 ? "bg-amber-500" : "bg-emerald-500"}`}
                        style={{ width: `${Math.min(100, (stock / Math.max(1, max)) * 100)}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </div>

      {/* Customer growth chart */}
      <div className="bg-white rounded-2xl p-5 border border-slate-100 shadow-sm">
        <div className="flex items-center justify-between mb-5">
          <div>
            <h2 className="text-sm font-semibold text-slate-800">Customer Growth</h2>
            <p className="text-xs text-slate-400 mt-0.5">New vs Returning</p>
          </div>
          <button onClick={() => setPage("customers")} className="text-xs font-medium text-indigo-600 hover:text-indigo-700 flex items-center gap-1">
            View All <ArrowUpRight size={12} />
          </button>
        </div>
        <ResponsiveContainer width="100%" height={180}>
          <BarChart data={currentGrowthData} barSize={18}>
            <CartesianGrid key="cg" strokeDasharray="3 3" stroke="#f1f5f9" />
            <XAxis key="x" dataKey="month" tick={{ fontSize: 11, fill: "#94a3b8" }} axisLine={false} tickLine={false} />
            <YAxis key="y" tick={{ fontSize: 11, fill: "#94a3b8" }} axisLine={false} tickLine={false} />
            <Tooltip key="tt" contentStyle={{ fontSize: 12, borderRadius: 10, border: "1px solid #e2e8f0" }} />
            <Legend key="lg" wrapperStyle={{ fontSize: 11 }} />
            <Bar key="new" dataKey="new" name="New Customers" fill="#4f46e5" radius={[4, 4, 0, 0]} />
            <Bar key="returning" dataKey="returning" name="Returning" fill="#8b5cf6" radius={[4, 4, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

// ─── AI Business Health Page ──────────────────────────────────────────────────

function BusinessHealthPage({ setPage }: { setPage: (p: Page) => void }) {
  const [healthData, setHealthData] = useState<BusinessHealthData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchHealth = () => {
    setLoading(true);
    setError(null);
    api.getBusinessHealth()
      .then((data) => {
        setHealthData(data);
        setLoading(false);
      })
      .catch((err) => {
        setError(err.message || "Failed to load business health metrics");
        setLoading(false);
      });
  };

  useEffect(() => {
    fetchHealth();
  }, []);

  const overallScore = healthData?.overall_score ?? healthData?.score ?? 0;
  const healthLevel = healthData?.health_level ?? (loading ? "Loading..." : "New Workspace");

  const getLevelStyles = (level: string) => {
    switch (level) {
      case "Excellent":
        return {
          badge: "bg-emerald-500/20 text-emerald-300 border-emerald-500/40",
          ring: "text-emerald-400",
          bar: "from-emerald-500 to-teal-400",
          chip: "bg-emerald-500/10 text-emerald-400 border-emerald-500/20",
        };
      case "Good":
        return {
          badge: "bg-indigo-500/20 text-indigo-300 border-indigo-500/40",
          ring: "text-indigo-400",
          bar: "from-indigo-500 to-violet-500",
          chip: "bg-indigo-500/10 text-indigo-400 border-indigo-500/20",
        };
      case "Needs Attention":
        return {
          badge: "bg-amber-500/20 text-amber-300 border-amber-500/40",
          ring: "text-amber-400",
          bar: "from-amber-500 to-yellow-400",
          chip: "bg-amber-500/10 text-amber-400 border-amber-500/20",
        };
      case "At Risk":
        return {
          badge: "bg-orange-500/20 text-orange-300 border-orange-500/40",
          ring: "text-orange-400",
          bar: "from-orange-500 to-rose-400",
          chip: "bg-orange-500/10 text-orange-400 border-orange-500/20",
        };
      case "New Workspace":
        return {
          badge: "bg-slate-500/20 text-slate-300 border-slate-500/40",
          ring: "text-slate-400",
          bar: "from-slate-500 to-indigo-500",
          chip: "bg-slate-500/10 text-slate-400 border-slate-500/20",
        };
      default:
        return {
          badge: "bg-rose-500/20 text-rose-300 border-rose-500/40",
          ring: "text-rose-400",
          bar: "from-rose-500 to-red-600",
          chip: "bg-rose-500/10 text-rose-400 border-rose-500/20",
        };
    }
  };

  const levelStyles = getLevelStyles(healthLevel);

  const componentIcons: Record<string, any> = {
    sales_growth: TrendingUp,
    profit_margin: PieChart,
    inventory_health: Package,
    customer_churn: Users,
    outstanding_invoices: FileText,
    employee_performance: UserCheck,
  };

  const componentPages: Record<string, Page> = {
    sales_growth: "sales",
    profit_margin: "profit",
    inventory_health: "inventory",
    customer_churn: "customers",
    outstanding_invoices: "invoices",
    employee_performance: "employees",
  };

  const componentDescriptions: Record<string, string> = {
    sales_growth: "Evaluates MoM revenue velocity and invoice generation volume.",
    profit_margin: "Realized gross margins across active software licenses and products.",
    inventory_health: "Proportions of catalog products safely above reorder points.",
    customer_churn: "ML-predicted customer retention and churn risk probabilities.",
    outstanding_invoices: "Receivables collection rates and overdue invoice penalties.",
    employee_performance: "Company-wide employee performance ratings and attendance.",
  };

  const components = healthData?.components && Array.isArray(healthData.components)
    ? healthData.components
    : [];

  return (
    <div className="space-y-6">
      {/* Top Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold text-slate-800 flex items-center gap-2.5">
            <Activity className="text-indigo-600" size={24} aria-hidden="true" />
            AI Business Health
          </h2>
          <p className="text-xs text-slate-500 mt-1">
            Real-time holistic business operational health index calculated dynamically from live business records
          </p>
        </div>
        <div className="flex items-center gap-3">
          <span className="text-xs text-slate-400">
            Last Updated: <strong className="text-slate-600">{healthData?.last_updated || "Live"}</strong>
          </span>
          <GradientButton onClick={fetchHealth} disabled={loading} size="sm">
            <RefreshCw size={13} className={loading ? "animate-spin" : ""} />
            {loading ? "Recalculating..." : "Refresh Health"}
          </GradientButton>
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-amber-50 border border-amber-200 text-amber-800 text-xs flex items-center gap-2">
          <AlertTriangle size={15} className="shrink-0" />
          <span>{error} (Showing latest cached metrics)</span>
        </div>
      )}

      {/* Main Hero Card */}
      <div className="bg-gradient-to-br from-slate-900 via-indigo-950 to-slate-900 rounded-3xl p-7 text-white shadow-xl relative overflow-hidden border border-slate-800">
        <div className="absolute top-0 right-0 w-96 h-96 bg-indigo-500/10 rounded-full blur-3xl pointer-events-none" />
        <div className="relative z-10">
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-6 pb-6 border-b border-white/10">
            <div className="flex items-center gap-5">
              <div className="w-20 h-20 rounded-2xl bg-white/10 backdrop-blur-md border border-white/15 flex flex-col items-center justify-center shrink-0 shadow-inner">
                <span className="text-3xl font-extrabold tracking-tight text-white">{overallScore}</span>
                <span className="text-[10px] text-slate-400 font-semibold tracking-wider uppercase">/ 100</span>
              </div>
              <div>
                <div className="flex items-center gap-2.5 mb-1.5">
                  <h2 className="text-lg font-bold text-white">Overall Business Health Score</h2>
                  <span className={`px-3 py-0.5 rounded-full text-xs font-semibold border ${levelStyles.badge}`}>
                    {healthLevel}
                  </span>
                </div>
                <p className="text-xs text-slate-300 max-w-xl leading-relaxed">
                  Composite rating dynamically synthesized across 6 operational dimensions: Sales, Profit Margins, Inventory Stock, Churn Risk, Invoices, and Workforce Efficiency.
                </p>
              </div>
            </div>

            <div className="flex items-center gap-3">
              <div className="px-3.5 py-2 rounded-xl bg-white/5 border border-white/10 flex items-center gap-2">
                <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
                <span className="text-xs font-medium text-slate-300">Live AI Backend Engine</span>
              </div>
            </div>
          </div>

          {/* Progress bar */}
          <div className="pt-5">
            <div className="flex items-center justify-between text-xs text-slate-400 mb-2 font-medium">
              <span>Overall Score Progress</span>
              <span className="text-white font-bold">{overallScore}% Capacity</span>
            </div>
            <div className="h-3 bg-white/10 rounded-full overflow-hidden p-0.5 backdrop-blur-sm">
              <div
                className={`h-full rounded-full bg-gradient-to-r ${levelStyles.bar} transition-all duration-700`}
                style={{ width: `${Math.min(100, Math.max(0, overallScore))}%` }}
              />
            </div>
          </div>
        </div>
      </div>

      {/* 6 Component Breakdown Grid */}
      <div>
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-sm font-semibold text-slate-800 flex items-center gap-2">
            <Sparkles size={16} className="text-indigo-600" />
            Six Core Operational Dimensions
          </h2>
          <span className="text-xs text-slate-500 font-medium">100% Data-Driven from SQLite</span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
          {components.length > 0 ? (
            components.map((c: any) => {
              const Icon = componentIcons[c.key] || Activity;
              const targetPage = componentPages[c.key];
              const desc = componentDescriptions[c.key] || "";
              const isHealthy = c.score >= 75;
              const isWarning = c.score >= 50 && c.score < 75;

              return (
                <div
                  key={c.key}
                  className="bg-white rounded-2xl p-5 border border-slate-100 shadow-sm hover:shadow-md transition-all flex flex-col justify-between"
                >
                  <div>
                    <div className="flex items-start justify-between mb-3">
                      <div className="flex items-center gap-3">
                        <div className="w-10 h-10 rounded-xl bg-indigo-50 text-indigo-600 flex items-center justify-center shrink-0">
                          <Icon size={18} />
                        </div>
                        <div>
                          <h3 className="text-sm font-semibold text-slate-800">{c.name}</h3>
                          <span className="text-[11px] text-slate-400 font-medium">Weight: {c.weight_pct || `${Math.round((c.weight || 0.15) * 100)}%`}</span>
                        </div>
                      </div>
                      <span
                        className={`text-xs px-2 py-0.5 rounded-md font-semibold border ${isHealthy
                          ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                          : isWarning
                            ? "bg-amber-50 text-amber-700 border-amber-200"
                            : "bg-red-50 text-red-600 border-red-200"
                          }`}
                      >
                        {c.score}/100
                      </span>
                    </div>

                    <p className="text-xs text-slate-500 mb-4 leading-relaxed">{desc}</p>

                    <div className="space-y-1.5 mb-4">
                      <div className="flex justify-between items-center text-xs">
                        <span className="text-slate-400 font-medium">Live Metric</span>
                        <span className="font-semibold text-slate-700">{c.metric}</span>
                      </div>
                      <div className="h-2 bg-slate-100 rounded-full overflow-hidden">
                        <div
                          className={`h-full rounded-full transition-all duration-500 ${isHealthy ? "bg-emerald-500" : isWarning ? "bg-amber-500" : "bg-red-500"}`}
                          style={{ width: `${Math.min(100, Math.max(0, c.score))}%` }}
                        />
                      </div>
                    </div>
                  </div>

                  {targetPage && (
                    <button
                      onClick={() => setPage(targetPage)}
                      className="w-full mt-2 py-2 px-3 rounded-xl bg-slate-50 hover:bg-indigo-50 hover:text-indigo-600 text-slate-600 text-xs font-semibold flex items-center justify-center gap-1.5 transition-colors group"
                    >
                      <span>View {c.name}</span>
                      <ChevronRight size={13} className="text-slate-400 group-hover:text-indigo-600 transition-transform group-hover:translate-x-0.5" />
                    </button>
                  )}
                </div>
              );
            })
          ) : (
            <div className="col-span-full bg-white rounded-2xl p-8 border border-slate-100 shadow-sm text-center">
              <Activity size={36} className="text-indigo-400 mx-auto mb-3" />
              <h3 className="text-sm font-semibold text-slate-700">No Operational Data Recorded Yet</h3>
              <p className="text-xs text-slate-400 mt-1 max-w-md mx-auto">
                Your business health score is dynamically computed from live customer, inventory, invoice, and team metrics. Add business records across the workspace to evaluate operational strength.
              </p>
            </div>
          )}
        </div>
      </div>

      {/* Why Your Score Changed Section */}
      <div className="bg-white rounded-2xl p-6 border border-slate-100 shadow-sm">
        <div className="flex items-center gap-2 mb-4">
          <div className="w-8 h-8 rounded-xl bg-indigo-50 flex items-center justify-center text-indigo-600">
            <BarChart2 size={16} />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-slate-800">Why Your Score Changed</h2>
            <p className="text-xs text-slate-400">Data-driven explanations based on live business events and calculations</p>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {(healthData?.reasons && healthData.reasons.length > 0 ? healthData.reasons : []).map((r, i) => {
            const isPositive = r.type === "positive";
            return (
              <div
                key={i}
                className={`p-3.5 rounded-xl border flex items-start gap-3 text-xs leading-relaxed transition-all ${isPositive
                  ? "bg-emerald-50/70 border-emerald-100 text-emerald-900"
                  : "bg-amber-50/70 border-amber-100 text-amber-900"
                  }`}
              >
                <span
                  className={`inline-flex items-center justify-center w-5 h-5 rounded-full shrink-0 font-bold text-xs ${isPositive ? "bg-emerald-100 text-emerald-700" : "bg-amber-100 text-amber-700"
                    }`}
                >
                  {isPositive ? "↑" : "↓"}
                </span>
                <span className="min-w-0 font-medium">{r.text}</span>
              </div>
            );
          })}
          {(!healthData?.reasons || healthData.reasons.length === 0) && (
            <div className="col-span-full py-6 text-center text-slate-400 text-xs">
              <Sparkles size={20} className="mx-auto mb-2 text-slate-300" />
              No score adjustments logged yet. Dynamic performance observations will appear as operations take place.
            </div>
          )}
        </div>
      </div>

      {/* Strategic Actions / Recommendations */}
      <div className="bg-gradient-to-br from-indigo-50 to-violet-50 rounded-2xl p-6 border border-indigo-100 shadow-sm">
        <div className="flex items-center gap-2 mb-4">
          <div className="w-8 h-8 rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 flex items-center justify-center text-white">
            <Zap size={16} />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-slate-800">AI Health Improvement Recommendations</h2>
            <p className="text-xs text-slate-500">Automated actionable steps to boost your business health score</p>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div className="bg-white/80 backdrop-blur-sm p-4 rounded-xl border border-indigo-100 flex flex-col justify-between">
            <div>
              <p className="text-xs font-semibold text-slate-800 mb-1">Restock Low-Stock SKUs</p>
              <p className="text-xs text-slate-500 leading-relaxed">
                Restocking critically low inventory units will recover +5 to +8 points on your overall score.
              </p>
            </div>
            <button
              onClick={() => setPage("inventory")}
              className="mt-3 text-xs text-indigo-600 font-semibold hover:text-indigo-700 text-left"
            >
              Go to Inventory →
            </button>
          </div>

          <div className="bg-white/80 backdrop-blur-sm p-4 rounded-xl border border-indigo-100 flex flex-col justify-between">
            <div>
              <p className="text-xs font-semibold text-slate-800 mb-1">Follow up on Overdue Invoices</p>
              <p className="text-xs text-slate-500 leading-relaxed">
                Collecting pending and overdue invoice receivables will boost the Outstanding Invoices sub-score.
              </p>
            </div>
            <button
              onClick={() => setPage("invoices")}
              className="mt-3 text-xs text-indigo-600 font-semibold hover:text-indigo-700 text-left"
            >
              View Invoices →
            </button>
          </div>

          <div className="bg-white/80 backdrop-blur-sm p-4 rounded-xl border border-indigo-100 flex flex-col justify-between">
            <div>
              <p className="text-xs font-semibold text-slate-800 mb-1">Customer Retention Campaign</p>
              <p className="text-xs text-slate-500 leading-relaxed">
                Re-engage accounts flagged by the ML churn prediction model with targeted renewal incentives.
              </p>
            </div>
            <button
              onClick={() => setPage("customers")}
              className="mt-3 text-xs text-indigo-600 font-semibold hover:text-indigo-700 text-left"
            >
              Review Customers →
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

// ─── AI Action Center Page ───────────────────────────────────────────────────

function ActionCenterPage({ setPage }: { setPage: (page: Page) => void }) {
  const [data, setData] = useState<ActionCenterData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedPriority, setSelectedPriority] = useState<string>("all");
  const [selectedCategory, setSelectedCategory] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [resolvedIds, setResolvedIds] = useState<string[]>(() => {
    try {
      const saved = localStorage.getItem("bizops_resolved_actions");
      return saved ? JSON.parse(saved) : [];
    } catch {
      return [];
    }
  });
  const [viewMode, setViewMode] = useState<"active" | "resolved">("active");
  const [expandedReasonId, setExpandedReasonId] = useState<string | null>(null);

  const fetchActionCenterData = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getActionCenter();
      setData(res);
    } catch (err: any) {
      console.error("Failed to load Action Center data:", err);
      setError("Unable to load live operational actions from database. Please check your backend connection.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchActionCenterData();
  }, []);

  const handleToggleResolve = (id: string) => {
    setResolvedIds((prev) => {
      const next = prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id];
      try {
        localStorage.setItem("bizops_resolved_actions", JSON.stringify(next));
      } catch { }
      return next;
    });
  };

  const categoryIcons: Record<string, any> = {
    inventory: Package,
    customers: Users,
    customer_churn: Users,
    invoices: FileText,
    sales: TrendingUp,
    profit: PieChart,
    employees: UserCheck,
  };

  const categoryLabels: Record<string, string> = {
    inventory: "Inventory",
    customers: "Customer Churn",
    customer_churn: "Customer Churn",
    invoices: "Invoices & Receivables",
    sales: "Sales Opportunities",
    profit: "Profit Optimization",
    employees: "Employee Operations",
  };

  const priorityStyles: Record<string, { badge: string; border: string; bg: string; dot: string; label: string }> = {
    critical: {
      badge: "bg-red-50 text-red-700 border-red-200",
      border: "border-red-200 hover:border-red-300",
      bg: "bg-gradient-to-r from-red-50/50 via-white to-white",
      dot: "bg-red-500",
      label: "Critical Priority",
    },
    high: {
      badge: "bg-amber-50 text-amber-700 border-amber-200",
      border: "border-amber-200 hover:border-amber-300",
      bg: "bg-gradient-to-r from-amber-50/40 via-white to-white",
      dot: "bg-amber-500",
      label: "High Priority",
    },
    medium: {
      badge: "bg-yellow-50 text-yellow-800 border-yellow-200",
      border: "border-yellow-200 hover:border-yellow-300",
      bg: "bg-gradient-to-r from-yellow-50/30 via-white to-white",
      dot: "bg-yellow-500",
      label: "Medium Priority",
    },
    low: {
      badge: "bg-emerald-50 text-emerald-700 border-emerald-200",
      border: "border-emerald-200 hover:border-emerald-300",
      bg: "bg-gradient-to-r from-emerald-50/30 via-white to-white",
      dot: "bg-emerald-500",
      label: "Low Priority",
    },
  };

  const allItems: ActionItem[] = data?.actions || data?.items || [];
  const activeItems = allItems.filter((i) => !resolvedIds.includes(i.id));
  const resolvedItems = allItems.filter((i) => resolvedIds.includes(i.id));

  const itemsToDisplay = (viewMode === "active" ? activeItems : resolvedItems).filter((item: ActionItem) => {
    if (selectedPriority !== "all" && item.priority !== selectedPriority) return false;
    if (selectedCategory !== "all") {
      const matchCat = item.category === selectedCategory ||
        (selectedCategory === "customers" && item.category === "customer_churn") ||
        (selectedCategory === "customer_churn" && item.category === "customers");
      if (!matchCat) return false;
    }
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      const matchTitle = item.title?.toLowerCase().includes(q);
      const matchDesc = (item.description || item.problem || "").toLowerCase().includes(q);
      const matchRec = (item.recommendation || "").toLowerCase().includes(q);
      const matchMetric = (item.metric || item.data_metrics || "").toLowerCase().includes(q);
      if (!matchTitle && !matchDesc && !matchRec && !matchMetric) return false;
    }
    return true;
  });

  return (
    <div className="space-y-6">
      {/* Header Banner */}
      <div className="relative overflow-hidden rounded-2xl bg-gradient-to-br from-slate-900 via-indigo-950 to-slate-900 p-6 md:p-8 text-white shadow-xl">
        <div className="absolute -right-16 -top-16 h-64 w-64 rounded-full bg-indigo-500/10 blur-3xl pointer-events-none" />
        <div className="absolute right-32 -bottom-16 h-64 w-64 rounded-full bg-amber-500/10 blur-3xl pointer-events-none" />

        <div className="relative z-10 flex flex-col md:flex-row md:items-center md:justify-between gap-6">
          <div className="space-y-2">
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-indigo-500/20 border border-indigo-400/30 text-indigo-300 text-xs font-semibold backdrop-blur-sm">
              <Zap size={13} className="text-amber-400" />
              Autonomous Operational Intelligence
            </div>
            <h2 className="text-2xl md:text-3xl font-bold tracking-tight text-white flex items-center gap-3">
              AI Action Center
            </h2>
            <p className="text-slate-300 text-sm max-w-2xl leading-relaxed">
              Real-time actionable decisions prioritized across inventory stockouts, ML customer churn risks, overdue receivables, sales opportunities, profit margins, and employee operations.
            </p>
          </div>

          <div className="flex items-center gap-3 self-start md:self-auto">
            <button
              onClick={fetchActionCenterData}
              disabled={loading}
              className="flex items-center gap-2 px-4 py-2.5 rounded-xl bg-white/10 hover:bg-white/15 border border-white/10 text-white text-xs font-semibold backdrop-blur-sm transition-all disabled:opacity-50 cursor-pointer"
            >
              <RefreshCw size={14} className={loading ? "animate-spin text-indigo-400" : "text-white"} />
              {loading ? "Analyzing..." : "Refresh Actions"}
            </button>
          </div>
        </div>

        {/* Priority Summary Metrics */}
        {data && (
          <div className="relative z-10 grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3 mt-6 pt-6 border-t border-white/10">
            <div className="bg-white/5 border border-white/10 rounded-xl p-3 backdrop-blur-sm">
              <p className="text-xs text-slate-400 font-medium">Total Pending</p>
              <p className="text-xl font-bold text-white mt-0.5">{activeItems.length}</p>
            </div>
            <div className="bg-red-500/10 border border-red-500/20 rounded-xl p-3 backdrop-blur-sm">
              <div className="flex items-center justify-between">
                <p className="text-xs text-red-300 font-medium">Critical</p>
                <span className="w-2 h-2 rounded-full bg-red-400 animate-pulse" />
              </div>
              <p className="text-xl font-bold text-red-400 mt-0.5">{data.summary.critical}</p>
            </div>
            <div className="bg-amber-500/10 border border-amber-500/20 rounded-xl p-3 backdrop-blur-sm">
              <div className="flex items-center justify-between">
                <p className="text-xs text-amber-300 font-medium">High</p>
                <span className="w-2 h-2 rounded-full bg-amber-400" />
              </div>
              <p className="text-xl font-bold text-amber-400 mt-0.5">{data.summary.high}</p>
            </div>
            <div className="bg-yellow-500/10 border border-yellow-500/20 rounded-xl p-3 backdrop-blur-sm">
              <div className="flex items-center justify-between">
                <p className="text-xs text-yellow-300 font-medium">Medium</p>
                <span className="w-2 h-2 rounded-full bg-yellow-400" />
              </div>
              <p className="text-xl font-bold text-yellow-300 mt-0.5">{data.summary.medium}</p>
            </div>
            <div className="bg-emerald-500/10 border border-emerald-500/20 rounded-xl p-3 backdrop-blur-sm col-span-2 sm:col-span-1">
              <div className="flex items-center justify-between">
                <p className="text-xs text-emerald-300 font-medium">Low</p>
                <span className="w-2 h-2 rounded-full bg-emerald-400" />
              </div>
              <p className="text-xl font-bold text-emerald-400 mt-0.5">{data.summary.low}</p>
            </div>
          </div>
        )}
      </div>

      {/* Control Bar: Filters, Search, and Tabs */}
      <div className="bg-white rounded-2xl p-5 border border-slate-100 shadow-sm space-y-4">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          {/* Active vs Resolved View Tabs */}
          <div className="flex items-center gap-1.5 p-1 bg-slate-100 rounded-xl w-fit">
            <button
              onClick={() => setViewMode("active")}
              className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold transition-all cursor-pointer ${viewMode === "active"
                ? "bg-white text-indigo-600 shadow-sm"
                : "text-slate-600 hover:text-slate-900"
                }`}
            >
              Active Actions ({activeItems.length})
            </button>
            <button
              onClick={() => setViewMode("resolved")}
              className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold transition-all cursor-pointer ${viewMode === "resolved"
                ? "bg-white text-indigo-600 shadow-sm"
                : "text-slate-600 hover:text-slate-900"
                }`}
            >
              Resolved History ({resolvedItems.length})
            </button>
          </div>

          {/* Search Input */}
          <div className="relative flex-1 max-w-md">
            <Search size={15} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search actions by keyword, customer, SKU, metric..."
              className="w-full pl-9 pr-4 py-2 bg-slate-50 border border-slate-200 rounded-xl text-xs text-slate-800 focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:bg-white transition-all"
            />
            {searchQuery && (
              <button
                type="button"
                aria-label="Clear action search"
                onClick={() => setSearchQuery("")}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600"
              >
                <X size={13} aria-hidden="true" />
              </button>
            )}
          </div>
        </div>

        {/* Priority & Category Filter Pills */}
        <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-100">
          <div className="flex items-center gap-1 text-xs text-slate-500 font-medium mr-2">
            <Filter size={13} className="text-slate-400" />
            <span>Priority:</span>
          </div>
          {[
            { id: "all", label: "All Priorities" },
            { id: "critical", label: "🔴 Critical" },
            { id: "high", label: "🟠 High" },
            { id: "medium", label: "🟡 Medium" },
            { id: "low", label: "🟢 Low" },
          ].map((p) => (
            <button
              key={p.id}
              onClick={() => setSelectedPriority(p.id)}
              className={`px-2.5 py-1 rounded-lg text-xs font-medium transition-all cursor-pointer ${selectedPriority === p.id
                ? "bg-indigo-600 text-white font-semibold shadow-sm"
                : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                }`}
            >
              {p.label}
            </button>
          ))}

          <div className="h-4 w-px bg-slate-200 mx-2 hidden sm:block" />

          <div className="flex items-center gap-1 text-xs text-slate-500 font-medium mr-2">
            <span>Category:</span>
          </div>
          {[
            { id: "all", label: "All Categories" },
            { id: "inventory", label: "Inventory" },
            { id: "customer_churn", label: "Churn Risk" },
            { id: "invoices", label: "Invoices" },
            { id: "sales", label: "Sales" },
            { id: "profit", label: "Profit" },
            { id: "employees", label: "Employees" },
          ].map((c) => (
            <button
              key={c.id}
              onClick={() => setSelectedCategory(c.id)}
              className={`px-2.5 py-1 rounded-lg text-xs font-medium transition-all cursor-pointer ${selectedCategory === c.id
                ? "bg-indigo-600 text-white font-semibold shadow-sm"
                : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                }`}
            >
              {c.label}
            </button>
          ))}
        </div>
      </div>

      {/* Loading State */}
      {loading && (
        <div className="bg-white rounded-2xl p-12 border border-slate-100 shadow-sm flex flex-col items-center justify-center text-center">
          <Loader2 size={32} className="text-indigo-600 animate-spin mb-3" />
          <h3 className="text-sm font-semibold text-slate-800">Analyzing Operations Across Database</h3>
          <p className="text-xs text-slate-500 mt-1">Cross-referencing inventory levels, ML churn predictions, invoices, and margins...</p>
        </div>
      )}

      {/* Error State */}
      {error && !loading && (
        <div className="bg-red-50 border border-red-200 rounded-2xl p-6 text-center">
          <AlertTriangle size={24} className="text-red-500 mx-auto mb-2" />
          <h3 className="text-sm font-bold text-red-800">Failed to Load Action Center</h3>
          <p className="text-xs text-red-600 mt-1 max-w-md mx-auto">{error}</p>
          <button
            onClick={fetchActionCenterData}
            className="mt-4 px-4 py-2 bg-red-600 text-white text-xs font-semibold rounded-xl hover:bg-red-700 transition-all"
          >
            Retry Analysis
          </button>
        </div>
      )}

      {/* Action Items List */}
      {!loading && !error && (
        <div className="space-y-4">
          {itemsToDisplay.length === 0 ? (
            <div className="bg-white rounded-2xl p-12 border border-slate-100 shadow-sm flex flex-col items-center justify-center text-center">
              <div className="w-12 h-12 rounded-full bg-emerald-50 text-emerald-600 flex items-center justify-center mb-3">
                <CheckCircle size={24} />
              </div>
              <h3 className="text-sm font-bold text-slate-800">
                {viewMode === "active" ? "All Systems Operational" : "No Resolved Actions Found"}
              </h3>
              <p className="text-xs text-slate-500 mt-1 max-w-md">
                {viewMode === "active"
                  ? "No active priority actions require attention under the selected filters. Operational health is performing smoothly."
                  : "Resolved action history will appear here once actions are marked as completed or dismissed."}
              </p>
              {(selectedPriority !== "all" || selectedCategory !== "all" || searchQuery) && (
                <button
                  onClick={() => {
                    setSelectedPriority("all");
                    setSelectedCategory("all");
                    setSearchQuery("");
                  }}
                  className="mt-4 px-3.5 py-1.5 bg-indigo-50 text-indigo-600 text-xs font-semibold rounded-lg hover:bg-indigo-100 transition-all"
                >
                  Clear Filters
                </button>
              )}
            </div>
          ) : (
            itemsToDisplay.map((item) => {
              const pStyle = priorityStyles[item.priority] || priorityStyles.low;
              const CategoryIcon = categoryIcons[item.category] || Zap;
              const isResolved = resolvedIds.includes(item.id);
              const isExpanded = expandedReasonId === item.id;

              return (
                <div
                  key={item.id}
                  className={`bg-white rounded-2xl border ${pStyle.border} shadow-sm hover:shadow-md transition-all p-5 md:p-6 flex flex-col justify-between gap-4 ${isResolved ? "opacity-75 bg-slate-50/50" : ""
                    }`}
                >
                  <div className="space-y-3">
                    {/* Header Row: Badges, Category, Timestamp, Priority */}
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2 flex-wrap">
                        {/* Priority Badge */}
                        <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-bold border ${pStyle.badge}`}>
                          <span className={`w-1.5 h-1.5 rounded-full ${pStyle.dot}`} />
                          {pStyle.label}
                        </span>

                        {/* Category Badge */}
                        <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-slate-100 text-slate-700 border border-slate-200">
                          <CategoryIcon size={12} className="text-indigo-600" />
                          {categoryLabels[item.category] || item.category}
                        </span>

                        {/* Impact Tag */}
                        {item.impact && (
                          <span className="text-[11px] font-semibold text-slate-500 bg-slate-50 px-2 py-0.5 rounded border border-slate-200">
                            Impact: {item.impact}
                          </span>
                        )}
                      </div>

                      <div className="flex items-center gap-2 text-xs text-slate-400 font-medium">
                        <Clock size={12} />
                        <span>Live SQLite Analysis</span>
                      </div>
                    </div>

                    {/* Title & Description */}
                    <div>
                      <h3 className="text-base font-bold text-slate-800 tracking-tight">
                        {item.title}
                      </h3>
                      <p className="text-xs text-slate-600 mt-1 leading-relaxed">
                        {item.description || item.problem}
                      </p>
                    </div>

                    {/* Live Metric Data Box & AI Recommendation */}
                    <div className="grid grid-cols-1 md:grid-cols-3 gap-3 pt-1">
                      {/* Metric Box */}
                      <div className="bg-slate-50 rounded-xl p-3 border border-slate-200/80">
                        <p className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">Live Metric</p>
                        <p className="text-xs font-bold text-slate-800 mt-0.5">{item.metric || item.data_metrics}</p>
                      </div>

                      {/* AI Recommendation Box */}
                      <div className="md:col-span-2 bg-indigo-50/60 rounded-xl p-3 border border-indigo-100 flex items-start gap-2.5">
                        <Sparkles size={15} className="text-indigo-600 shrink-0 mt-0.5" />
                        <div>
                          <p className="text-[11px] font-bold text-indigo-900 uppercase tracking-wider">AI Recommendation</p>
                          <p className="text-xs text-indigo-950 font-medium mt-0.5 leading-relaxed">
                            {item.recommendation}
                          </p>
                        </div>
                      </div>
                    </div>

                    {/* Expandable "Why this action?" Reasoning */}
                    {(item.why_reason || item.why_explanation) && (
                      <div className="pt-1">
                        <button
                          onClick={() => setExpandedReasonId(isExpanded ? null : item.id)}
                          className="text-xs text-slate-500 hover:text-indigo-600 font-semibold flex items-center gap-1 transition-colors cursor-pointer"
                        >
                          <Info size={13} className="text-indigo-500" />
                          <span>{isExpanded ? "Hide data explanation" : "Why this action? (Data explanation)"}</span>
                          <ChevronRight
                            size={13}
                            className={`transition-transform duration-200 ${isExpanded ? "rotate-90" : ""}`}
                          />
                        </button>
                        {isExpanded && (
                          <div className="mt-2 p-3 bg-slate-50 rounded-xl border border-slate-200 text-xs text-slate-600 leading-relaxed animate-in fade-in duration-200">
                            <span className="font-semibold text-slate-700">Root Cause & Analysis: </span>
                            {item.why_reason || item.why_explanation}
                          </div>
                        )}
                      </div>
                    )}
                  </div>

                  {/* Actions Footer */}
                  <div className="flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-slate-100">
                    <div className="flex items-center gap-2">
                      {/* Direct Navigation Button */}
                      <button
                        onClick={() => {
                          const targetPage = item.target_page as Page;
                          if (targetPage) {
                            setPage(targetPage);
                          }
                        }}
                        className="inline-flex items-center gap-1.5 px-3.5 py-2 bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold rounded-xl shadow-sm hover:shadow transition-all cursor-pointer"
                      >
                        <span>{item.action_label || "Take Action"}</span>
                        <ArrowUpRight size={13} />
                      </button>
                    </div>

                    {/* Resolve / Unresolve Button */}
                    <button
                      onClick={() => handleToggleResolve(item.id)}
                      className={`inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold border transition-all cursor-pointer ${isResolved
                        ? "bg-slate-100 border-slate-200 text-slate-600 hover:bg-slate-200"
                        : "bg-emerald-50 border-emerald-200 text-emerald-700 hover:bg-emerald-100"
                        }`}
                    >
                      <Check size={13} />
                      <span>{isResolved ? "Mark Active" : "Resolve Action"}</span>
                    </button>
                  </div>
                </div>
              );
            })
          )}
        </div>
      )}
    </div>
  );
}

// ─── Safe Content Rendering & HTML Escaping Utilities ────────────────────────

function escapeHtml(value: unknown): string {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function isSafeLinkUrl(rawUrl: string): boolean {
  const trimmed = rawUrl.trim();
  if (!trimmed) return false;
  if (trimmed.startsWith("/") && !trimmed.startsWith("//")) return true;
  const lower = trimmed.toLowerCase();
  return lower.startsWith("https://") || lower.startsWith("http://") || lower.startsWith("mailto:");
}

function renderSafeInlineMarkdown(line: string): React.ReactNode {
  const tokens: React.ReactNode[] = [];
  const pattern = /(\*\*[^*]+\*\*|\*[^*]+\*|\[[^\]]+\]\([^)]+\))/g;
  let lastIdx = 0;
  let match: RegExpExecArray | null;
  let keyCounter = 0;

  while ((match = pattern.exec(line)) !== null) {
    if (match.index > lastIdx) {
      tokens.push(line.slice(lastIdx, match.index));
    }
    const token = match[0];
    if (token.startsWith("**") && token.endsWith("**")) {
      tokens.push(<strong key={`b-${keyCounter++}`}>{token.slice(2, -2)}</strong>);
    } else if (token.startsWith("*") && token.endsWith("*")) {
      tokens.push(<em key={`i-${keyCounter++}`}>{token.slice(1, -1)}</em>);
    } else if (token.startsWith("[")) {
      const sepIdx = token.indexOf("](");
      const label = token.slice(1, sepIdx);
      const url = token.slice(sepIdx + 2, -1);
      if (isSafeLinkUrl(url)) {
        tokens.push(
          <a
            key={`a-${keyCounter++}`}
            href={url.trim()}
            target="_blank"
            rel="noopener noreferrer"
            className="underline text-indigo-600 hover:text-indigo-800"
          >
            {label}
          </a>
        );
      } else {
        tokens.push(label);
      }
    }
    lastIdx = pattern.lastIndex;
  }

  if (lastIdx < line.length) {
    tokens.push(line.slice(lastIdx));
  }
  return tokens.length > 0 ? tokens : line;
}

// ─── AI Copilot Page ──────────────────────────────────────────────────────────

function AICopilotPage() {
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState<Array<{ role: string; content: string; chart?: boolean }>>([
    {
      role: "ai",
      content: "Hello! I am your AI Business Operations Copilot. I have real-time access to your private database — customers, inventory, invoices, and performance.\n\nAsk me about your current revenue, customer churn risk, inventory restocking, or team performance."
    }
  ]);
  const [typing, setTyping] = useState(false);
  const [activeChat, setActiveChat] = useState(0);
  const endRef = useRef<HTMLDivElement>(null);

  const sendMessage = async (customPrompt?: string) => {
    const textToSend = customPrompt || input;
    if (!textToSend.trim()) return;
    setInput("");
    setMessages(prev => [...prev, { role: "user", content: textToSend }]);
    setTyping(true);

    try {
      const response = await api.sendCopilotMessage(textToSend);
      setMessages(prev => [...prev, { role: "ai", content: response.content, chart: response.chart }]);
    } catch (err) {
      setMessages(prev => [...prev, {
        role: "ai",
        content: `Unable to complete query for "${textToSend}". Please ensure the backend server is reachable.`
      }]);
    } finally {
      setTyping(false);
    }
  };

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, typing]);

  return (
    <div className="flex flex-col md:flex-row gap-5 min-h-[540px] md:h-[calc(100vh-112px)]">
      {/* Chat History Sidebar */}
      <div className="w-full md:w-56 shrink-0 bg-white rounded-2xl border border-slate-100 shadow-sm p-4 flex flex-col gap-3">
        <button
          onClick={() => {
            setMessages([{ role: "ai", content: "New conversation started. How can I assist your business operations today?" }]);
          }}
          className="flex items-center gap-2 w-full py-2.5 px-3 bg-gradient-to-r from-indigo-500 to-violet-600 text-white text-sm font-medium rounded-xl hover:from-indigo-600 hover:to-violet-700 transition-all shadow-sm"
        >
          <Plus size={14} />
          New Chat
        </button>
        <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mt-1">Recent</p>
        <div className="space-y-1 flex-1 overflow-y-auto">
          {chatHistory.length > 0 ? (
            chatHistory.map(({ id, title, time }, idx) => (
              <button
                key={id}
                onClick={() => setActiveChat(idx)}
                className={`w-full text-left px-3 py-2.5 rounded-xl transition-colors ${activeChat === idx ? "bg-indigo-50 text-indigo-700" : "hover:bg-slate-50 text-slate-600"}`}
              >
                <p className="text-xs font-medium truncate">{title}</p>
                <p className="text-xs text-slate-400 mt-0.5">{time}</p>
              </button>
            ))
          ) : (
            <div className="py-8 text-center text-slate-400">
              <Bot size={20} className="mx-auto mb-2 text-slate-300" />
              <p className="text-xs">No prior chats</p>
              <p className="text-[10px] text-slate-400 mt-0.5">Start a conversation</p>
            </div>
          )}
        </div>
      </div>

      {/* Main Chat */}
      <div className="flex-1 flex flex-col bg-white rounded-2xl border border-slate-100 shadow-sm overflow-hidden">
        {/* Chat header */}
        <div className="px-6 py-4 border-b border-slate-100 flex items-center gap-3">
          <div className="w-8 h-8 rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 flex items-center justify-center">
            <Bot size={16} className="text-white" />
          </div>
          <div>
            <p className="text-sm font-semibold text-slate-800">AI Business Copilot</p>
            <div className="flex items-center gap-1.5">
              <div className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
              <p className="text-xs text-slate-400">Online • Connected to Live Database & ML Models</p>
            </div>
          </div>
          <div className="ml-auto flex items-center gap-2">
            <button
              type="button"
              onClick={() => sendMessage("Generate comprehensive business health summary")}
              className="p-2 rounded-xl hover:bg-slate-50 text-slate-400 hover:text-slate-600"
              title="Refresh summary"
              aria-label="Refresh AI business summary"
            >
              <RefreshCw size={14} aria-hidden="true" />
            </button>
          </div>
        </div>

        {/* Messages */}
        <div className="flex-1 overflow-y-auto p-6 space-y-5">
          {messages.map((msg, i) => (
            <div key={i} className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"} gap-3`}>
              {msg.role === "ai" && (
                <div className="w-8 h-8 rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 flex items-center justify-center shrink-0 mt-1">
                  <Bot size={14} className="text-white" />
                </div>
              )}
              <div className={`max-w-2xl ${msg.role === "user" ? "bg-gradient-to-r from-indigo-500 to-violet-600 text-white rounded-2xl rounded-tr-sm px-4 py-3" : "bg-slate-50 rounded-2xl rounded-tl-sm px-4 py-3 border border-slate-100"}`}>
                <div className={`text-sm leading-relaxed whitespace-pre-line ${msg.role === "user" ? "text-white" : "text-slate-700"}`}>
                  {msg.content.split("\n").map((line, j) => {
                    if (line.startsWith("**") && line.endsWith("**") && line.length > 4) {
                      return <p key={j} className="font-semibold mt-1">{renderSafeInlineMarkdown(line.slice(2, -2))}</p>;
                    }
                    if (line.startsWith("- ")) {
                      return (
                        <p key={j} className="flex items-start gap-1.5 mt-1">
                          <span className="mt-1 text-indigo-400 shrink-0">•</span>
                          <span>{renderSafeInlineMarkdown(line.slice(2))}</span>
                        </p>
                      );
                    }
                    return <p key={j} className={j > 0 ? "mt-1" : ""}>{renderSafeInlineMarkdown(line)}</p>;
                  })}
                </div>

                {msg.role === "ai" && (
                  <div className="mt-2 flex items-center gap-2">
                    {["Dive deeper", "Create report", "Take action"].map(a => (
                      <button
                        key={a}
                        onClick={() => sendMessage(`${a} on this insight`)}
                        className="text-xs px-2.5 py-1 rounded-lg bg-white border border-slate-200 text-slate-600 hover:border-indigo-300 hover:text-indigo-600 transition-colors"
                      >
                        {a}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ))}
          {typing && (
            <div className="flex gap-3">
              <div className="w-8 h-8 rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 flex items-center justify-center shrink-0">
                <Bot size={14} className="text-white" />
              </div>
              <div className="bg-slate-50 rounded-2xl rounded-tl-sm px-4 py-3 flex items-center gap-1.5">
                {[0, 1, 2].map(i => (
                  <div key={i} className="w-2 h-2 rounded-full bg-slate-400 animate-bounce" style={{ animationDelay: `${i * 0.15}s` }} />
                ))}
              </div>
            </div>
          )}
          <div ref={endRef} />
        </div>

        {/* Suggested prompts */}
        <div className="px-6 py-3 border-t border-slate-100">
          <div className="flex flex-wrap gap-2 mb-3">
            {suggestedPrompts.slice(0, 4).map(p => (
              <button
                key={p}
                onClick={() => sendMessage(p)}
                className="text-xs px-3 py-1.5 bg-slate-50 border border-slate-200 rounded-lg text-slate-600 hover:border-indigo-300 hover:text-indigo-600 transition-colors"
              >
                {p}
              </button>
            ))}
          </div>
          <div className="flex items-center gap-3 bg-slate-50 border border-slate-200 rounded-2xl px-4 py-3 focus-within:border-indigo-300 focus-within:ring-2 focus-within:ring-indigo-500/10">
            <input
              value={input}
              onChange={e => setInput(e.target.value)}
              onKeyDown={e => e.key === "Enter" && sendMessage()}
              aria-label="Ask AI Business Copilot"
              placeholder="Ask anything about your business..."
              className="flex-1 min-w-0 bg-transparent text-sm text-slate-700 placeholder-slate-400 focus:outline-none"
            />
            <button
              type="button"
              onClick={() => sendMessage()}
              disabled={!input.trim()}
              aria-label="Send message"
              title="Send message"
              className="p-2 rounded-xl bg-gradient-to-r from-indigo-500 to-violet-600 text-white hover:from-indigo-600 hover:to-violet-700 disabled:opacity-50 transition-all shrink-0"
            >
              <Send size={14} aria-hidden="true" />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

// ─── Customer Management ──────────────────────────────────────────────────────

function parseMoneyValue(raw: string | number | undefined): number {
  if (typeof raw === "number") return Number.isFinite(raw) ? raw : 0;
  if (!raw) return 0;
  const cleaned = String(raw).replace(/[^0-9.\-]/g, "");
  const n = parseFloat(cleaned);
  return Number.isFinite(n) ? n : 0;
}

function parseSortableDateValue(raw: string | undefined): number {
  if (!raw || !raw.trim()) return 0;
  const trimmed = raw.trim();
  const direct = Date.parse(trimmed);
  if (!Number.isNaN(direct)) return direct;
  return 0;
}

function CustomersPage({ defaultPageSize = 10 }: { defaultPageSize?: number }) {
  const [customersList, setCustomersList] = useState<Customer[]>([]);
  const [selected, setSelected] = useState<Customer | null>(null);
  const [view, setView] = useState<"table" | "cards">("table");
  const [search, setSearch] = useState("");
  const [churnPrediction, setChurnPrediction] = useState<ChurnPredictionResult | null>(null);
  const [loadingChurn, setLoadingChurn] = useState(false);
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [editingCustomer, setEditingCustomer] = useState<Customer | null>(null);

  // Filter & Sort state (DEF-016)
  const [isFilterOpen, setIsFilterOpen] = useState(false);
  const [draftStatusFilter, setDraftStatusFilter] = useState<string>("All");
  const [draftChurnTier, setDraftChurnTier] = useState<string>("All");
  const [draftMinOrders, setDraftMinOrders] = useState<string>("");
  const [draftSortBy, setDraftSortBy] = useState<string>("default");
  const [appliedFilters, setAppliedFilters] = useState({
    status: "All",
    churnTier: "All",
    minOrders: "",
    sortBy: "default",
  });

  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  // Form State
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [company, setCompany] = useState("");
  const [status, setStatus] = useState<"Active" | "Inactive" | "At Risk">("Active");
  const [ltv, setLtv] = useState("₹0");
  const [orders, setOrders] = useState(0);

  const [currentPage, setCurrentPage] = useState(1);
  const [pageSize, setPageSize] = useState(defaultPageSize);

  useEffect(() => {
    setPageSize(defaultPageSize);
    setCurrentPage(1);
  }, [defaultPageSize]);

  useEffect(() => {
    if (!isFilterOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setIsFilterOpen(false);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [isFilterOpen]);

  const fetchCustomers = () => {
    setLoading(true);
    setPageError(null);
    api.getCustomers()
      .then(data => setCustomersList(data || []))
      .catch(err => {
        console.error("Error fetching customers:", err);
        setPageError(err?.message || "Failed to load customers from backend.");
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    fetchCustomers();
  }, []);

  const handleSelectCustomer = async (cust: Customer | null) => {
    if (!cust || selected?.id === cust.id) {
      setSelected(null);
      setChurnPrediction(null);
      return;
    }
    setSelected(cust);
    setLoadingChurn(true);
    try {
      const result = await api.predictCustomerChurn(cust.id);
      setChurnPrediction(result);
    } catch {
      setChurnPrediction({
        churn_probability: cust.churn,
        risk: cust.churn > 60 ? "HIGH" : cust.churn > 30 ? "MEDIUM" : "LOW",
        recommendation: cust.churn > 60 ? "Contact customer immediately for retention." : "Customer engagement is normal."
      });
    } finally {
      setLoadingChurn(false);
    }
  };

  const openAddModal = () => {
    setEditingCustomer(null);
    setName("");
    setEmail("");
    setCompany("");
    setStatus("Active");
    setLtv("₹5,00,000");
    setOrders(10);
    setFormError(null);
    setIsModalOpen(true);
  };

  const openEditModal = (cust: Customer, e?: React.MouseEvent) => {
    e?.stopPropagation();
    setEditingCustomer(cust);
    setName(cust.name);
    setEmail(cust.email);
    setCompany(cust.company);
    setStatus(cust.status);
    setLtv(cust.ltv);
    setOrders(cust.orders);
    setFormError(null);
    setIsModalOpen(true);
  };

  const handleDeleteCustomer = async (id: number, e?: React.MouseEvent) => {
    e?.stopPropagation();
    if (!window.confirm("Are you sure you want to delete this customer?")) return;
    setPageError(null);
    try {
      await api.deleteCustomer(id);
      fetchCustomers();
      if (selected?.id === id) setSelected(null);
    } catch (err: any) {
      setPageError(err?.message || "Cannot delete customer.");
    }
  };

  const handleSaveCustomer = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !email.trim()) {
      setFormError("Please fill in all required fields (Name and Email).");
      return;
    }
    setFormError(null);
    setIsSaving(true);
    try {
      if (editingCustomer) {
        await api.updateCustomer(editingCustomer.id, { name, email, company, status, ltv, orders });
      } else {
        await api.createCustomer({ name, email, company, status, ltv, orders, total_spend: orders * 40000 });
      }
      setIsModalOpen(false);
      fetchCustomers();
    } catch (err: any) {
      setFormError(err?.message || "Failed to save customer record.");
    } finally {
      setIsSaving(false);
    }
  };

  const activeFilterCount =
    (appliedFilters.status !== "All" ? 1 : 0) +
    (appliedFilters.churnTier !== "All" ? 1 : 0) +
    (appliedFilters.minOrders.trim() !== "" ? 1 : 0) +
    (appliedFilters.sortBy !== "default" ? 1 : 0);

  const applyCustomerFilters = () => {
    setAppliedFilters({
      status: draftStatusFilter,
      churnTier: draftChurnTier,
      minOrders: draftMinOrders,
      sortBy: draftSortBy,
    });
    setCurrentPage(1);
    setIsFilterOpen(false);
  };

  const resetCustomerFilters = () => {
    setDraftStatusFilter("All");
    setDraftChurnTier("All");
    setDraftMinOrders("");
    setDraftSortBy("default");
    setAppliedFilters({ status: "All", churnTier: "All", minOrders: "", sortBy: "default" });
    setSearch("");
    setCurrentPage(1);
  };

  const filteredCustomers = useMemo(() => {
    const q = search.trim().toLowerCase();
    const minOrd = appliedFilters.minOrders.trim() !== "" ? Number(appliedFilters.minOrders) : null;
    const list = customersList.filter(c => {
      if (q && !(
        c.name.toLowerCase().includes(q) ||
        c.company.toLowerCase().includes(q) ||
        c.email.toLowerCase().includes(q)
      )) return false;
      if (appliedFilters.status !== "All" && c.status !== appliedFilters.status) return false;
      if (appliedFilters.churnTier === "Low" && c.churn >= 30) return false;
      if (appliedFilters.churnTier === "Medium" && (c.churn < 30 || c.churn > 60)) return false;
      if (appliedFilters.churnTier === "High" && c.churn <= 60) return false;
      if (minOrd !== null && !Number.isNaN(minOrd) && c.orders < minOrd) return false;
      return true;
    });
    const sorted = [...list];
    switch (appliedFilters.sortBy) {
      case "name_asc":
        sorted.sort((a, b) => a.name.localeCompare(b.name));
        break;
      case "ltv_desc":
        sorted.sort((a, b) => (b.total_spend ?? parseMoneyValue(b.ltv)) - (a.total_spend ?? parseMoneyValue(a.ltv)));
        break;
      case "orders_desc":
        sorted.sort((a, b) => b.orders - a.orders);
        break;
      case "churn_desc":
        sorted.sort((a, b) => b.churn - a.churn);
        break;
      default:
        break;
    }
    return sorted;
  }, [customersList, search, appliedFilters]);

  const totalPages = Math.max(1, Math.ceil(filteredCustomers.length / pageSize));
  const paginatedCustomers = filteredCustomers.slice((currentPage - 1) * pageSize, currentPage * pageSize);

  return (
    <div className="space-y-5">
      <ErrorBanner message={pageError} onRetry={fetchCustomers} onDismiss={() => setPageError(null)} />

      {/* Analytics cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {[
          { label: "Total Customers", value: `${customersList.length}`, change: customersList.length > 0 ? "Live DB count" : "No records", icon: Users, color: "bg-indigo-500" },
          { label: "Active Customers", value: `${customersList.filter(c => c.status === "Active").length}`, change: customersList.length > 0 ? `${Math.round((customersList.filter(c => c.status === "Active").length / customersList.length) * 100)}% active` : "0%", icon: CheckCircle, color: "bg-emerald-500" },
          { label: "At Risk", value: `${customersList.filter(c => c.status === "At Risk" || c.churn > 50).length}`, change: customersList.filter(c => c.status === "At Risk" || c.churn > 50).length > 0 ? "Needs review" : "None", icon: AlertTriangle, color: "bg-amber-500" },
          { label: "Avg Churn Risk", value: `${Math.round(customersList.reduce((s, c) => s + c.churn, 0) / Math.max(1, customersList.length))}%`, change: customersList.length > 0 ? "ML-scored" : "No data", icon: RotateCcw, color: "bg-violet-500" },
        ].map(c => <KPICard key={c.label} title={c.label} value={c.value} change={c.change} icon={c.icon} color={c.color} />)}
      </div>

      <div className="flex flex-col lg:flex-row gap-5">
        {/* Table / Cards View */}
        <div className="flex-1 min-w-0 bg-white rounded-2xl border border-slate-100 shadow-sm overflow-hidden">
          <div className="flex flex-wrap items-center gap-3 px-4 sm:px-5 py-4 border-b border-slate-100">
            <h2 className="text-sm font-semibold text-slate-800 flex-1 min-w-[140px]">All Customers ({filteredCustomers.length})</h2>
            <SearchBar value={search} onChange={(val) => { setSearch(val); setCurrentPage(1); }} placeholder="Search customers..." />
            <div className="relative">
              <button
                type="button"
                aria-expanded={isFilterOpen}
                aria-controls="customers-filter-panel"
                onClick={() => setIsFilterOpen(prev => !prev)}
                className={`flex items-center gap-1.5 px-3 py-2 border rounded-xl text-xs transition-colors cursor-pointer ${activeFilterCount > 0 ? "border-indigo-300 bg-indigo-50 text-indigo-700 font-semibold" : "border-slate-200 text-slate-600 hover:bg-slate-50"}`}
              >
                <Filter size={13} aria-hidden="true" />
                <span>Filter{activeFilterCount > 0 ? ` (${activeFilterCount})` : ""}</span>
              </button>
              {isFilterOpen && (
                <div
                  id="customers-filter-panel"
                  className="mt-2 p-4 bg-white border border-slate-200 rounded-2xl shadow-xl z-30 w-72 max-w-[calc(100vw-2rem)] sm:absolute sm:right-0 space-y-3 text-xs"
                >
                  <div>
                    <label htmlFor="cust-filter-status" className="block font-semibold text-slate-700 mb-1">Status</label>
                    <select
                      id="cust-filter-status"
                      value={draftStatusFilter}
                      onChange={e => setDraftStatusFilter(e.target.value)}
                      className="w-full border border-slate-200 rounded-xl px-2.5 py-1.5 bg-white text-slate-700"
                    >
                      <option value="All">All Statuses</option>
                      <option value="Active">Active</option>
                      <option value="At Risk">At Risk</option>
                      <option value="Inactive">Inactive</option>
                    </select>
                  </div>
                  <div>
                    <label htmlFor="cust-filter-churn" className="block font-semibold text-slate-700 mb-1">Churn Risk Tier</label>
                    <select
                      id="cust-filter-churn"
                      value={draftChurnTier}
                      onChange={e => setDraftChurnTier(e.target.value)}
                      className="w-full border border-slate-200 rounded-xl px-2.5 py-1.5 bg-white text-slate-700"
                    >
                      <option value="All">All Tiers</option>
                      <option value="Low">Low (&lt;30%)</option>
                      <option value="Medium">Medium (30%–60%)</option>
                      <option value="High">High (&gt;60%)</option>
                    </select>
                  </div>
                  <div>
                    <label htmlFor="cust-filter-orders" className="block font-semibold text-slate-700 mb-1">Minimum Orders</label>
                    <input
                      id="cust-filter-orders"
                      type="number"
                      min={0}
                      placeholder="e.g. 2"
                      value={draftMinOrders}
                      onChange={e => setDraftMinOrders(e.target.value)}
                      className="w-full border border-slate-200 rounded-xl px-2.5 py-1.5 text-slate-700"
                    />
                  </div>
                  <div>
                    <label htmlFor="cust-filter-sort" className="block font-semibold text-slate-700 mb-1">Sort By</label>
                    <select
                      id="cust-filter-sort"
                      value={draftSortBy}
                      onChange={e => setDraftSortBy(e.target.value)}
                      className="w-full border border-slate-200 rounded-xl px-2.5 py-1.5 bg-white text-slate-700"
                    >
                      <option value="default">Default Order</option>
                      <option value="name_asc">Name (A–Z)</option>
                      <option value="ltv_desc">Highest LTV</option>
                      <option value="orders_desc">Most Orders</option>
                      <option value="churn_desc">Highest Churn Risk</option>
                    </select>
                  </div>
                  <div className="flex items-center justify-between gap-2 pt-2 border-t border-slate-100">
                    <button
                      type="button"
                      onClick={() => { resetCustomerFilters(); setIsFilterOpen(false); }}
                      className="px-3 py-1.5 rounded-lg text-slate-600 hover:bg-slate-100 font-medium cursor-pointer"
                    >
                      Reset Filters
                    </button>
                    <button
                      type="button"
                      onClick={applyCustomerFilters}
                      className="px-3 py-1.5 rounded-lg bg-indigo-600 text-white font-semibold hover:bg-indigo-700 cursor-pointer"
                    >
                      Apply Filters
                    </button>
                  </div>
                </div>
              )}
            </div>
            <div className="flex items-center border border-slate-200 rounded-xl overflow-hidden">
              <button type="button" aria-label="Table view" onClick={() => setView("table")} className={`p-2 ${view === "table" ? "bg-indigo-50 text-indigo-600" : "text-slate-400 hover:bg-slate-50"}`}><List size={14} aria-hidden="true" /></button>
              <button type="button" aria-label="Cards view" onClick={() => setView("cards")} className={`p-2 ${view === "cards" ? "bg-indigo-50 text-indigo-600" : "text-slate-400 hover:bg-slate-50"}`}><Grid size={14} aria-hidden="true" /></button>
            </div>
            <GradientButton size="sm" onClick={openAddModal}><Plus size={13} aria-hidden="true" />Add Customer</GradientButton>
          </div>
          {activeFilterCount > 0 && (
            <div className="px-5 py-2 bg-indigo-50/50 border-b border-indigo-100 flex flex-wrap items-center justify-between gap-2 text-xs text-indigo-700">
              <span>
                Filtered view: <strong>{filteredCustomers.length}</strong> of {customersList.length} customers
                {appliedFilters.status !== "All" ? ` · Status: ${appliedFilters.status}` : ""}
                {appliedFilters.churnTier !== "All" ? ` · Churn: ${appliedFilters.churnTier}` : ""}
                {appliedFilters.minOrders.trim() ? ` · Orders >= ${appliedFilters.minOrders}` : ""}
              </span>
              <button type="button" onClick={resetCustomerFilters} className="underline font-semibold hover:text-indigo-900 cursor-pointer">
                Clear All
              </button>
            </div>
          )}

          {loading ? (
            <div className="p-4">
              <SkeletonTable rows={5} />
            </div>
          ) : view === "table" ? (
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="border-b border-slate-50">
                    {["Name", "Company", "Status", "LTV", "Orders", "Churn Risk", "Actions"].map(h => (
                      <th key={h} className="text-left px-5 py-3 text-xs font-semibold text-slate-400 uppercase tracking-wide">{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-50">
                  {filteredCustomers.length > 0 ? (
                    paginatedCustomers.map(c => (
                      <tr
                        key={c.id}
                        onClick={() => handleSelectCustomer(c)}
                        className={`hover:bg-slate-50 cursor-pointer transition-colors ${selected?.id === c.id ? "bg-indigo-50/50" : ""}`}
                      >
                      <td className="px-5 py-3.5">
                        <div className="flex items-center gap-3">
                          <div className="w-7 h-7 rounded-full bg-gradient-to-br from-indigo-300 to-violet-400 flex items-center justify-center text-white text-xs font-bold shrink-0">
                            {c.name.split(" ").map(n => n[0]).join("")}
                          </div>
                          <div>
                            <p className="text-sm font-medium text-slate-800">{c.name}</p>
                            <p className="text-xs text-slate-400">{c.email}</p>
                          </div>
                        </div>
                      </td>
                      <td className="px-5 py-3.5 text-sm text-slate-600">{c.company}</td>
                      <td className="px-5 py-3.5"><StatusBadge status={c.status} /></td>
                      <td className="px-5 py-3.5 text-sm font-semibold text-slate-800">{c.ltv}</td>
                      <td className="px-5 py-3.5 text-sm text-slate-600">{c.orders}</td>
                      <td className="px-5 py-3.5">
                        <div className="flex items-center gap-2">
                          <div className="flex-1 h-1.5 bg-slate-100 rounded-full overflow-hidden w-16">
                            <div className={`h-full rounded-full ${c.churn > 60 ? "bg-red-500" : c.churn > 30 ? "bg-amber-500" : "bg-emerald-500"}`} style={{ width: `${c.churn}%` }} />
                          </div>
                          <span className={`text-xs font-medium ${c.churn > 60 ? "text-red-500" : c.churn > 30 ? "text-amber-600" : "text-emerald-600"}`}>{c.churn}%</span>
                        </div>
                      </td>
                      <td className="px-5 py-3.5">
                        <div className="flex items-center gap-1">
                          <button type="button" onClick={(e) => { e.stopPropagation(); handleSelectCustomer(c); }} className="p-1.5 rounded-lg hover:bg-indigo-50 text-slate-400 hover:text-indigo-600" title="View" aria-label={`View customer ${c.name}`}><Eye size={13} aria-hidden="true" /></button>
                          <button type="button" onClick={(e) => openEditModal(c, e)} className="p-1.5 rounded-lg hover:bg-indigo-50 text-slate-400 hover:text-indigo-600" title="Edit" aria-label={`Edit customer ${c.name}`}><Edit2 size={13} aria-hidden="true" /></button>
                          <button type="button" onClick={(e) => handleDeleteCustomer(c.id, e)} className="p-1.5 rounded-lg hover:bg-red-50 text-slate-400 hover:text-red-500" title="Delete" aria-label={`Delete customer ${c.name}`}><Trash2 size={13} aria-hidden="true" /></button>
                        </div>
                      </td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={7} className="px-5 py-12 text-center text-slate-400">
                      <Users size={32} aria-hidden="true" className="mx-auto mb-2 text-slate-300" />
                      <p className="text-sm font-medium text-slate-600">No customers found</p>
                      <p className="text-xs text-slate-400 mt-1">
                        {activeFilterCount > 0 || search
                          ? "Adjust your search or active filters to see matching records."
                          : "Get started by adding your first business customer."}
                      </p>
                      {activeFilterCount > 0 || search ? (
                        <button type="button" onClick={resetCustomerFilters} className="mt-4 inline-flex items-center gap-1.5 px-4 py-2 bg-indigo-50 text-indigo-600 rounded-xl text-xs font-semibold hover:bg-indigo-100 transition-colors shadow-sm cursor-pointer">
                          Reset Filters
                        </button>
                      ) : (
                        <button type="button" onClick={openAddModal} className="mt-4 inline-flex items-center gap-1.5 px-4 py-2 bg-indigo-600 text-white rounded-xl text-xs font-semibold hover:bg-indigo-700 transition-colors shadow-sm cursor-pointer">
                          <Plus size={14} aria-hidden="true" /> Add Customer
                        </button>
                      )}
                    </td>
                  </tr>
                )}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 p-5">
              {filteredCustomers.length > 0 ? (
                paginatedCustomers.map(c => (
                <div key={c.id} onClick={() => handleSelectCustomer(c)} className={`p-4 rounded-xl border transition-all cursor-pointer ${selected?.id === c.id ? "border-indigo-300 bg-indigo-50/40 shadow-sm" : "border-slate-100 hover:border-slate-200"}`}>
                  <div className="flex items-start justify-between mb-3">
                    <div className="flex items-center gap-3">
                      <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-indigo-400 to-violet-500 flex items-center justify-center text-white text-sm font-bold">
                        {c.name.split(" ").map(n => n[0]).join("")}
                      </div>
                      <div>
                        <p className="text-sm font-semibold text-slate-800">{c.name}</p>
                        <p className="text-xs text-slate-500">{c.company}</p>
                      </div>
                    </div>
                    <StatusBadge status={c.status} />
                  </div>
                  <div className="grid grid-cols-2 gap-2 text-xs py-2 border-t border-slate-100 mb-3">
                    <div><span className="text-slate-400">LTV:</span> <span className="font-semibold text-slate-700">{c.ltv}</span></div>
                    <div><span className="text-slate-400">Orders:</span> <span className="font-semibold text-slate-700">{c.orders}</span></div>
                  </div>
                  <div className="flex items-center justify-between text-xs">
                    <span className="text-slate-500">Churn Risk: <strong className={c.churn > 50 ? "text-red-500" : "text-emerald-600"}>{c.churn}%</strong></span>
                    <div className="flex items-center gap-1">
                      <button type="button" onClick={(e) => openEditModal(c, e)} aria-label={`Edit customer ${c.name}`} className="p-1 rounded hover:bg-slate-100 text-slate-400"><Edit2 size={12} aria-hidden="true" /></button>
                      <button type="button" onClick={(e) => handleDeleteCustomer(c.id, e)} aria-label={`Delete customer ${c.name}`} className="p-1 rounded hover:bg-red-50 text-slate-400 hover:text-red-500"><Trash2 size={12} aria-hidden="true" /></button>
                    </div>
                  </div>
                </div>
              ))
            ) : (
              <div className="col-span-1 md:col-span-2 py-12 text-center text-slate-400">
                <Users size={32} aria-hidden="true" className="mx-auto mb-2 text-slate-300" />
                {search || activeFilterCount > 0 ? (
                  <>
                    <p className="text-sm font-medium text-slate-600">No customers found matching your criteria</p>
                    <p className="text-xs text-slate-400 mt-1">Check your keyword or reset filters.</p>
                    <button type="button" onClick={resetCustomerFilters} className="mt-4 inline-flex items-center gap-1.5 px-4 py-2 bg-indigo-50 text-indigo-600 rounded-xl text-xs font-semibold hover:bg-indigo-100 transition-colors shadow-sm cursor-pointer">
                      Reset Filters
                    </button>
                  </>
                ) : (
                  <>
                    <p className="text-sm font-medium text-slate-600">No customers found</p>
                    <p className="text-xs text-slate-400 mt-1">Get started by adding your first business customer.</p>
                    <button type="button" onClick={openAddModal} className="mt-4 inline-flex items-center gap-1.5 px-4 py-2 bg-indigo-600 text-white rounded-xl text-xs font-semibold hover:bg-indigo-700 transition-colors shadow-sm cursor-pointer">
                      <Plus size={14} aria-hidden="true" /> Add Customer
                    </button>
                  </>
                )}
              </div>
            )}
            </div>
          )}

          {filteredCustomers.length > 0 && (
            <div className="flex flex-col sm:flex-row items-center justify-between gap-3 px-5 py-3.5 border-t border-slate-100 bg-slate-50/50 text-xs text-slate-600">
              <div className="flex items-center gap-2">
                <label htmlFor="customers-page-size">Rows per page:</label>
                <select
                  id="customers-page-size"
                  aria-label="Customer rows per page"
                  value={pageSize}
                  onChange={(e) => { setPageSize(Number(e.target.value)); setCurrentPage(1); }}
                  className="border border-slate-200 rounded-lg px-2 py-1 bg-white text-xs outline-none focus:ring-1 focus:ring-indigo-500 cursor-pointer"
                >
                  <option value={5}>5</option>
                  <option value={10}>10</option>
                  <option value={25}>25</option>
                  <option value={50}>50</option>
                  <option value={100}>100</option>
                </select>
                <span className="text-slate-400 ml-2">
                  Showing {filteredCustomers.length === 0 ? 0 : (currentPage - 1) * pageSize + 1} to {Math.min(currentPage * pageSize, filteredCustomers.length)} of {filteredCustomers.length}
                </span>
              </div>
              <div className="flex items-center gap-2">
                <button
                  onClick={() => setCurrentPage(p => Math.max(1, p - 1))}
                  disabled={currentPage <= 1}
                  className="px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 disabled:opacity-40 disabled:cursor-not-allowed font-medium transition-colors"
                >
                  Previous
                </button>
                <span className="px-2 font-medium text-slate-700">
                  Page {currentPage} of {totalPages}
                </span>
                <button
                  onClick={() => setCurrentPage(p => Math.min(totalPages, p + 1))}
                  disabled={currentPage >= totalPages}
                  className="px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 disabled:opacity-40 disabled:cursor-not-allowed font-medium transition-colors"
                >
                  Next
                </button>
              </div>
            </div>
          )}
        </div>

        {/* Profile drawer with Real ML Churn Prediction */}
        {selected && (
          <div className="w-full lg:w-72 shrink-0 bg-white rounded-2xl border border-slate-100 shadow-sm p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-800">Customer Profile</h3>
              <button type="button" aria-label="Close customer profile" onClick={() => setSelected(null)} className="text-slate-400 hover:text-slate-600 p-1 rounded-lg"><X size={14} aria-hidden="true" /></button>
            </div>
            <div className="text-center py-4">
              <div className="w-16 h-16 rounded-2xl bg-gradient-to-br from-indigo-400 to-violet-500 flex items-center justify-center text-white text-xl font-bold mx-auto mb-3">
                {selected.name.split(" ").map(n => n[0]).join("")}
              </div>
              <p className="font-semibold text-slate-800">{selected.name}</p>
              <p className="text-xs text-slate-500">{selected.company}</p>
              <div className="mt-2"><StatusBadge status={selected.status} /></div>
            </div>
            <div className="space-y-2.5">
              {[
                { label: "Email", value: selected.email, icon: Mail },
                { label: "Lifetime Value", value: selected.ltv, icon: DollarSign },
                { label: "Total Orders", value: `${selected.orders} orders`, icon: ShoppingCart },
                { label: "Customer Since", value: selected.joined, icon: Calendar },
              ].map(({ label, value, icon: Icon }) => (
                <div key={label} className="flex items-center gap-3">
                  <div className="w-7 h-7 rounded-lg bg-slate-50 flex items-center justify-center shrink-0">
                    <Icon size={12} aria-hidden="true" className="text-slate-400" />
                  </div>
                  <div className="min-w-0">
                    <p className="text-xs text-slate-400">{label}</p>
                    <p className="text-xs font-medium text-slate-700 truncate">{value}</p>
                  </div>
                </div>
              ))}
            </div>

            {/* AI Churn Prediction Box */}
            <div className="bg-amber-50 border border-amber-100 rounded-xl p-3">
              <div className="flex items-center gap-2 mb-1">
                <Bot size={12} aria-hidden="true" className="text-amber-600" />
                <span className="text-xs font-semibold text-amber-700">AI Churn Prediction (ML Model)</span>
              </div>
              {loadingChurn ? (
                <div className="py-2 flex items-center gap-2 text-xs text-amber-600">
                  <Loader2 size={12} className="animate-spin" /> Calculating ML churn score...
                </div>
              ) : churnPrediction && !isChurnPredictionAvailable(churnPrediction) ? (
                <div className="py-2 text-xs text-amber-900">
                  <p className="font-semibold text-amber-800">Not enough data for prediction</p>
                  <p className="text-amber-700 mt-1 leading-relaxed">
                    {churnPrediction.message || "Customer has no historical transactions. Engage customer to initiate first order."}
                  </p>
                </div>
              ) : (
                <>
                  <div className="h-2 bg-amber-100 rounded-full overflow-hidden mb-1.5 mt-2">
                    <div
                      className={`h-full rounded-full ${(isChurnPredictionAvailable(churnPrediction) ? churnPrediction.churn_probability : selected.churn) > 60 ? "bg-red-500" : (isChurnPredictionAvailable(churnPrediction) ? churnPrediction.churn_probability : selected.churn) > 30 ? "bg-amber-500" : "bg-emerald-500"}`}
                      style={{ width: `${isChurnPredictionAvailable(churnPrediction) ? churnPrediction.churn_probability : selected.churn}%` }}
                    />
                  </div>
                  <p className="text-xs font-semibold text-amber-800">
                    {isChurnPredictionAvailable(churnPrediction) ? churnPrediction.churn_probability : selected.churn}% churn probability ({isChurnPredictionAvailable(churnPrediction) ? churnPrediction.risk : (selected.churn > 60 ? "HIGH" : "LOW")} Risk)
                  </p>
                  <p className="text-xs text-amber-700 mt-1 leading-relaxed">
                    {churnPrediction?.recommendation || "Proactive engagement recommended to ensure continued account retention."}
                  </p>
                </>
              )}
            </div>

            <div className="grid grid-cols-2 gap-2">
              <button type="button" onClick={() => openEditModal(selected)} className="text-xs py-2 px-3 bg-indigo-50 text-indigo-700 rounded-xl font-medium hover:bg-indigo-100">Edit Details</button>
              <button type="button" onClick={() => { window.location.href = `mailto:${selected.email}?subject=Follow-up from Operations&body=Hello ${selected.name},%0D%0A%0D%0AReaching out regarding your account.`; }} className="text-xs py-2 px-3 bg-violet-50 text-violet-700 rounded-xl font-medium hover:bg-violet-100">Send Email</button>
            </div>
          </div>
        )}
      </div>

      {/* Add / Edit Customer Modal */}
      <AccessibleModal
        isOpen={isModalOpen}
        onClose={() => setIsModalOpen(false)}
        labelledBy="customer-modal-title"
      >
        <div className="flex items-center justify-between border-b border-slate-100 pb-3">
          <h3 id="customer-modal-title" className="text-sm font-bold text-slate-800">{editingCustomer ? "Edit Customer" : "Add New Customer"}</h3>
          <button type="button" aria-label="Close customer dialog" onClick={() => setIsModalOpen(false)} className="text-slate-400 hover:text-slate-600 p-1 rounded-lg"><X size={16} aria-hidden="true" /></button>
        </div>
        {formError && (
          <div role="alert" className="p-3 bg-rose-50 border border-rose-200 text-rose-700 rounded-xl text-xs flex items-center gap-2">
            <AlertTriangle size={14} aria-hidden="true" className="shrink-0" />
            <span>{formError}</span>
          </div>
        )}
        <form onSubmit={handleSaveCustomer} className="space-y-3 text-xs">
          <div>
            <label htmlFor="cust-form-name" className="block font-medium text-slate-700 mb-1">Customer Full Name *</label>
            <input id="cust-form-name" required value={name} onChange={e => setName(e.target.value)} placeholder="e.g. Selvaraj Annamalai" className="w-full border border-slate-200 rounded-xl px-3 py-2 text-slate-800 focus:outline-none focus:ring-2 focus:ring-indigo-500/20" />
          </div>
          <div>
            <label htmlFor="cust-form-email" className="block font-medium text-slate-700 mb-1">Email Address *</label>
            <input id="cust-form-email" required type="email" value={email} onChange={e => setEmail(e.target.value)} placeholder="selvaraj@company.in" className="w-full border border-slate-200 rounded-xl px-3 py-2 text-slate-800 focus:outline-none focus:ring-2 focus:ring-indigo-500/20" />
          </div>
          <div>
            <label htmlFor="cust-form-company" className="block font-medium text-slate-700 mb-1">Company Name *</label>
            <input id="cust-form-company" required value={company} onChange={e => setCompany(e.target.value)} placeholder="Acme Enterprise Pvt. Ltd" className="w-full border border-slate-200 rounded-xl px-3 py-2 text-slate-800 focus:outline-none focus:ring-2 focus:ring-indigo-500/20" />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label htmlFor="cust-form-status" className="block font-medium text-slate-700 mb-1">Status</label>
              <select id="cust-form-status" value={status} onChange={e => setStatus(e.target.value as any)} className="w-full border border-slate-200 rounded-xl px-3 py-2 text-slate-800 focus:outline-none">
                <option value="Active">Active</option>
                <option value="At Risk">At Risk</option>
                <option value="Inactive">Inactive</option>
              </select>
            </div>
            <div>
              <label htmlFor="cust-form-orders" className="block font-medium text-slate-700 mb-1">Total Orders</label>
              <input id="cust-form-orders" type="number" min={0} value={orders} onChange={e => setOrders(Number(e.target.value))} className="w-full border border-slate-200 rounded-xl px-3 py-2 text-slate-800 focus:outline-none" />
            </div>
          </div>
          <div>
            <label htmlFor="cust-form-ltv" className="block font-medium text-slate-700 mb-1">Estimated LTV</label>
            <input id="cust-form-ltv" value={ltv} onChange={e => setLtv(e.target.value)} placeholder="₹10,40,000" className="w-full border border-slate-200 rounded-xl px-3 py-2 text-slate-800 focus:outline-none" />
          </div>
          <div className="flex justify-end gap-2 pt-3 border-t border-slate-100">
            <button type="button" onClick={() => setIsModalOpen(false)} className="px-4 py-2 rounded-xl text-slate-600 bg-slate-100 hover:bg-slate-200 font-medium">Cancel</button>
            <GradientButton size="sm" disabled={isSaving}>
              {isSaving ? <RefreshCw size={13} className="animate-spin" /> : <CheckCircle size={13} />}
              {isSaving ? "Saving..." : (editingCustomer ? "Save Changes" : "Create Customer")}
            </GradientButton>
          </div>
        </form>
      </AccessibleModal>
    </div>
  );
}

// ─── Sales Analytics ──────────────────────────────────────────────────────────

function SalesPage() {
  const [period, setPeriod] = useState("monthly");
  const [salesOverview, setSalesOverview] = useState<SalesOverview | null>(null);
  const [forecast, setForecast] = useState<SalesForecastResult | null>(null);

  useEffect(() => {
    api.getSalesOverview().then(data => setSalesOverview(data)).catch(() => { });
    api.getSalesForecast().then(data => setForecast(data)).catch(() => { });
  }, []);

  const monthlyData = salesOverview?.monthly || [];
  const dailyData = salesOverview?.daily || [];
  const categoryData = salesOverview?.product_categories || [];

  const kpis = salesOverview?.kpis || {
    total_revenue: "₹0",
    total_revenue_change: "Not enough data",
    total_orders: "0",
    total_orders_change: "Not enough data",
    avg_order_value: "₹0",
    avg_order_value_change: "Not enough data",
    conversion_rate: "Not available",
    conversion_rate_change: "Not available"
  };

  const handleExportSalesCSV = () => {
    const isDaily = period === "daily";
    const data = isDaily ? dailyData : monthlyData;
    const headers = [isDaily ? "Day" : "Month", isDaily ? "Sales (INR)" : "Revenue (INR)", "Orders"];
    const rows = data.map((d: any) => [isDaily ? d.day : d.month, isDaily ? d.sales : d.revenue, d.orders]);
    downloadCSV(`sales_revenue_${period}.csv`, headers, rows);
  };

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {[
          { title: "Total Revenue", value: kpis.total_revenue, change: kpis.total_revenue_change, icon: DollarSign, color: "bg-indigo-500" },
          { title: "Total Orders", value: kpis.total_orders, change: kpis.total_orders_change, icon: ShoppingCart, color: "bg-violet-500" },
          { title: "Avg Order Value", value: kpis.avg_order_value, change: kpis.avg_order_value_change, icon: TrendingUp, color: "bg-emerald-500" },
          { title: "Conversion Rate", value: kpis.conversion_rate, change: kpis.conversion_rate_change, icon: Target, color: "bg-cyan-500" },
        ].map(c => <KPICard key={c.title} {...c} />)}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <div className="lg:col-span-2 bg-white rounded-2xl p-5 border border-slate-100 shadow-sm min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-5">
            <h2 className="text-sm font-semibold text-slate-800">Revenue Trend</h2>
            <div className="flex items-center gap-2">
              {["daily", "monthly"].map(p => (
                <button type="button" key={p} onClick={() => setPeriod(p)} className={`text-xs px-3 py-1.5 rounded-lg font-medium capitalize transition-colors ${period === p ? "bg-indigo-500 text-white" : "bg-slate-100 text-slate-600 hover:bg-slate-200"}`}>{p}</button>
              ))}
              <button type="button" onClick={handleExportSalesCSV} className="flex items-center gap-1 text-xs px-3 py-1.5 rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-50"><Download size={12} aria-hidden="true" />Export</button>
            </div>
          </div>
          <ResponsiveContainer width="100%" height={240}>
            <AreaChart data={period === "daily" ? dailyData : monthlyData}>
              <CartesianGrid key="cg" strokeDasharray="3 3" stroke="#f1f5f9" />
              <XAxis key="x" dataKey={period === "daily" ? "day" : "month"} tick={{ fontSize: 11, fill: "#94a3b8" }} axisLine={false} tickLine={false} />
              <YAxis key="y" tick={{ fontSize: 11, fill: "#94a3b8" }} axisLine={false} tickLine={false} />
              <Tooltip key="tt" contentStyle={{ fontSize: 12, borderRadius: 10, border: "1px solid #e2e8f0" }} />
              <Area key="area" type="monotone" dataKey={period === "daily" ? "sales" : "revenue"} stroke="#4f46e5" strokeWidth={2.5} fill="url(#sales-gr1)" dot={{ fill: "#4f46e5", strokeWidth: 0, r: 3 }} />
            </AreaChart>
          </ResponsiveContainer>
        </div>
        <div className="bg-white rounded-2xl p-5 border border-slate-100 shadow-sm flex flex-col justify-between min-w-0">
          <h2 className="text-sm font-semibold text-slate-800 mb-4">Product Performance</h2>
          {categoryData.length > 0 ? (
            <>
              <ResponsiveContainer width="100%" height={200}>
                <RePieChart>
                  <Pie key="pie" data={categoryData} cx="50%" cy="50%" innerRadius={50} outerRadius={80} paddingAngle={4} dataKey="value">
                    {categoryData.map((e, i) => <Cell key={`sales-pie-${i}`} fill={e.color} />)}
                  </Pie>
                  <Tooltip key="tt" formatter={(v: any) => [`${v}%`, ""]} contentStyle={{ fontSize: 11, borderRadius: 8 }} />
                </RePieChart>
              </ResponsiveContainer>
              <div className="space-y-2">
                {categoryData.map(({ name, value, color }) => (
                  <div key={name} className="flex items-center justify-between text-xs">
                    <div className="flex items-center gap-2">
                      <div className="w-2 h-2 rounded-full" style={{ background: color }} />
                      <span className="text-slate-600">{name}</span>
                    </div>
                    <span className="font-semibold text-slate-700">{value}%</span>
                  </div>
                ))}
              </div>
            </>
          ) : (
            <div className="flex-1 flex flex-col items-center justify-center py-10 text-center text-slate-400">
              <Package size={32} className="text-slate-300 mb-2" />
              <p className="text-xs font-medium text-slate-600">No product sales recorded yet</p>
              <p className="text-[11px] text-slate-400 mt-1 max-w-xs">Product sales distribution will populate as invoices with line items are recorded.</p>
            </div>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="bg-white rounded-2xl p-5 border border-slate-100 shadow-sm">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-sm font-semibold text-slate-800">Daily Sales Heatmap</h2>
            <span className="text-[11px] text-slate-400">Past 28 Days Activity</span>
          </div>
          <div className="grid grid-cols-7 gap-1.5">
            {["M", "T", "W", "T", "F", "S", "S"].map((d, i) => (
              <div key={i} className="text-center text-xs font-semibold text-slate-400 mb-1">{d}</div>
            ))}
            {(salesOverview?.heatmap && salesOverview.heatmap.length > 0 ? salesOverview.heatmap : Array.from({ length: 28 }).map((_, i) => ({
              date: "",
              sales: 0,
              orders: 0,
              intensity: 0
            }))).map((day, i) => {
              const intensity = day.intensity;
              const bg = intensity > 0.8
                ? "bg-indigo-700"
                : intensity > 0.6
                  ? "bg-indigo-500"
                  : intensity > 0.4
                    ? "bg-indigo-300"
                    : intensity > 0
                      ? "bg-indigo-100"
                      : "bg-slate-100";
              const title = day.sales > 0
                ? `${day.date}: ₹${day.sales.toLocaleString("en-IN")} (${day.orders} order${day.orders === 1 ? '' : 's'})`
                : `${day.date || 'Day ' + (i + 1)}: ₹0 (No sales)`;
              return <div key={i} className={`aspect-square rounded transition-all hover:scale-110 cursor-pointer ${bg}`} title={title} />;
            })}
          </div>
        </div>
        <div className="bg-gradient-to-br from-indigo-50 to-violet-50 rounded-2xl p-5 border border-indigo-100 flex flex-col justify-between">
          <div className="flex items-center gap-2 mb-4">
            <div className="w-7 h-7 rounded-lg bg-gradient-to-br from-indigo-500 to-violet-600 flex items-center justify-center">
              <Sparkles size={14} className="text-white" />
            </div>
            <h2 className="text-sm font-semibold text-slate-800">AI Sales Forecast (ML Predictive Model)</h2>
          </div>
          {forecast?.has_forecast && forecast.monthly_forecasts && forecast.monthly_forecasts.length > 0 ? (
            <div className="space-y-3">
              {forecast.monthly_forecasts.map(({ month, predicted_revenue_formatted, delta, confidence }) => (
                <div key={month} className="bg-white rounded-xl p-3.5 border border-indigo-100">
                  <div className="flex justify-between items-center mb-2">
                    <p className="text-xs font-semibold text-slate-700">{month}</p>
                    <Badge label={delta} variant={delta.includes("+") ? "success" : "info"} />
                  </div>
                  <p className="text-xl font-bold text-slate-800 mb-2">{predicted_revenue_formatted}</p>
                  <div className="flex items-center gap-2">
                    <div className="flex-1 h-1.5 bg-slate-100 rounded-full overflow-hidden">
                      <div className="h-full bg-gradient-to-r from-indigo-400 to-violet-500 rounded-full" style={{ width: `${confidence}%` }} />
                    </div>
                    <span className="text-xs text-slate-500">{confidence}% statistical confidence</span>
                  </div>
                </div>
              ))}
              {forecast.q3_forecast && (
                <div className="bg-white/80 rounded-xl p-3 border border-indigo-100 flex items-center justify-between text-xs">
                  <span className="text-slate-600 font-medium">Q3 Target Projection: <strong className="text-slate-800">{forecast.q3_forecast}</strong></span>
                  <span className="text-indigo-600 font-semibold">{forecast.q3_delta} ({forecast.q3_confidence}% conf.)</span>
                </div>
              )}
            </div>
          ) : (
            <div className="bg-white rounded-xl p-6 border border-indigo-100 text-center flex-1 flex flex-col items-center justify-center">
              <TrendingUp size={32} className="text-indigo-300 mb-3" />
              <p className="text-sm font-semibold text-slate-700 mb-1">
                {forecast?.message || "Not enough sales data to generate a forecast."}
              </p>
              <p className="text-xs text-slate-500 max-w-sm">
                ML models require at least 3 historical transaction records to train predictive regression trajectories.
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

// ─── Inventory Management ─────────────────────────────────────────────────────

function InventoryPage({ defaultPageSize = 10 }: { defaultPageSize?: number }) {
  const [productsList, setProductsList] = useState<Product[]>([]);
  const [selected, setSelected] = useState<Product | null>(null);
  const [search, setSearch] = useState("");
  const [demandForecast, setDemandForecast] = useState<InventoryForecastResult | null>(null);
  const [loadingForecast, setLoadingForecast] = useState(false);
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [editingProduct, setEditingProduct] = useState<Product | null>(null);

  // Filter & Sort state (DEF-016)
  const [isFilterOpen, setIsFilterOpen] = useState(false);
  const [draftStatusFilter, setDraftStatusFilter] = useState<string>("All");
  const [draftCategoryFilter, setDraftCategoryFilter] = useState<string>("All");
  const [draftMaxPrice, setDraftMaxPrice] = useState<string>("");
  const [draftSortBy, setDraftSortBy] = useState<string>("default");
  const [appliedFilters, setAppliedFilters] = useState({
    status: "All",
    category: "All",
    maxPrice: "",
    sortBy: "default",
  });

  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [restockMsg, setRestockMsg] = useState<string | null>(null);

  // Form State
  const [name, setName] = useState("");
  const [sku, setSku] = useState("");
  const [category, setCategory] = useState("Software");
  const [stock, setStock] = useState(100);
  const [reorder, setReorder] = useState(30);
  const [price, setPrice] = useState("₹49,999");
  const [trend, setTrend] = useState("+10%");

  const [currentPage, setCurrentPage] = useState(1);
  const [pageSize, setPageSize] = useState(defaultPageSize);

  useEffect(() => {
    setPageSize(defaultPageSize);
    setCurrentPage(1);
  }, [defaultPageSize]);

  useEffect(() => {
    if (!isFilterOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setIsFilterOpen(false);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [isFilterOpen]);

  const fetchInventory = () => {
    setLoading(true);
    setPageError(null);
    api.getInventory()
      .then(data => setProductsList(data || []))
      .catch(err => {
        console.error("Error fetching inventory:", err);
        setPageError(err?.message || "Failed to load inventory from backend.");
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    fetchInventory();
  }, []);

  const handleSelectProduct = async (prod: Product | null) => {
    if (!prod || selected?.id === prod.id) {
      setSelected(null);
      setDemandForecast(null);
      return;
    }
    setSelected(prod);
    setLoadingForecast(true);
    try {
      const result = await api.predictProductDemand(prod.id);
      setDemandForecast(result);
    } catch {
      setDemandForecast(null);
    } finally {
      setLoadingForecast(false);
    }
  };

  const handleRestock = async (productId: number, qty: number = 50) => {
    try {
      const updated = await api.restockProduct(productId, qty);
      setSelected(updated);
      fetchInventory();
      setRestockMsg(`Successfully restocked ${qty} units for ${updated.name}!`);
      setTimeout(() => setRestockMsg(null), 3500);
    } catch (err) {
      console.error("Restock error:", err);
    }
  };

  const openAddModal = () => {
    setEditingProduct(null);
    setName("");
    setSku(`SKU-${Math.floor(Math.random() * 900 + 100)}`);
    setCategory("Software");
    setStock(100);
    setReorder(30);
    setPrice("₹49,999");
    setTrend("+5%");
    setFormError(null);
    setIsModalOpen(true);
  };

  const openEditModal = (prod: Product, e?: React.MouseEvent) => {
    e?.stopPropagation();
    setEditingProduct(prod);
    setName(prod.name);
    setSku(prod.sku);
    setCategory(prod.category);
    setStock(prod.stock);
    setReorder(prod.reorder);
    setPrice(prod.price);
    setTrend(prod.trend);
    setFormError(null);
    setIsModalOpen(true);
  };

  const handleDeleteProduct = async (id: number, e?: React.MouseEvent) => {
    e?.stopPropagation();
    if (!window.confirm("Are you sure you want to delete this product?")) return;
    setPageError(null);
    try {
      await api.deleteProduct(id);
      fetchInventory();
      if (selected?.id === id) setSelected(null);
    } catch (err: any) {
      setPageError(err?.message || "Cannot delete product.");
    }
  };

  const handleSaveProduct = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !category.trim()) {
      setFormError("Please fill in all required fields (Product Name and Category).");
      return;
    }
    setFormError(null);
    setIsSaving(true);
    try {
      if (editingProduct) {
        await api.updateProduct(editingProduct.id, { name, sku, category, stock, reorder, price, trend });
      } else {
        await api.createProduct({ name, sku, category, stock, reorder, price, trend });
      }
      setIsModalOpen(false);
      fetchInventory();
    } catch (err: any) {
      setFormError(err?.message || "Failed to save product record.");
    } finally {
      setIsSaving(false);
    }
  };

  const categoryOptions = useMemo(
    () => ["All", ...Array.from(new Set(productsList.map(p => p.category).filter(Boolean)))],
    [productsList]
  );

  const activeFilterCount =
    (appliedFilters.status !== "All" ? 1 : 0) +
    (appliedFilters.category !== "All" ? 1 : 0) +
    (appliedFilters.maxPrice.trim() !== "" ? 1 : 0) +
    (appliedFilters.sortBy !== "default" ? 1 : 0);

  const applyInventoryFilters = () => {
    setAppliedFilters({
      status: draftStatusFilter,
      category: draftCategoryFilter,
      maxPrice: draftMaxPrice,
      sortBy: draftSortBy,
    });
    setCurrentPage(1);
    setIsFilterOpen(false);
  };

  const resetInventoryFilters = () => {
    setDraftStatusFilter("All");
    setDraftCategoryFilter("All");
    setDraftMaxPrice("");
    setDraftSortBy("default");
    setAppliedFilters({ status: "All", category: "All", maxPrice: "", sortBy: "default" });
    setSearch("");
    setCurrentPage(1);
  };

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    const maxP = appliedFilters.maxPrice.trim() !== "" ? Number(appliedFilters.maxPrice) : null;
    const list = productsList.filter(p => {
      if (q && !(
        p.name.toLowerCase().includes(q) ||
        p.sku.toLowerCase().includes(q) ||
        p.category.toLowerCase().includes(q)
      )) return false;
      if (appliedFilters.status !== "All" && p.status !== appliedFilters.status) return false;
      if (appliedFilters.category !== "All" && p.category !== appliedFilters.category) return false;
      const pNum = p.price_num ?? parseMoneyValue(p.price);
      if (maxP !== null && !Number.isNaN(maxP) && pNum > maxP) return false;
      return true;
    });
    const sorted = [...list];
    switch (appliedFilters.sortBy) {
      case "name_asc":
        sorted.sort((a, b) => a.name.localeCompare(b.name));
        break;
      case "stock_asc":
        sorted.sort((a, b) => a.stock - b.stock);
        break;
      case "price_desc":
        sorted.sort((a, b) => (b.price_num ?? parseMoneyValue(b.price)) - (a.price_num ?? parseMoneyValue(a.price)));
        break;
      default:
        break;
    }
    return sorted;
  }, [productsList, search, appliedFilters]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const paginated = filtered.slice((currentPage - 1) * pageSize, currentPage * pageSize);

  return (
    <div className="space-y-5">
      <ErrorBanner message={pageError} onRetry={fetchInventory} onDismiss={() => setPageError(null)} />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {[
          { title: "Total Products", value: `${productsList.length}`, change: productsList.length > 0 ? "Live catalog" : "No items", icon: Package, color: "bg-indigo-500" },
          { title: "In Stock", value: `${productsList.filter(p => p.status === "In Stock").length}`, change: productsList.length > 0 ? `${Math.round((productsList.filter(p => p.status === "In Stock").length / productsList.length) * 100)}% healthy` : "0%", icon: CheckCircle, color: "bg-emerald-500" },
          { title: "Low Stock", value: `${productsList.filter(p => p.status === "Low Stock").length}`, change: productsList.filter(p => p.status === "Low Stock").length > 0 ? "Reorder soon" : "None", icon: AlertTriangle, color: "bg-amber-500" },
          { title: "Critical / Out", value: `${productsList.filter(p => p.status === "Critical" || p.status === "Out of Stock").length}`, change: productsList.filter(p => p.status === "Critical" || p.status === "Out of Stock").length > 0 ? "Urgent" : "None", icon: X, color: "bg-red-500" },
        ].map(c => <KPICard key={c.title} {...c} />)}
      </div>
      <div className="flex flex-col lg:flex-row gap-5">
        <div className="flex-1 min-w-0 bg-white rounded-2xl border border-slate-100 shadow-sm overflow-hidden">
          <div className="flex flex-wrap items-center gap-3 px-4 sm:px-5 py-4 border-b border-slate-100">
            <h2 className="text-sm font-semibold text-slate-800 flex-1 min-w-[150px]">Product Inventory ({filtered.length})</h2>
            <SearchBar value={search} onChange={(val) => { setSearch(val); setCurrentPage(1); }} placeholder="Search products..." />
            <div className="relative">
              <button
                type="button"
                aria-expanded={isFilterOpen}
                aria-controls="inventory-filter-panel"
                onClick={() => setIsFilterOpen(prev => !prev)}
                className={`flex items-center gap-1.5 px-3 py-2 border rounded-xl text-xs transition-colors cursor-pointer ${activeFilterCount > 0 ? "border-indigo-300 bg-indigo-50 text-indigo-700 font-semibold" : "border-slate-200 text-slate-600 hover:bg-slate-50"}`}
              >
                <Filter size={13} aria-hidden="true" />
                <span>Filter{activeFilterCount > 0 ? ` (${activeFilterCount})` : ""}</span>
              </button>
              {isFilterOpen && (
                <div
                  id="inventory-filter-panel"
                  className="mt-2 p-4 bg-white border border-slate-200 rounded-2xl shadow-xl z-30 w-72 max-w-[calc(100vw-2rem)] sm:absolute sm:right-0 space-y-3 text-xs"
                >
                  <div>
                    <label htmlFor="inv-filter-status" className="block font-semibold text-slate-700 mb-1">Stock Status</label>
                    <select
                      id="inv-filter-status"
                      value={draftStatusFilter}
                      onChange={e => setDraftStatusFilter(e.target.value)}
                      className="w-full border border-slate-200 rounded-xl px-2.5 py-1.5 bg-white text-slate-700"
                    >
                      <option value="All">All Stock States</option>
                      <option value="In Stock">In Stock</option>
                      <option value="Low Stock">Low Stock</option>
                      <option value="Critical">Critical</option>
                      <option value="Out of Stock">Out of Stock</option>
                    </select>
                  </div>
                  <div>
                    <label htmlFor="inv-filter-category" className="block font-semibold text-slate-700 mb-1">Category</label>
                    <select
                      id="inv-filter-category"
                      value={draftCategoryFilter}
                      onChange={e => setDraftCategoryFilter(e.target.value)}
                      className="w-full border border-slate-200 rounded-xl px-2.5 py-1.5 bg-white text-slate-700"
                    >
                      {categoryOptions.map(cat => <option key={cat} value={cat}>{cat === "All" ? "All Categories" : cat}</option>)}
                    </select>
                  </div>
                  <div>
                    <label htmlFor="inv-filter-maxprice" className="block font-semibold text-slate-700 mb-1">Max Price (₹)</label>
                    <input
                      id="inv-filter-maxprice"
                      type="number"
                      min={0}
                      placeholder="e.g. 50000"
                      value={draftMaxPrice}
                      onChange={e => setDraftMaxPrice(e.target.value)}
                      className="w-full border border-slate-200 rounded-xl px-2.5 py-1.5 text-slate-700"
                    />
                  </div>
                  <div>
                    <label htmlFor="inv-filter-sort" className="block font-semibold text-slate-700 mb-1">Sort By</label>
                    <select
                      id="inv-filter-sort"
                      value={draftSortBy}
                      onChange={e => setDraftSortBy(e.target.value)}
                      className="w-full border border-slate-200 rounded-xl px-2.5 py-1.5 bg-white text-slate-700"
                    >
                      <option value="default">Default Order</option>
                      <option value="name_asc">Product Name (A–Z)</option>
                      <option value="stock_asc">Lowest Stock First</option>
                      <option value="price_desc">Highest Price</option>
                    </select>
                  </div>
                  <div className="flex items-center justify-between gap-2 pt-2 border-t border-slate-100">
                    <button
                      type="button"
                      onClick={() => { resetInventoryFilters(); setIsFilterOpen(false); }}
                      className="px-3 py-1.5 rounded-lg text-slate-600 hover:bg-slate-100 font-medium cursor-pointer"
                    >
                      Reset Filters
                    </button>
                    <button
                      type="button"
                      onClick={applyInventoryFilters}
                      className="px-3 py-1.5 rounded-lg bg-indigo-600 text-white font-semibold hover:bg-indigo-700 cursor-pointer"
                    >
                      Apply Filters
                    </button>
                  </div>
                </div>
              )}
            </div>
            <GradientButton size="sm" onClick={openAddModal}><Plus size={13} aria-hidden="true" />Add Product</GradientButton>
          </div>
          {activeFilterCount > 0 && (
            <div className="px-5 py-2 bg-indigo-50/50 border-b border-indigo-100 flex flex-wrap items-center justify-between gap-2 text-xs text-indigo-700">
              <span>
                Filtered view: <strong>{filtered.length}</strong> of {productsList.length} products
                {appliedFilters.status !== "All" ? ` · Status: ${appliedFilters.status}` : ""}
                {appliedFilters.category !== "All" ? ` · Category: ${appliedFilters.category}` : ""}
                {appliedFilters.maxPrice.trim() ? ` · Price <= ₹${appliedFilters.maxPrice}` : ""}
              </span>
              <button type="button" onClick={resetInventoryFilters} className="underline font-semibold hover:text-indigo-900 cursor-pointer">
                Clear All
              </button>
            </div>
          )}
          {loading ? (
            <div className="p-4">
              <SkeletonTable rows={5} />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full">
              <thead>
                <tr className="border-b border-slate-50">
                  {["Product", "SKU", "Category", "Stock", "Reorder At", "Price", "Status", "Trend", "Actions"].map(h => (
                    <th key={h} className="text-left px-5 py-3 text-xs font-semibold text-slate-400 uppercase tracking-wide">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-50">
                {filtered.length > 0 ? (
                  paginated.map(p => (
                    <tr
                      key={p.id}
                      onClick={() => handleSelectProduct(p)}
                      className={`hover:bg-slate-50 cursor-pointer transition-colors ${selected?.id === p.id ? "bg-indigo-50/50" : ""}`}
                    >
                    <td className="px-5 py-3.5">
                      <div className="flex items-center gap-3">
                        <div className="w-8 h-8 rounded-lg bg-slate-100 flex items-center justify-center shrink-0">
                          <Package size={14} className="text-slate-400" />
                        </div>
                        <p className="text-sm font-medium text-slate-800">{p.name}</p>
                      </div>
                    </td>
                    <td className="px-5 py-3.5 text-xs font-mono text-slate-500">{p.sku}</td>
                    <td className="px-5 py-3.5"><Badge label={p.category} variant="info" /></td>
                    <td className="px-5 py-3.5 text-sm font-semibold text-slate-800">{p.stock}</td>
                    <td className="px-5 py-3.5 text-sm text-slate-500">{p.reorder}</td>
                    <td className="px-5 py-3.5 text-sm font-medium text-slate-700">{p.price}</td>
                    <td className="px-5 py-3.5"><StatusBadge status={p.status} /></td>
                    <td className="px-5 py-3.5">
                      <span className={`text-xs font-semibold ${p.trend.startsWith("+") ? "text-emerald-600" : p.trend === "N/A" ? "text-slate-400" : "text-red-500"}`}>
                        {p.trend}
                      </span>
                    </td>
                    <td className="px-5 py-3.5">
                      <div className="flex items-center gap-1">
                        <button type="button" onClick={(e) => { e.stopPropagation(); handleSelectProduct(p); }} className="p-1.5 rounded-lg hover:bg-indigo-50 text-slate-400 hover:text-indigo-600" title="View" aria-label={`View product ${p.name}`}><Eye size={13} aria-hidden="true" /></button>
                        <button type="button" onClick={(e) => openEditModal(p, e)} className="p-1.5 rounded-lg hover:bg-indigo-50 text-slate-400 hover:text-indigo-600" title="Edit" aria-label={`Edit product ${p.name}`}><Edit2 size={13} aria-hidden="true" /></button>
                        <button type="button" onClick={(e) => handleDeleteProduct(p.id, e)} className="p-1.5 rounded-lg hover:bg-red-50 text-slate-400 hover:text-red-500" title="Delete" aria-label={`Delete product ${p.name}`}><Trash2 size={13} aria-hidden="true" /></button>
                      </div>
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={9} className="px-5 py-12 text-center text-slate-400">
                    <Package size={32} aria-hidden="true" className="mx-auto mb-2 text-slate-300" />
                    <p className="text-sm font-medium text-slate-600">No products cataloged</p>
                    <p className="text-xs text-slate-400 mt-1">
                      {activeFilterCount > 0 || search ? "No products match your search or active filters." : "Add catalog items to manage stock and forecast demand."}
                    </p>
                    {activeFilterCount > 0 || search ? (
                      <button type="button" onClick={resetInventoryFilters} className="mt-4 inline-flex items-center gap-1.5 px-4 py-2 bg-indigo-50 text-indigo-600 rounded-xl text-xs font-semibold hover:bg-indigo-100 transition-colors shadow-sm cursor-pointer">
                        Reset Filters
                      </button>
                    ) : (
                      <button type="button" onClick={openAddModal} className="mt-4 inline-flex items-center gap-1.5 px-4 py-2 bg-indigo-600 text-white rounded-xl text-xs font-semibold hover:bg-indigo-700 transition-colors shadow-sm cursor-pointer">
                        <Plus size={14} aria-hidden="true" /> Add Product
                      </button>
                    )}
                  </td>
                </tr>
              )}
              </tbody>
            </table>
          </div>
        )}

        {filtered.length > 0 && (
          <div className="flex flex-col sm:flex-row items-center justify-between gap-3 px-5 py-3.5 border-t border-slate-100 bg-slate-50/50 text-xs text-slate-600">
            <div className="flex items-center gap-2">
              <label htmlFor="inventory-page-size">Rows per page:</label>
              <select
                id="inventory-page-size"
                aria-label="Inventory rows per page"
                value={pageSize}
                onChange={(e) => { setPageSize(Number(e.target.value)); setCurrentPage(1); }}
                className="border border-slate-200 rounded-lg px-2 py-1 bg-white text-xs outline-none focus:ring-1 focus:ring-indigo-500 cursor-pointer"
              >
                <option value={5}>5</option>
                <option value={10}>10</option>
                <option value={25}>25</option>
                <option value={50}>50</option>
                <option value={100}>100</option>
              </select>
              <span className="text-slate-400 ml-2">
                Showing {filtered.length === 0 ? 0 : (currentPage - 1) * pageSize + 1} to {Math.min(currentPage * pageSize, filtered.length)} of {filtered.length}
              </span>
            </div>
            <div className="flex items-center gap-2">
              <button
                onClick={() => setCurrentPage(p => Math.max(1, p - 1))}
                disabled={currentPage <= 1}
                className="px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 disabled:opacity-40 disabled:cursor-not-allowed font-medium transition-colors"
              >
                Previous
              </button>
              <span className="px-2 font-medium text-slate-700">
                Page {currentPage} of {totalPages}
              </span>
              <button
                onClick={() => setCurrentPage(p => Math.min(totalPages, p + 1))}
                disabled={currentPage >= totalPages}
                className="px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 disabled:opacity-40 disabled:cursor-not-allowed font-medium transition-colors"
              >
                Next
              </button>
            </div>
          </div>
        )}
      </div>
        {selected && (
          <div className="w-full lg:w-72 shrink-0 bg-white rounded-2xl border border-slate-100 shadow-sm p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-800">Product Detail</h3>
              <button type="button" aria-label="Close product detail" onClick={() => setSelected(null)} className="text-slate-400 hover:text-slate-600 p-1 rounded-lg"><X size={14} aria-hidden="true" /></button>
            </div>
            <div className="w-full h-24 bg-slate-50 rounded-xl flex items-center justify-center">
              <Package size={36} aria-hidden="true" className="text-slate-300" />
            </div>
            <div>
              <p className="font-semibold text-slate-800">{selected.name}</p>
              <p className="text-xs text-slate-500 font-mono mt-0.5">{selected.sku}</p>
            </div>
            {restockMsg && (
              <div role="status" aria-live="polite" className="p-2.5 bg-emerald-50 border border-emerald-200 text-emerald-700 rounded-xl text-xs flex items-center gap-2">
                <CheckCircle size={14} aria-hidden="true" className="shrink-0" />
                <span>{restockMsg}</span>
              </div>
            )}
            <div className="space-y-2.5">
              {[
                { label: "Category", value: selected.category },
                { label: "Price", value: selected.price },
                { label: "Current Stock", value: `${selected.stock} units` },
                { label: "Reorder Level", value: `${selected.reorder} units` },
              ].map(({ label, value }) => (
                <div key={label} className="flex justify-between text-xs">
                  <span className="text-slate-400">{label}</span>
                  <span className="font-medium text-slate-700">{value}</span>
                </div>
              ))}
            </div>

            {/* AI Demand Forecast connected to ML Model */}
            <div className="bg-gradient-to-br from-indigo-50 to-violet-50 rounded-xl p-3 border border-indigo-100">
              <div className="flex items-center gap-2 mb-2">
                <Bot size={12} aria-hidden="true" className="text-indigo-600" />
                <span className="text-xs font-semibold text-indigo-700">AI Demand Forecast (ML)</span>
              </div>
              {loadingForecast ? (
                <div className="py-2 flex items-center gap-2 text-xs text-indigo-600">
                  <Loader2 size={12} className="animate-spin" /> Calculating demand forecast...
                </div>
              ) : demandForecast && !isInventoryForecastAvailable(demandForecast) ? (
                <div className="py-2 text-xs text-indigo-900">
                  <p className="font-semibold text-indigo-800">Not enough data for prediction</p>
                  <p className="text-slate-600 mt-1 leading-relaxed">
                    {demandForecast.message || "Record catalog sales to calibrate product turnover and demand forecasting."}
                  </p>
                </div>
              ) : isInventoryForecastAvailable(demandForecast) ? (
                <div className="space-y-1.5 text-xs text-slate-700">
                  <div className="flex justify-between">
                    <span className="text-slate-500">7-Day Demand:</span>
                    <strong className="text-indigo-700">{demandForecast.predicted_demand_7_days} units</strong>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-slate-500">30-Day Demand:</span>
                    <strong className="text-indigo-700">{demandForecast.predicted_demand_30_days} units</strong>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-slate-500">Stockout Risk:</span>
                    <span className={`font-bold ${demandForecast.stockout_risk === "HIGH" ? "text-red-500" : "text-emerald-600"}`}>{demandForecast.stockout_risk}</span>
                  </div>
                  <p className="text-xs text-slate-600 leading-relaxed mt-2 pt-1 border-t border-indigo-100/60">
                    {demandForecast.recommendation}
                  </p>
                </div>
              ) : (
                <p className="text-xs text-slate-600 leading-relaxed">
                  {selected.status === "Critical" || selected.status === "Out of Stock"
                    ? "Urgent restock recommended. Estimated stockout in 2-3 days."
                    : "Demand stable. Estimated consumption: 28 units/month. Next reorder due in ~3 weeks."}
                </p>
              )}
            </div>

            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                onClick={() => handleRestock(selected.id, demandForecast?.recommended_reorder || 50)}
                className="text-xs py-2 bg-indigo-50 text-indigo-700 rounded-xl font-medium hover:bg-indigo-100 cursor-pointer"
              >
                Restock Order
              </button>
              <button type="button" onClick={() => openEditModal(selected)} className="text-xs py-2 bg-violet-50 text-violet-700 rounded-xl font-medium hover:bg-violet-100 cursor-pointer">Edit Product</button>
            </div>
          </div>
        )}
      </div>

      {/* Add / Edit Product Modal */}
      <AccessibleModal
        isOpen={isModalOpen}
        onClose={() => setIsModalOpen(false)}
        labelledBy="product-modal-title"
      >
        <div className="flex items-center justify-between border-b border-slate-100 pb-3">
          <h3 id="product-modal-title" className="text-sm font-bold text-slate-800">{editingProduct ? "Edit Product" : "Add New Product"}</h3>
          <button type="button" aria-label="Close product dialog" onClick={() => setIsModalOpen(false)} className="text-slate-400 hover:text-slate-600 p-1 rounded-lg"><X size={16} aria-hidden="true" /></button>
        </div>
        {formError && (
          <div role="alert" className="p-3 bg-rose-50 border border-rose-200 text-rose-700 rounded-xl text-xs flex items-center gap-2">
            <AlertTriangle size={14} aria-hidden="true" className="shrink-0" />
            <span>{formError}</span>
          </div>
        )}
        <form onSubmit={handleSaveProduct} className="space-y-3 text-xs">
          <div>
            <label htmlFor="prod-form-name" className="block font-medium text-slate-700 mb-1">Product Name *</label>
            <input id="prod-form-name" required value={name} onChange={e => setName(e.target.value)} placeholder="e.g. Enterprise Suite Pro" className="w-full border border-slate-200 rounded-xl px-3 py-2 text-slate-800 focus:outline-none focus:ring-2 focus:ring-indigo-500/20" />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label htmlFor="prod-form-sku" className="block font-medium text-slate-700 mb-1">SKU Code *</label>
              <input id="prod-form-sku" required value={sku} onChange={e => setSku(e.target.value)} placeholder="ESP-001" className="w-full border border-slate-200 rounded-xl px-3 py-2 text-slate-800 focus:outline-none" />
            </div>
            <div>
              <label htmlFor="prod-form-category" className="block font-medium text-slate-700 mb-1">Category</label>
              <select id="prod-form-category" value={category} onChange={e => setCategory(e.target.value)} className="w-full border border-slate-200 rounded-xl px-3 py-2 text-slate-800 focus:outline-none">
                <option value="Software">Software</option>
                <option value="Storage">Storage</option>
                <option value="Services">Services</option>
                <option value="Hardware">Hardware</option>
                <option value="Training">Training</option>
              </select>
            </div>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label htmlFor="prod-form-stock" className="block font-medium text-slate-700 mb-1">Current Stock</label>
              <input id="prod-form-stock" type="number" min={0} value={stock} onChange={e => setStock(Number(e.target.value))} className="w-full border border-slate-200 rounded-xl px-3 py-2 text-slate-800 focus:outline-none" />
            </div>
            <div>
              <label htmlFor="prod-form-reorder" className="block font-medium text-slate-700 mb-1">Reorder Level</label>
              <input id="prod-form-reorder" type="number" min={0} value={reorder} onChange={e => setReorder(Number(e.target.value))} className="w-full border border-slate-200 rounded-xl px-3 py-2 text-slate-800 focus:outline-none" />
            </div>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label htmlFor="prod-form-price" className="block font-medium text-slate-700 mb-1">Price</label>
              <input id="prod-form-price" value={price} onChange={e => setPrice(e.target.value)} placeholder="₹3,49,000" className="w-full border border-slate-200 rounded-xl px-3 py-2 text-slate-800 focus:outline-none" />
            </div>
            <div>
              <label htmlFor="prod-form-trend" className="block font-medium text-slate-700 mb-1">Trend</label>
              <input id="prod-form-trend" value={trend} onChange={e => setTrend(e.target.value)} placeholder="+12%" className="w-full border border-slate-200 rounded-xl px-3 py-2 text-slate-800 focus:outline-none" />
            </div>
          </div>
          <div className="flex justify-end gap-2 pt-3 border-t border-slate-100">
            <button type="button" onClick={() => setIsModalOpen(false)} className="px-4 py-2 rounded-xl text-slate-600 bg-slate-100 hover:bg-slate-200 font-medium">Cancel</button>
            <GradientButton size="sm" disabled={isSaving}>
              {isSaving ? <RefreshCw size={13} className="animate-spin" /> : <CheckCircle size={13} />}
              {isSaving ? "Saving..." : (editingProduct ? "Save Changes" : "Add Product")}
            </GradientButton>
          </div>
        </form>
      </AccessibleModal>
    </div>
  );
}

// ─── Invoice Management ───────────────────────────────────────────────────────

function parsePriceNum(priceStr: string | number | undefined): number {
  if (typeof priceStr === "number") return priceStr;
  if (!priceStr) return 0;
  const cleaned = String(priceStr).replace(/₹|,|\/mo/g, "").trim();
  const val = parseFloat(cleaned);
  return isNaN(val) ? 0 : val;
}

async function downloadInvoicePDF(inv: Invoice, companyName = "AI Business Operations Copilot") {
  try {
    const blob = await api.downloadInvoicePDF(inv.id);
    if (!blob || blob.size === 0) {
      throw new Error("Empty document received from server.");
    }
    const displayNum = inv.invoice_number || inv.id || "INVOICE";
    const cleanId = displayNum.replace(/[^a-zA-Z0-9_\-]/g, "_");
    const filename = `Invoice_${cleanId}.pdf`;
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  } catch (err: any) {
    console.error("Failed to download PDF invoice:", err);
    alert(`Could not download PDF invoice: ${err.message || "Failed to generate PDF document."}`);
  }
}

function InvoicesPage({ defaultPageSize = 10 }: { defaultPageSize?: number }) {
  const [invoicesList, setInvoicesList] = useState<Invoice[]>([]);
  const [customersList, setCustomersList] = useState<Customer[]>([]);
  const [productsList, setProductsList] = useState<Product[]>([]);
  const [preview, setPreview] = useState<Invoice | null>(null);
  const [search, setSearch] = useState("");
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);
  const isSubmittingRef = useRef(false);

  // Filter & Sort state (DEF-016)
  const [isFilterOpen, setIsFilterOpen] = useState(false);
  const [draftStatusFilter, setDraftStatusFilter] = useState<string>("All");
  const [draftMinAmount, setDraftMinAmount] = useState<string>("");
  const [draftMaxAmount, setDraftMaxAmount] = useState<string>("");
  const [draftStartDate, setDraftStartDate] = useState<string>("");
  const [draftEndDate, setDraftEndDate] = useState<string>("");
  const [draftSortBy, setDraftSortBy] = useState<string>("default");
  const [appliedFilters, setAppliedFilters] = useState({
    status: "All",
    minAmount: "",
    maxAmount: "",
    startDate: "",
    endDate: "",
    sortBy: "default",
  });

  // Form State for New Invoice
  const [client, setClient] = useState("");
  const [invoiceNumber, setInvoiceNumber] = useState("");
  const [idempotencyKey, setIdempotencyKey] = useState("");
  const [due, setDue] = useState("Sep 30, 2026");
  const [status, setStatus] = useState<"Paid" | "Pending" | "Overdue" | "Draft">("Pending");
  const [taxRate, setTaxRate] = useState(18); // Default 18% GST
  const [discount, setDiscount] = useState(0);

  const newSubmissionKey = () =>
    typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
      ? crypto.randomUUID()
      : `idem_${Date.now()}_${Math.random().toString(36).slice(2, 10)}`;

  // Multi-Product Line Items
  const [lineItems, setLineItems] = useState<Array<{ product_id: number; product_name: string; quantity: number; unit_price: number }>>([]);

  const fetchInvoices = () => {
    api.getInvoices()
      .then(data => setInvoicesList(data))
      .catch(() => { });
  };

  const fetchDependencies = () => {
    api.getCustomers()
      .then(custs => setCustomersList(custs || []))
      .catch(() => setCustomersList([]));

    api.getInventory()
      .then(prods => setProductsList(prods || []))
      .catch(() => setProductsList([]));
  };

  useEffect(() => {
    fetchInvoices();
    fetchDependencies();
  }, []);

  // Initialize line items when modal opens
  const openCreateModal = () => {
    setErrorMessage(null);
    setSuccessMessage(null);
    const defaultCust = customersList[0]?.company || customersList[0]?.name || "";
    setClient(defaultCust);
    setInvoiceNumber("");
    setIdempotencyKey(newSubmissionKey());

    const defaultProd = productsList.find(p => p.stock > 0) || productsList[0];
    if (defaultProd) {
      setLineItems([{
        product_id: defaultProd.id,
        product_name: defaultProd.name,
        quantity: 1,
        unit_price: defaultProd.price_num || parsePriceNum(defaultProd.price)
      }]);
    } else {
      setLineItems([]);
    }
    setTaxRate(18);
    setDiscount(0);
    setDue("Sep 30, 2026");
    setStatus("Pending");
    setIsModalOpen(true);
  };

  const handleProductChange = (index: number, productId: number) => {
    const prod = productsList.find(p => p.id === productId);
    if (!prod) return;
    const updated = [...lineItems];
    const unitPrice = prod.price_num || parsePriceNum(prod.price);
    const maxQty = Math.max(1, prod.stock);
    updated[index] = {
      product_id: prod.id,
      product_name: prod.name,
      unit_price: unitPrice,
      quantity: Math.min(updated[index]?.quantity || 1, maxQty)
    };
    setLineItems(updated);
  };

  const handleQuantityChange = (index: number, qty: number) => {
    const updated = [...lineItems];
    const item = updated[index];
    if (!item) return;
    const prod = productsList.find(p => p.id === item.product_id);
    const safeQty = Math.max(1, qty);
    updated[index] = { ...item, quantity: safeQty };
    setLineItems(updated);
  };

  const addItemRow = () => {
    const defaultProd = productsList.find(p => p.stock > 0) || productsList[0];
    if (defaultProd) {
      setLineItems([
        ...lineItems,
        {
          product_id: defaultProd.id,
          product_name: defaultProd.name,
          quantity: 1,
          unit_price: defaultProd.price_num || parsePriceNum(defaultProd.price)
        }
      ]);
    }
  };

  const removeItemRow = (index: number) => {
    if (lineItems.length <= 1) return;
    setLineItems(lineItems.filter((_, i) => i !== index));
  };

  // Calculations
  const subtotal = lineItems.reduce((acc, item) => acc + (item.unit_price * item.quantity), 0);
  const taxAmount = subtotal * (Math.max(0, taxRate) / 100);
  const grandTotal = Math.max(0, subtotal + taxAmount - Math.max(0, discount));

  const handleCreateInvoice = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isSubmittingRef.current || loading) return;
    setErrorMessage(null);

    if (!client) {
      setErrorMessage("Please select a customer.");
      return;
    }

    if (lineItems.length === 0) {
      setErrorMessage("Please add at least one product line item.");
      return;
    }

    // Client-side stock check validation
    for (const item of lineItems) {
      const prod = productsList.find(p => p.id === item.product_id);
      if (!prod) {
        setErrorMessage(`Product '${item.product_name}' not found in inventory.`);
        return;
      }
      if (item.quantity > prod.stock) {
        setErrorMessage(`Requested quantity (${item.quantity}) for '${prod.name}' exceeds available stock (${prod.stock}).`);
        return;
      }
    }

    isSubmittingRef.current = true;
    setLoading(true);
    try {
      const submissionKey = idempotencyKey || newSubmissionKey();
      const newInv = await api.createInvoice({
        client,
        invoice_number: invoiceNumber.trim() || undefined,
        idempotency_key: submissionKey,
        due,
        status,
        tax: taxRate,
        discount,
        line_items: lineItems.map(item => ({
          product_id: item.product_id,
          quantity: item.quantity,
          unit_price: item.unit_price,
          product_name: item.product_name
        }))
      });

      setIsModalOpen(false);
      setInvoiceNumber("");
      setIdempotencyKey("");
      setSuccessMessage(`Invoice ${newInv.invoice_number || newInv.id} created successfully! Inventory stock has been automatically updated.`);
      fetchInvoices();
      fetchDependencies();
      setPreview(newInv);
    } catch (err: any) {
      console.error("Create invoice error:", err);
      setErrorMessage(err.message || "Failed to create invoice. Transaction rolled back.");
    } finally {
      isSubmittingRef.current = false;
      setLoading(false);
    }
  };

  const handleAIGenerate = async () => {
    if (isSubmittingRef.current || loading) return;
    setErrorMessage(null);
    isSubmittingRef.current = true;
    setLoading(true);
    try {
      if (!customersList || customersList.length === 0) {
        setErrorMessage("Cannot AI-generate invoice: Please register at least one customer first.");
        return;
      }
      const firstCustomer = customersList[0]?.company || customersList[0]?.name || "Client Account";
      const availableProd = productsList.find(p => p.stock >= 2) || productsList[0];

      if (!availableProd || availableProd.stock < 1) {
        setErrorMessage("Cannot AI-generate invoice: No in-stock products available in inventory.");
        return;
      }

      const generated = await api.createInvoice({
        client: firstCustomer,
        idempotency_key: newSubmissionKey(),
        due: "Sep 30, 2026",
        status: "Draft",
        tax: 18,
        discount: 5000,
        line_items: [{
          product_id: availableProd.id,
          quantity: 1,
          unit_price: availableProd.price_num || parsePriceNum(availableProd.price),
          product_name: availableProd.name
        }]
      });

      fetchInvoices();
      fetchDependencies();
      setPreview(generated);
      setSuccessMessage(`AI Generated draft invoice ${generated.invoice_number || generated.id} for ${firstCustomer} with 1 unit of ${availableProd.name}! Stock deducted.`);
      setTimeout(() => setSuccessMessage(null), 5000);
    } catch (err: any) {
      console.error("AI Invoice Generation Error:", err);
      setErrorMessage(`AI Invoice Generation failed: ${err.message}`);
    } finally {
      isSubmittingRef.current = false;
      setLoading(false);
    }
  };

  const handleStatusChange = async (id: string, newStatus: string) => {
    try {
      const updated = await api.updateInvoiceStatus(id, newStatus);
      fetchInvoices();
      if (preview?.id === id) setPreview(updated);
    } catch (err) {
      console.error("Update status error:", err);
    }
  };

  const handleDeleteInvoice = async (inv: Invoice, e?: React.MouseEvent) => {
    e?.stopPropagation();
    const displayNum = inv.invoice_number || inv.id;
    if (!window.confirm(`Are you sure you want to delete invoice ${displayNum}?`)) return;
    try {
      await api.deleteInvoice(inv.id);
      fetchInvoices();
      if (preview?.id === inv.id) setPreview(null);
    } catch (err) {
      console.error("Delete invoice error:", err);
    }
  };

  const [currentPage, setCurrentPage] = useState(1);
  const [pageSize, setPageSize] = useState(defaultPageSize);

  useEffect(() => {
    setPageSize(defaultPageSize);
    setCurrentPage(1);
  }, [defaultPageSize]);

  useEffect(() => {
    if (!isFilterOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setIsFilterOpen(false);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [isFilterOpen]);

  const activeFilterCount =
    (appliedFilters.status !== "All" ? 1 : 0) +
    (appliedFilters.minAmount.trim() !== "" ? 1 : 0) +
    (appliedFilters.maxAmount.trim() !== "" ? 1 : 0) +
    (appliedFilters.startDate !== "" || appliedFilters.endDate !== "" ? 1 : 0) +
    (appliedFilters.sortBy !== "default" ? 1 : 0);

  const applyInvoiceFilters = () => {
    setAppliedFilters({
      status: draftStatusFilter,
      minAmount: draftMinAmount,
      maxAmount: draftMaxAmount,
      startDate: draftStartDate,
      endDate: draftEndDate,
      sortBy: draftSortBy,
    });
    setCurrentPage(1);
    setIsFilterOpen(false);
  };

  const resetInvoiceFilters = () => {
    setDraftStatusFilter("All");
    setDraftMinAmount("");
    setDraftMaxAmount("");
    setDraftStartDate("");
    setDraftEndDate("");
    setDraftSortBy("default");
    setAppliedFilters({ status: "All", minAmount: "", maxAmount: "", startDate: "", endDate: "", sortBy: "default" });
    setSearch("");
    setCurrentPage(1);
  };

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    const minAmt = appliedFilters.minAmount.trim() !== "" ? Number(appliedFilters.minAmount) : null;
    const maxAmt = appliedFilters.maxAmount.trim() !== "" ? Number(appliedFilters.maxAmount) : null;
    const startMs = appliedFilters.startDate ? Date.parse(`${appliedFilters.startDate}T00:00:00`) : null;
    const endMs = appliedFilters.endDate ? Date.parse(`${appliedFilters.endDate}T23:59:59`) : null;

    const list = invoicesList.filter(inv => {
      if (q && !(
        inv.client.toLowerCase().includes(q) ||
        inv.id.toLowerCase().includes(q) ||
        (inv.invoice_number || "").toLowerCase().includes(q) ||
        inv.status.toLowerCase().includes(q)
      )) return false;
      if (appliedFilters.status !== "All" && inv.status !== appliedFilters.status) return false;
      const amtNum = inv.amount_num ?? parsePriceNum(inv.amount);
      if (minAmt !== null && !Number.isNaN(minAmt) && amtNum < minAmt) return false;
      if (maxAmt !== null && !Number.isNaN(maxAmt) && amtNum > maxAmt) return false;
      if (startMs !== null || endMs !== null) {
        const issuedMs = parseSortableDateValue(inv.issued) || parseSortableDateValue(inv.created_at);
        if (startMs !== null && (!issuedMs || issuedMs < startMs)) return false;
        if (endMs !== null && (!issuedMs || issuedMs > endMs)) return false;
      }
      return true;
    });

    const sorted = [...list];
    switch (appliedFilters.sortBy) {
      case "amount_desc":
        sorted.sort((a, b) => (b.amount_num ?? parsePriceNum(b.amount)) - (a.amount_num ?? parsePriceNum(a.amount)));
        break;
      case "amount_asc":
        sorted.sort((a, b) => (a.amount_num ?? parsePriceNum(a.amount)) - (b.amount_num ?? parsePriceNum(b.amount)));
        break;
      case "client_asc":
        sorted.sort((a, b) => a.client.localeCompare(b.client));
        break;
      default:
        break;
    }
    return sorted;
  }, [invoicesList, search, appliedFilters]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const paginatedInvoices = filtered.slice((currentPage - 1) * pageSize, currentPage * pageSize);

  const handleExportInvoicesCSV = () => {
    const headers = ["Invoice Number", "Client", "Amount", "Issued Date", "Due Date", "Status", "Items"];
    const rows = filtered.map(i => [i.invoice_number || i.id, i.client, i.amount, i.issued, i.due, i.status, i.items || ""]);
    downloadCSV("invoices_ledger.csv", headers, rows);
  };

  return (
    <div className="space-y-5">
      <ErrorBanner message={errorMessage} onRetry={fetchInvoices} onDismiss={() => setErrorMessage(null)} />
      {/* Global Success Banner */}
      {successMessage && (
        <div role="status" aria-live="polite" className="bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs px-4 py-3 rounded-xl flex items-center justify-between">
          <div className="flex items-center gap-2">
            <CheckCircle size={15} aria-hidden="true" className="text-emerald-600" />
            <span>{successMessage}</span>
          </div>
          <button type="button" aria-label="Dismiss success banner" onClick={() => setSuccessMessage(null)} className="text-emerald-500 hover:text-emerald-700"><X size={14} aria-hidden="true" /></button>
        </div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {(() => {
          const totalInvoiced = invoicesList.reduce((s, i) => s + (i.amount_num || parsePriceNum(i.amount)), 0);
          const totalPaid = invoicesList.filter(i => i.status === "Paid").reduce((s, i) => s + (i.amount_num || parsePriceNum(i.amount)), 0);
          const totalPending = invoicesList.filter(i => i.status === "Pending").reduce((s, i) => s + (i.amount_num || parsePriceNum(i.amount)), 0);
          const totalOverdue = invoicesList.filter(i => i.status === "Overdue").reduce((s, i) => s + (i.amount_num || parsePriceNum(i.amount)), 0);
          return [
            { title: "Total Invoiced", value: `₹${totalInvoiced.toLocaleString("en-IN")}`, change: `${invoicesList.length} total`, icon: FileText, color: "bg-indigo-500" },
            { title: "Paid", value: `₹${totalPaid.toLocaleString("en-IN")}`, change: `${invoicesList.filter(i => i.status === "Paid").length} paid`, icon: CheckCircle, color: "bg-emerald-500" },
            { title: "Pending", value: `₹${totalPending.toLocaleString("en-IN")}`, change: `${invoicesList.filter(i => i.status === "Pending").length} pending`, icon: Clock, color: "bg-amber-500" },
            { title: "Overdue", value: `₹${totalOverdue.toLocaleString("en-IN")}`, change: `${invoicesList.filter(i => i.status === "Overdue").length} overdue`, icon: AlertTriangle, color: "bg-red-500" },
          ];
        })().map(c => <KPICard key={c.title} {...c} />)}
      </div>

      <div className="flex flex-col xl:flex-row gap-5">
        <div className="flex-1 min-w-0 bg-white rounded-2xl border border-slate-100 shadow-sm overflow-hidden">
          <div className="flex flex-wrap items-center gap-3 px-4 sm:px-5 py-4 border-b border-slate-100">
            <h2 className="text-sm font-semibold text-slate-800 flex-1 min-w-[120px]">Invoices ({filtered.length})</h2>
            <SearchBar value={search} onChange={(val) => { setSearch(val); setCurrentPage(1); }} placeholder="Search invoices..." />
            <button type="button" onClick={handleExportInvoicesCSV} className="flex items-center gap-1.5 px-3 py-2 border border-slate-200 rounded-xl text-xs text-slate-600 hover:bg-slate-50"><Download size={13} aria-hidden="true" />Export CSV</button>
            <div className="relative">
              <button
                type="button"
                aria-expanded={isFilterOpen}
                aria-controls="invoices-filter-panel"
                onClick={() => setIsFilterOpen(prev => !prev)}
                className={`flex items-center gap-1.5 px-3 py-2 border rounded-xl text-xs transition-colors cursor-pointer ${activeFilterCount > 0 ? "border-indigo-300 bg-indigo-50 text-indigo-700 font-semibold" : "border-slate-200 text-slate-600 hover:bg-slate-50"}`}
              >
                <Filter size={13} aria-hidden="true" />
                <span>Filter{activeFilterCount > 0 ? ` (${activeFilterCount})` : ""}</span>
              </button>
              {isFilterOpen && (
                <div
                  id="invoices-filter-panel"
                  className="mt-2 p-4 bg-white border border-slate-200 rounded-2xl shadow-xl z-30 w-72 max-w-[calc(100vw-2rem)] sm:absolute sm:right-0 space-y-3 text-xs"
                >
                  <div>
                    <label htmlFor="inv-ledger-status" className="block font-semibold text-slate-700 mb-1">Invoice Status</label>
                    <select
                      id="inv-ledger-status"
                      value={draftStatusFilter}
                      onChange={e => setDraftStatusFilter(e.target.value)}
                      className="w-full border border-slate-200 rounded-xl px-2.5 py-1.5 bg-white text-slate-700"
                    >
                      <option value="All">All Statuses</option>
                      <option value="Paid">Paid</option>
                      <option value="Pending">Pending</option>
                      <option value="Overdue">Overdue</option>
                      <option value="Draft">Draft</option>
                    </select>
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <div>
                      <label htmlFor="inv-filter-minamt" className="block font-semibold text-slate-700 mb-1">Min Amount</label>
                      <input
                        id="inv-filter-minamt"
                        type="number"
                        min={0}
                        placeholder="0"
                        value={draftMinAmount}
                        onChange={e => setDraftMinAmount(e.target.value)}
                        className="w-full border border-slate-200 rounded-xl px-2 py-1.5 text-slate-700"
                      />
                    </div>
                    <div>
                      <label htmlFor="inv-filter-maxamt" className="block font-semibold text-slate-700 mb-1">Max Amount</label>
                      <input
                        id="inv-filter-maxamt"
                        type="number"
                        min={0}
                        placeholder="Max"
                        value={draftMaxAmount}
                        onChange={e => setDraftMaxAmount(e.target.value)}
                        className="w-full border border-slate-200 rounded-xl px-2 py-1.5 text-slate-700"
                      />
                    </div>
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <div>
                      <label htmlFor="inv-filter-start" className="block font-semibold text-slate-700 mb-1">Issued From</label>
                      <input
                        id="inv-filter-start"
                        type="date"
                        value={draftStartDate}
                        onChange={e => setDraftStartDate(e.target.value)}
                        className="w-full border border-slate-200 rounded-xl px-2 py-1 text-slate-700"
                      />
                    </div>
                    <div>
                      <label htmlFor="inv-filter-end" className="block font-semibold text-slate-700 mb-1">Issued To</label>
                      <input
                        id="inv-filter-end"
                        type="date"
                        value={draftEndDate}
                        onChange={e => setDraftEndDate(e.target.value)}
                        className="w-full border border-slate-200 rounded-xl px-2 py-1 text-slate-700"
                      />
                    </div>
                  </div>
                  <div>
                    <label htmlFor="inv-filter-sort" className="block font-semibold text-slate-700 mb-1">Sort By</label>
                    <select
                      id="inv-filter-sort"
                      value={draftSortBy}
                      onChange={e => setDraftSortBy(e.target.value)}
                      className="w-full border border-slate-200 rounded-xl px-2.5 py-1.5 bg-white text-slate-700"
                    >
                      <option value="default">Newest First</option>
                      <option value="amount_desc">Amount (High–Low)</option>
                      <option value="amount_asc">Amount (Low–High)</option>
                      <option value="client_asc">Client (A–Z)</option>
                    </select>
                  </div>
                  <div className="flex items-center justify-between gap-2 pt-2 border-t border-slate-100">
                    <button
                      type="button"
                      onClick={() => { resetInvoiceFilters(); setIsFilterOpen(false); }}
                      className="px-3 py-1.5 rounded-lg text-slate-600 hover:bg-slate-100 font-medium cursor-pointer"
                    >
                      Reset Filters
                    </button>
                    <button
                      type="button"
                      onClick={applyInvoiceFilters}
                      className="px-3 py-1.5 rounded-lg bg-indigo-600 text-white font-semibold hover:bg-indigo-700 cursor-pointer"
                    >
                      Apply Filters
                    </button>
                  </div>
                </div>
              )}
            </div>
            <GradientButton size="sm" onClick={handleAIGenerate} disabled={loading}><Sparkles size={13} aria-hidden="true" />AI Generate</GradientButton>
            <GradientButton size="sm" variant="secondary" onClick={openCreateModal}><Plus size={13} aria-hidden="true" />New Invoice</GradientButton>
          </div>
          {activeFilterCount > 0 && (
            <div className="px-5 py-2 bg-indigo-50/50 border-b border-indigo-100 flex flex-wrap items-center justify-between gap-2 text-xs text-indigo-700">
              <span>
                Filtered view: <strong>{filtered.length}</strong> of {invoicesList.length} invoices
                {appliedFilters.status !== "All" ? ` · Status: ${appliedFilters.status}` : ""}
              </span>
              <button type="button" onClick={resetInvoiceFilters} className="underline font-semibold hover:text-indigo-900 cursor-pointer">
                Clear All
              </button>
            </div>
          )}
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="border-b border-slate-50">
                  {["Invoice", "Client", "Amount", "Issued", "Due Date", "Status", "Actions"].map(h => (
                    <th key={h} className="text-left px-5 py-3 text-xs font-semibold text-slate-400 uppercase tracking-wide">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-50">
                {filtered.length > 0 ? (
                  paginatedInvoices.map(inv => (
                    <tr key={inv.id} className="hover:bg-slate-50 cursor-pointer transition-colors" onClick={() => setPreview(preview?.id === inv.id ? null : inv)}>
                      <td className="px-5 py-3.5 text-sm font-mono font-medium text-indigo-600">{inv.invoice_number || inv.id}</td>
                      <td className="px-5 py-3.5 text-sm text-slate-700">{inv.client}</td>
                      <td className="px-5 py-3.5 text-sm font-bold text-slate-800">{inv.amount}</td>
                      <td className="px-5 py-3.5 text-sm text-slate-500">{inv.issued}</td>
                      <td className="px-5 py-3.5 text-sm text-slate-500">{inv.due}</td>
                      <td className="px-5 py-3.5"><StatusBadge status={inv.status} /></td>
                      <td className="px-5 py-3.5">
                        <div className="flex items-center gap-1">
                          <button type="button" onClick={(e) => { e.stopPropagation(); setPreview(inv); }} className="p-1.5 rounded-lg hover:bg-indigo-50 text-slate-400 hover:text-indigo-600" title="View" aria-label={`View invoice ${inv.invoice_number || inv.id}`}><Eye size={13} aria-hidden="true" /></button>
                          <button type="button" onClick={(e) => { e.stopPropagation(); downloadInvoicePDF(inv); }} className="p-1.5 rounded-lg hover:bg-indigo-50 text-slate-400 hover:text-indigo-600" title="Download PDF" aria-label={`Download PDF for invoice ${inv.invoice_number || inv.id}`}><Download size={13} aria-hidden="true" /></button>
                          <button type="button" onClick={(e) => handleDeleteInvoice(inv, e)} className="p-1.5 rounded-lg hover:bg-red-50 text-slate-400 hover:text-red-500" title="Delete" aria-label={`Delete invoice ${inv.invoice_number || inv.id}`}><Trash2 size={13} aria-hidden="true" /></button>
                        </div>
                      </td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={7} className="px-5 py-12 text-center text-slate-400">
                      <FileText size={32} aria-hidden="true" className="mx-auto mb-2 text-slate-300" />
                      <p className="text-sm font-medium text-slate-600">No invoices found</p>
                      <p className="text-xs text-slate-400 mt-1">
                        {activeFilterCount > 0 || search ? "No invoices match your search or active filters." : "Generate an invoice to bill customers."}
                      </p>
                      {activeFilterCount > 0 || search ? (
                        <button type="button" onClick={resetInvoiceFilters} className="mt-4 inline-flex items-center gap-1.5 px-4 py-2 bg-indigo-50 text-indigo-600 rounded-xl text-xs font-semibold hover:bg-indigo-100 transition-colors shadow-sm cursor-pointer">
                          Reset Filters
                        </button>
                      ) : (
                        <button type="button" onClick={openCreateModal} className="mt-4 inline-flex items-center gap-1.5 px-4 py-2 bg-indigo-600 text-white rounded-xl text-xs font-semibold hover:bg-indigo-700 transition-colors shadow-sm cursor-pointer">
                          <Plus size={14} aria-hidden="true" /> New Invoice
                        </button>
                      )}
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>

          {filtered.length > 0 && (
            <div className="flex flex-col sm:flex-row items-center justify-between gap-3 px-5 py-3.5 border-t border-slate-100 bg-slate-50/50 text-xs text-slate-600">
              <div className="flex items-center gap-2">
                <label htmlFor="invoices-page-size">Rows per page:</label>
                <select
                  id="invoices-page-size"
                  aria-label="Invoice rows per page"
                  value={pageSize}
                  onChange={(e) => { setPageSize(Number(e.target.value)); setCurrentPage(1); }}
                  className="border border-slate-200 rounded-lg px-2 py-1 bg-white text-xs outline-none focus:ring-1 focus:ring-indigo-500 cursor-pointer"
                >
                  <option value={5}>5</option>
                  <option value={10}>10</option>
                  <option value={25}>25</option>
                  <option value={50}>50</option>
                  <option value={100}>100</option>
                </select>
                <span className="text-slate-400 ml-2">
                  Showing {filtered.length === 0 ? 0 : (currentPage - 1) * pageSize + 1} to {Math.min(currentPage * pageSize, filtered.length)} of {filtered.length}
                </span>
              </div>
              <div className="flex items-center gap-2">
                <button
                  onClick={() => setCurrentPage(p => Math.max(1, p - 1))}
                  disabled={currentPage <= 1}
                  className="px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 disabled:opacity-40 disabled:cursor-not-allowed font-medium transition-colors"
                >
                  Previous
                </button>
                <span className="px-2 font-medium text-slate-700">
                  Page {currentPage} of {totalPages}
                </span>
                <button
                  onClick={() => setCurrentPage(p => Math.min(totalPages, p + 1))}
                  disabled={currentPage >= totalPages}
                  className="px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 disabled:opacity-40 disabled:cursor-not-allowed font-medium transition-colors"
                >
                  Next
                </button>
              </div>
            </div>
          )}
        </div>

        {/* Invoice Preview Panel */}
        {preview && (
          <div className="w-full xl:w-84 shrink-0 bg-white rounded-2xl border border-slate-100 shadow-sm overflow-hidden">
            <div className="flex items-center justify-between px-5 py-4 border-b border-slate-100">
              <h3 className="text-sm font-semibold text-slate-800">Invoice Details</h3>
              <button type="button" aria-label="Close invoice details" onClick={() => setPreview(null)} className="text-slate-400 hover:text-slate-600 p-1 rounded-lg"><X size={14} aria-hidden="true" /></button>
            </div>
            <div className="p-5 space-y-4">
              <div className="bg-gradient-to-r from-indigo-500 to-violet-600 rounded-xl p-4 text-white">
                <div className="flex items-center justify-between mb-3">
                  <div className="flex items-center gap-2">
                    <Cpu size={16} />
                    <span className="font-bold text-sm">AI BizOps Billing</span>
                  </div>
                  <StatusBadge status={preview.status} />
                </div>
                <p className="font-mono text-xs opacity-80">{preview.invoice_number || preview.id}</p>
                <p className="text-2xl font-extrabold mt-1">{preview.amount}</p>
              </div>

              <div className="space-y-2 text-xs">
                <div className="flex justify-between">
                  <span className="text-slate-400">Customer</span>
                  <span className="font-medium text-slate-700 text-right">{preview.client}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Issue Date</span>
                  <span className="font-medium text-slate-700">{preview.issued}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Due Date</span>
                  <span className="font-medium text-slate-700">{preview.due}</span>
                </div>
              </div>

              {/* Line Items List */}
              <div className="border-t border-slate-100 pt-3">
                <h4 className="text-xs font-semibold text-slate-700 mb-2">Line Items</h4>
                {preview.line_items && preview.line_items.length > 0 ? (
                  <div className="space-y-1.5">
                    {preview.line_items.map((item, i) => (
                      <div key={i} className="flex justify-between text-xs p-2 rounded-lg bg-slate-50">
                        <div>
                          <p className="font-medium text-slate-800">{item.product_name}</p>
                          <p className="text-slate-400 text-[10px]">{item.quantity} × ₹{item.unit_price.toLocaleString()}</p>
                        </div>
                        <span className="font-semibold text-slate-800">₹{item.line_total.toLocaleString()}</span>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="p-2 rounded-lg bg-slate-50 text-xs text-slate-600">
                    {preview.items || "Professional Services & Software License"}
                  </div>
                )}
              </div>

              {/* Totals Breakdown */}
              {(preview.subtotal !== undefined && preview.subtotal > 0) && (
                <div className="border-t border-slate-100 pt-3 space-y-1 text-xs">
                  <div className="flex justify-between text-slate-500">
                    <span>Subtotal</span>
                    <span>₹{preview.subtotal.toLocaleString()}</span>
                  </div>
                  {(preview.tax !== undefined && preview.tax !== null) ? (
                    <div className="flex justify-between text-slate-500">
                      <span>Tax ({preview.tax}%)</span>
                      <span>+₹{((preview.subtotal * preview.tax) / 100).toLocaleString()}</span>
                    </div>
                  ) : null}
                  {preview.discount ? (
                    <div className="flex justify-between text-emerald-600">
                      <span>Discount</span>
                      <span>-₹{preview.discount.toLocaleString()}</span>
                    </div>
                  ) : null}
                  <div className="flex justify-between font-bold text-slate-800 pt-1 border-t border-slate-100">
                    <span>Grand Total</span>
                    <span>{preview.amount}</span>
                  </div>
                </div>
              )}

              <div className="flex items-center gap-2 pt-2">
                {preview.status !== "Paid" && (
                  <button onClick={() => handleStatusChange(preview.id, "Paid")} className="w-full text-xs py-2 bg-emerald-50 text-emerald-700 rounded-xl font-medium hover:bg-emerald-100 transition-colors">
                    Mark as Paid
                  </button>
                )}
              </div>
              <div className="grid grid-cols-2 gap-2">
                <button onClick={() => downloadInvoicePDF(preview)} className="flex items-center justify-center gap-1.5 text-xs py-2.5 bg-indigo-50 text-indigo-700 rounded-xl font-medium hover:bg-indigo-100"><Download size={12} />Download PDF</button>
                <button onClick={() => { const dispNum = preview.invoice_number || preview.id; window.location.href = `mailto:?subject=Invoice ${dispNum}&body=Dear ${preview.client},%0D%0A%0D%0APlease find details for invoice ${dispNum} in amount of ${preview.amount}. Due: ${preview.due}`; }} className="flex items-center justify-center gap-1.5 text-xs py-2.5 bg-violet-50 text-violet-700 rounded-xl font-medium hover:bg-violet-100"><Mail size={12} />Send Email</button>
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Real Billing New Invoice Modal */}
      <AccessibleModal
        isOpen={isModalOpen}
        onClose={() => setIsModalOpen(false)}
        labelledBy="invoice-modal-title"
        maxWidthClass="max-w-xl"
      >
        <div className="flex items-center justify-between border-b border-slate-100 pb-3">
          <div>
            <h3 id="invoice-modal-title" className="text-sm font-bold text-slate-800">Create New Invoice</h3>
            <p className="text-xs text-slate-400 mt-0.5">Real Billing &amp; Inventory Stock Deduction</p>
          </div>
          <button type="button" aria-label="Close create invoice dialog" onClick={() => setIsModalOpen(false)} className="text-slate-400 hover:text-slate-600 p-1 rounded-lg"><X size={16} aria-hidden="true" /></button>
        </div>

        {errorMessage && (
          <div role="alert" className="bg-red-50 border border-red-200 text-red-700 text-xs px-4 py-3 rounded-xl flex items-start gap-2">
            <AlertTriangle size={15} aria-hidden="true" className="shrink-0 mt-0.5 text-red-500" />
            <span>{errorMessage}</span>
          </div>
        )}

        <form onSubmit={handleCreateInvoice} className="space-y-4 text-xs">
          {/* Customer & Dates */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label htmlFor="inv-form-client" className="block font-medium text-slate-700 mb-1">Select Customer *</label>
              <select
                id="inv-form-client"
                required
                value={client}
                onChange={e => setClient(e.target.value)}
                className="w-full border border-slate-200 rounded-xl px-3 py-2 text-slate-800 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 bg-white"
              >
                {customersList.map(c => (
                  <option key={c.id} value={c.company || c.name}>
                    {c.company || c.name} ({c.name})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="inv-form-status" className="block font-medium text-slate-700 mb-1">Status</label>
              <select
                id="inv-form-status"
                value={status}
                onChange={e => setStatus(e.target.value as any)}
                className="w-full border border-slate-200 rounded-xl px-3 py-2 text-slate-800 focus:outline-none bg-white"
              >
                <option value="Pending">Pending</option>
                <option value="Paid">Paid</option>
                <option value="Draft">Draft</option>
                <option value="Overdue">Overdue</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label htmlFor="inv-form-number" className="block font-medium text-slate-700 mb-1">Invoice # (Optional)</label>
              <input
                id="inv-form-number"
                value={invoiceNumber}
                onChange={e => {
                  setInvoiceNumber(e.target.value);
                  setIdempotencyKey(newSubmissionKey());
                }}
                placeholder="Auto-generated if blank"
                className="w-full border border-slate-200 rounded-xl px-3 py-2 text-slate-800 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
              />
            </div>
            <div>
              <label htmlFor="inv-form-due" className="block font-medium text-slate-700 mb-1">Due Date</label>
              <input
                id="inv-form-due"
                value={due}
                onChange={e => setDue(e.target.value)}
                placeholder="e.g. Sep 30, 2026"
                className="w-full border border-slate-200 rounded-xl px-3 py-2 text-slate-800 focus:outline-none"
              />
            </div>
          </div>

              {/* Line Items Section */}
              <div className="border border-slate-100 rounded-xl p-3 bg-slate-50/50 space-y-3">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-slate-800">Invoice Items</span>
                  <button
                    type="button"
                    onClick={addItemRow}
                    className="flex items-center gap-1 text-xs text-indigo-600 hover:text-indigo-700 font-medium"
                  >
                    <Plus size={13} /> Add Product
                  </button>
                </div>

                <div className="space-y-2.5">
                  {lineItems.map((item, idx) => {
                    const prod = productsList.find(p => p.id === item.product_id);
                    const stock = prod?.stock ?? 0;
                    const isExceeded = item.quantity > stock;

                    return (
                      <div key={idx} className="p-3 bg-white border border-slate-200 rounded-xl space-y-2">
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-[11px] font-semibold text-slate-500">Item #{idx + 1}</span>
                          {lineItems.length > 1 && (
                            <button
                              type="button"
                              onClick={() => removeItemRow(idx)}
                              className="text-red-400 hover:text-red-600 p-1"
                              title="Remove line item"
                            >
                              <Trash2 size={13} />
                            </button>
                          )}
                        </div>

                        <div className="grid grid-cols-2 sm:grid-cols-12 gap-2 items-end">
                          <div className="col-span-2 sm:col-span-6">
                            <label htmlFor={`inv-item-prod-${idx}`} className="block text-[11px] font-medium text-slate-600 mb-1">Product</label>
                            <select
                              id={`inv-item-prod-${idx}`}
                              value={item.product_id}
                              onChange={e => handleProductChange(idx, Number(e.target.value))}
                              className="w-full border border-slate-200 rounded-lg px-2.5 py-1.5 text-xs text-slate-800 focus:outline-none bg-white"
                            >
                              {productsList.map(p => (
                                <option key={p.id} value={p.id}>
                                  {p.name} (Stock: {p.stock})
                                </option>
                              ))}
                            </select>
                          </div>

                          <div className="col-span-1 sm:col-span-2">
                            <span className="block text-[11px] font-medium text-slate-600 mb-1">Stock</span>
                            <span className={`inline-block px-2 py-1.5 rounded-lg text-xs font-semibold w-full text-center ${stock === 0 ? "bg-red-50 text-red-600" : stock < 10 ? "bg-amber-50 text-amber-600" : "bg-emerald-50 text-emerald-600"
                              }`}>
                              {stock} left
                            </span>
                          </div>

                          <div className="col-span-1 sm:col-span-2">
                            <label htmlFor={`inv-item-qty-${idx}`} className="block text-[11px] font-medium text-slate-600 mb-1">Qty *</label>
                            <input
                              id={`inv-item-qty-${idx}`}
                              type="number"
                              min={1}
                              max={stock}
                              value={item.quantity}
                              onChange={e => handleQuantityChange(idx, parseInt(e.target.value) || 1)}
                              className={`w-full border rounded-lg px-2.5 py-1.5 text-xs text-slate-800 focus:outline-none ${isExceeded ? "border-red-500 bg-red-50/50" : "border-slate-200"
                                }`}
                            />
                          </div>

                          <div className="col-span-2 sm:col-span-2 text-right">
                            <span className="block text-[11px] font-medium text-slate-600 mb-1">Line Total</span>
                            <p className="text-xs font-bold text-slate-800 py-1.5">
                              ₹{(item.unit_price * item.quantity).toLocaleString()}
                            </p>
                          </div>
                        </div>

                        {isExceeded && (
                          <p className="text-[11px] text-red-500 font-medium">
                            Quantity exceeds available stock ({stock} available).
                          </p>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* Tax & Discount */}
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block font-medium text-slate-700 mb-1">Tax Rate (%)</label>
                  <input
                    type="number"
                    min={0}
                    max={100}
                    value={taxRate}
                    onChange={e => setTaxRate(Number(e.target.value))}
                    className="w-full border border-slate-200 rounded-xl px-3 py-2 text-slate-800 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block font-medium text-slate-700 mb-1">Discount (₹)</label>
                  <input
                    type="number"
                    min={0}
                    value={discount}
                    onChange={e => setDiscount(Number(e.target.value))}
                    className="w-full border border-slate-200 rounded-xl px-3 py-2 text-slate-800 focus:outline-none"
                  />
                </div>
              </div>

              {/* Summary Breakdown Box */}
              <div className="bg-indigo-50/60 border border-indigo-100 rounded-xl p-3 space-y-1.5">
                <div className="flex justify-between text-slate-600">
                  <span>Subtotal ({lineItems.reduce((acc, i) => acc + i.quantity, 0)} items)</span>
                  <span className="font-semibold text-slate-800">₹{subtotal.toLocaleString()}</span>
                </div>
                {taxRate > 0 && (
                  <div className="flex justify-between text-slate-600">
                    <span>Tax ({taxRate}%)</span>
                    <span className="font-semibold text-slate-800">+₹{taxAmount.toLocaleString()}</span>
                  </div>
                )}
                {discount > 0 && (
                  <div className="flex justify-between text-emerald-700">
                    <span>Discount</span>
                    <span className="font-semibold">-₹{discount.toLocaleString()}</span>
                  </div>
                )}
                <div className="flex justify-between text-sm font-bold text-slate-900 pt-1.5 border-t border-indigo-100">
                  <span>Grand Total</span>
                  <span className="text-indigo-600">₹{grandTotal.toLocaleString()}</span>
                </div>
              </div>

              <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
                <button
                  type="button"
                  disabled={loading}
                  onClick={() => setIsModalOpen(false)}
                  className="px-4 py-2 rounded-xl text-slate-600 bg-slate-100 hover:bg-slate-200 font-medium disabled:opacity-50"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={loading || lineItems.some(i => i.quantity > (productsList.find(p => p.id === i.product_id)?.stock ?? 0))}
                  className="px-4 py-2 bg-gradient-to-r from-indigo-500 to-violet-600 text-white font-semibold rounded-xl hover:from-indigo-600 hover:to-violet-700 transition-all shadow-sm shadow-indigo-200 disabled:opacity-50 disabled:cursor-not-allowed flex items-center gap-1.5"
                >
                  {loading ? <Loader2 size={13} aria-hidden="true" className="animate-spin" /> : <CheckCircle size={13} aria-hidden="true" />}
                  <span>Save Invoice &amp; Deduct Stock</span>
                </button>
              </div>
            </form>
      </AccessibleModal>
    </div>
  );
}

// ─── Employee Management ──────────────────────────────────────────────────────

function EmployeesPage({ defaultPageSize = 10 }: { defaultPageSize?: number }) {
  const [employeesList, setEmployeesList] = useState<Employee[]>([]);
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<Employee | null>(null);
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [editingEmp, setEditingEmp] = useState<Employee | null>(null);

  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  // Filter & sort state
  const [isFilterOpen, setIsFilterOpen] = useState(false);
  const [draftDeptFilter, setDraftDeptFilter] = useState("All");
  const [draftStatusFilter, setDraftStatusFilter] = useState("All");
  const [draftMinPerf, setDraftMinPerf] = useState("");
  const [draftSortBy, setDraftSortBy] = useState("default");
  const [appliedFilters, setAppliedFilters] = useState({
    dept: "All",
    status: "All",
    minPerformance: "",
    sortBy: "default",
  });

  // Form State
  const [name, setName] = useState("");
  const [role, setRole] = useState("");
  const [dept, setDept] = useState("Engineering");
  const [salary, setSalary] = useState("₹85,000/mo");
  const [attendance, setAttendance] = useState(96);
  const [performance, setPerformance] = useState(92);
  const [status, setStatus] = useState<"Active" | "On Leave" | "Inactive">("Active");

  const [currentPage, setCurrentPage] = useState(1);
  const [pageSize, setPageSize] = useState(defaultPageSize);

  useEffect(() => {
    setPageSize(defaultPageSize);
    setCurrentPage(1);
  }, [defaultPageSize]);

  const fetchEmployees = () => {
    setLoading(true);
    setPageError(null);
    api.getEmployees()
      .then(data => setEmployeesList(data || []))
      .catch(err => {
        console.error("Error fetching employees:", err);
        setPageError(err?.message || "Failed to load employees from backend.");
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    fetchEmployees();
  }, []);

  const openAddModal = () => {
    setEditingEmp(null);
    setName("");
    setRole("Senior Developer");
    setDept("Engineering");
    setSalary("₹90,000/mo");
    setAttendance(95);
    setPerformance(90);
    setStatus("Active");
    setFormError(null);
    setIsModalOpen(true);
  };

  const openEditModal = (emp: Employee, e?: React.MouseEvent) => {
    e?.stopPropagation();
    setEditingEmp(emp);
    setName(emp.name);
    setRole(emp.role);
    setDept(emp.dept);
    setSalary(emp.salary);
    setAttendance(emp.attendance);
    setPerformance(emp.performance);
    setStatus(emp.status);
    setFormError(null);
    setIsModalOpen(true);
  };

  const handleDeleteEmployee = async (id: number, e?: React.MouseEvent) => {
    e?.stopPropagation();
    if (!window.confirm("Are you sure you want to delete this employee record?")) return;
    try {
      setPageError(null);
      await api.deleteEmployee(id);
      fetchEmployees();
      if (selected?.id === id) setSelected(null);
    } catch (err: any) {
      console.error("Delete employee error:", err);
      setPageError(err?.message || "Failed to delete employee record.");
    }
  };

  const handleSaveEmployee = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !role.trim() || !dept.trim()) {
      setFormError("Please fill in all required fields (Name, Role, and Department).");
      return;
    }
    setFormError(null);
    setIsSaving(true);
    try {
      if (editingEmp) {
        await api.updateEmployee(editingEmp.id, { name, role, dept, salary, attendance, performance, status });
      } else {
        await api.createEmployee({ name, role, dept, salary, attendance, performance, status });
      }
      setIsModalOpen(false);
      fetchEmployees();
    } catch (err: any) {
      setFormError(err?.message || "Failed to save employee record.");
    } finally {
      setIsSaving(false);
    }
  };

  const availableDepts = useMemo(() => {
    const base = new Set(["Engineering", "Sales", "Product", "Support", "Analytics"]);
    employeesList.forEach(e => {
      if (e.dept) base.add(e.dept);
    });
    return Array.from(base).sort();
  }, [employeesList]);

  const activeFilterCount =
    (appliedFilters.dept !== "All" ? 1 : 0) +
    (appliedFilters.status !== "All" ? 1 : 0) +
    (appliedFilters.minPerformance.trim() !== "" ? 1 : 0) +
    (appliedFilters.sortBy !== "default" ? 1 : 0);

  const applyEmpFilters = () => {
    setAppliedFilters({
      dept: draftDeptFilter,
      status: draftStatusFilter,
      minPerformance: draftMinPerf,
      sortBy: draftSortBy,
    });
    setCurrentPage(1);
    setIsFilterOpen(false);
  };

  const resetEmpFilters = () => {
    setDraftDeptFilter("All");
    setDraftStatusFilter("All");
    setDraftMinPerf("");
    setDraftSortBy("default");
    setAppliedFilters({ dept: "All", status: "All", minPerformance: "", sortBy: "default" });
    setSearch("");
    setCurrentPage(1);
  };

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    const minPerf = appliedFilters.minPerformance.trim() !== "" ? Number(appliedFilters.minPerformance) : null;

    const list = employeesList.filter(e => {
      if (q && !(
        e.name.toLowerCase().includes(q) ||
        e.role.toLowerCase().includes(q) ||
        e.dept.toLowerCase().includes(q)
      )) return false;
      if (appliedFilters.dept !== "All" && e.dept !== appliedFilters.dept) return false;
      if (appliedFilters.status !== "All" && e.status !== appliedFilters.status) return false;
      if (minPerf !== null && !Number.isNaN(minPerf) && e.performance < minPerf) return false;
      return true;
    });

    const sorted = [...list];
    switch (appliedFilters.sortBy) {
      case "name_asc":
        sorted.sort((a, b) => a.name.localeCompare(b.name));
        break;
      case "perf_desc":
        sorted.sort((a, b) => (b.performance || 0) - (a.performance || 0));
        break;
      case "att_desc":
        sorted.sort((a, b) => (b.attendance || 0) - (a.attendance || 0));
        break;
      default:
        break;
    }
    return sorted;
  }, [employeesList, search, appliedFilters]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const paginated = filtered.slice((currentPage - 1) * pageSize, currentPage * pageSize);

  return (
    <div className="space-y-5">
      <ErrorBanner message={pageError} onRetry={fetchEmployees} onDismiss={() => setPageError(null)} />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {[
          { title: "Total Employees", value: `${employeesList.length}`, change: employeesList.length > 0 ? "Live roster" : "No staff", icon: Users, color: "bg-indigo-500" },
          { title: "Active Today", value: `${employeesList.filter(e => e.status === "Active").length}`, change: employeesList.length > 0 ? `${Math.round((employeesList.filter(e => e.status === "Active").length / employeesList.length) * 100)}% active` : "0%", icon: CheckCircle, color: "bg-emerald-500" },
          { title: "On Leave", value: `${employeesList.filter(e => e.status === "On Leave").length}`, change: employeesList.filter(e => e.status === "On Leave").length > 0 ? "Leave active" : "None", icon: Calendar, color: "bg-amber-500" },
          { title: "Avg Performance", value: `${employeesList.length > 0 ? Math.round(employeesList.reduce((s, e) => s + e.performance, 0) / employeesList.length) : 0}%`, change: employeesList.length > 0 ? "Reviewed" : "No data", icon: Award, color: "bg-violet-500" },
        ].map(c => <KPICard key={c.title} {...c} />)}
      </div>
      <div className="bg-white rounded-2xl border border-slate-100 shadow-sm">
        <div className="flex flex-wrap items-center gap-3 px-4 sm:px-5 py-4 border-b border-slate-100">
          <h2 className="text-sm font-semibold text-slate-800 flex-1 min-w-[140px]">All Employees ({filtered.length})</h2>
          <SearchBar value={search} onChange={(val) => { setSearch(val); setCurrentPage(1); }} placeholder="Search employees..." />
          <div className="relative">
            <button
              type="button"
              aria-expanded={isFilterOpen}
              aria-controls="employees-filter-panel"
              onClick={() => setIsFilterOpen(prev => !prev)}
              className={`flex items-center gap-1.5 px-3 py-2 border rounded-xl text-xs transition-colors cursor-pointer ${activeFilterCount > 0 ? "border-indigo-300 bg-indigo-50 text-indigo-700 font-semibold" : "border-slate-200 text-slate-600 hover:bg-slate-50"}`}
            >
              <Filter size={13} aria-hidden="true" />
              <span>Filter{activeFilterCount > 0 ? ` (${activeFilterCount})` : ""}</span>
            </button>
            {isFilterOpen && (
              <div
                id="employees-filter-panel"
                className="mt-2 p-4 bg-white border border-slate-200 rounded-2xl shadow-xl z-30 w-72 max-w-[calc(100vw-2rem)] sm:absolute sm:right-0 space-y-3 text-xs"
              >
                <div>
                  <label htmlFor="emp-filter-dept" className="block font-semibold text-slate-700 mb-1">Department</label>
                  <select
                    id="emp-filter-dept"
                    value={draftDeptFilter}
                    onChange={e => setDraftDeptFilter(e.target.value)}
                    className="w-full border border-slate-200 rounded-xl px-2.5 py-1.5 bg-white text-slate-700"
                  >
                    <option value="All">All Departments</option>
                    {availableDepts.map(d => (
                      <option key={d} value={d}>{d}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label htmlFor="emp-filter-status" className="block font-semibold text-slate-700 mb-1">Status</label>
                  <select
                    id="emp-filter-status"
                    value={draftStatusFilter}
                    onChange={e => setDraftStatusFilter(e.target.value)}
                    className="w-full border border-slate-200 rounded-xl px-2.5 py-1.5 bg-white text-slate-700"
                  >
                    <option value="All">All Statuses</option>
                    <option value="Active">Active</option>
                    <option value="On Leave">On Leave</option>
                    <option value="Inactive">Inactive</option>
                  </select>
                </div>
                <div>
                  <label htmlFor="emp-filter-minperf" className="block font-semibold text-slate-700 mb-1">Min Performance %</label>
                  <input
                    id="emp-filter-minperf"
                    type="number"
                    min={0}
                    max={100}
                    placeholder="0"
                    value={draftMinPerf}
                    onChange={e => setDraftMinPerf(e.target.value)}
                    className="w-full border border-slate-200 rounded-xl px-2.5 py-1.5 text-slate-700"
                  />
                </div>
                <div>
                  <label htmlFor="emp-filter-sort" className="block font-semibold text-slate-700 mb-1">Sort By</label>
                  <select
                    id="emp-filter-sort"
                    value={draftSortBy}
                    onChange={e => setDraftSortBy(e.target.value)}
                    className="w-full border border-slate-200 rounded-xl px-2.5 py-1.5 bg-white text-slate-700"
                  >
                    <option value="default">Default Order</option>
                    <option value="name_asc">Name (A–Z)</option>
                    <option value="perf_desc">Performance (High–Low)</option>
                    <option value="att_desc">Attendance (High–Low)</option>
                  </select>
                </div>
                <div className="flex items-center justify-between gap-2 pt-2 border-t border-slate-100">
                  <button
                    type="button"
                    onClick={() => { resetEmpFilters(); setIsFilterOpen(false); }}
                    className="px-3 py-1.5 rounded-lg text-slate-600 hover:bg-slate-100 font-medium cursor-pointer"
                  >
                    Reset Filters
                  </button>
                  <button
                    type="button"
                    onClick={applyEmpFilters}
                    className="px-3 py-1.5 rounded-lg bg-indigo-600 text-white font-semibold hover:bg-indigo-700 cursor-pointer"
                  >
                    Apply Filters
                  </button>
                </div>
              </div>
            )}
          </div>
          <GradientButton size="sm" onClick={openAddModal}><Plus size={13} aria-hidden="true" />Add Employee</GradientButton>
        </div>
        {activeFilterCount > 0 && (
          <div className="px-5 py-2 bg-indigo-50/50 border-b border-indigo-100 flex flex-wrap items-center justify-between gap-2 text-xs text-indigo-700">
            <span>
              Filtered view: <strong>{filtered.length}</strong> of {employeesList.length} employees
              {appliedFilters.dept !== "All" ? ` · Dept: ${appliedFilters.dept}` : ""}
              {appliedFilters.status !== "All" ? ` · Status: ${appliedFilters.status}` : ""}
            </span>
            <button type="button" onClick={resetEmpFilters} className="underline font-semibold hover:text-indigo-900 cursor-pointer">
              Clear All
            </button>
          </div>
        )}
        {loading ? (
          <div className="p-4">
            <SkeletonTable rows={5} />
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
            <thead>
              <tr className="border-b border-slate-50">
                {["Employee", "Role", "Department", "Salary", "Attendance", "Performance", "Status", "Actions"].map(h => (
                  <th key={h} className="text-left px-5 py-3 text-xs font-semibold text-slate-400 uppercase tracking-wide">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-50">
              {filtered.length > 0 ? (
                paginated.map(e => (
                  <tr key={e.id} onClick={() => setSelected(selected?.id === e.id ? null : e)} className={`hover:bg-slate-50 transition-colors cursor-pointer ${selected?.id === e.id ? "bg-indigo-50/50" : ""}`}>
                  <td className="px-5 py-3.5">
                    <div className="flex items-center gap-3">
                      <div className="w-8 h-8 rounded-full bg-gradient-to-br from-indigo-300 to-violet-400 flex items-center justify-center text-white text-xs font-bold shrink-0">
                        {e.name.split(" ").map(n => n[0]).join("")}
                      </div>
                      <div>
                        <p className="text-sm font-medium text-slate-800">{e.name}</p>
                        <p className="text-xs text-slate-400">Since {e.joined}</p>
                      </div>
                    </div>
                  </td>
                  <td className="px-5 py-3.5 text-sm text-slate-600">{e.role}</td>
                  <td className="px-5 py-3.5"><Badge label={e.dept} variant="info" /></td>
                  <td className="px-5 py-3.5 text-sm font-semibold text-slate-800">{e.salary}</td>
                  <td className="px-5 py-3.5">
                    <div className="flex items-center gap-2">
                      <div className="w-16 h-1.5 bg-slate-100 rounded-full overflow-hidden">
                        <div className="h-full bg-indigo-500 rounded-full" style={{ width: `${e.attendance}%` }} />
                      </div>
                      <span className="text-xs font-medium text-slate-600">{e.attendance}%</span>
                    </div>
                  </td>
                  <td className="px-5 py-3.5">
                    <div className="flex items-center gap-2">
                      <div className="w-16 h-1.5 bg-slate-100 rounded-full overflow-hidden">
                        <div className="h-full bg-violet-500 rounded-full" style={{ width: `${e.performance}%` }} />
                      </div>
                      <span className="text-xs font-medium text-slate-600">{e.performance}%</span>
                    </div>
                  </td>
                  <td className="px-5 py-3.5"><StatusBadge status={e.status} /></td>
                  <td className="px-5 py-3.5">
                    <div className="flex items-center gap-1">
                      <button type="button" aria-label={`View ${e.name}`} onClick={(e_evt) => { e_evt.stopPropagation(); setSelected(e); }} className="p-1.5 rounded-lg hover:bg-indigo-50 text-slate-400 hover:text-indigo-600" title="View"><Eye size={13} aria-hidden="true" /></button>
                      <button type="button" aria-label={`Edit ${e.name}`} onClick={(e_evt) => openEditModal(e, e_evt)} className="p-1.5 rounded-lg hover:bg-indigo-50 text-slate-400 hover:text-indigo-600" title="Edit"><Edit2 size={13} aria-hidden="true" /></button>
                      <button type="button" aria-label={`Delete ${e.name}`} onClick={(e_evt) => handleDeleteEmployee(e.id, e_evt)} className="p-1.5 rounded-lg hover:bg-red-50 text-slate-400 hover:text-red-500" title="Delete"><Trash2 size={13} aria-hidden="true" /></button>
                    </div>
                  </td>
                </tr>
              ))
            ) : employeesList.length > 0 ? (
              <tr>
                <td colSpan={8} className="px-5 py-12 text-center text-slate-400">
                  <Filter size={28} className="mx-auto mb-2 text-slate-300" aria-hidden="true" />
                  <p className="text-sm font-medium text-slate-600">No employees match your filters</p>
                  <p className="text-xs text-slate-400 mt-1">Adjust search terms or filter criteria to inspect other team members.</p>
                  <button type="button" onClick={resetEmpFilters} className="mt-4 inline-flex items-center gap-1.5 px-4 py-2 border border-slate-200 rounded-xl text-xs font-semibold text-slate-700 hover:bg-slate-50 cursor-pointer">
                    Clear Filters
                  </button>
                </td>
              </tr>
            ) : (
              <tr>
                <td colSpan={8} className="px-5 py-12 text-center text-slate-400">
                  <UserCheck size={32} className="mx-auto mb-2 text-slate-300" aria-hidden="true" />
                  <p className="text-sm font-medium text-slate-600">No employees listed</p>
                  <p className="text-xs text-slate-400 mt-1">Onboard employees to track attendance and team performance.</p>
                  <button type="button" onClick={openAddModal} className="mt-4 inline-flex items-center gap-1.5 px-4 py-2 bg-indigo-600 text-white rounded-xl text-xs font-semibold hover:bg-indigo-700 transition-colors shadow-sm">
                    <Plus size={14} aria-hidden="true" /> Add Employee
                  </button>
                </td>
              </tr>
            )}
            </tbody>
          </table>
        </div>
      )}

      {filtered.length > 0 && (
        <div className="flex flex-col sm:flex-row items-center justify-between gap-3 px-5 py-3.5 border-t border-slate-100 bg-slate-50/50 rounded-b-2xl text-xs text-slate-600">
          <div className="flex items-center gap-2">
            <label htmlFor="emp-page-size">Rows per page:</label>
            <select
              id="emp-page-size"
              aria-label="Rows per page"
              value={pageSize}
              onChange={(e) => { setPageSize(Number(e.target.value)); setCurrentPage(1); }}
              className="border border-slate-200 rounded-lg px-2 py-1 bg-white text-xs outline-none focus:ring-1 focus:ring-indigo-500 cursor-pointer"
            >
              <option value={5}>5</option>
              <option value={10}>10</option>
              <option value={25}>25</option>
              <option value={50}>50</option>
              <option value={100}>100</option>
            </select>
            <span className="text-slate-400 ml-2">
              Showing {filtered.length === 0 ? 0 : (currentPage - 1) * pageSize + 1} to {Math.min(currentPage * pageSize, filtered.length)} of {filtered.length}
            </span>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setCurrentPage(p => Math.max(1, p - 1))}
              disabled={currentPage <= 1}
              className="px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 disabled:opacity-40 disabled:cursor-not-allowed font-medium transition-colors"
            >
              Previous
            </button>
            <span className="px-2 font-medium text-slate-700">
              Page {currentPage} of {totalPages}
            </span>
            <button
              type="button"
              onClick={() => setCurrentPage(p => Math.min(totalPages, p + 1))}
              disabled={currentPage >= totalPages}
              className="px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 disabled:opacity-40 disabled:cursor-not-allowed font-medium transition-colors"
            >
              Next
            </button>
          </div>
        </div>
      )}
    </div>

      {/* Payroll summary & Dynamic AI HR Insights */}
      {(() => {
        const currentMonthName = new Date().toLocaleString("en-US", { month: "long", year: "numeric" });
        const totalBaseSalary = employeesList.reduce((sum, e) => {
          const num = parseInt(e.salary ? e.salary.replace(/[^0-9]/g, "") : "0") || 0;
          return sum + num;
        }, 0);
        const estimatedBonus = totalBaseSalary > 0 ? Math.round(totalBaseSalary * 0.05) : 0;
        const estimatedBenefits = totalBaseSalary > 0 ? Math.round(totalBaseSalary * 0.08) : 0;
        const taxWithheld = totalBaseSalary > 0 ? Math.round(totalBaseSalary * 0.10) : 0;
        const netPayout = Math.max(0, totalBaseSalary + estimatedBonus - taxWithheld);

        const payrollItems = [
          { label: "Base Salaries", value: `₹${totalBaseSalary.toLocaleString("en-IN")}` },
          { label: "Bonuses", value: `₹${estimatedBonus.toLocaleString("en-IN")}` },
          { label: "Benefits", value: `₹${estimatedBenefits.toLocaleString("en-IN")}` },
          { label: "Tax Withheld (TDS)", value: `₹${taxWithheld.toLocaleString("en-IN")}` },
          { label: "Net Payout", value: `₹${netPayout.toLocaleString("en-IN")}` },
        ];

        const dynamicHRInsights: Array<{ text: string; type: "positive" | "warning" | "info" }> = [];
        if (employeesList.length > 0) {
          const topPerformer = [...employeesList].sort((a, b) => ((b.performance || 0) + (b.attendance || 0)) - ((a.performance || 0) + (a.attendance || 0)))[0];
          if (topPerformer) {
            dynamicHRInsights.push({
              text: `${topPerformer.name} (${topPerformer.role}) leads the organization with ${topPerformer.attendance}% attendance and ${topPerformer.performance}% performance rating.`,
              type: "positive"
            });
          }
          const atRiskEmp = employeesList.find(e => e.status === "On Leave" || (e.attendance && e.attendance < 85) || (e.performance && e.performance < 75));
          if (atRiskEmp) {
            dynamicHRInsights.push({
              text: `${atRiskEmp.name} (${atRiskEmp.role}) currently shows ${atRiskEmp.attendance}% attendance (${atRiskEmp.status}). Recommended: schedule a 1-on-1 check-in.`,
              type: "warning"
            });
          }
          const avgAttendance = Math.round(employeesList.reduce((s, e) => s + (e.attendance || 0), 0) / employeesList.length);
          dynamicHRInsights.push({
            text: `Team-wide attendance is tracking at ${avgAttendance}% across ${employeesList.length} staff member${employeesList.length === 1 ? '' : 's'}.`,
            type: "info"
          });
          dynamicHRInsights.push({
            text: `Workforce deployment is operating at ${employeesList.filter(e => e.status === "Active").length}/${employeesList.length} active capacity.`,
            type: "positive"
          });
        }

        return (
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
            <div className="bg-white rounded-2xl p-5 border border-slate-100 shadow-sm">
              <h2 className="text-sm font-semibold text-slate-800 mb-4">Payroll Summary — {currentMonthName}</h2>
              <div className="space-y-2.5">
                {payrollItems.map(({ label, value }) => (
                  <div key={label} className="flex justify-between text-sm">
                    <span className="text-slate-500">{label}</span>
                    <span className={`font-semibold ${label === "Net Payout" ? "text-indigo-600" : "text-slate-800"}`}>{value}</span>
                  </div>
                ))}
              </div>
            </div>
            <div className="lg:col-span-2 bg-gradient-to-br from-indigo-50 to-violet-50 rounded-2xl p-5 border border-indigo-100 flex flex-col justify-between">
              <div className="flex items-center gap-2 mb-4">
                <Bot size={16} className="text-indigo-600" aria-hidden="true" />
                <h2 className="text-sm font-semibold text-slate-800">AI HR Insights</h2>
              </div>
              {dynamicHRInsights.length > 0 ? (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  {dynamicHRInsights.map(({ text, type }, i) => {
                    const colors = { positive: "text-emerald-700 bg-emerald-50 border-emerald-200", warning: "text-amber-700 bg-amber-50 border-amber-200", info: "text-indigo-700 bg-indigo-50 border-indigo-200" };
                    return <div key={i} className={`text-xs p-3 rounded-xl border leading-relaxed ${colors[type]}`}>{text}</div>;
                  })}
                </div>
              ) : (
                <div className="flex-1 flex flex-col items-center justify-center py-6 text-center text-slate-400">
                  <UserCheck size={28} className="text-indigo-300 mb-2" aria-hidden="true" />
                  <p className="text-xs font-semibold text-slate-700">No Employee Records Yet</p>
                  <p className="text-[11px] text-slate-400 mt-1 max-w-sm">Add employee profiles to compute dynamic payroll distribution and attendance insights.</p>
                </div>
              )}
            </div>
          </div>
        );
      })()}

      {/* Add / Edit Employee Modal */}
      <AccessibleModal
        isOpen={isModalOpen}
        onClose={() => setIsModalOpen(false)}
        labelledBy="emp-modal-title"
        maxWidthClass="max-w-md"
      >
        <div className="space-y-4">
          <div className="flex items-center justify-between border-b border-slate-100 pb-3">
            <h3 id="emp-modal-title" className="text-sm font-bold text-slate-800">{editingEmp ? "Edit Employee" : "Add New Employee"}</h3>
            <button type="button" aria-label="Close employee modal" onClick={() => setIsModalOpen(false)} className="text-slate-400 hover:text-slate-600"><X size={16} aria-hidden="true" /></button>
          </div>
          {formError && (
            <div role="alert" className="p-3 bg-rose-50 border border-rose-200 text-rose-700 rounded-xl text-xs flex items-center gap-2">
              <AlertTriangle size={14} className="shrink-0" aria-hidden="true" />
              <span>{formError}</span>
            </div>
          )}
          <form onSubmit={handleSaveEmployee} className="space-y-3 text-xs">
            <div>
              <label htmlFor="emp-form-name" className="block font-medium text-slate-700 mb-1">Employee Full Name *</label>
              <input id="emp-form-name" required value={name} onChange={e => setName(e.target.value)} placeholder="e.g. Anbarasi Krishnamoorthy" className="w-full border border-slate-200 rounded-xl px-3 py-2 text-slate-800 focus:outline-none focus:ring-2 focus:ring-indigo-500/20" />
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label htmlFor="emp-form-role" className="block font-medium text-slate-700 mb-1">Role / Designation *</label>
                <input id="emp-form-role" required value={role} onChange={e => setRole(e.target.value)} placeholder="Head of Sales" className="w-full border border-slate-200 rounded-xl px-3 py-2 text-slate-800 focus:outline-none" />
              </div>
              <div>
                <label htmlFor="emp-form-dept" className="block font-medium text-slate-700 mb-1">Department</label>
                <select id="emp-form-dept" value={dept} onChange={e => setDept(e.target.value)} className="w-full border border-slate-200 rounded-xl px-3 py-2 text-slate-800 focus:outline-none">
                  <option value="Sales">Sales</option>
                  <option value="Engineering">Engineering</option>
                  <option value="Product">Product</option>
                  <option value="Support">Support</option>
                  <option value="Analytics">Analytics</option>
                </select>
              </div>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label htmlFor="emp-form-salary" className="block font-medium text-slate-700 mb-1">Monthly Salary</label>
                <input id="emp-form-salary" value={salary} onChange={e => setSalary(e.target.value)} placeholder="₹82,000/mo" className="w-full border border-slate-200 rounded-xl px-3 py-2 text-slate-800 focus:outline-none" />
              </div>
              <div>
                <label htmlFor="emp-form-status" className="block font-medium text-slate-700 mb-1">Status</label>
                <select id="emp-form-status" value={status} onChange={e => setStatus(e.target.value as any)} className="w-full border border-slate-200 rounded-xl px-3 py-2 text-slate-800 focus:outline-none">
                  <option value="Active">Active</option>
                  <option value="On Leave">On Leave</option>
                  <option value="Inactive">Inactive</option>
                </select>
              </div>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label htmlFor="emp-form-attendance" className="block font-medium text-slate-700 mb-1">Attendance %</label>
                <input id="emp-form-attendance" type="number" min={0} max={100} value={attendance} onChange={e => setAttendance(Number(e.target.value))} className="w-full border border-slate-200 rounded-xl px-3 py-2 text-slate-800 focus:outline-none" />
              </div>
              <div>
                <label htmlFor="emp-form-performance" className="block font-medium text-slate-700 mb-1">Performance %</label>
                <input id="emp-form-performance" type="number" min={0} max={100} value={performance} onChange={e => setPerformance(Number(e.target.value))} className="w-full border border-slate-200 rounded-xl px-3 py-2 text-slate-800 focus:outline-none" />
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-3 border-t border-slate-100">
              <button type="button" onClick={() => setIsModalOpen(false)} className="px-4 py-2 rounded-xl text-slate-600 bg-slate-100 hover:bg-slate-200 font-medium">Cancel</button>
              <GradientButton size="sm" disabled={isSaving}>
                {isSaving ? <RefreshCw size={13} className="animate-spin" aria-hidden="true" /> : <CheckCircle size={13} aria-hidden="true" />}
                {isSaving ? "Saving..." : (editingEmp ? "Save Employee" : "Add Employee")}
              </GradientButton>
            </div>
          </form>
        </div>
      </AccessibleModal>
    </div>
  );
}

// ─── Reports Page ─────────────────────────────────────────────────────────────

function triggerBlobDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

function sanitizeCsvCell(val: unknown): string {
  const raw = String(val ?? "");
  if (raw.length > 0 && ["=", "+", "-", "@", "\t", "\r"].includes(raw[0])) {
    if (!(raw[0] === "-" && /^-\d+(?:\.\d+)?$/.test(raw.trim()))) {
      return `'${raw}`;
    }
  }
  return raw;
}

function downloadCSV(filename: string, headers: string[], rows: (string | number)[][]) {
  const escCell = (val: unknown) => `"${sanitizeCsvCell(val).replace(/"/g, '""')}"`;
  const csv = [headers.map(escCell).join(","), ...rows.map(r => r.map(escCell).join(","))].join("\n");
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  triggerBlobDownload(blob, filename);
}

function downloadHtmlSummary(reportName: string, rows: { label: string; value: string }[], companyName?: string) {
  const date = new Date().toLocaleDateString("en-IN", { day: "2-digit", month: "long", year: "numeric" });
  const comp = companyName || "AI Business Operations Copilot";
  const safeReportName = escapeHtml(reportName);
  const safeComp = escapeHtml(comp);
  const safeDate = escapeHtml(date);
  const html = `<!DOCTYPE html><html><head><meta charset="utf-8"/><title>${safeReportName}</title>
  <style>body{font-family:Arial,sans-serif;margin:40px;color:#1e293b}h1{color:#4f46e5;font-size:22px;margin-bottom:4px}
  .meta{color:#64748b;font-size:13px;margin-bottom:28px}table{width:100%;border-collapse:collapse;font-size:14px}
  th{background:#f1f5f9;text-align:left;padding:10px 14px;font-weight:600;color:#475569;border-bottom:2px solid #e2e8f0}
  td{padding:10px 14px;border-bottom:1px solid #f1f5f9}tr:hover td{background:#f8fafc}
  .footer{margin-top:32px;font-size:11px;color:#94a3b8;text-align:center}</style></head>
  <body><h1>${safeReportName}</h1><p class="meta">${safeComp} &nbsp;|&nbsp; Generated: ${safeDate}</p>
  <table><thead><tr><th>Metric</th><th>Value</th></tr></thead><tbody>
  ${rows.map(r => `<tr><td>${escapeHtml(r.label)}</td><td>${escapeHtml(r.value)}</td></tr>`).join("")}
  </tbody></table><p class="footer">AI Business Operations Copilot &mdash; Confidential</p></body></html>`;
  const blob = new Blob([html], { type: "text/html;charset=utf-8;" });
  triggerBlobDownload(blob, reportName.replace(/\s+/g, "_") + ".html");
}

function ReportsPage({ user, defaultPageSize = 50 }: { user?: UserSession | null; defaultPageSize?: number }) {
  const templates = [
    { id: "financial", name: "Revenue Report", icon: DollarSign, desc: "Monthly P&L, revenue breakdown, trend analysis" },
    { id: "customers", name: "Customer Report", icon: Users, desc: "Customer growth, churn, LTV, segmentation" },
    { id: "inventory", name: "Inventory Report", icon: Package, desc: "Stock levels, turnover rate, reorder analysis" },
    { id: "employees", name: "Employee Report", icon: UserCheck, desc: "Attendance, performance, payroll summary" },
    { id: "sales", name: "Sales Report", icon: TrendingUp, desc: "Sales by channel, period, product, region" },
    { id: "insights", name: "AI Insights Report", icon: Bot, desc: "AI-generated business health summary" },
  ];

  const [activeReport, setActiveReport] = useState<string>("financial");
  const [reportDataState, setReportDataState] = useState<ReportData | null>(null);
  const [reportLoading, setReportLoading] = useState<boolean>(true);
  const [reportError, setReportError] = useState<string | null>(null);
  const [startDate, setStartDate] = useState<string>("");
  const [endDate, setEndDate] = useState<string>("");
  const [reportPage, setReportPage] = useState<number>(1);
  const [reportPageSize, setReportPageSize] = useState<number>(defaultPageSize || 50);
  const [refreshTick, setRefreshTick] = useState<number>(0);

  useEffect(() => {
    if (defaultPageSize) {
      setReportPageSize(defaultPageSize);
      setReportPage(1);
    }
  }, [defaultPageSize]);

  const activeTemplate = templates.find(t => t.id === activeReport) || templates[0];

  useEffect(() => {
    let cancelled = false;
    setReportLoading(true);
    setReportError(null);
    api.getReport(activeReport, {
      startDate: startDate || undefined,
      endDate: endDate || undefined,
      page: reportPage,
      pageSize: reportPageSize,
    })
      .then(data => {
        if (!cancelled) {
          setReportDataState(data);
          setReportError(null);
        }
      })
      .catch((err: any) => {
        if (!cancelled) {
          setReportDataState(null);
          setReportError(err?.message || "Failed to load report data.");
        }
      })
      .finally(() => {
        if (!cancelled) setReportLoading(false);
      });
    return () => { cancelled = true; };
  }, [activeReport, startDate, endDate, reportPage, reportPageSize, refreshTick]);

  const [reportHistory, setReportHistory] = useState<Array<{ name: string; date: string; by: string; type: string; key: string }>>([]);

  const authorName = user?.name || "Operations Team";

  async function handleCSV() {
    if (!reportDataState || reportError || reportLoading) return;
    try {
      const blob = await api.downloadReportCSV(activeReport, {
        startDate: startDate || undefined,
        endDate: endDate || undefined,
      });
      triggerBlobDownload(blob, activeTemplate.name.replace(/\s+/g, "_") + ".csv");
    } catch {
      downloadCSV(activeTemplate.name.replace(/\s+/g, "_") + ".csv", reportDataState.headers, reportDataState.rows);
    }
    const dateStr = new Date().toLocaleDateString("en-IN", { month: "short", day: "2-digit", year: "numeric" });
    setReportHistory(prev => [
      { name: `${activeTemplate.name} (CSV)`, date: dateStr, by: authorName, type: activeTemplate.name.split(" ")[0], key: activeTemplate.id },
      ...prev
    ]);
  }

  async function handleGenuinePDF() {
    if (!reportDataState || reportError || reportLoading) return;
    try {
      const blob = await api.downloadReportPDF(activeReport, {
        startDate: startDate || undefined,
        endDate: endDate || undefined,
      });
      triggerBlobDownload(blob, activeTemplate.name.replace(/\s+/g, "_") + ".pdf");
      const dateStr = new Date().toLocaleDateString("en-IN", { month: "short", day: "2-digit", year: "numeric" });
      setReportHistory(prev => [
        { name: `${activeTemplate.name} (PDF)`, date: dateStr, by: authorName, type: activeTemplate.name.split(" ")[0], key: activeTemplate.id },
        ...prev
      ]);
    } catch (err: any) {
      setReportError(err?.message || "Failed to export PDF report.");
    }
  }

  function handleHtmlSummary() {
    if (!reportDataState || reportError || reportLoading) return;
    downloadHtmlSummary(activeTemplate.name, reportDataState.summary, user?.company);
    const dateStr = new Date().toLocaleDateString("en-IN", { month: "short", day: "2-digit", year: "numeric" });
    setReportHistory(prev => [
      { name: `${activeTemplate.name} (HTML Summary)`, date: dateStr, by: authorName, type: activeTemplate.name.split(" ")[0], key: activeTemplate.id },
      ...prev
    ]);
  }

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-5">
          <h2 className="text-sm font-semibold text-slate-800 mb-4">Report Templates</h2>
          <div className="space-y-2">
            {templates.map(({ id, name, icon: Icon, desc }) => (
              <button type="button" key={id} onClick={() => { setActiveReport(id); setReportPage(1); }} className={`w-full flex items-center gap-3 p-3 rounded-xl text-left transition-colors ${activeReport === id ? "bg-indigo-50 border border-indigo-100" : "hover:bg-slate-50"}`}>
                <div className={`w-8 h-8 rounded-lg flex items-center justify-center shrink-0 ${activeReport === id ? "bg-indigo-100" : "bg-slate-100"}`}>
                  <Icon size={14} aria-hidden="true" className={activeReport === id ? "text-indigo-600" : "text-slate-400"} />
                </div>
                <div className="min-w-0">
                  <p className={`text-xs font-semibold ${activeReport === id ? "text-indigo-700" : "text-slate-700"}`}>{name}</p>
                  <p className="text-xs text-slate-400 truncate">{desc}</p>
                </div>
              </button>
            ))}
          </div>
        </div>
        <div className="lg:col-span-2 bg-white rounded-2xl border border-slate-100 shadow-sm p-5">
          <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
            <div>
              <h2 className="text-sm font-semibold text-slate-800">{activeTemplate.name}</h2>
              <p className="text-xs text-slate-400 mt-0.5">Live Backend Generated Report</p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <div className="flex flex-wrap items-center gap-1.5 text-xs">
                <input
                  type="date"
                  aria-label="Report start date"
                  value={startDate}
                  onChange={e => { setStartDate(e.target.value); setReportPage(1); }}
                  className="px-2 py-1.5 border border-slate-200 rounded-xl text-xs text-slate-600 bg-white"
                />
                <span className="text-slate-400">to</span>
                <input
                  type="date"
                  aria-label="Report end date"
                  value={endDate}
                  onChange={e => { setEndDate(e.target.value); setReportPage(1); }}
                  className="px-2 py-1.5 border border-slate-200 rounded-xl text-xs text-slate-600 bg-white"
                />
                {(startDate || endDate) && (
                  <button
                    type="button"
                    onClick={() => { setStartDate(""); setEndDate(""); setReportPage(1); }}
                    className="px-2 py-1.5 text-xs text-slate-500 hover:text-slate-700"
                  >
                    Clear
                  </button>
                )}
              </div>
              <button type="button" onClick={() => setRefreshTick(t => t + 1)} className="flex items-center gap-1.5 text-xs px-3 py-2 border border-slate-200 rounded-xl text-slate-600 hover:bg-slate-50"><RefreshCw size={12} aria-hidden="true" />Refresh</button>
              <button type="button" onClick={handleGenuinePDF} disabled={reportLoading || !!reportError || !reportDataState} className="flex items-center gap-1.5 text-xs px-3 py-2 bg-indigo-50 rounded-xl text-indigo-700 hover:bg-indigo-100 disabled:opacity-40"><Download size={12} aria-hidden="true" />PDF</button>
              <button type="button" onClick={handleHtmlSummary} disabled={reportLoading || !!reportError || !reportDataState} className="flex items-center gap-1.5 text-xs px-3 py-2 bg-slate-100 rounded-xl text-slate-700 hover:bg-slate-200 disabled:opacity-40"><Download size={12} aria-hidden="true" />HTML Summary</button>
              <button type="button" onClick={handleCSV} disabled={reportLoading || !!reportError || !reportDataState} className="flex items-center gap-1.5 text-xs px-3 py-2 bg-emerald-50 rounded-xl text-emerald-700 hover:bg-emerald-100 disabled:opacity-40"><Download size={12} aria-hidden="true" />Excel</button>
            </div>
          </div>

          <ErrorBanner message={reportError} onRetry={() => setRefreshTick(t => t + 1)} onDismiss={() => setReportError(null)} />

          {reportLoading ? (
            <SkeletonTable rows={5} />
          ) : !reportError && reportDataState ? (
            <>
              {/* AI Summary */}
              <div className="bg-gradient-to-br from-indigo-50 to-violet-50 rounded-xl p-4 border border-indigo-100 mb-5">
                <div className="flex items-center gap-2 mb-2">
                  <Sparkles size={14} className="text-indigo-600" aria-hidden="true" />
                  <span className="text-xs font-semibold text-indigo-700">AI-Generated Summary</span>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {(reportDataState.summary || []).map(({ label, value }) => (
                    <div key={label} className="flex items-center justify-between bg-white/60 rounded-lg px-3 py-2">
                      <span className="text-xs text-slate-500">{label}</span>
                      <span className="text-xs font-semibold text-slate-800">{value}</span>
                    </div>
                  ))}
                </div>
              </div>
              {/* Truncation Notice */}
              {reportDataState.truncated && (
                <div role="status" className="mb-4 px-3.5 py-2.5 rounded-xl bg-amber-50 border border-amber-200 text-amber-800 text-xs flex items-center gap-2">
                  <AlertTriangle size={14} className="shrink-0 text-amber-600" aria-hidden="true" />
                  <span>Results capped at 25,000 rows for bounded processing. Narrow your date range filter to inspect a complete subset.</span>
                </div>
              )}
              {/* Data Table */}
              <div className="overflow-x-auto rounded-xl border border-slate-100">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="bg-slate-50">
                      {(reportDataState.headers || []).map(h => (
                        <th key={h} className="px-3 py-2.5 text-left font-semibold text-slate-500 uppercase tracking-wide whitespace-nowrap">{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-50">
                    {reportDataState.rows && reportDataState.rows.length > 0 ? (
                      reportDataState.rows.map((row, i) => (
                        <tr key={i} className="hover:bg-slate-50">
                          {row.map((cell, j) => (
                            <td key={j} className="px-3 py-2.5 text-slate-700 whitespace-nowrap">{cell}</td>
                          ))}
                        </tr>
                      ))
                    ) : (
                      <tr>
                        <td colSpan={Math.max(1, reportDataState.headers?.length || 1)} className="py-10 text-center text-slate-400">
                          <BarChart3 size={22} className="mx-auto mb-2 text-slate-300" aria-hidden="true" />
                          <p className="text-xs font-medium text-slate-600">No records found for {activeTemplate.name}</p>
                          <p className="text-[11px] text-slate-400 mt-0.5">Add business data or adjust the date filter above.</p>
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
              {reportDataState.pagination && reportDataState.pagination.total_rows > 0 && (
                <div className="flex flex-wrap items-center justify-between gap-2 mt-3 px-1 text-xs text-slate-500">
                  <div className="flex items-center gap-2">
                    <span>
                      Showing {(reportDataState.pagination.page - 1) * reportDataState.pagination.page_size + 1}–
                      {Math.min(reportDataState.pagination.page * reportDataState.pagination.page_size, reportDataState.pagination.total_rows)} of {reportDataState.pagination.total_rows}
                    </span>
                    <select
                      aria-label="Report rows per page"
                      value={reportPageSize}
                      onChange={(e) => { setReportPageSize(Number(e.target.value)); setReportPage(1); }}
                      className="px-2 py-1 border border-slate-200 rounded-lg text-xs text-slate-600 bg-white"
                    >
                      {[10, 25, 50, 100].map(sz => (
                        <option key={sz} value={sz}>{sz} / page</option>
                      ))}
                    </select>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      disabled={!reportDataState.pagination.has_prev}
                      onClick={() => setReportPage(p => Math.max(1, p - 1))}
                      className="px-2.5 py-1 border border-slate-200 rounded-lg disabled:opacity-40 hover:bg-slate-50"
                    >
                      Prev
                    </button>
                    <span>Page {reportDataState.pagination.page} of {reportDataState.pagination.total_pages}</span>
                    <button
                      type="button"
                      disabled={!reportDataState.pagination.has_next}
                      onClick={() => setReportPage(p => p + 1)}
                      className="px-2.5 py-1 border border-slate-200 rounded-lg disabled:opacity-40 hover:bg-slate-50"
                    >
                      Next
                    </button>
                  </div>
                </div>
              )}
            </>
          ) : null}
        </div>
      </div>
      <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-5">
        <h2 className="text-sm font-semibold text-slate-800 mb-4">Report History</h2>
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr className="border-b border-slate-50">
                {["Report Name", "Generated", "Generated By", "Type", "Actions"].map(h => (
                  <th key={h} className="text-left px-4 py-2.5 text-xs font-semibold text-slate-400 uppercase tracking-wide">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-50">
              {reportHistory.length > 0 ? (
                reportHistory.map((r, idx) => (
                  <tr key={`${r.name}-${idx}`} className="hover:bg-slate-50">
                    <td className="px-4 py-3 text-sm font-medium text-slate-800">{r.name}</td>
                    <td className="px-4 py-3 text-sm text-slate-500">{r.date}</td>
                    <td className="px-4 py-3 text-sm text-slate-600">{r.by}</td>
                    <td className="px-4 py-3"><Badge label={r.type} variant="info" /></td>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-1">
                        <button type="button" aria-label={`View ${r.name}`} onClick={() => setActiveReport(r.key)} className="p-1.5 rounded-lg hover:bg-indigo-50 text-slate-400 hover:text-indigo-600" title="View"><Eye size={13} aria-hidden="true" /></button>
                        <button type="button" aria-label={`Download CSV for ${r.name}`} onClick={handleCSV} className="p-1.5 rounded-lg hover:bg-emerald-50 text-slate-400 hover:text-emerald-600" title="Download CSV"><Download size={13} aria-hidden="true" /></button>
                      </div>
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={5} className="py-8 text-center text-slate-400">
                    <BarChart3 size={24} className="mx-auto mb-2 text-slate-300" aria-hidden="true" />
                    <p className="text-xs font-medium text-slate-600">No reports generated yet</p>
                    <p className="text-[11px] text-slate-400 mt-0.5">Click 'HTML Summary' or 'Excel' on any template above to export live records.</p>
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

// ─── Profit Analyzer Page ────────────────────────────────────────────────────

function fmt(n: number) {
  if (n >= 10000000) return "₹" + (n / 10000000).toFixed(2) + "Cr";
  if (n >= 100000) return "₹" + (n / 100000).toFixed(2) + "L";
  return "₹" + n.toLocaleString("en-IN");
}

function profitStatus(margin: number): { label: string; color: string; bg: string } {
  if (margin >= 60) return { label: "Excellent", color: "text-emerald-700", bg: "bg-emerald-50" };
  if (margin >= 40) return { label: "Good", color: "text-indigo-700", bg: "bg-indigo-50" };
  if (margin >= 25) return { label: "Average", color: "text-amber-700", bg: "bg-amber-50" };
  return { label: "Low", color: "text-red-700", bg: "bg-red-50" };
}

const miniTrend = (color: string, up: boolean) => (
  <svg width="56" height="24" viewBox="0 0 56 24">
    <polyline
      points={up ? "0,20 10,16 20,14 30,10 40,7 56,3" : "0,4 10,8 20,10 30,14 40,16 56,20"}
      fill="none" stroke={color} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"
    />
  </svg>
);

function ProfitAnalyzerPage({ user }: { user?: UserSession | null }) {
  const [search, setSearch] = useState("");
  const [catFilter, setCatFilter] = useState("All");
  const [statusFilter, setStatusFilter] = useState("All");
  const [productsData, setProductsData] = useState<ProfitProduct[]>([]);
  const [salesOverview, setSalesOverview] = useState<SalesOverview | null>(null);

  useEffect(() => {
    api.getProfitProducts()
      .then(data => setProductsData(data))
      .catch(() => { });
    api.getSalesOverview()
      .then(data => setSalesOverview(data))
      .catch(() => { });
  }, []);

  const rows = useMemo(() => {
    const list = productsData;

    return list.map(p => {
      const revenue = p.sell * p.qty;
      const totalCost = p.buy * p.qty;
      const profit = revenue - totalCost;
      const margin = Math.round((profit / Math.max(1, revenue)) * 100);
      return { ...p, revenue, totalCost, profit, margin, status: profitStatus(margin) };
    });
  }, [productsData]);

  const categories = ["All", ...Array.from(new Set(rows.map(r => r.category)))];
  const statusOpts = ["All", "Excellent", "Good", "Average", "Low"];

  const filtered = rows.filter(r => {
    const matchCat = catFilter === "All" || r.category === catFilter;
    const matchStatus = statusFilter === "All" || r.status.label === statusFilter;
    const matchSearch = r.name.toLowerCase().includes(search.toLowerCase());
    return matchCat && matchStatus && matchSearch;
  });

  const totalRevenue = rows.reduce((s, r) => s + r.revenue, 0);
  const totalCost = rows.reduce((s, r) => s + r.totalCost, 0);
  const totalProfit = rows.reduce((s, r) => s + r.profit, 0);
  const avgMargin = Math.round((totalProfit / Math.max(1, totalRevenue)) * 100);

  const monthlyRevenue = salesOverview?.monthly?.map(m => ({
    month: m.month,
    revenue: m.revenue,
    cost: m.expenses,
    profit: m.profit
  })) || [];

  const topProducts = [...rows].sort((a, b) => b.profit - a.profit).slice(0, 5);
  const lowProducts = [...rows].sort((a, b) => a.margin - b.margin).slice(0, 5);
  const marginByProduct = rows.map(r => ({ name: r.name.split(" ").slice(0, 2).join(" "), margin: r.margin }));

  const pieData = [
    { name: "Software", value: rows.filter(r => r.category.includes("Software") || r.category.includes("AI")).reduce((s, r) => s + r.revenue, 0), color: "#4f46e5" },
    { name: "Cloud/Dev", value: rows.filter(r => r.category.includes("Cloud") || r.category.includes("Developer")).reduce((s, r) => s + r.revenue, 0), color: "#8b5cf6" },
    { name: "Marketing", value: rows.filter(r => r.category.includes("Marketing")).reduce((s, r) => s + r.revenue, 0), color: "#06b6d4" },
    { name: "Integration", value: rows.filter(r => r.category.includes("Integration") || r.category.includes("Business")).reduce((s, r) => s + r.revenue, 0), color: "#10b981" },
  ];

  function handleExportCSV() {
    const headers = ["Product", "Category", "Buy Price", "Sell Price", "Qty", "Revenue", "Total Cost", "Profit", "Margin %", "Status"];
    const csvRows = filtered.map(r => [r.name, r.category, r.buy, r.sell, r.qty, r.revenue, r.totalCost, r.profit, r.margin + "%", r.status.label]);
    downloadCSV("profit_analysis.csv", headers, csvRows);
  }

  async function handleExportPDF() {
    try {
      const blob = await api.downloadProfitPDF({ category: catFilter, search });
      triggerBlobDownload(blob, "Profit_Analyzer_Report.pdf");
    } catch (err: any) {
      alert(`Could not download Profit Analyzer PDF: ${err?.message || "Failed to generate PDF document."}`);
    }
  }

  const handleAIProfitAnalysis = () => {
    if (rows.length === 0) {
      alert("No product data recorded. Add products to analyze profit optimization.");
      return;
    }
    const highestMargin = [...rows].sort((a, b) => b.margin - a.margin)[0];
    alert(`AI Profit Optimization: Promoting ${highestMargin.name} (${highestMargin.margin}% gross margin) provides highest margin efficiency.`);
  };

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
        <div>
          <h2 className="text-xl sm:text-2xl font-bold text-slate-900">Profit Analyzer</h2>
          <p className="text-sm text-slate-500 mt-1">Analyze revenue, profit, margins, and overall business performance using AI-powered insights.</p>
        </div>
        <div className="flex items-center gap-2 flex-wrap justify-start sm:justify-end">
          <button type="button" onClick={handleExportPDF} className="flex items-center gap-1.5 px-3 py-2 border border-slate-200 rounded-xl text-xs font-medium text-slate-600 hover:bg-slate-50 transition-colors"><Download size={13} aria-hidden="true" />PDF</button>
          <button type="button" onClick={handleExportCSV} className="flex items-center gap-1.5 px-3 py-2 bg-emerald-50 border border-emerald-100 rounded-xl text-xs font-medium text-emerald-700 hover:bg-emerald-100 transition-colors"><Download size={13} aria-hidden="true" />Excel</button>
          <GradientButton size="sm" onClick={handleAIProfitAnalysis}><Sparkles size={13} aria-hidden="true" />AI Profit Analysis</GradientButton>
        </div>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-4">
        {[
          { title: "Total Revenue", value: fmt(totalRevenue), change: salesOverview?.kpis?.total_revenue_change || (totalRevenue > 0 ? "Actual Rev" : "Not enough data"), up: true, icon: DollarSign, color: "text-indigo-600", bg: "bg-indigo-50" },
          { title: "Total Cost", value: fmt(totalCost), change: totalCost > 0 ? "COGS Tracked" : "₹0 recorded", up: false, icon: ShoppingCart, color: "text-amber-600", bg: "bg-amber-50" },
          { title: "Total Profit", value: fmt(totalProfit), change: totalProfit >= 0 ? "Positive Return" : "Loss", up: totalProfit >= 0, icon: TrendingUp, color: "text-emerald-600", bg: "bg-emerald-50" },
          { title: "Profit Margin", value: avgMargin + "%", change: avgMargin >= 40 ? "Healthy Margin" : (totalRevenue > 0 ? "Low Margin" : "Not enough data"), up: avgMargin >= 30, icon: Activity, color: "text-violet-600", bg: "bg-violet-50" },
          { title: "Profit Status", value: totalRevenue > 0 ? (avgMargin >= 50 ? "Excellent" : avgMargin >= 25 ? "Good" : "Average") : "New Workspace", change: totalRevenue > 0 ? "Live Metric" : "Awaiting Data", up: avgMargin >= 25, icon: Award, color: "text-cyan-600", bg: "bg-cyan-50" },
          { title: "Growth Trend", value: salesOverview?.kpis?.total_revenue_change || "Not enough data", change: "vs prior period", up: !salesOverview?.kpis?.total_revenue_change?.includes("-"), icon: BarChart2, color: "text-rose-600", bg: "bg-rose-50" },
        ].map(({ title, value, change, up, icon: Icon, color, bg }) => (
          <div key={title} className="bg-white rounded-2xl border border-slate-100 shadow-sm p-4 flex flex-col gap-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-slate-500">{title}</span>
              <div className={`w-8 h-8 rounded-xl ${bg} flex items-center justify-center`}>
                <Icon size={15} className={color} aria-hidden="true" />
              </div>
            </div>
            <p className="text-lg font-bold text-slate-900 leading-none">{value}</p>
            <div className="flex items-center justify-between">
              <span className={`text-xs font-semibold flex items-center gap-1 ${up ? "text-emerald-600" : "text-red-500"}`}>
                {up ? <ArrowUpRight size={11} aria-hidden="true" /> : <ArrowDownRight size={11} aria-hidden="true" />}{change}
              </span>
              {miniTrend(up ? "#10b981" : "#f59e0b", up)}
            </div>
          </div>
        ))}
      </div>

      {/* Charts Row 1 */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <div className="lg:col-span-2 bg-white rounded-2xl border border-slate-100 shadow-sm p-5">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
            <div>
              <h2 className="text-sm font-semibold text-slate-800">Monthly Revenue vs Cost vs Profit</h2>
              <p className="text-xs text-slate-400 mt-0.5">Last 6 months performance</p>
            </div>
            <div className="flex items-center gap-3 text-xs">
              <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-sm bg-indigo-500 inline-block" />Revenue</span>
              <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-sm bg-amber-400 inline-block" />Cost</span>
              <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-sm bg-emerald-500 inline-block" />Profit</span>
            </div>
          </div>
          <ResponsiveContainer width="100%" height={220}>
            <AreaChart data={monthlyRevenue}>
              <CartesianGrid key="cg" strokeDasharray="3 3" stroke="#f1f5f9" />
              <XAxis key="x" dataKey="month" tick={{ fontSize: 11, fill: "#94a3b8" }} axisLine={false} tickLine={false} />
              <YAxis key="y" tick={{ fontSize: 11, fill: "#94a3b8" }} axisLine={false} tickLine={false} tickFormatter={v => "₹" + (v / 100000).toFixed(0) + "L"} />
              <Tooltip key="tt" formatter={(v: any) => [fmt(v), ""]} contentStyle={{ fontSize: 12, borderRadius: 10, border: "1px solid #e2e8f0" }} />
              <Area key="revenue" type="monotone" dataKey="revenue" stroke="#4f46e5" strokeWidth={2.5} fill="url(#profit-rev)" dot={false} />
              <Area key="cost" type="monotone" dataKey="cost" stroke="#f59e0b" strokeWidth={2} fill="url(#profit-cost)" dot={false} />
              <Area key="profit" type="monotone" dataKey="profit" stroke="#10b981" strokeWidth={2.5} fill="url(#profit-pft)" dot={false} />
            </AreaChart>
          </ResponsiveContainer>
        </div>

        <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-5">
          <h2 className="text-sm font-semibold text-slate-800 mb-1">Revenue by Category</h2>
          <p className="text-xs text-slate-400 mb-3">Distribution this month</p>
          <ResponsiveContainer width="100%" height={160}>
            <RePieChart>
              <Pie key="pie" data={pieData} cx="50%" cy="50%" innerRadius={45} outerRadius={72} dataKey="value" paddingAngle={3}>
                {pieData.map((e, i) => <Cell key={"profit-pie-" + i} fill={e.color} />)}
              </Pie>
              <Tooltip key="tt" formatter={(v: any) => [fmt(v), ""]} contentStyle={{ fontSize: 12, borderRadius: 10 }} />
            </RePieChart>
          </ResponsiveContainer>
          <div className="space-y-1.5 mt-2">
            {pieData.map(d => (
              <div key={d.name} className="flex items-center justify-between text-xs">
                <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-sm inline-block" style={{ background: d.color }} />{d.name}</span>
                <span className="font-semibold text-slate-700">{fmt(d.value)}</span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Filters + Table */}
      <div className="bg-white rounded-2xl border border-slate-100 shadow-sm overflow-hidden">
        <div className="flex items-center gap-3 px-4 sm:px-5 py-4 border-b border-slate-100 flex-wrap">
          <h2 className="text-sm font-semibold text-slate-800 flex-1 min-w-[140px]">Product Profit Table</h2>
          <div className="flex items-center gap-2 bg-slate-50 border border-slate-200 rounded-xl px-3 py-2">
            <Search size={13} className="text-slate-400" aria-hidden="true" />
            <input aria-label="Search product profit table" value={search} onChange={e => setSearch(e.target.value)} placeholder="Search product…" className="bg-transparent text-xs text-slate-700 outline-none w-36 placeholder:text-slate-400" />
          </div>
          <select aria-label="Filter by product category" value={catFilter} onChange={e => setCatFilter(e.target.value)} className="text-xs border border-slate-200 rounded-xl px-3 py-2 text-slate-600 bg-white outline-none focus:ring-2 focus:ring-indigo-500/20 cursor-pointer">
            {categories.map(c => <option key={c}>{c}</option>)}
          </select>
          <select aria-label="Filter by profit status" value={statusFilter} onChange={e => setStatusFilter(e.target.value)} className="text-xs border border-slate-200 rounded-xl px-3 py-2 text-slate-600 bg-white outline-none focus:ring-2 focus:ring-indigo-500/20 cursor-pointer">
            {statusOpts.map(s => <option key={s}>{s}</option>)}
          </select>
          <button type="button" onClick={handleExportCSV} className="flex items-center gap-1.5 px-3 py-2 bg-emerald-50 rounded-xl text-xs font-medium text-emerald-700 hover:bg-emerald-100"><Download size={12} aria-hidden="true" />Export</button>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr className="border-b border-slate-50 bg-slate-50/50">
                {["Product Name", "Category", "Buy Price", "Sell Price", "Qty Sold", "Revenue", "Total Cost", "Profit", "Margin", "Status"].map(h => (
                  <th key={h} className="text-left px-4 py-3 text-xs font-semibold text-slate-400 uppercase tracking-wide whitespace-nowrap">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-50">
              {filtered.map(r => (
                <tr key={r.name} className="hover:bg-slate-50/50 transition-colors">
                  <td className="px-4 py-3.5">
                    <div className="flex items-center gap-3">
                      <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-indigo-100 to-violet-100 flex items-center justify-center shrink-0">
                        <Layers size={13} className="text-indigo-500" />
                      </div>
                      <span className="text-sm font-medium text-slate-800 whitespace-nowrap">{r.name}</span>
                    </div>
                  </td>
                  <td className="px-4 py-3.5"><Badge label={r.category} variant="info" /></td>
                  <td className="px-4 py-3.5 text-sm text-slate-600">₹{r.buy.toLocaleString("en-IN")}</td>
                  <td className="px-4 py-3.5 text-sm font-medium text-slate-700">₹{r.sell.toLocaleString("en-IN")}</td>
                  <td className="px-4 py-3.5 text-sm text-slate-600">{r.qty.toLocaleString("en-IN")}</td>
                  <td className="px-4 py-3.5 text-sm font-semibold text-slate-800">{fmt(r.revenue)}</td>
                  <td className="px-4 py-3.5 text-sm text-amber-600">{fmt(r.totalCost)}</td>
                  <td className="px-4 py-3.5 text-sm font-bold text-emerald-600">{fmt(r.profit)}</td>
                  <td className="px-4 py-3.5">
                    <div className="flex items-center gap-2">
                      <div className="w-16 h-1.5 bg-slate-100 rounded-full overflow-hidden">
                        <div className="h-full rounded-full" style={{ width: r.margin + "%", background: r.margin >= 60 ? "#10b981" : r.margin >= 40 ? "#4f46e5" : r.margin >= 25 ? "#f59e0b" : "#ef4444" }} />
                      </div>
                      <span className="text-xs font-semibold text-slate-700">{r.margin}%</span>
                    </div>
                  </td>
                  <td className="px-4 py-3.5">
                    <span className={`text-xs font-semibold px-2.5 py-1 rounded-lg ${r.status.bg} ${r.status.color}`}>{r.status.label}</span>
                  </td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr className="bg-slate-50 border-t-2 border-slate-200">
                <td className="px-4 py-3 text-xs font-bold text-slate-700" colSpan={5}>Total ({filtered.length} products)</td>
                <td className="px-4 py-3 text-sm font-bold text-slate-800">{fmt(filtered.reduce((s, r) => s + r.revenue, 0))}</td>
                <td className="px-4 py-3 text-sm font-bold text-amber-600">{fmt(filtered.reduce((s, r) => s + r.totalCost, 0))}</td>
                <td className="px-4 py-3 text-sm font-bold text-emerald-600">{fmt(filtered.reduce((s, r) => s + r.profit, 0))}</td>
                <td className="px-4 py-3 text-sm font-bold text-slate-700">{Math.round(filtered.reduce((s, r) => s + r.margin, 0) / Math.max(filtered.length, 1))}% avg</td>
                <td />
              </tr>
            </tfoot>
          </table>
        </div>
      </div>
    </div>
  );
}

// ─── Notifications Page ───────────────────────────────────────────────────────

function NotificationsPage({ defaultPageSize = 10 }: { defaultPageSize?: number }) {
  const [filter, setFilter] = useState("All");
  const [items, setItems] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [notifError, setNotifError] = useState<string | null>(null);
  const [currentPage, setCurrentPage] = useState(1);
  const [pageSize, setPageSize] = useState(defaultPageSize);

  useEffect(() => {
    setPageSize(defaultPageSize);
    setCurrentPage(1);
  }, [defaultPageSize]);

  const syncUnreadBadge = (nextItems: any[]) => {
    const unread = nextItems.filter(i => !i.read).length;
    if (typeof window !== "undefined") {
      window.dispatchEvent(new CustomEvent("bizops_notifications_updated", { detail: { unread } }));
    }
  };

  const loadNotifications = () => {
    setLoading(true);
    setNotifError(null);
    api.getNotifications()
      .then(data => {
        const list = data || [];
        setItems(list);
        syncUnreadBadge(list);
      })
      .catch((err: any) => {
        setItems([]);
        setNotifError(err?.message || "Failed to load notifications.");
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadNotifications();
  }, []);

  const handleDismiss = async (e: React.MouseEvent, id: number) => {
    e.stopPropagation();
    setNotifError(null);
    try {
      await api.deleteNotification(id);
      setItems(prev => {
        const next = prev.filter(i => i.id !== id);
        syncUnreadBadge(next);
        return next;
      });
    } catch (err: any) {
      setNotifError(err?.message || "Failed to delete notification.");
    }
  };

  const handleClearAll = async () => {
    if (!window.confirm("Are you sure you want to clear all notifications?")) return;
    setNotifError(null);
    try {
      await api.clearAllNotifications();
      setItems([]);
      syncUnreadBadge([]);
    } catch (err: any) {
      setNotifError(err?.message || "Failed to clear notifications.");
    }
  };

  const handleToggleUnread = async (e: React.MouseEvent, id: number) => {
    e.stopPropagation();
    setNotifError(null);
    try {
      await api.markNotificationUnread(id);
      setItems(prev => {
        const next = prev.map(i => i.id === id ? { ...i, read: false } : i);
        syncUnreadBadge(next);
        return next;
      });
    } catch (err: any) {
      setNotifError(err?.message || "Failed to update notification status.");
    }
  };

  const typeIcon: Record<string, any> = { ai: Bot, inventory: Package, payment: CreditCard, customer: Users, revenue: TrendingUp, employee: UserCheck };
  const typeColor: Record<string, string> = { ai: "bg-indigo-100 text-indigo-600", inventory: "bg-amber-100 text-amber-600", payment: "bg-red-100 text-red-600", customer: "bg-violet-100 text-violet-600", revenue: "bg-emerald-100 text-emerald-600", employee: "bg-blue-100 text-blue-600" };
  const filters = ["All", "AI", "Inventory", "Customer", "Payment", "Revenue", "Employee"];
  const filtered = filter === "All" ? items : items.filter(n => n.type === filter.toLowerCase());
  const unreadCount = items.filter(n => !n.read).length;
  const totalPages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const paginated = filtered.slice((currentPage - 1) * pageSize, currentPage * pageSize);

  return (
    <div className="max-w-3xl space-y-5">
      <ErrorBanner message={notifError} onDismiss={() => setNotifError(null)} />
      <div className="flex items-center justify-between flex-wrap gap-2">
        <div className="flex items-center gap-2 flex-wrap">
          {filters.map(f => (
            <button type="button" key={f} onClick={() => { setFilter(f); setCurrentPage(1); }} className={`px-3 py-1.5 rounded-xl text-xs font-medium transition-colors ${filter === f ? "bg-indigo-500 text-white" : "bg-white border border-slate-200 text-slate-600 hover:bg-slate-50"}`}>{f}</button>
          ))}
        </div>
        <div className="flex items-center gap-3">
          <span className="text-xs text-slate-500 font-medium">{unreadCount} unread</span>
          <button type="button" onClick={async () => {
            setNotifError(null);
            try {
              await api.markAllNotificationsRead();
              setItems(prev => {
                const next = prev.map(i => ({ ...i, read: true }));
                syncUnreadBadge(next);
                return next;
              });
            } catch (err: any) {
              setNotifError(err?.message || "Failed to mark all notifications as read.");
            }
          }} className="text-xs text-indigo-600 hover:text-indigo-700 font-medium">
            Mark all read
          </button>
          {items.length > 0 && (
            <button type="button" onClick={handleClearAll} className="text-xs text-rose-600 hover:text-rose-700 font-medium">
              Clear all
            </button>
          )}
        </div>
      </div>
      <div className="space-y-3">
        {loading ? (
          <div className="text-center py-12 text-slate-400">
            <RefreshCw size={24} className="animate-spin mx-auto mb-2 text-indigo-500" aria-hidden="true" />
            <p className="text-xs">Loading notifications...</p>
          </div>
        ) : filtered.length === 0 ? (
          <div className="text-center py-12 bg-white rounded-2xl border border-slate-100 p-8 shadow-sm">
            <Bell size={32} className="mx-auto mb-2 text-slate-300" aria-hidden="true" />
            <p className="text-sm font-semibold text-slate-700">No notifications</p>
            <p className="text-xs text-slate-400 mt-1">You're all caught up with business alerts.</p>
          </div>
        ) : (
          paginated.map(n => {
            const Icon = typeIcon[n.type] || Bell;
            const handleMarkRead = async (e?: React.MouseEvent) => {
              e?.stopPropagation();
              setNotifError(null);
              try {
                await api.markNotificationRead(n.id);
                setItems(prev => {
                  const next = prev.map(i => i.id === n.id ? { ...i, read: true } : i);
                  syncUnreadBadge(next);
                  return next;
                });
              } catch (err: any) {
                setNotifError(err?.message || "Failed to mark notification as read.");
              }
            };
            return (
              <div key={n.id} onClick={() => { if (!n.read) handleMarkRead(); }} className={`bg-white rounded-2xl p-4 border shadow-sm cursor-pointer hover:shadow-md transition-all relative group ${n.read ? "border-slate-100" : "border-indigo-100 shadow-indigo-50"}`}>
                <div className="flex items-start gap-3 sm:gap-4">
                  <div className={`w-9 h-9 rounded-xl flex items-center justify-center shrink-0 ${typeColor[n.type]}`}>
                    <Icon size={16} aria-hidden="true" />
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center justify-between gap-2 mb-1">
                      <p className={`text-sm font-semibold ${n.read ? "text-slate-600" : "text-slate-900"}`}>{n.title}</p>
                      <span className="text-xs text-slate-400 shrink-0">{n.time}</span>
                    </div>
                    <p className="text-xs text-slate-500 leading-relaxed">{n.desc}</p>
                  </div>
                  {!n.read ? (
                    <button
                      type="button"
                      onClick={handleMarkRead}
                      className="text-[11px] text-indigo-600 hover:text-indigo-700 px-2 py-1 rounded-lg hover:bg-indigo-50 shrink-0 font-medium"
                      title="Mark read"
                    >
                      Mark read
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={(e) => handleToggleUnread(e, n.id)}
                      className="text-[11px] text-slate-400 hover:text-indigo-600 px-2 py-1 rounded-lg hover:bg-indigo-50 shrink-0"
                      title="Mark unread"
                    >
                      Mark unread
                    </button>
                  )}
                  <button
                    type="button"
                    aria-label={`Dismiss ${n.title}`}
                    onClick={(e) => handleDismiss(e, n.id)}
                    className="p-1 rounded-lg text-slate-400 hover:text-rose-500 hover:bg-rose-50 transition-colors ml-1"
                    title="Dismiss notification"
                  >
                    <X size={14} aria-hidden="true" />
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>

      {filtered.length > 0 && (
        <div className="flex flex-col sm:flex-row items-center justify-between gap-3 px-5 py-3.5 border border-slate-100 rounded-2xl bg-white shadow-sm text-xs text-slate-600">
          <div className="flex items-center gap-2">
            <label htmlFor="notif-page-size">Rows per page:</label>
            <select
              id="notif-page-size"
              aria-label="Rows per page"
              value={pageSize}
              onChange={(e) => { setPageSize(Number(e.target.value)); setCurrentPage(1); }}
              className="border border-slate-200 rounded-lg px-2 py-1 bg-white text-xs outline-none focus:ring-1 focus:ring-indigo-500 cursor-pointer"
            >
              <option value={5}>5</option>
              <option value={10}>10</option>
              <option value={25}>25</option>
              <option value={50}>50</option>
            </select>
            <span className="text-slate-400 ml-2">
              Showing {filtered.length === 0 ? 0 : (currentPage - 1) * pageSize + 1} to {Math.min(currentPage * pageSize, filtered.length)} of {filtered.length}
            </span>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setCurrentPage(p => Math.max(1, p - 1))}
              disabled={currentPage <= 1}
              className="px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 disabled:opacity-40 disabled:cursor-not-allowed font-medium transition-colors"
            >
              Previous
            </button>
            <span className="px-2 font-medium text-slate-700">
              Page {currentPage} of {totalPages}
            </span>
            <button
              type="button"
              onClick={() => setCurrentPage(p => Math.min(totalPages, p + 1))}
              disabled={currentPage >= totalPages}
              className="px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 disabled:opacity-40 disabled:cursor-not-allowed font-medium transition-colors"
            >
              Next
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

// ─── Toggle Row ──────────────────────────────────────────────────────────────

function ToggleRow({
  id,
  label,
  desc,
  enabled,
  onChange,
  disabled = false,
}: {
  id?: string;
  label: string;
  desc: string;
  enabled: boolean;
  onChange?: (next: boolean) => void;
  disabled?: boolean;
}) {
  const inputId = id || `toggle-${label.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
  return (
    <div className={`flex items-center justify-between gap-4 p-4 border border-slate-100 rounded-xl ${disabled ? "opacity-70 bg-slate-50/60" : ""}`}>
      <div className="min-w-0">
        <label htmlFor={inputId} className="block text-sm font-medium text-slate-800 cursor-pointer">{label}</label>
        <p className="text-xs text-slate-500 mt-0.5">{desc}</p>
      </div>
      <button
        id={inputId}
        type="button"
        role="switch"
        aria-checked={enabled}
        aria-label={label}
        disabled={disabled}
        onClick={() => { if (!disabled && onChange) onChange(!enabled); }}
        className={`w-11 h-6 rounded-full transition-colors shrink-0 relative ${enabled ? "bg-indigo-500" : "bg-slate-200"} ${disabled ? "cursor-not-allowed" : "cursor-pointer"}`}
      >
        <div className={`absolute top-1 w-4 h-4 bg-white rounded-full shadow transition-transform ${enabled ? "translate-x-6" : "translate-x-1"}`} />
      </button>
    </div>
  );
}

// ─── Settings Page ────────────────────────────────────────────────────────────

type SettingsSection = "Company Profile" | "User Profile" | "Appearance" | "Notifications" | "AI Preferences" | "Security";

const SETTINGS_SECTIONS: SettingsSection[] = [
  "Company Profile",
  "User Profile",
  "Appearance",
  "Notifications",
  "AI Preferences",
  "Security",
];

const ACCENT_PALETTE = [
  { hex: "#4f46e5", name: "Indigo" },
  { hex: "#8b5cf6", name: "Violet" },
  { hex: "#06b6d4", name: "Cyan" },
  { hex: "#10b981", name: "Emerald" },
  { hex: "#f59e0b", name: "Amber" },
  { hex: "#ef4444", name: "Rose" },
];

function SettingsPage({
  user,
  initialSettings,
  onUserUpdated,
  onSettingsUpdated,
}: {
  user?: UserSession | null;
  initialSettings?: UserSettings | null;
  onUserUpdated?: (u: UserSession) => void;
  onSettingsUpdated?: (s: UserSettings) => void;
}) {
  const [activeSection, setActiveSection] = useState<SettingsSection>("Company Profile");
  const [loading, setLoading] = useState(!initialSettings);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saveSuccess, setSaveSuccess] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [schemaReady, setSchemaReady] = useState(initialSettings?.settings_schema_ready ?? true);
  const [migrationNotice, setMigrationNotice] = useState<string | null>(initialSettings?.migration_notice || null);

  // Company Profile form state
  const [company, setCompany] = useState(initialSettings?.company ?? user?.company ?? "");
  const [bizType, setBizType] = useState(initialSettings?.biz_type ?? user?.biz_type ?? "Business Operations");
  const [website, setWebsite] = useState(initialSettings?.website ?? "");
  const [country, setCountry] = useState(initialSettings?.country ?? "India");

  // User Profile form state
  const [fullName, setFullName] = useState(initialSettings?.name ?? user?.name ?? "");
  const [jobTitle, setJobTitle] = useState(initialSettings?.job_title ?? "");
  const [phone, setPhone] = useState(initialSettings?.phone ?? "");

  // Appearance state
  const [theme, setTheme] = useState<"light" | "dark" | "system">(initialSettings?.theme ?? "light");
  const [accentColor, setAccentColor] = useState(initialSettings?.accent_color ?? "#4f46e5");
  const [compactMode, setCompactMode] = useState(initialSettings?.compact_mode ?? false);

  // Notification preferences state
  const [notifyInventoryAlerts, setNotifyInventoryAlerts] = useState(initialSettings?.notify_inventory_alerts ?? true);
  const [notifyInvoiceEvents, setNotifyInvoiceEvents] = useState(initialSettings?.notify_invoice_events ?? true);
  const [notifyAiInsights, setNotifyAiInsights] = useState(initialSettings?.notify_ai_insights ?? true);

  // AI & Workspace Preferences state
  const [aiProactiveInsights, setAiProactiveInsights] = useState(initialSettings?.ai_proactive_insights ?? true);
  const [aiActionSuggestions, setAiActionSuggestions] = useState(initialSettings?.ai_action_suggestions ?? true);
  const [defaultPageSize, setDefaultPageSize] = useState<10 | 25 | 50 | 100>(initialSettings?.default_page_size ?? 10);

  const hydrateFromSettings = (s: UserSettings) => {
    setCompany(s.company ?? "");
    setBizType(s.biz_type ?? "Business Operations");
    setWebsite(s.website ?? "");
    setCountry(s.country ?? "India");
    setFullName(s.name ?? "");
    setJobTitle(s.job_title ?? "");
    setPhone(s.phone ?? "");
    setTheme(s.theme || "light");
    setAccentColor(s.accent_color || "#4f46e5");
    setCompactMode(Boolean(s.compact_mode));
    setNotifyInventoryAlerts(Boolean(s.notify_inventory_alerts));
    setNotifyInvoiceEvents(Boolean(s.notify_invoice_events));
    setNotifyAiInsights(Boolean(s.notify_ai_insights));
    setAiProactiveInsights(Boolean(s.ai_proactive_insights));
    setAiActionSuggestions(Boolean(s.ai_action_suggestions));
    setDefaultPageSize(([10, 25, 50, 100].includes(s.default_page_size) ? s.default_page_size : 10) as 10 | 25 | 50 | 100);
    setSchemaReady(s.settings_schema_ready !== false);
    setMigrationNotice(s.migration_notice || null);
  };

  const fetchSettings = () => {
    setLoading(true);
    setLoadError(null);
    api.getSettings()
      .then(data => {
        hydrateFromSettings(data);
        applyAppearanceToDocument(data.theme, data.accent_color, data.compact_mode);
        onSettingsUpdated?.(data);
        if (data.user) {
          onUserUpdated?.(data.user);
        }
      })
      .catch((err: any) => {
        setLoadError(err?.message || "Failed to load persisted settings.");
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    fetchSettings();
  }, []);

  const persistSection = async (
    payload: UserSettingsUpdatePayload,
    successText: string
  ) => {
    setSaveError(null);
    setSaveSuccess(null);
    setIsSaving(true);
    try {
      const updated = await api.updateSettings(payload);
      hydrateFromSettings(updated);
      applyAppearanceToDocument(updated.theme, updated.accent_color, updated.compact_mode);
      onSettingsUpdated?.(updated);
      if (updated.user) {
        onUserUpdated?.(updated.user);
      } else if (user) {
        onUserUpdated?.({
          ...user,
          name: updated.name,
          company: updated.company,
          biz_type: updated.biz_type,
        });
      }
      setSaveSuccess(successText);
    } catch (err: any) {
      setSaveError(err?.message || "Failed to save settings to database.");
    } finally {
      setIsSaving(false);
    }
  };

  const handleSaveCompany = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!company.trim()) {
      setSaveError("Company name is required.");
      return;
    }
    const cleanWeb = website.trim();
    if (cleanWeb && !/^(https?:\/\/)?[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(\/.*)?$/.test(cleanWeb)) {
      setSaveError("Enter a valid website domain or URL (e.g., https://acme.example.com).");
      return;
    }
    await persistSection(
      {
        section: "company",
        company: company.trim(),
        biz_type: bizType.trim() || "Business Operations",
        website: cleanWeb,
        country: country.trim() || "India",
      },
      "Company profile saved to database."
    );
  };

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!fullName.trim()) {
      setSaveError("Full name is required.");
      return;
    }
    const cleanPhone = phone.trim();
    if (cleanPhone && !/^[0-9+\-\s()]{7,20}$/.test(cleanPhone)) {
      setSaveError("Phone number must be 7–20 digits/characters.");
      return;
    }
    await persistSection(
      {
        section: "profile",
        name: fullName.trim(),
        job_title: jobTitle.trim(),
        phone: cleanPhone,
      },
      "User profile saved to database."
    );
  };

  const handleSaveAppearance = async (e: React.FormEvent) => {
    e.preventDefault();
    await persistSection(
      {
        section: "appearance",
        theme,
        accent_color: accentColor,
        compact_mode: compactMode,
      },
      "Appearance preferences saved to database."
    );
  };

  const handleSaveNotifications = async (e: React.FormEvent) => {
    e.preventDefault();
    await persistSection(
      {
        section: "notifications",
        notify_inventory_alerts: notifyInventoryAlerts,
        notify_invoice_events: notifyInvoiceEvents,
        notify_ai_insights: notifyAiInsights,
      },
      "Notification preferences saved to database."
    );
  };

  const handleSaveAI = async (e: React.FormEvent) => {
    e.preventDefault();
    await persistSection(
      {
        section: "ai",
        ai_proactive_insights: aiProactiveInsights,
        ai_action_suggestions: aiActionSuggestions,
        default_page_size: defaultPageSize,
      },
      "AI and workspace preferences saved to database."
    );
  };

  return (
    <div className="flex flex-col md:flex-row gap-5">
      <nav aria-label="Settings sections" className="w-full md:w-56 shrink-0 bg-white rounded-2xl border border-slate-100 shadow-sm p-3 h-fit">
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-1 gap-1">
          {SETTINGS_SECTIONS.map(s => (
            <button
              key={s}
              type="button"
              onClick={() => { setActiveSection(s); setSaveSuccess(null); setSaveError(null); }}
              className={`w-full text-left px-3 py-2.5 rounded-xl text-sm transition-colors cursor-pointer ${activeSection === s ? "bg-indigo-50 text-indigo-700 font-semibold" : "text-slate-600 hover:bg-slate-50"}`}
            >
              {s}
            </button>
          ))}
        </div>
      </nav>

      <div className="flex-1 min-w-0 bg-white rounded-2xl border border-slate-100 shadow-sm p-5 sm:p-6">
        <div className="flex items-center justify-between gap-3 mb-5">
          <h2 className="text-base font-semibold text-slate-800">{activeSection}</h2>
          <button
            type="button"
            onClick={fetchSettings}
            disabled={loading || isSaving}
            className="text-xs px-3 py-1.5 rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-50 flex items-center gap-1.5 disabled:opacity-50 cursor-pointer"
          >
            <RefreshCw size={12} className={loading ? "animate-spin" : ""} aria-hidden="true" />
            Reload
          </button>
        </div>

        <ErrorBanner message={loadError} onRetry={fetchSettings} onDismiss={() => setLoadError(null)} />

        {!schemaReady && (
          <div role="alert" className="mb-5 p-3.5 rounded-xl bg-amber-50 border border-amber-200 text-amber-800 text-xs flex items-start gap-2.5">
            <AlertTriangle size={16} className="shrink-0 mt-0.5 text-amber-600" aria-hidden="true" />
            <div>
              <p className="font-semibold">Settings storage schema pending migration</p>
              <p className="mt-0.5">{migrationNotice || "Apply database migration 010 to persist extended workspace settings."}</p>
            </div>
          </div>
        )}

        {saveError && (
          <div role="alert" className="mb-4 p-3 bg-rose-50 border border-rose-200 text-rose-700 rounded-xl text-xs flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <AlertTriangle size={14} className="shrink-0" aria-hidden="true" />
              <span>{saveError}</span>
            </div>
            <button type="button" aria-label="Dismiss save error" onClick={() => setSaveError(null)} className="text-rose-500 hover:text-rose-700"><X size={14} aria-hidden="true" /></button>
          </div>
        )}

        {saveSuccess && (
          <div role="status" aria-live="polite" className="mb-4 p-3 bg-emerald-50 border border-emerald-200 text-emerald-700 rounded-xl text-xs flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <CheckCircle size={14} className="shrink-0" aria-hidden="true" />
              <span>{saveSuccess}</span>
            </div>
            <button type="button" aria-label="Dismiss save notice" onClick={() => setSaveSuccess(null)} className="text-emerald-600 hover:text-emerald-800"><X size={14} aria-hidden="true" /></button>
          </div>
        )}

        {loading ? (
          <div className="py-12 flex flex-col items-center justify-center text-slate-400">
            <RefreshCw size={22} className="animate-spin text-indigo-500 mb-2" aria-hidden="true" />
            <p className="text-xs">Loading settings from database...</p>
          </div>
        ) : (
          <>
            {activeSection === "Company Profile" && (
              <form onSubmit={handleSaveCompany} className="space-y-5 max-w-lg">
                <div className="flex items-center gap-4 sm:gap-5 p-4 bg-slate-50 rounded-2xl">
                  <div className="w-14 h-14 sm:w-16 sm:h-16 rounded-2xl bg-gradient-to-br from-indigo-400 to-violet-500 flex items-center justify-center text-white text-lg sm:text-xl font-bold shrink-0">
                    {getInitials(company || fullName || "OP")}
                  </div>
                  <div className="min-w-0">
                    <p className="font-semibold text-slate-800 truncate">{company || "Operations Workspace"}</p>
                    <p className="text-sm text-slate-500 truncate">{bizType || "Business Operations"}</p>
                    <p className="text-xs text-slate-400 mt-0.5 truncate">{website || "No website configured"}</p>
                  </div>
                </div>
                <div>
                  <label htmlFor="settings-company-name" className="block text-sm font-medium text-slate-700 mb-1.5">Company Name *</label>
                  <input
                    id="settings-company-name"
                    required
                    value={company}
                    onChange={e => setCompany(e.target.value)}
                    placeholder="Your company name"
                    className="w-full border border-slate-200 rounded-xl px-4 py-2.5 text-sm text-slate-700 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 focus:border-indigo-300"
                  />
                </div>
                <div>
                  <label htmlFor="settings-biz-type" className="block text-sm font-medium text-slate-700 mb-1.5">Business Type</label>
                  <input
                    id="settings-biz-type"
                    value={bizType}
                    onChange={e => setBizType(e.target.value)}
                    placeholder="e.g. SaaS, Retail, Consulting"
                    className="w-full border border-slate-200 rounded-xl px-4 py-2.5 text-sm text-slate-700 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 focus:border-indigo-300"
                  />
                </div>
                <div>
                  <label htmlFor="settings-website" className="block text-sm font-medium text-slate-700 mb-1.5">Website</label>
                  <input
                    id="settings-website"
                    value={website}
                    onChange={e => setWebsite(e.target.value)}
                    placeholder="https://example.com"
                    className="w-full border border-slate-200 rounded-xl px-4 py-2.5 text-sm text-slate-700 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 focus:border-indigo-300"
                  />
                </div>
                <div>
                  <label htmlFor="settings-country" className="block text-sm font-medium text-slate-700 mb-1.5">Country</label>
                  <input
                    id="settings-country"
                    value={country}
                    onChange={e => setCountry(e.target.value)}
                    placeholder="India"
                    className="w-full border border-slate-200 rounded-xl px-4 py-2.5 text-sm text-slate-700 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 focus:border-indigo-300"
                  />
                </div>
                <GradientButton type="submit" disabled={isSaving}>
                  {isSaving ? <RefreshCw size={14} className="animate-spin" aria-hidden="true" /> : <CheckCircle size={14} aria-hidden="true" />}
                  {isSaving ? "Saving Changes..." : "Save Company Profile"}
                </GradientButton>
              </form>
            )}

            {activeSection === "User Profile" && (
              <form onSubmit={handleSaveProfile} className="space-y-4 max-w-lg">
                <div>
                  <label htmlFor="settings-user-name" className="block text-sm font-medium text-slate-700 mb-1.5">Full Name *</label>
                  <input
                    id="settings-user-name"
                    required
                    value={fullName}
                    onChange={e => setFullName(e.target.value)}
                    className="w-full border border-slate-200 rounded-xl px-4 py-2.5 text-sm text-slate-700 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 focus:border-indigo-300"
                  />
                </div>
                <div>
                  <label htmlFor="settings-user-email" className="block text-sm font-medium text-slate-700 mb-1.5">Account Email (Read-only)</label>
                  <input
                    id="settings-user-email"
                    readOnly
                    disabled
                    value={user?.email || ""}
                    className="w-full border border-slate-200 rounded-xl px-4 py-2.5 text-sm text-slate-500 bg-slate-50 cursor-not-allowed"
                  />
                </div>
                <div>
                  <label htmlFor="settings-job-title" className="block text-sm font-medium text-slate-700 mb-1.5">Job Title / Role</label>
                  <input
                    id="settings-job-title"
                    value={jobTitle}
                    onChange={e => setJobTitle(e.target.value)}
                    placeholder="e.g. Operations Director"
                    className="w-full border border-slate-200 rounded-xl px-4 py-2.5 text-sm text-slate-700 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 focus:border-indigo-300"
                  />
                </div>
                <div>
                  <label htmlFor="settings-phone" className="block text-sm font-medium text-slate-700 mb-1.5">Phone Number</label>
                  <input
                    id="settings-phone"
                    type="tel"
                    value={phone}
                    onChange={e => setPhone(e.target.value)}
                    placeholder="+91 98765 43210"
                    className="w-full border border-slate-200 rounded-xl px-4 py-2.5 text-sm text-slate-700 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 focus:border-indigo-300"
                  />
                </div>
                <GradientButton type="submit" disabled={isSaving}>
                  {isSaving ? <RefreshCw size={14} className="animate-spin" aria-hidden="true" /> : <CheckCircle size={14} aria-hidden="true" />}
                  {isSaving ? "Saving Profile..." : "Save Profile"}
                </GradientButton>
              </form>
            )}

            {activeSection === "Appearance" && (
              <form onSubmit={handleSaveAppearance} className="space-y-5 max-w-lg">
                <div>
                  <p className="text-sm font-medium text-slate-700 mb-3">Theme Mode</p>
                  <div className="grid grid-cols-3 gap-3">
                    {([
                      { id: "light", label: "Light", Icon: Sun },
                      { id: "dark", label: "Dark", Icon: Moon },
                      { id: "system", label: "System", Icon: Cpu },
                    ] as const).map(({ id, label, Icon }) => {
                      const active = theme === id;
                      return (
                        <button
                          key={id}
                          type="button"
                          aria-pressed={active}
                          onClick={() => {
                            setTheme(id);
                            applyAppearanceToDocument(id, accentColor, compactMode);
                          }}
                          className={`flex flex-col items-center gap-2 p-4 rounded-xl border text-sm font-medium transition-all cursor-pointer ${active ? "border-indigo-500 bg-indigo-50 text-indigo-700 ring-2 ring-indigo-500/20" : "border-slate-200 text-slate-600 hover:bg-slate-50"}`}
                        >
                          <Icon size={18} aria-hidden="true" />
                          {label}
                        </button>
                      );
                    })}
                  </div>
                </div>
                <div>
                  <p className="text-sm font-medium text-slate-700 mb-3">Accent Color</p>
                  <div className="flex flex-wrap gap-3">
                    {ACCENT_PALETTE.map(({ hex, name }) => {
                      const active = accentColor.toLowerCase() === hex.toLowerCase();
                      return (
                        <button
                          key={hex}
                          type="button"
                          aria-label={`Accent color ${name}`}
                          aria-pressed={active}
                          onClick={() => {
                            setAccentColor(hex);
                            applyAppearanceToDocument(theme, hex, compactMode);
                          }}
                          className={`w-9 h-9 rounded-full border-2 shadow cursor-pointer transition-transform ${active ? "border-slate-900 scale-110 ring-2 ring-offset-2 ring-indigo-500" : "border-white hover:scale-105"}`}
                          style={{ background: hex }}
                        />
                      );
                    })}
                  </div>
                </div>
                <ToggleRow
                  id="settings-compact-mode"
                  label="Compact Table Layout"
                  desc="Use tighter vertical padding in Customers, Inventory, Invoices, and Employees tables."
                  enabled={compactMode}
                  onChange={(next) => {
                    setCompactMode(next);
                    applyAppearanceToDocument(theme, accentColor, next);
                  }}
                />
                <GradientButton type="submit" disabled={isSaving}>
                  {isSaving ? <RefreshCw size={14} className="animate-spin" aria-hidden="true" /> : <CheckCircle size={14} aria-hidden="true" />}
                  {isSaving ? "Saving Appearance..." : "Save Appearance"}
                </GradientButton>
              </form>
            )}

            {activeSection === "Notifications" && (
              <form onSubmit={handleSaveNotifications} className="space-y-4 max-w-lg">
                <ToggleRow
                  id="settings-notify-inventory"
                  label="Inventory & Stock Alerts"
                  desc="Create alerts when new low-stock products or inventory threshold events occur."
                  enabled={notifyInventoryAlerts}
                  onChange={setNotifyInventoryAlerts}
                />
                <ToggleRow
                  id="settings-notify-invoices"
                  label="Invoice & Payment Notifications"
                  desc="Create alerts when invoices are issued, paid, or marked overdue."
                  enabled={notifyInvoiceEvents}
                  onChange={setNotifyInvoiceEvents}
                />
                <ToggleRow
                  id="settings-notify-ai"
                  label="AI Insights & Action Alerts"
                  desc="Create notifications from proactive AI insight scans and high-risk alerts."
                  enabled={notifyAiInsights}
                  onChange={setNotifyAiInsights}
                />
                <GradientButton type="submit" disabled={isSaving}>
                  {isSaving ? <RefreshCw size={14} className="animate-spin" aria-hidden="true" /> : <CheckCircle size={14} aria-hidden="true" />}
                  {isSaving ? "Saving Notifications..." : "Save Notification Preferences"}
                </GradientButton>
              </form>
            )}

            {activeSection === "AI Preferences" && (
              <form onSubmit={handleSaveAI} className="space-y-4 max-w-lg">
                <ToggleRow
                  id="settings-ai-proactive"
                  label="Proactive AI Insights"
                  desc="Automatically compute and surface ML/operational insights on your dashboard."
                  enabled={aiProactiveInsights}
                  onChange={setAiProactiveInsights}
                />
                <ToggleRow
                  id="settings-ai-actions"
                  label="AI Action Suggestions"
                  desc="Generate prioritized recommendations in Action Center from your business records."
                  enabled={aiActionSuggestions}
                  onChange={setAiActionSuggestions}
                />
                <div>
                  <label htmlFor="settings-default-page-size" className="block text-sm font-medium text-slate-700 mb-1.5">Default Table Page Size</label>
                  <select
                    id="settings-default-page-size"
                    value={defaultPageSize}
                    onChange={e => setDefaultPageSize(Number(e.target.value) as 10 | 25 | 50 | 100)}
                    className="w-full border border-slate-200 rounded-xl px-4 py-2.5 text-sm text-slate-700 bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
                  >
                    <option value={10}>10 rows per page</option>
                    <option value={25}>25 rows per page</option>
                    <option value={50}>50 rows per page</option>
                    <option value={100}>100 rows per page</option>
                  </select>
                </div>
                <GradientButton type="submit" disabled={isSaving}>
                  {isSaving ? <RefreshCw size={14} className="animate-spin" aria-hidden="true" /> : <CheckCircle size={14} aria-hidden="true" />}
                  {isSaving ? "Saving AI Preferences..." : "Save AI & App Preferences"}
                </GradientButton>
              </form>
            )}

            {activeSection === "Security" && (
              <div className="space-y-4 max-w-lg">
                <div className="p-4 rounded-xl bg-slate-50 border border-slate-100 space-y-2.5 text-xs">
                  <p className="text-sm font-semibold text-slate-800">Active Session Security Policy</p>
                  <div className="flex justify-between gap-3 text-slate-600">
                    <span>Authentication Cookie</span>
                    <span className="font-semibold text-emerald-700">HttpOnly · SameSite=Lax</span>
                  </div>
                  <div className="flex justify-between gap-3 text-slate-600">
                    <span>CSRF Protection</span>
                    <span className="font-semibold text-emerald-700">Double-Submit Header Verified</span>
                  </div>
                  <div className="flex justify-between gap-3 text-slate-600">
                    <span>Session Timeouts</span>
                    <span className="font-semibold text-slate-800">30m Idle · 7d Max Lifetime</span>
                  </div>
                </div>
                <ToggleRow
                  id="settings-sec-2fa"
                  label="Two-Factor Authentication (Unavailable)"
                  desc="TOTP enrollment is not enabled in this workspace release."
                  enabled={false}
                  disabled={true}
                />
                <ToggleRow
                  id="settings-sec-sso"
                  label="Enterprise Single Sign-On (Unavailable)"
                  desc="SAML / OIDC identity federation is not enabled in this workspace release."
                  enabled={false}
                  disabled={true}
                />
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}

// ─── Profile Page ─────────────────────────────────────────────────────────────

function ProfilePage({
  setPage,
  user,
  userSettings,
}: {
  setPage: (p: Page) => void;
  user: UserSession | null;
  userSettings?: UserSettings | null;
}) {
  const displayName = userSettings?.name || user?.name || "User";
  const displayEmail = userSettings?.email || user?.email || "";
  const displayCompany = userSettings?.company || user?.company || "Operations Workspace";
  const displayRole = userSettings?.job_title || user?.biz_type || "Operations Lead";
  const [activity, setActivity] = useState<DashboardActivity[]>([]);

  useEffect(() => {
    api.getDashboardActivity().then(data => setActivity(data)).catch(() => { });
  }, []);

  return (
    <div className="max-w-4xl space-y-5">
      <div className="bg-white rounded-2xl border border-slate-100 shadow-sm overflow-hidden">
        <div className="h-28 bg-gradient-to-r from-indigo-500 to-violet-600" />
        <div className="px-5 sm:px-6 pb-6">
          <div className="flex flex-wrap items-end justify-between gap-3 -mt-10 mb-5">
            <div className="w-20 h-20 rounded-2xl bg-gradient-to-br from-indigo-400 to-violet-500 flex items-center justify-center text-white text-2xl font-bold border-4 border-white shadow-lg">
              {getInitials(displayName)}
            </div>
            <div className="flex gap-2 mt-2">
              <GradientButton variant="outline" size="sm" onClick={() => setPage("settings")}><Edit2 size={13} aria-hidden="true" />Account Settings</GradientButton>
            </div>
          </div>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <h2 className="text-lg font-bold text-slate-800">{displayName}</h2>
              <p className="text-slate-500 text-sm">{displayRole} · {displayCompany}</p>
              <div className="flex flex-wrap items-center gap-4 mt-3">
                {displayEmail && <span className="flex items-center gap-1.5 text-xs text-slate-500"><Mail size={12} aria-hidden="true" />{displayEmail}</span>}
                {userSettings?.phone && <span className="flex items-center gap-1.5 text-xs text-slate-500"><Phone size={12} aria-hidden="true" />{userSettings.phone}</span>}
                <span className="flex items-center gap-1.5 text-xs text-slate-500"><Shield size={12} aria-hidden="true" />Verified Account</span>
              </div>
            </div>
            <Badge label="Active Workspace" variant="info" />
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <div className="lg:col-span-2 grid grid-cols-1 sm:grid-cols-3 gap-4">
          {[
            { label: "Account Status", value: "Active", icon: CheckCircle, color: "bg-indigo-100 text-indigo-600" },
            { label: "Data Isolation", value: "Verified", icon: Shield, color: "bg-violet-100 text-violet-600" },
            { label: "AI Copilot", value: "Online", icon: Bot, color: "bg-emerald-100 text-emerald-600" },
          ].map(({ label, value, icon: Icon, color }) => (
            <div key={label} className="bg-white rounded-2xl p-5 border border-slate-100 shadow-sm text-center">
              <div className={`w-10 h-10 rounded-xl ${color} flex items-center justify-center mx-auto mb-3`}>
                <Icon size={18} aria-hidden="true" />
              </div>
              <p className="text-lg font-bold text-slate-800">{value}</p>
              <p className="text-xs text-slate-500 mt-1">{label}</p>
            </div>
          ))}
          <div className="sm:col-span-3 bg-white rounded-2xl p-5 border border-slate-100 shadow-sm">
            <h3 className="text-sm font-semibold text-slate-800 mb-4">Recent Workspace Activity</h3>
            <div className="space-y-4">
              {activity.length > 0 ? (
                activity.map(({ text, time, color }, i) => (
                  <div key={i} className="flex items-center gap-3">
                    <div className="w-8 h-8 rounded-full bg-slate-50 flex items-center justify-center shrink-0">
                      <Activity size={14} className={color} aria-hidden="true" />
                    </div>
                    <div className="flex-1 min-w-0">
                      <p className="text-xs font-medium text-slate-700">{text}</p>
                      <p className="text-xs text-slate-400">{time}</p>
                    </div>
                  </div>
                ))
              ) : (
                <div className="py-8 text-center text-slate-400">
                  <Activity size={24} className="mx-auto mb-2 text-slate-300" aria-hidden="true" />
                  <p className="text-xs font-medium text-slate-600">No recent activity logged</p>
                  <p className="text-[11px] text-slate-400 mt-0.5">Operational events and audit logs will appear here.</p>
                </div>
              )}
            </div>
          </div>
        </div>

        <div className="space-y-4">
          <div className="bg-white rounded-2xl p-5 border border-slate-100 shadow-sm">
            <h3 className="text-sm font-semibold text-slate-800 mb-4">Security</h3>
            <div className="space-y-3">
              {[
                { label: "HttpOnly Session Cookie", status: true, icon: Shield },
                { label: "CSRF Token Binding", status: true, icon: Lock },
                { label: "Workspace Scope", value: user?.id ? `Tenant #${user.id}` : "Private", icon: Cpu },
              ].map(({ label, status, value, icon: Icon }) => (
                <div key={label} className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2.5">
                    <Icon size={13} className="text-slate-400" aria-hidden="true" />
                    <span className="text-xs text-slate-600">{label}</span>
                  </div>
                  {value ? <span className="text-xs font-semibold text-slate-700">{value}</span> : (
                    <CheckCircle size={14} aria-hidden="true" className={status ? "text-emerald-500" : "text-slate-300"} />
                  )}
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

// ─── Pricing & Billing Page ───────────────────────────────────────────────────

function PricingPage() {
  const [annual, setAnnual] = useState(true);
  const [empCount, setEmpCount] = useState<number>(0);

  useEffect(() => {
    api.getEmployees().then(list => setEmpCount(list.length)).catch(() => { });
  }, []);

  return (
    <div className="max-w-5xl space-y-6">
      <div className="bg-gradient-to-r from-indigo-500 to-violet-600 rounded-2xl p-5 sm:p-6 text-white">
        <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4">
          <div>
            <Badge label="Workspace Plan" variant="default" />
            <h2 className="text-2xl font-bold mt-2">Standard Operations Tier</h2>
            <p className="text-indigo-200 text-sm mt-1">Plan pricing catalog · Live tenant usage tracked below</p>
          </div>
          <div className="sm:text-right">
            <p className="text-3xl font-extrabold">$99<span className="text-lg font-normal opacity-80">/mo</span></p>
            <p className="text-indigo-200 text-xs mt-1">$1,188/yr reference tier</p>
          </div>
        </div>
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mt-6">
          {[
            { label: "AI Copilot", value: "Active" },
            { label: "Team Members", value: `${empCount}` },
            { label: "Tenant Isolation", value: "Enforced" },
            { label: "Session Policy", value: "Server-Verified" },
          ].map(({ label, value }) => (
            <div key={label} className="bg-white/10 rounded-xl p-3">
              <p className="text-xs text-indigo-200">{label}</p>
              <p className="text-sm font-semibold mt-1">{value}</p>
            </div>
          ))}
        </div>
      </div>

      <div>
        <div className="flex flex-wrap items-center justify-between gap-3 mb-5">
          <h2 className="text-sm font-semibold text-slate-800">Available Plans</h2>
          <div className="flex items-center gap-3">
            <span className={`text-sm font-medium ${!annual ? "text-slate-800" : "text-slate-400"}`}>Monthly</span>
            <button
              type="button"
              role="switch"
              aria-checked={annual}
              aria-label="Toggle annual billing preview"
              onClick={() => setAnnual(!annual)}
              className={`w-11 h-6 rounded-full transition-colors relative cursor-pointer ${annual ? "bg-indigo-500" : "bg-slate-200"}`}
            >
              <div className={`absolute top-1 w-4 h-4 bg-white rounded-full shadow transition-transform ${annual ? "translate-x-6" : "translate-x-1"}`} />
            </button>
            <span className={`text-sm font-medium ${annual ? "text-slate-800" : "text-slate-400"}`}>Annual <span className="text-emerald-600">-20%</span></span>
          </div>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
          {[
            { name: "Starter", price: annual ? 39 : 49, current: false, features: ["3 users", "AI Copilot (100 queries/mo)", "Core modules", "Email support"] },
            { name: "Pro", price: annual ? 99 : 129, current: true, features: ["15 users", "AI Copilot unlimited", "All modules + analytics", "Priority support", "Custom integrations"] },
            { name: "Enterprise", price: annual ? 299 : 379, current: false, features: ["Unlimited users", "Dedicated AI model", "Multi-business", "Dedicated CSM", "SLA & SSO"] },
          ].map(({ name, price, current, features }) => (
            <div key={name} className={`rounded-2xl p-6 border ${current ? "border-indigo-200 bg-indigo-50" : "border-slate-200 bg-white"}`}>
              {current && <Badge label="Current Plan" variant="info" />}
              <h3 className="text-base font-bold text-slate-800 mt-3 mb-1">{name}</h3>
              <p className="text-3xl font-extrabold text-slate-900 mb-4">${price}<span className="text-sm font-normal text-slate-500">/mo</span></p>
              <ul className="space-y-2 mb-6">
                {features.map(f => (
                  <li key={f} className="flex items-center gap-2 text-xs text-slate-600">
                    <CheckCircle size={12} className="text-emerald-500 shrink-0" aria-hidden="true" />
                    {f}
                  </li>
                ))}
              </ul>
              {current ? (
                <button type="button" disabled className="w-full py-2.5 rounded-xl text-sm font-medium border border-indigo-200 text-indigo-600 bg-white cursor-default">Current Plan</button>
              ) : (
                <button
                  type="button"
                  disabled
                  title="Self-service subscription changes are disabled in this workspace"
                  className="w-full py-2.5 rounded-xl text-sm font-medium border border-slate-200 text-slate-400 bg-slate-50 cursor-not-allowed"
                >
                  Self-Serve Billing Unavailable
                </button>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

// ─── Design System Page ───────────────────────────────────────────────────────

function DesignSystemPage() {
  return (
    <div className="max-w-5xl space-y-8">
      <section className="bg-white rounded-2xl p-5 sm:p-6 border border-slate-100 shadow-sm">
        <h2 className="text-sm font-semibold text-slate-800 mb-5 flex items-center gap-2"><Palette size={15} className="text-indigo-500" aria-hidden="true" />Color Palette</h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          {[
            { name: "Primary Scale", colors: [{ name: "Indigo 500", hex: "#4f46e5" }, { name: "Indigo 600", hex: "#4338ca" }, { name: "Violet 500", hex: "#8b5cf6" }, { name: "Violet 600", hex: "#7c3aed" }] },
            { name: "Semantic", colors: [{ name: "Success", hex: "#10b981" }, { name: "Warning", hex: "#f59e0b" }, { name: "Error", hex: "#ef4444" }, { name: "Info", hex: "#06b6d4" }] },
            { name: "Neutrals", colors: [{ name: "Slate 900", hex: "#0f172a" }, { name: "Slate 600", hex: "#475569" }, { name: "Slate 300", hex: "#cbd5e1" }, { name: "Slate 50", hex: "#f8fafc" }] },
            { name: "Gradients", colors: [{ name: "Brand", hex: "linear-gradient(135deg, #4f46e5, #8b5cf6)" }, { name: "Success", hex: "linear-gradient(135deg, #10b981, #06b6d4)" }, { name: "Warm", hex: "linear-gradient(135deg, #f59e0b, #ef4444)" }, { name: "Cool", hex: "linear-gradient(135deg, #06b6d4, #4f46e5)" }] },
          ].map(({ name, colors }) => (
            <div key={name}>
              <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-3">{name}</p>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                {colors.map(({ name: cname, hex }) => (
                  <div key={cname}>
                    <div className="h-12 rounded-xl mb-1.5" style={{ background: hex }} />
                    <p className="text-xs text-slate-600 text-center truncate">{cname}</p>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

// ─── Inactivity Warning Modal (SEC-11) ───────────────────────────────────────

function InactivityWarningModal({
  remainingSeconds,
  onExtend,
  onLogout,
  isExtending,
}: {
  remainingSeconds: number;
  onExtend: () => void;
  onLogout: () => void;
  isExtending: boolean;
}) {
  const extendBtnRef = useRef<HTMLButtonElement>(null);
  const mins = Math.floor(remainingSeconds / 60);
  const secs = remainingSeconds % 60;
  const timeFormatted = `${mins}:${secs < 10 ? "0" : ""}${secs}`;

  useEffect(() => {
    extendBtnRef.current?.focus();
  }, []);

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="inactivity-warning-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4 animate-fadeIn"
    >
      <div className="bg-slate-900 border border-amber-500/40 rounded-2xl p-6 max-w-md w-full shadow-2xl text-white">
        <div className="flex items-center gap-3 text-amber-400 mb-4">
          <div className="w-10 h-10 rounded-xl bg-amber-500/20 flex items-center justify-center shrink-0">
            <Clock size={22} className="animate-pulse text-amber-400" />
          </div>
          <div>
            <h3 id="inactivity-warning-title" className="font-semibold text-base text-white">
              Session Inactivity Warning
            </h3>
            <p className="text-xs text-amber-400/80">Automatic logout pending</p>
          </div>
        </div>
        <p className="text-sm text-slate-300 mb-4 leading-relaxed">
          You have been inactive. For security and compliance, your business session will automatically expire in:
        </p>
        <div className="text-center py-3 bg-slate-800/80 rounded-xl border border-white/5 mb-6">
          <span className="text-3xl font-mono font-bold text-amber-400 tracking-wider">
            {timeFormatted}
          </span>
        </div>
        <div className="flex gap-3">
          <button
            type="button"
            onClick={onLogout}
            className="flex-1 px-4 py-2.5 rounded-xl border border-white/10 text-sm font-medium text-slate-300 hover:bg-white/5 transition-colors"
          >
            Sign Out Now
          </button>
          <button
            ref={extendBtnRef}
            type="button"
            onClick={onExtend}
            disabled={isExtending}
            className="flex-1 px-4 py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-sm font-medium text-white shadow-lg shadow-indigo-600/30 transition-all flex items-center justify-center gap-2"
          >
            {isExtending ? <RefreshCw size={16} className="animate-spin" /> : null}
            Stay Signed In
          </button>
        </div>
      </div>
    </div>
  );
}

// ─── Root App Component ───────────────────────────────────────────────────────

export default function App() {
  const [currentUser, setCurrentUser] = useState<UserSession | null>(null);
  const [userSettings, setUserSettings] = useState<UserSettings | null>(null);
  const [isAuthChecking, setIsAuthChecking] = useState<boolean>(true);
  const [loginNotice, setLoginNotice] = useState<string | null>(null);
  const [loginEmail, setLoginEmail] = useState<string>("");
  const [intendedPage, setIntendedPage] = useState<Page | null>(() => {
    if (typeof window === "undefined") return null;
    const p = resolvePageFromPathname(window.location.pathname);
    return !["landing", "login", "signup", "not-found"].includes(p) ? p : null;
  });
  const [page, setPage] = useState<Page>(() => {
    if (typeof window !== "undefined") {
      return resolvePageFromPathname(window.location.pathname);
    }
    return "landing";
  });

  // Session inactivity and warning state (SEC-11)
  const [showInactivityWarning, setShowInactivityWarning] = useState(false);
  const [inactivityCountdown, setInactivityCountdown] = useState(120);
  const [isExtendingSession, setIsExtendingSession] = useState(false);
  const lastActivityRef = useRef<number>(Date.now());

  const syncBrowserUrl = useCallback((targetPage: Page, replace = false) => {
    if (typeof window === "undefined") return;
    const targetPath = PAGE_TO_PATH[targetPage];
    if (!targetPath) return;
    const currentNorm = normalizePathname(window.location.pathname);
    if (currentNorm === targetPath && !replace) return;
    try {
      if (replace) {
        window.history.replaceState({ page: targetPage }, "", targetPath);
      } else {
        window.history.pushState({ page: targetPage }, "", targetPath);
      }
    } catch { }
  }, []);

  const handlePageChange = useCallback((newPage: Page, opts?: { replace?: boolean }) => {
    setPage(newPage);
    syncBrowserUrl(newPage, Boolean(opts?.replace));
    try {
      if (!["landing", "login", "signup", "not-found"].includes(newPage)) {
        localStorage.setItem("bizops_active_page", newPage);
      }
    } catch { }
  }, [syncBrowserUrl]);

  const handleAutoLogout = useCallback((reason: string) => {
    setCurrentUser(null);
    setUserSettings(null);
    applyAppearanceToDocument("light", "#4f46e5", false);
    setLoginNotice(reason);
    setShowInactivityWarning(false);
    try {
      localStorage.removeItem("bizops_active_page");
      localStorage.removeItem("bizops_user");
      localStorage.removeItem("bizops_session_token");
      localStorage.setItem("bizops_logout_sync", JSON.stringify({ reason, time: Date.now() }));
    } catch { }
    setPage("login");
    syncBrowserUrl("login", true);
  }, [syncBrowserUrl]);

  const handleExtendSession = async () => {
    setIsExtendingSession(true);
    try {
      await api.extendSession();
      lastActivityRef.current = Date.now();
      setShowInactivityWarning(false);
      try {
        localStorage.setItem("bizops_last_interaction", String(Date.now()));
      } catch { }
    } catch {
      // If extension failed due to expiration, 401 handler triggers logout
    } finally {
      setIsExtendingSession(false);
    }
  };

  // Verify backend session on mount via HttpOnly cookie
  useEffect(() => {
    let isMounted = true;
    const pathPage = typeof window !== "undefined" ? resolvePageFromPathname(window.location.pathname) : "landing";

    api.getCurrentUser()
      .then(res => {
        if (!isMounted) return;
        const validUser = res?.user || (res?.email ? { id: res.id, name: res.name, email: res.email, company: res.company, biz_type: res.biz_type } : null);
        if (validUser) {
          setCurrentUser(validUser);
          lastActivityRef.current = Date.now();
          if (pathPage === "not-found") {
            setPage("not-found");
          } else if (!["landing", "login", "signup"].includes(pathPage)) {
            setPage(pathPage);
            try {
              localStorage.setItem("bizops_active_page", pathPage);
            } catch { }
          } else {
            let savedPage: Page | null = null;
            try {
              savedPage = localStorage.getItem("bizops_active_page") as Page;
            } catch { }
            const target =
              savedPage && !["landing", "login", "signup", "not-found"].includes(savedPage)
                ? savedPage
                : "dashboard";
            setPage(target);
            syncBrowserUrl(target, true);
          }
        } else {
          setCurrentUser(null);
          applyAppearanceToDocument("light", "#4f46e5", false);
        }
      })
      .catch(() => {
        if (!isMounted) return;
        setCurrentUser(null);
        applyAppearanceToDocument("light", "#4f46e5", false);
      })
      .finally(() => {
        if (isMounted) {
          setIsAuthChecking(false);
        }
      });

    // Handle expired or revoked sessions immediately across all authenticated views
    const handleUnauthorized = (event?: any) => {
      const reasonDetail = event?.detail?.reason || "Your session has expired. Please sign in again.";
      let userMsg = "Your session has expired. Please sign in again.";
      if (reasonDetail.toLowerCase().includes("inactivity")) {
        userMsg = "Your session has expired due to inactivity. Please sign in again.";
      } else if (reasonDetail.toLowerCase().includes("lifetime")) {
        userMsg = "Your session has reached its maximum absolute lifetime (7 days). Please sign in again.";
      } else if (reasonDetail.toLowerCase().includes("revoked")) {
        userMsg = "Your session has been revoked. Please sign in again.";
      }
      handleAutoLogout(userMsg);
    };
    window.addEventListener("bizops_unauthorized", handleUnauthorized);

    return () => {
      isMounted = false;
      window.removeEventListener("bizops_unauthorized", handleUnauthorized);
    };
  }, [handleAutoLogout, syncBrowserUrl]);

  // Synchronize React view state when browser Back / Forward buttons are used
  useEffect(() => {
    const handlePopState = () => {
      const nextPage = resolvePageFromPathname(window.location.pathname);
      setPage(nextPage);
      if (currentUser && !["landing", "login", "signup", "not-found"].includes(nextPage)) {
        try {
          localStorage.setItem("bizops_active_page", nextPage);
        } catch { }
      }
    };
    window.addEventListener("popstate", handlePopState);
    return () => window.removeEventListener("popstate", handlePopState);
  }, [currentUser]);

  // Load persisted workspace settings and apply saved theme/accent/layout when authenticated
  useEffect(() => {
    if (!currentUser) {
      setUserSettings(null);
      applyAppearanceToDocument("light", "#4f46e5", false);
      return;
    }
    let active = true;
    api.getSettings()
      .then(s => {
        if (!active) return;
        setUserSettings(s);
        applyAppearanceToDocument(s.theme, s.accent_color, s.compact_mode);
      })
      .catch(() => { });
    return () => { active = false; };
  }, [currentUser?.id]);

  // React dynamically to OS color-scheme changes when "System" theme is active
  useEffect(() => {
    if (!currentUser || !userSettings) return;
    applyAppearanceToDocument(userSettings.theme, userSettings.accent_color, userSettings.compact_mode);
    if (userSettings.theme !== "system" || typeof window.matchMedia !== "function") return;
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const listener = () => applyAppearanceToDocument("system", userSettings.accent_color, userSettings.compact_mode);
    mq.addEventListener?.("change", listener);
    return () => mq.removeEventListener?.("change", listener);
  }, [currentUser, userSettings]);

  // Multi-tab logout and activity synchronization (SEC-11)
  useEffect(() => {
    const handleStorageChange = (e: StorageEvent) => {
      if (e.key === "bizops_logout_sync" && e.newValue) {
        try {
          const data = JSON.parse(e.newValue);
          let reason = data.reason || "Your session has expired. Please sign in again.";
          if (reason.toLowerCase().includes("inactivity")) {
            reason = "Your session has expired due to inactivity. Please sign in again.";
          }
          setCurrentUser(null);
          setUserSettings(null);
          applyAppearanceToDocument("light", "#4f46e5", false);
          setLoginNotice(reason);
          setShowInactivityWarning(false);
          setPage("login");
          syncBrowserUrl("login", true);
        } catch {
          setCurrentUser(null);
          setUserSettings(null);
          applyAppearanceToDocument("light", "#4f46e5", false);
          setLoginNotice("Your session has expired. Please sign in again.");
          setShowInactivityWarning(false);
          setPage("login");
          syncBrowserUrl("login", true);
        }
      } else if (e.key === "bizops_last_interaction" && e.newValue) {
        const otherTabTime = parseInt(e.newValue, 10);
        if (!isNaN(otherTabTime) && otherTabTime > lastActivityRef.current) {
          lastActivityRef.current = otherTabTime;
          setShowInactivityWarning(false);
        }
      }
    };
    window.addEventListener("storage", handleStorageChange);
    return () => window.removeEventListener("storage", handleStorageChange);
  }, [syncBrowserUrl]);

  // Track genuine user interactions (clicks, keys, scrolls) to maintain client-side activity
  useEffect(() => {
    if (!currentUser) return;

    const onUserInteraction = () => {
      const now = Date.now();
      // If warning modal is open, do not auto-dismiss with passive movement; user must click "Stay Signed In"
      if (!showInactivityWarning) {
        if (now - lastActivityRef.current > 5000) {
          lastActivityRef.current = now;
          try {
            localStorage.setItem("bizops_last_interaction", String(now));
          } catch { }
        }
      }
    };

    window.addEventListener("mousemove", onUserInteraction);
    window.addEventListener("keydown", onUserInteraction);
    window.addEventListener("click", onUserInteraction);
    window.addEventListener("scroll", onUserInteraction);
    window.addEventListener("touchstart", onUserInteraction);

    return () => {
      window.removeEventListener("mousemove", onUserInteraction);
      window.removeEventListener("keydown", onUserInteraction);
      window.removeEventListener("click", onUserInteraction);
      window.removeEventListener("scroll", onUserInteraction);
      window.removeEventListener("touchstart", onUserInteraction);
    };
  }, [currentUser, showInactivityWarning]);

  // Session inactivity check interval (runs every second while authenticated)
  useEffect(() => {
    if (!currentUser) {
      setShowInactivityWarning(false);
      return;
    }

    lastActivityRef.current = Date.now();
    const IDLE_TIMEOUT_SEC = 1800; // 30 minutes default
    const WARNING_SEC = 120;       // 2 minutes warning

    const intervalId = setInterval(() => {
      const elapsed = Math.floor((Date.now() - lastActivityRef.current) / 1000);
      const remaining = IDLE_TIMEOUT_SEC - elapsed;

      if (remaining <= 0) {
        setShowInactivityWarning(false);
        handleAutoLogout("Your session has expired due to inactivity. Please sign in again.");
      } else if (remaining <= WARNING_SEC) {
        setInactivityCountdown(remaining);
        setShowInactivityWarning(true);
      } else {
        setShowInactivityWarning(false);
      }
    }, 1000);

    return () => clearInterval(intervalId);
  }, [currentUser, handleAutoLogout]);

  const handleLoginSuccess = (user: UserSession) => {
    const destination: Page =
      intendedPage && !["landing", "login", "signup", "not-found"].includes(intendedPage)
        ? intendedPage
        : "dashboard";
    setCurrentUser(user);
    setLoginNotice(null);
    setIntendedPage(null);
    lastActivityRef.current = Date.now();
    setShowInactivityWarning(false);
    try {
      localStorage.setItem("bizops_active_page", destination);
      localStorage.setItem("bizops_user", JSON.stringify(user));
      localStorage.setItem("bizops_last_interaction", String(Date.now()));
    } catch { }
    setPage(destination);
    syncBrowserUrl(destination, true);
  };

  const handleLogout = async () => {
    try {
      await api.logoutUser().catch(() => { });
    } catch { }
    setCurrentUser(null);
    setUserSettings(null);
    setIntendedPage(null);
    applyAppearanceToDocument("light", "#4f46e5", false);
    setLoginNotice("You have been signed out successfully.");
    setShowInactivityWarning(false);
    try {
      localStorage.removeItem("bizops_active_page");
      localStorage.removeItem("bizops_user");
      localStorage.removeItem("bizops_session_token");
      localStorage.setItem("bizops_logout_sync", JSON.stringify({ reason: "Signed out successfully", time: Date.now() }));
    } catch { }
    setPage("login");
    syncBrowserUrl("login", true);
  };

  // While initial session verification is in progress, show themed loading state
  if (isAuthChecking) {
    return (
      <div className="min-h-screen bg-gradient-to-br from-slate-900 via-indigo-950 to-slate-900 flex items-center justify-center p-6" style={{ fontFamily: "'Inter', sans-serif" }}>
        <div className="text-center">
          <div className="w-12 h-12 rounded-2xl bg-gradient-to-br from-indigo-400 to-violet-500 flex items-center justify-center mx-auto mb-4 animate-pulse">
            <Cpu size={24} className="text-white" aria-hidden="true" />
          </div>
          <p className="text-slate-400 text-sm font-medium flex items-center justify-center gap-2">
            <Loader2 size={16} className="animate-spin text-indigo-400" aria-hidden="true" />
            Loading AI Business Operations Copilot...
          </p>
        </div>
      </div>
    );
  }

  const publicPages: Page[] = ["landing", "login", "signup", "not-found"];

  // Route Guard: Unauthenticated visitors requesting protected pages are presented login
  if (!currentUser && !publicPages.includes(page)) {
    return (
      <>
        <GradientDefs />
        <LoginPage
          setPage={(nextPage) => {
            if (["landing", "login", "signup"].includes(nextPage)) {
              setIntendedPage(null);
            }
            handlePageChange(nextPage);
          }}
          onLoginSuccess={handleLoginSuccess}
          initialNotice="Please sign in to access your dashboard."
          initialEmail={loginEmail}
        />
      </>
    );
  }

  // Unauthenticated / public view rendering (includes clean unauthenticated 404 route)
  if (!currentUser && publicPages.includes(page)) {
    return (
      <>
        <GradientDefs />
        {page === "landing" && <LandingPage setPage={handlePageChange} />}
        {page === "login" && (
          <LoginPage
            setPage={handlePageChange}
            onLoginSuccess={handleLoginSuccess}
            initialNotice={loginNotice}
            initialEmail={loginEmail}
          />
        )}
        {page === "signup" && (
          <SignUpPage
            setPage={handlePageChange}
            onRegistered={(newEmail) => {
              setLoginEmail(newEmail);
              setLoginNotice("Account created successfully. Please sign in.");
              handlePageChange("login");
            }}
          />
        )}
        {page === "not-found" && (
          <NotFoundPage
            isAuthenticated={false}
            hasBannerH1={false}
            onNavigateHome={() => handlePageChange("landing")}
            onNavigateLogin={() => handlePageChange("login")}
          />
        )}
      </>
    );
  }

  const defaultPageSize = userSettings?.default_page_size ?? 10;

  return (
    <>
      <GradientDefs />
      {showInactivityWarning && (
        <InactivityWarningModal
          remainingSeconds={inactivityCountdown}
          onExtend={handleExtendSession}
          onLogout={handleLogout}
          isExtending={isExtendingSession}
        />
      )}
      <AppLayout page={page} setPage={handlePageChange} user={currentUser} onLogout={handleLogout}>
        {page === "dashboard" && <DashboardPage setPage={handlePageChange} user={currentUser} />}
        {page === "business-health" && <BusinessHealthPage setPage={handlePageChange} />}
        {page === "action-center" && <ActionCenterPage setPage={handlePageChange} />}
        {page === "copilot" && <AICopilotPage />}
        {page === "customers" && <CustomersPage defaultPageSize={defaultPageSize} />}
        {page === "sales" && <SalesPage />}
        {page === "inventory" && <InventoryPage defaultPageSize={defaultPageSize} />}
        {page === "invoices" && <InvoicesPage defaultPageSize={defaultPageSize} />}
        {page === "employees" && <EmployeesPage defaultPageSize={defaultPageSize} />}
        {page === "reports" && <ReportsPage user={currentUser} defaultPageSize={userSettings?.default_page_size ?? 50} />}
        {page === "notifications" && <NotificationsPage defaultPageSize={defaultPageSize} />}
        {page === "settings" && (
          <SettingsPage
            user={currentUser}
            initialSettings={userSettings}
            onUserUpdated={setCurrentUser}
            onSettingsUpdated={setUserSettings}
          />
        )}
        {page === "profile" && <ProfilePage setPage={handlePageChange} user={currentUser} userSettings={userSettings} />}
        {page === "pricing" && <PricingPage />}
        {page === "design-system" && <DesignSystemPage />}
        {page === "profit" && <ProfitAnalyzerPage user={currentUser} />}
        {![
          "dashboard", "business-health", "action-center", "copilot", "customers",
          "sales", "inventory", "invoices", "employees", "reports", "notifications",
          "settings", "profile", "pricing", "design-system", "profit"
        ].includes(page) && (
          <NotFoundPage
            isAuthenticated={true}
            hasBannerH1={true}
            onNavigateHome={() => handlePageChange("dashboard")}
          />
        )}
      </AppLayout>
    </>
  );
}

