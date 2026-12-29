import { NextRequest, NextResponse } from "next/server";
import { lookup } from "dns/promises";
import net from "net";
import tls from "tls";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

type Check = { id: string; endpoint_id: string; status: "up" | "down"; availability: "up" | "blocked" | "down"; status_code: number | null; latency_ms: number | null; error: string | null; checked_at: string };
type Endpoint = { id: string; name: string; monitor_type: string; url: string; keyword: string | null; keyword_mode: string; target_port: number | null; method: string; interval_seconds: number; timeout_seconds: number; expected_status: number; failure_threshold: number; recovery_threshold: number; ssl_expiry_enabled: boolean; is_active: boolean; created_at: string; latest_check: Check | null };

const seed: Array<[string, string]> = [
  ["PulseWatch", "https://pulsewatch-three-phi.vercel.app"],
  ["Brahma", "https://automation-hub-brahma.vercel.app"],
  ["Twiggy Genie", "https://twiggy-genie-omega.vercel.app"],
  ["Portfolio", "https://adityacool-dev.vercel.app"],
];

type Store = { endpoints: Endpoint[]; checks: Check[]; maintenance: Record<string, unknown>[]; audit: Record<string, unknown>[] };
const g = globalThis as unknown as { __pulsewatch?: Store };
if (!g.__pulsewatch) {
  g.__pulsewatch = {
    endpoints: seed.map(([name, url], i) => ({ id: `seed-${i + 1}`, name, monitor_type: "http", url, keyword: null, keyword_mode: "exists", target_port: null, method: "GET", interval_seconds: 60, timeout_seconds: 10, expected_status: 200, failure_threshold: 2, recovery_threshold: 1, ssl_expiry_enabled: true, is_active: true, created_at: new Date().toISOString(), latest_check: null })),
    checks: [], maintenance: [], audit: [],
  };
}
const store = g.__pulsewatch;

function isPrivateHost(host: string) {
  return host === "localhost" || host.endsWith(".local") || /^(127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|0\.|::1)/.test(host);
}

