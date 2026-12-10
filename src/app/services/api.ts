/**
 * Centralized API service for frontend -> backend communication
 * Connects React UI to FastAPI backend running on http://localhost:8000
 */

export function getBaseApiUrl(): string {
  // In the browser, always return relative path "" so that all API requests
  // are routed through the Vite proxy (http://localhost:5173 -> http://127.0.0.1:8000),
  // keeping the application on ONLY http://localhost:5173/ and avoiding cross-origin issues.
  return "";
}

// ─── Interfaces & Types ────────────────────────────────────────────────────────

export interface Customer {
  id: number;
  name: string;
  email: string;
  company: string;
  status: "Active" | "Inactive" | "At Risk";
  ltv: string;
  total_spend?: number;
  orders: number;
  joined: string;
  churn: number;
  days_since_last_purchase?: number;
  support_tickets?: number;
  complaints?: number;
  average_order_value?: number;
}

export interface Employee {
  id: number;
  name: string;
  role: string;
  dept: string;
  salary: string;
  status: "Active" | "On Leave" | "Inactive";
  attendance: number;
  performance: number;
  joined: string;
}

export interface Product {
  id: number;
  name: string;
  sku: string;
  category: string;
  stock: number;
  reorder: number;
  price: string;
  price_num?: number;
  status: "In Stock" | "Low Stock" | "Critical" | "Out of Stock";
  trend: string;
  avg_daily_demand?: number;
  trend_factor?: number;
  promotion_factor?: number;
}

export interface InvoiceItem {
  id?: number;
  invoice_id?: string;
  product_id: number;
  product_name: string;
  quantity: number;
  unit_price: number;
  line_total?: number;
}

export interface Invoice {
  id: string;
  invoice_number?: string;
  customer_id?: number;
  idempotency_key?: string;
  created_at?: string;
  client: string;
  amount: string;
  amount_num?: number;
  due: string;
  issued: string;
  status: "Paid" | "Pending" | "Overdue" | "Draft" | "Cancelled";
  items?: string;
  subtotal?: number;
  tax?: number;
  discount?: number;
  total?: number;
  line_items?: InvoiceItem[];
}

export interface ChurnPredictionAvailable {
  customer_id?: number;
  name?: string;
  has_prediction?: true;
  churn_probability: number;
  risk: "HIGH" | "MEDIUM" | "LOW";
  recommendation: string;
  model_metrics?: Record<string, unknown>;
}

export interface ChurnPredictionUnavailable {
  customer_id?: number;
  name?: string;
  has_prediction: false;
  risk: "UNKNOWN";
  churn_probability: null;
  message: string;
  recommendation: string;
  model_metrics?: Record<string, unknown>;
}

export type ChurnPredictionResult = ChurnPredictionAvailable | ChurnPredictionUnavailable;

export function isChurnPredictionAvailable(
  res: ChurnPredictionResult | null | undefined
): res is ChurnPredictionAvailable {
  return Boolean(res && res.has_prediction !== false && typeof res.churn_probability === "number");
}

export interface InventoryForecastAvailable {
  product_id: number;
  name: string;
  has_prediction?: true;
  current_stock: number;
  reorder_level: number;
  predicted_demand_7_days: number;
  predicted_demand_30_days: number;
  stockout_risk: "HIGH" | "MEDIUM" | "LOW";
  recommended_reorder: number;
  recommendation: string;
  model_metrics?: Record<string, unknown>;
}

export interface InventoryForecastUnavailable {
  product_id: number;
  name: string;
  has_prediction: false;
  message: string;
  stockout_risk: "UNKNOWN";
  predicted_demand_7_days: null;
  predicted_demand_30_days: null;
  recommended_reorder: number;
  recommendation: string;
  model_metrics?: Record<string, unknown>;
}

export type InventoryForecastResult = InventoryForecastAvailable | InventoryForecastUnavailable;

export function isInventoryForecastAvailable(
  res: InventoryForecastResult | null | undefined
): res is InventoryForecastAvailable {
  return Boolean(res && res.has_prediction !== false && typeof res.predicted_demand_7_days === "number");
}

export interface SalesForecastResult {
  has_forecast: boolean;
  message?: string;
  monthly_forecasts?: Array<{
    month: string;
    predicted_revenue: number;
    predicted_revenue_formatted: string;
    delta: string;
    confidence: number;
  }>;
  q3_forecast?: string | null;
  q3_delta?: string | null;
  q3_confidence?: number | null;
  annual_target?: string | null;
  annual_delta?: string | null;
  annual_confidence?: number | null;
}

export interface SalesHeatmapDay {
  date: string;
  day_label: string;
  sales: number;
  orders: number;
  intensity: number;
}

export interface SalesOverview {
  kpis: {
    total_revenue: string;
    total_revenue_change: string;
    total_orders: string;
    total_orders_change: string;
    avg_order_value: string;
    avg_order_value_change: string;
    conversion_rate: string;
    conversion_rate_change: string;
  };
  monthly: Array<{ month: string; revenue: number; expenses: number; profit: number }>;
  daily: Array<{ day: string; sales: number; orders: number }>;
  heatmap: Array<SalesHeatmapDay>;
  customer_growth: Array<{ month: string; new: number; returning: number }>;
  product_categories: Array<{ name: string; value: number; color: string }>;
}

export interface DashboardStats {
  kpis: {
    today_revenue: string;
    today_revenue_change: string;
    monthly_revenue: string;
    monthly_revenue_change: string;
    active_customers: string;
    active_customers_change: string;
    pending_orders: string;
    pending_orders_change: string;
    inventory_health: string;
    inventory_health_change: string;
    business_health: string;
    business_health_change: string;
  };
  low_stock_alerts: Product[];
}

export interface DashboardInsight {
  text: string;
  type: "positive" | "warning" | "danger" | "info";
}

export interface BusinessHealthComponent {
  score: number;
  weight: number;
  metric: string;
  status: "positive" | "warning" | "danger";
}

export interface BusinessHealthReason {
  type: "positive" | "negative";
  component: string;
  text: string;
}

export interface BusinessHealthData {
  overall_score: number;
  score?: number;
  health_level: "Excellent" | "Good" | "Needs Attention" | "At Risk" | "Critical" | string;
  weights: Record<string, number>;
  components: {
    sales_growth: number;
    profit_margin: number;
    inventory_health: number;
    customer_churn: number;
    outstanding_invoices: number;
    employee_performance: number;
  };
  component_details: {
    sales_growth: BusinessHealthComponent;
    profit_margin: BusinessHealthComponent;
    inventory_health: BusinessHealthComponent;
    customer_churn: BusinessHealthComponent;
    outstanding_invoices: BusinessHealthComponent;
    employee_performance: BusinessHealthComponent;
  };
  reasons: BusinessHealthReason[];
  last_updated: string;
}

export type ActionPriority = "critical" | "high" | "medium" | "low" | string;
export type ActionCategory = "inventory" | "customers" | "invoices" | "sales" | "profit" | "employees" | string;

export interface ActionItem {
  id: string;
  priority: ActionPriority;
  category: ActionCategory;
  title: string;
  problem?: string;
  description?: string;
  data_metrics?: string;
  metric?: string;
  recommendation: string;
  why_explanation?: string;
  why_reason?: string;
  impact?: string;
  entity_id: string | number;
  entity_type: string;
  action_type: string;
  action_label?: string;
  target_page: string;
  primary_button_label?: string;
  secondary_button_label?: string;
}

export interface ActionCenterSummary {
  total: number;
  critical: number;
  high: number;
  medium: number;
  low: number;
  by_category: Record<string, number>;
}

export interface ActionCenterData {
  status: string;
  summary: ActionCenterSummary;
  actions: ActionItem[];
  items?: ActionItem[];
  last_analyzed: string;
}

export interface DashboardActivity {
  icon: string;
  text: string;
  time: string;
  color: string;
}

export interface CopilotResponse {
  role: "ai";
  content: string;
  chart?: boolean;
}

export interface ReportPagination {
  page: number;
  page_size: number;
  total_rows: number;
  total_pages: number;
  has_next: boolean;
  has_prev: boolean;
}

export interface ReportData {
  report_type?: string;
  headers: string[];
  rows: (string | number)[][];
  summary: Array<{ label: string; value: string }>;
  pagination?: ReportPagination;
  truncated?: boolean;
}

export interface ProfitProduct {
  id: number;
  name: string;
  category: string;
  buy: number;
  sell: number;
  qty: number;
}

export interface NotificationItem {
  id: number;
  type: string;
  title: string;
  desc: string;
  read: boolean | number;
  time?: string;
  created_at?: string;
}

export interface UserSession {
  id?: number;
  name: string;
  email: string;
  company?: string;
  biz_type?: string;
}