async function runCheck(ep: Endpoint): Promise<Check> {
  const start = Date.now();
  let statusCode: number | null = null;
  let error: string | null = null;
  let up = false;
  try {
    if (ep.monitor_type === "port" || ep.monitor_type === "ping") {
      const host = ep.url.replace(/^https?:\/\//, "").split("/")[0].split(":")[0];
      if (isPrivateHost(host)) throw new Error("Private hosts are not allowed");
      const port = ep.target_port ?? 443;
      await new Promise<void>((resolve, reject) => {
        const socket = net.connect({ host, port, timeout: ep.timeout_seconds * 1000 });
        socket.once("connect", () => { socket.end(); resolve(); });
        socket.once("timeout", () => { socket.destroy(); reject(new Error("Connection timed out")); });
        socket.once("error", reject);
      });
      up = true;
    } else {
      const url = new URL(ep.url);
      if (!["http:", "https:"].includes(url.protocol) || isPrivateHost(url.hostname)) throw new Error("Only public HTTP/HTTPS URLs are allowed");
      const res = await fetch(url, { method: ep.method === "HEAD" ? "HEAD" : "GET", redirect: "follow", signal: AbortSignal.timeout(ep.timeout_seconds * 1000), headers: { "user-agent": "PulseWatch/1.0" } });
      statusCode = res.status;
      up = res.status === ep.expected_status || (ep.expected_status === 200 && res.status >= 200 && res.status < 400);
      if (up && ep.monitor_type === "keyword" && ep.keyword) {
        const text = (await res.text()).toLowerCase();
        const found = text.includes(ep.keyword.toLowerCase());
        up = ep.keyword_mode === "not_exists" ? !found : found;
        if (!up) error = ep.keyword_mode === "not_exists" ? "Keyword found on page" : "Keyword missing on page";
      }
      if (!up && !error) error = `Expected HTTP ${ep.expected_status}, got ${res.status}`;
    }
  } catch (e) {
    error = e instanceof Error ? e.message : "Check failed";
  }
  const check: Check = { id: crypto.randomUUID(), endpoint_id: ep.id, status: up ? "up" : "down", availability: up ? "up" : "down", status_code: statusCode, latency_ms: Date.now() - start, error, checked_at: new Date().toISOString() };
  ep.latest_check = check;
  store.checks.push(check);
  if (store.checks.length > 2000) store.checks.splice(0, store.checks.length - 2000);
  return check;
}

async function ensureChecked() {
  const stale = store.endpoints.filter((e) => e.is_active && (!e.latest_check || Date.now() - new Date(e.latest_check.checked_at).getTime() > 30_000));
  if (stale.length) await Promise.all(stale.map(runCheck));
}

function summary() {
  const eps = store.endpoints;
  const lat = eps.flatMap((e) => e.latest_check?.latency_ms != null ? [e.latest_check.latency_ms] : []);
  return { total: eps.length, up: eps.filter((e) => e.is_active && e.latest_check?.availability === "up").length, down: eps.filter((e) => e.is_active && e.latest_check?.availability === "down").length, blocked: 0, paused: eps.filter((e) => !e.is_active).length, average_latency_ms: lat.length ? lat.reduce((a, b) => a + b, 0) / lat.length : null };
}

async function handle(req: NextRequest, path: string[]) {
  const joined = path.join("/");
  const body = req.method === "GET" || req.method === "DELETE" ? {} : await req.json().catch(() => ({}));
  if (joined === "auth/status") return { enabled: false, authenticated: true, email: null, role: "operator" };
  if (joined === "auth/login") return { enabled: false, authenticated: true, email: body.email ?? null, role: "operator" };
  if (joined === "auth/logout") return null;
  if (joined === "public/status") {
    await ensureChecked();
    const today = new Date();
    return { name: "PulseWatch", state: store.endpoints.some((e) => e.latest_check?.availability === "down") ? "degraded" : "operational", updated_at: new Date().toISOString(), services: store.endpoints.map((e) => ({ name: e.name, status: e.latest_check?.availability ?? "up", checked_at: e.latest_check?.checked_at ?? null, uptime_90d_percentage: e.latest_check?.availability === "up" ? 100 : 0, history_90d: Array.from({ length: 90 }, (_, i) => { const d = new Date(today); d.setDate(d.getDate() - (89 - i)); return { date: d.toISOString().slice(0, 10), state: i === 89 ? (e.latest_check?.availability === "up" ? "up" : "down") : "no_data" }; }) })), recent_incidents: [] };
  }
  if (joined === "endpoints" && req.method === "GET") { await ensureChecked(); return store.endpoints; }
  if (joined === "endpoints" && req.method === "POST") {
    const ep: Endpoint = { id: crypto.randomUUID(), name: String(body.name || "Monitor"), monitor_type: String(body.monitor_type || "http"), url: String(body.url || ""), keyword: body.keyword ?? null, keyword_mode: String(body.keyword_mode || "exists"), target_port: body.target_port ?? null, method: String(body.method || "GET"), interval_seconds: Number(body.interval_seconds || 60), timeout_seconds: Number(body.timeout_seconds || 10), expected_status: Number(body.expected_status || 200), failure_threshold: Number(body.failure_threshold || 2), recovery_threshold: Number(body.recovery_threshold || 1), ssl_expiry_enabled: Boolean(body.ssl_expiry_enabled), is_active: true, created_at: new Date().toISOString(), latest_check: null };
    store.endpoints.push(ep);
    return ep;
  }
  if (joined === "dashboard/summary") { await ensureChecked(); return summary(); }
  if (joined === "incidents") return [];
  if (joined.startsWith("incidents/")) return { detail: "No incidents" };
  if (joined === "maintenance" && req.method === "GET") return store.maintenance;
  if (joined === "maintenance" && req.method === "POST") { const m = { id: crypto.randomUUID(), ...body, created_at: new Date().toISOString() }; store.maintenance.push(m); return m; }
  if (joined.startsWith("maintenance/") && req.method === "DELETE") { store.maintenance = store.maintenance.filter((m) => m.id !== path[1]); return null; }
  if (joined === "notifications/status") return { telegram: false, webhook: false, email: false, channels: {} };
  if (joined === "audit") return store.audit;
  if (path[0] === "endpoints" && path[1]) {
    const ep = store.endpoints.find((e) => e.id === path[1]);
    if (!ep) return NextResponse.json({ detail: "Monitor not found" }, { status: 404 });
    if (path[2] === "metrics") {
      await ensureChecked();
      const series = store.checks.filter((c) => c.endpoint_id === ep.id);
      const ok = series.filter((c) => c.availability === "up").length;
      const lat = series.flatMap((c) => c.latency_ms != null ? [c.latency_ms] : []).sort((a, b) => a - b);
      return { endpoint_id: ep.id, window_hours: Number(req.nextUrl.searchParams.get("hours") || 24), total_checks: series.length, successful_checks: ok, uptime_percentage: series.length ? Math.round((ok / series.length) * 10000) / 100 : null, average_latency_ms: lat.length ? lat.reduce((a, b) => a + b, 0) / lat.length : null, p95_latency_ms: lat.length ? lat[Math.min(lat.length - 1, Math.floor(lat.length * 0.95))] : null, incident_count: 0, series };
    }
    if (path[2] === "check" && req.method === "POST") return runCheck(ep);
    if (path[2] === "diagnostics") {
      const host = ep.url.replace(/^https?:\/\//, "").split("/")[0].split(":")[0];
      const start = Date.now();
      const addresses = await lookup(host, { all: true }).catch(() => []);
      let tlsInfo: { issuer: string | null; expires: string | null; days: number | null } = { issuer: null, expires: null, days: null };
      if (ep.url.startsWith("https://")) {
        tlsInfo = await new Promise((resolve) => {
          const socket = tls.connect({ host, port: 443, servername: host, timeout: 8000 }, () => {
            const cert = socket.getPeerCertificate();
            const expires = cert.valid_to ? new Date(cert.valid_to) : null;
            socket.end();
            resolve({ issuer: cert.issuer?.O ?? cert.issuer?.CN ?? null, expires: expires?.toISOString() ?? null, days: expires ? Math.floor((expires.getTime() - Date.now()) / 86400000) : null });
          });
          socket.once("error", () => resolve(tlsInfo));
          socket.once("timeout", () => { socket.destroy(); resolve(tlsInfo); });
        });
      }
      return { hostname: host, resolved_addresses: addresses.map((a) => a.address), dns_latency_ms: Date.now() - start, tls_enabled: ep.url.startsWith("https://"), tls_issuer: tlsInfo.issuer, tls_expires_at: tlsInfo.expires, tls_days_remaining: tlsInfo.days, tls_status: !ep.url.startsWith("https://") ? "not_applicable" : tlsInfo.days == null ? "warning" : tlsInfo.days < 0 ? "expired" : tlsInfo.days < 30 ? "warning" : "valid" };
    }
    if (req.method === "PATCH") { Object.assign(ep, body); return ep; }
    if (req.method === "DELETE") { store.endpoints = store.endpoints.filter((e) => e.id !== ep.id); return null; }
  }
  return NextResponse.json({ detail: "Not found" }, { status: 404 });
}

async function dispatch(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  const result = await handle(req, path);
  if (result instanceof NextResponse) return result;
  if (result === null) return new NextResponse(null, { status: 204 });
  return NextResponse.json(result);
}

export const GET = dispatch;
export const POST = dispatch;
export const PATCH = dispatch;
export const DELETE = dispatch;