export interface UserSettings {
  user_id?: number;
  name: string;
  email: string;
  company: string;
  biz_type: string;
  website: string;
  country: string;
  phone: string;
  job_title: string;
  theme: "light" | "dark" | "system";
  accent_color: string;
  compact_mode: boolean;
  notify_inventory_alerts: boolean;
  notify_invoice_events: boolean;
  notify_ai_insights: boolean;
  ai_proactive_insights: boolean;
  ai_action_suggestions: boolean;
  default_page_size: 10 | 25 | 50 | 100;
  settings_schema_ready?: boolean;
  company_profile_supported?: boolean;
  persistence_supported?: boolean;
  migration_notice?: string | null;
  updated_at?: string | null;
  user?: UserSession;
}

export interface UserSettingsUpdatePayload {
  section?: "company" | "profile" | "appearance" | "notifications" | "ai" | "all";
  name?: string;
  company?: string;
  biz_type?: string;
  website?: string;
  country?: string;
  phone?: string;
  job_title?: string;
  theme?: "light" | "dark" | "system";
  accent_color?: string;
  compact_mode?: boolean;
  notify_inventory_alerts?: boolean;
  notify_invoice_events?: boolean;
  notify_ai_insights?: boolean;
  ai_proactive_insights?: boolean;
  ai_action_suggestions?: boolean;
  default_page_size?: number;
}

export interface AuthResponse {
  status: string;
  message?: string;
  token?: string;
  id?: number;
  name?: string;
  email?: string;
  company?: string;
  biz_type?: string;
  csrf_token?: string;
  user?: UserSession;
}

export interface SessionStatusResponse {
  authenticated: boolean;
  user_id?: number;
  idle_timeout_seconds: number;
  absolute_timeout_seconds: number;
  warning_seconds: number;
  idle_remaining_seconds: number;
  absolute_remaining_seconds: number;
  remaining_seconds: number;
  should_warn: boolean;
}

export interface SessionExtendResponse {
  status: string;
  message?: string;
  idle_timeout_seconds: number;
  idle_remaining_seconds: number;
  absolute_remaining_seconds: number;
  remaining_seconds: number;
  warning_seconds: number;
}

// ─── Generic HTTP Request Handler ─────────────────────────────────────────────

// Automatically purge legacy session tokens from browser localStorage on script evaluation
if (typeof localStorage !== "undefined") {
  try {
    localStorage.removeItem("bizops_session_token");
  } catch {}
}

let inMemoryCsrfToken: string | null = null;

export function setCsrfToken(token: string) {
  inMemoryCsrfToken = token;
}

export function getStoredCsrfToken(): string | null {
  return inMemoryCsrfToken || getCookie("csrf_token");
}

function getCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie.match(new RegExp(`(^|;\\s*)(${name})=([^;]*)`));
  return match ? decodeURIComponent(match[3]) : null;
}

interface RequestOptions extends RequestInit {
  timeout?: number;
  suppressUnauthorizedEvent?: boolean;
}

async function request<T>(endpoint: string, options: RequestOptions = {}): Promise<T> {
  const { timeout, suppressUnauthorizedEvent, ...fetchOptions } = options;
  const baseUrl = getBaseApiUrl();
  const primaryUrl = `${baseUrl}${endpoint}`;
  const method = (fetchOptions.method || "GET").toUpperCase();
  const csrfToken = inMemoryCsrfToken || getCookie("csrf_token");

  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(csrfToken && ["POST", "PUT", "PATCH", "DELETE"].includes(method) ? { "X-CSRF-Token": csrfToken } : {}),
    ...((fetchOptions.headers as Record<string, string>) || {}),
  };

  const controller = new AbortController();
  const timeoutMs = timeout || 15000;
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs);

  const executeFetch = async (targetUrl: string) => {
    return await fetch(targetUrl, {
      ...fetchOptions,
      signal: controller.signal,
      headers,
      credentials: "include",
    });
  };

  let res: Response;
  try {
    res = await executeFetch(primaryUrl);
  } catch (err: any) {
    clearTimeout(timeoutId);
    if (err?.name === "AbortError") {
      throw new Error("Request timed out. The server took too long to respond. Please try again.");
    }
    console.error(`Network Error on [${method} ${endpoint}]:`, err);
    throw new Error("Unable to connect to the backend server. Please verify the FastAPI backend is running and healthy.");
  } finally {
    clearTimeout(timeoutId);
  }

  if (!res.ok) {
    const errorText = await res.text();
    let errorJson: any = null;
    try {
      errorJson = JSON.parse(errorText);
    } catch {
      errorJson = null;
    }

    if (res.status === 401 && !suppressUnauthorizedEvent) {
      const reasonDetail = errorJson?.detail || errorText || "Unauthorized - session expired";
      if (typeof localStorage !== "undefined") {
        try {
          localStorage.removeItem("bizops_session_token");
          localStorage.removeItem("bizops_user");
          localStorage.setItem("bizops_logout_sync", JSON.stringify({ reason: reasonDetail, time: Date.now() }));
        } catch {}
      }
      if (typeof window !== "undefined") {
        window.dispatchEvent(new CustomEvent("bizops_unauthorized", { detail: { reason: reasonDetail } }));
      }
    }

    if (!errorJson && (res.status === 502 || res.status === 503 || res.status === 504)) {
      throw new Error("Unable to connect to the backend server. Please verify the FastAPI backend is running and healthy.");
    }

    if (res.status === 429) {
      const retryAfter = res.headers.get("Retry-After");
      const detail = errorJson?.detail || errorJson?.message;
      if (detail) {
        throw new Error(detail);
      }
      const retryText = retryAfter ? ` Please try again in ${retryAfter} seconds.` : " Please try again later.";
      throw new Error(`Too many requests. You have been temporarily rate limited.${retryText}`);
    }

    if (res.status === 413) {
      const detail = errorJson?.detail || errorJson?.message;
      throw new Error(detail || "Request payload is too large. Please reduce the data size and try again.");
    }

    if (res.status === 409) {
      throw new Error(errorJson?.detail || errorJson?.message || "A duplicate record conflict occurred. Please check your inputs.");
    }

    if (res.status === 422) {
      if (Array.isArray(errorJson?.detail)) {
        const issues = errorJson.detail.map((d: any) => d.msg || JSON.stringify(d)).join("; ");
        throw new Error(`Validation Error: ${issues}`);
      }
      throw new Error(errorJson?.detail || errorJson?.message || "Invalid input parameters. Please check your inputs.");
    }

    if (res.status === 503) {
      const retryAfter = res.headers.get("Retry-After");
      const detail = errorJson?.detail || errorJson?.message;
      if (detail) {
        const retrySuffix = retryAfter && !detail.includes("second") ? ` Please retry in ${retryAfter} seconds.` : "";
        throw new Error(`${detail}${retrySuffix}`);
      }
      const retryText = retryAfter ? ` Please retry in ${retryAfter} seconds.` : " Please try again shortly.";
      throw new Error(`Service temporarily unavailable.${retryText}`);
    }

    if (res.status === 504) {
      throw new Error("The request timed out on the server. Please try again with a smaller query or payload.");
    }

    const errMsg =
      errorJson?.detail ||
      errorJson?.message ||
      (res.status === 500
        ? "An unexpected server error occurred while processing your request. Please try again."
        : res.status === 403
        ? "Access denied. You do not have permission to view or modify this resource."
        : res.status === 404
        ? "The requested resource was not found."
        : `HTTP Error ${res.status}: ${res.statusText}`);
    throw new Error(errMsg);
  }
  const data = await res.json();
  if (data && typeof data === "object" && data.csrf_token) {
    inMemoryCsrfToken = data.csrf_token;
  }
  return data;
}

async function requestBlob(endpoint: string, options: RequestInit = {}): Promise<Blob> {
  const baseUrl = getBaseApiUrl();
  const primaryUrl = `${baseUrl}${endpoint}`;
  const method = (options.method || "GET").toUpperCase();
  const csrfToken = inMemoryCsrfToken || getCookie("csrf_token");

  const headers: Record<string, string> = {
    ...(csrfToken && ["POST", "PUT", "PATCH", "DELETE"].includes(method) ? { "X-CSRF-Token": csrfToken } : {}),
    ...((options.headers as Record<string, string>) || {}),
  };

  const res = await fetch(primaryUrl, {
    ...options,
    headers,
    credentials: "include",
  });

  if (!res.ok) {
    let errDetail = `Server responded with HTTP ${res.status}`;
    try {
      const errJson = await res.json();
      if (errJson?.detail) errDetail = errJson.detail;
    } catch {}
    throw new Error(errDetail);
  }

  return await res.blob();
}

// ─── Bounded Multi-Page Tenant Fetcher (Prevents First-Page Truncation) ──────

const DEFAULT_API_CHUNK_SIZE = 500;
const MAX_CLIENT_FETCH_ROWS = 25000;

async function fetchAllTenantPages<T>(
  fetchChunk: (limit: number, offset: number) => Promise<T[]>
): Promise<T[]> {
  const allRows: T[] = [];
  let offset = 0;
  let reachedSafetyCap = false;
  while (allRows.length < MAX_CLIENT_FETCH_ROWS) {
    const chunk = await fetchChunk(DEFAULT_API_CHUNK_SIZE, offset);
    if (!Array.isArray(chunk) || chunk.length === 0) break;
    allRows.push(...chunk);
    if (chunk.length < DEFAULT_API_CHUNK_SIZE) break;
    offset += chunk.length;
    if (allRows.length >= MAX_CLIENT_FETCH_ROWS) {
      reachedSafetyCap = true;
      break;
    }
  }
  if (reachedSafetyCap) {
    console.warn(`Client pagination reached bounded limit (${MAX_CLIENT_FETCH_ROWS} rows).`);
    if (typeof window !== "undefined") {
      window.dispatchEvent(new CustomEvent("bizops_data_truncated", { detail: { limit: MAX_CLIENT_FETCH_ROWS } }));
    }
  }
  return allRows;
}

// ─── API Client Methods ───────────────────────────────────────────────────────

export const api = {
  // System Health
  async checkHealth(): Promise<{ status: string; database: string; models: Record<string, boolean> }> {
    return request("/health");
  },

  // Customers
  async getCustomers(limit?: number, offset?: number): Promise<Customer[]> {
    if (limit === undefined && offset === undefined) {
      return fetchAllTenantPages<Customer>((chunkLimit, chunkOffset) =>
        request<Customer[]>(`/api/customers?limit=${chunkLimit}&offset=${chunkOffset}`)
      );
    }
    const params = new URLSearchParams();
    if (limit !== undefined) params.append("limit", String(limit));
    if (offset !== undefined) params.append("offset", String(offset));
    const qs = params.toString();
    return request<Customer[]>(`/api/customers${qs ? `?${qs}` : ""}`);
  },

  async createCustomer(customer: Partial<Customer>): Promise<Customer> {
    return request<Customer>("/api/customers", {
      method: "POST",
      body: JSON.stringify(customer),
    });
  },

  async updateCustomer(id: number, customer: Partial<Customer>): Promise<Customer> {
    return request<Customer>(`/api/customers/${id}`, {
      method: "PUT",
      body: JSON.stringify(customer),
    });
  },

  async deleteCustomer(id: number): Promise<{ status: string; deleted_id: number }> {
    return request(`/api/customers/${id}`, {
      method: "DELETE",
    });
  },

  async predictCustomerChurn(customerId: number): Promise<ChurnPredictionResult> {
    return request<ChurnPredictionResult>(`/api/customers/${customerId}/churn`, {
      method: "POST",
    });
  },

  async predictChurnStandalone(params: {
    total_orders: number;
    total_spend: number;
    days_since_last_purchase: number;
    support_tickets: number;
    complaints: number;
    average_order_value: number;
  }): Promise<ChurnPredictionAvailable> {
    return request<ChurnPredictionAvailable>("/api/predict/churn", {
      method: "POST",
      body: JSON.stringify(params),
    });
  },

  // Employees
  async getEmployees(limit?: number, offset?: number): Promise<Employee[]> {
    if (limit === undefined && offset === undefined) {
      return fetchAllTenantPages<Employee>((chunkLimit, chunkOffset) =>
        request<Employee[]>(`/api/employees?limit=${chunkLimit}&offset=${chunkOffset}`)
      );
    }
    const params = new URLSearchParams();
    if (limit !== undefined) params.append("limit", String(limit));
    if (offset !== undefined) params.append("offset", String(offset));
    const qs = params.toString();
    return request<Employee[]>(`/api/employees${qs ? `?${qs}` : ""}`);
  },

  async createEmployee(employee: Partial<Employee>): Promise<Employee> {
    return request<Employee>("/api/employees", {
      method: "POST",
      body: JSON.stringify(employee),
    });
  },

  async updateEmployee(id: number, employee: Partial<Employee>): Promise<Employee> {
    return request<Employee>(`/api/employees/${id}`, {
      method: "PUT",
      body: JSON.stringify(employee),
    });
  },

  async deleteEmployee(id: number): Promise<{ status: string; deleted_id: number }> {
    return request(`/api/employees/${id}`, {
      method: "DELETE",
    });
  },

  // Inventory / Products
  async getInventory(limit?: number, offset?: number): Promise<Product[]> {
    if (limit === undefined && offset === undefined) {
      return fetchAllTenantPages<Product>((chunkLimit, chunkOffset) =>
        request<Product[]>(`/api/inventory?limit=${chunkLimit}&offset=${chunkOffset}`)
      );
    }
    const params = new URLSearchParams();
    if (limit !== undefined) params.append("limit", String(limit));
    if (offset !== undefined) params.append("offset", String(offset));
    const qs = params.toString();
    return request<Product[]>(`/api/inventory${qs ? `?${qs}` : ""}`);
  },

  async createProduct(product: Partial<Product>): Promise<Product> {
    return request<Product>("/api/inventory", {
      method: "POST",
      body: JSON.stringify(product),
    });
  },

  async updateProduct(id: number, product: Partial<Product>): Promise<Product> {
    return request<Product>(`/api/inventory/${id}`, {
      method: "PUT",
      body: JSON.stringify(product),
    });
  },

  async deleteProduct(id: number): Promise<{ status: string; deleted_id: number }> {
    return request(`/api/inventory/${id}`, {
      method: "DELETE",
    });
  },

  async restockProduct(id: number, quantity: number = 50): Promise<Product> {
    return request<Product>(`/api/inventory/${id}/restock?quantity=${quantity}`, {
      method: "POST",
    });
  },

  async predictProductDemand(productId: number): Promise<InventoryForecastResult> {
    return request<InventoryForecastResult>(`/api/inventory/${productId}/forecast`, {
      method: "POST",
    });
  },

  async predictInventoryStandalone(params: {
    avg_daily_demand: number;
    trend: number;
    promotion_factor: number;
    current_stock: number;
    reorder_level: number;
  }): Promise<{
    predicted_demand_7_days: number;
    predicted_demand_30_days: number;
    stockout_risk: "HIGH" | "MEDIUM" | "LOW";
    recommended_reorder: number;
    recommendation: string;
  }> {
    return request("/api/predict/inventory", {
      method: "POST",
      body: JSON.stringify(params),
    });
  },

  // Invoices
  async getInvoices(limit?: number, offset?: number): Promise<Invoice[]> {
    if (limit === undefined && offset === undefined) {
      return fetchAllTenantPages<Invoice>((chunkLimit, chunkOffset) =>
        request<Invoice[]>(`/api/invoices?limit=${chunkLimit}&offset=${chunkOffset}`)
      );
    }
    const params = new URLSearchParams();
    if (limit !== undefined) params.append("limit", String(limit));
    if (offset !== undefined) params.append("offset", String(offset));
    const qs = params.toString();
    return request<Invoice[]>(`/api/invoices${qs ? `?${qs}` : ""}`);
  },

  async getInvoice(id: string): Promise<Invoice> {
    return request<Invoice>(`/api/invoices/${encodeURIComponent(id)}`);
  },

  async createInvoice(invoice: Partial<Invoice> & { line_items?: Array<{ product_id: number; quantity: number; unit_price?: number; product_name?: string }> }): Promise<Invoice> {
    // Strip any client-supplied internal identifier or ownership field; server generates PK & assigns tenant
    const { id: _ignoredId, user_id: _ignoredUid, ...safePayload } = invoice as any;
    const headers: Record<string, string> = {};
    if (safePayload.idempotency_key) {
      headers["X-Idempotency-Key"] = String(safePayload.idempotency_key);
    }
    return request<Invoice>("/api/invoices", {
      method: "POST",
      headers,
      body: JSON.stringify(safePayload),
    });
  },

  async updateInvoice(id: string, updates: { invoice_number?: string; due?: string; issued?: string; status?: string }): Promise<Invoice> {
    return request<Invoice>(`/api/invoices/${encodeURIComponent(id)}`, {
      method: "PUT",
      body: JSON.stringify(updates),
    });
  },

  async updateInvoiceStatus(id: string, status: string): Promise<Invoice> {
    return request<Invoice>(`/api/invoices/${encodeURIComponent(id)}/status`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    });
  },

  async deleteInvoice(id: string): Promise<{ status: string; deleted_id: string }> {
    return request(`/api/invoices/${encodeURIComponent(id)}`, {
      method: "DELETE",
    });
  },

  async downloadInvoicePDF(id: string): Promise<Blob> {
    return requestBlob(`/api/invoices/${encodeURIComponent(id)}/pdf`);
  },

  // Global Multi-Entity Search
  async globalSearch(q: string): Promise<{
    query: string;
    total: number;
    results: {
      customers: any[];
      products: any[];
      invoices: any[];
      employees: any[];
    };
  }> {
    return request(`/api/search?q=${encodeURIComponent(q)}`);
  },

  // AI & ML Model Holdout Metrics
  async getModelMetrics(): Promise<any> {
    return request("/api/ai/models/metrics");
  },

  // Sales Analytics
  async getSalesOverview(): Promise<SalesOverview> {
    return request<SalesOverview>("/api/sales/overview");
  },

  async getSalesForecast(): Promise<SalesForecastResult> {
    return request<SalesForecastResult>("/api/sales/forecast");
  },

  async predictSalesStandalone(params: {
    month_index: number;
    orders: number;
    marketing_spend: number;
  }): Promise<{ predicted_revenue: number; currency: string }> {
    return request("/api/predict/sales", {
      method: "POST",
      body: JSON.stringify(params),
    });
  },

  // Dashboard
  async getDashboardStats(): Promise<DashboardStats> {
    return request<DashboardStats>("/api/dashboard/stats");
  },

  async getBusinessHealth(): Promise<BusinessHealthData> {
    return request<BusinessHealthData>("/api/business-health");
  },

  async getActionCenter(): Promise<ActionCenterData> {
    return request<ActionCenterData>("/api/action-center");
  },

  async getDashboardInsights(): Promise<DashboardInsight[]> {
    return request<DashboardInsight[]>("/api/dashboard/insights");
  },

  async getDashboardActivity(): Promise<DashboardActivity[]> {
    return request<DashboardActivity[]>("/api/dashboard/activity");
  },

  // AI Copilot
  async sendCopilotMessage(message: string): Promise<CopilotResponse> {
    return request<CopilotResponse>("/api/copilot/chat", {
      method: "POST",
      body: JSON.stringify({ message }),
    });
  },

  // Reports
  async getReport(
    reportType: string,
    filters?: { startDate?: string; endDate?: string; page?: number; pageSize?: number }
  ): Promise<ReportData> {
    const params = new URLSearchParams();
    if (filters?.startDate) params.append("start_date", filters.startDate);
    if (filters?.endDate) params.append("end_date", filters.endDate);
    if (filters?.page !== undefined) params.append("page", String(filters.page));
    if (filters?.pageSize !== undefined) params.append("page_size", String(filters.pageSize));
    const qs = params.toString();
    return request<ReportData>(`/api/reports/${encodeURIComponent(reportType)}${qs ? `?${qs}` : ""}`);
  },

  async downloadReportPDF(
    reportType: string,
    filters?: { startDate?: string; endDate?: string }
  ): Promise<Blob> {
    const params = new URLSearchParams();
    if (filters?.startDate) params.append("start_date", filters.startDate);
    if (filters?.endDate) params.append("end_date", filters.endDate);
    const qs = params.toString();
    return requestBlob(`/api/reports/${encodeURIComponent(reportType)}/pdf${qs ? `?${qs}` : ""}`);
  },

  async downloadReportCSV(
    reportType: string,
    filters?: { startDate?: string; endDate?: string }
  ): Promise<Blob> {
    const params = new URLSearchParams();
    if (filters?.startDate) params.append("start_date", filters.startDate);
    if (filters?.endDate) params.append("end_date", filters.endDate);
    const qs = params.toString();
    return requestBlob(`/api/reports/${encodeURIComponent(reportType)}/csv${qs ? `?${qs}` : ""}`);
  },

  // Profit Analyzer
  async getProfitProducts(): Promise<ProfitProduct[]> {
    return request<ProfitProduct[]>("/api/profit/products");
  },

  async downloadProfitPDF(filters?: { category?: string; search?: string }): Promise<Blob> {
    const params = new URLSearchParams();
    if (filters?.category && filters.category !== "All") params.append("category", filters.category);
    if (filters?.search?.trim()) params.append("search", filters.search.trim());
    const qs = params.toString();
    return requestBlob(`/api/profit/pdf${qs ? `?${qs}` : ""}`);
  },

  async downloadProfitCSV(filters?: { category?: string; search?: string }): Promise<Blob> {
    const params = new URLSearchParams();
    if (filters?.category && filters.category !== "All") params.append("category", filters.category);
    if (filters?.search?.trim()) params.append("search", filters.search.trim());
    const qs = params.toString();
    return requestBlob(`/api/profit/csv${qs ? `?${qs}` : ""}`);
  },

  // Notifications
  async getNotifications(limit: number = 500, offset: number = 0): Promise<NotificationItem[]> {
    const params = new URLSearchParams();
    if (limit !== undefined) params.append("limit", String(limit));
    if (offset !== undefined) params.append("offset", String(offset));
    const qs = params.toString();
    return request<NotificationItem[]>(`/api/notifications${qs ? `?${qs}` : ""}`, {
      headers: { "X-Passive-Polling": "true" }
    });
  },

  async markAllNotificationsRead(): Promise<{ status: string }> {
    return request<{ status: string }>("/api/notifications/read-all", { method: "POST" });
  },

  async markNotificationRead(id: number): Promise<{ status: string; id?: number; read?: boolean }> {
    return request<{ status: string; id?: number; read?: boolean }>(`/api/notifications/${id}/read`, { method: "POST" });
  },

  async markNotificationUnread(id: number): Promise<{ status: string; id?: number; read?: boolean }> {
    return request<{ status: string; id?: number; read?: boolean }>(`/api/notifications/${id}/unread`, { method: "POST" });
  },

  async deleteNotification(id: number): Promise<{ status: string }> {
    return request<{ status: string }>(`/api/notifications/${id}`, { method: "DELETE" });
  },

  async clearAllNotifications(): Promise<{ status: string }> {
    return request<{ status: string }>("/api/notifications", { method: "DELETE" });
  },

  // Authentication & Users
  async registerUser(data: { name: string; email: string; password?: string; company?: string; biz_type?: string }): Promise<AuthResponse> {
    return request<AuthResponse>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify(data),
    });
  },

  async register(data: { name: string; email: string; password?: string; company?: string; biz_type?: string }): Promise<AuthResponse> {
    return this.registerUser(data);
  },

  async loginUser(data: { email: string; password?: string }): Promise<AuthResponse> {
    const res = await request<AuthResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(data),
      suppressUnauthorizedEvent: true,
    });
    // Session is maintained strictly via HttpOnly cookie; ensure no session tokens exist in localStorage
    if (typeof localStorage !== "undefined") {
      try {
        localStorage.removeItem("bizops_session_token");
      } catch {}
    }
    return res;
  },

  async login(data: { email: string; password?: string }): Promise<AuthResponse> {
    return this.loginUser(data);
  },

  async getCurrentUser(): Promise<AuthResponse> {
    try {
      return await request<AuthResponse>("/api/auth/me", {
        suppressUnauthorizedEvent: true,
      });
    } catch (err: any) {
      if (typeof localStorage !== "undefined" && err?.message?.includes("401")) {
        try {
          localStorage.removeItem("bizops_session_token");
        } catch {}
      }
      throw err;
    }
  },

  // User & Workspace Settings (DEF-003)
  async getSettings(): Promise<UserSettings> {
    return request<UserSettings>("/api/settings");
  },

  async updateSettings(payload: UserSettingsUpdatePayload): Promise<UserSettings & { status?: string }> {
    return request<UserSettings & { status?: string }>("/api/settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  },

  async getMe(email?: string): Promise<AuthResponse> {
    if (email) {
      return request<AuthResponse>(`/api/auth/me?email=${encodeURIComponent(email)}`);
    }
    return this.getCurrentUser();
  },

  async getCsrfToken(): Promise<{ csrf_token: string }> {
    return request<{ csrf_token: string }>("/api/auth/csrf");
  },

  async getSessionStatus(): Promise<SessionStatusResponse> {
    return request<SessionStatusResponse>("/api/auth/session-status", {
      headers: { "X-Passive-Polling": "true" }
    });
  },

  async extendSession(): Promise<SessionExtendResponse> {
    return request<SessionExtendResponse>("/api/auth/session-extend", {
      method: "POST"
    });
  },

  async logoutUser(): Promise<{ status: string; message?: string }> {
    try {
      return await request<{ status: string; message?: string }>("/api/auth/logout", {
        method: "POST",
      });
    } finally {
      if (typeof localStorage !== "undefined") {
        localStorage.removeItem("bizops_session_token");
        localStorage.removeItem("bizops_user");
      }
      inMemoryCsrfToken = null;
    }
  },

  async logout(): Promise<{ status: string; message?: string }> {
    return this.logoutUser();
  },
};

