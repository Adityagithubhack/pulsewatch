"use client";

import { useEffect, useState } from "react";
import { BackButton } from "../../components/BackButton";
import { API_URL } from "../../lib/api";

type HistoryDay = { date: string; state: "up" | "degraded" | "down" | "no_data" };
type PublicService = {
  name: string;
  status: string;
  checked_at: string | null;
  uptime_90d_percentage: number | null;
  history_90d: HistoryDay[];
};
type PublicIncident = {
  service: string;
  opened_at: string;
  resolved_at: string | null;
  state: string;
};
type PublicStatus = {
  name: string;
  state: string;
  updated_at: string;
  services: PublicService[];
  recent_incidents: PublicIncident[];
};

export default function StatusPage() {
  const [data, setData] = useState<PublicStatus | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    async function load() {
      try {
        const response = await fetch(`${API_URL}/api/public/status`, { cache: "no-store" });
        if (!response.ok) throw new Error("Status feed unavailable");
        setData(await response.json());
        setError("");
      } catch (caught) {
        setError(caught instanceof Error ? caught.message : "Status feed unavailable");
      }
    }
    void load();
    const timer = window.setInterval(() => void load(), 30_000);
    return () => window.clearInterval(timer);
  }, []);

  const operational = data?.state === "operational";
  return (
    <main className="public-status-page">
      <header>
        <div className="public-header-left">
          <BackButton />
          <a href="/" className="public-brand">
            <span className="brand-mark"><i /><i /><i /></span>PulseWatch
          </a>
        </div>
        <span>Service Status</span>
      </header>
      <section className="status-hero">
        <p className="eyebrow">Live service health</p>
        <h1>{data?.name ?? "System status"}</h1>
        <p>Availability and incident information for monitored services.</p>
      </section>
      {error && <div className="public-state error-state"><i />{error}</div>}
      {!error && (
        <div className={`public-state ${operational ? "operational" : "degraded"}`}>
          <i />
          <div>
            <strong>{!data ? "Loading current status…" : operational ? "All systems operational" : data.state.replaceAll("_", " ")}</strong>
            <span>{data ? `Last updated ${new Date(data.updated_at).toLocaleString()}` : "Connecting to telemetry"}</span>
          </div>
        </div>
      )}
      <section className="public-services">
        <div className="public-section-title">
          <h2>Services</h2>
          <span>{data?.services.length ?? 0} components · 90-day history</span>
        </div>
        {data?.services.map((service) => (
          <article key={service.name} className="public-service">
            <div className="public-service-head">
              <div>
                <strong>{service.name}</strong>
                <span>{service.checked_at ? `Checked ${new Date(service.checked_at).toLocaleString()}` : "Awaiting first check"}</span>
              </div>
              <div className="public-uptime">
                <strong>{service.uptime_90d_percentage == null ? "—" : `${service.uptime_90d_percentage.toFixed(2)}%`}</strong>
                <span>90-day uptime</span>
              </div>
              <span className={`public-service-state ${service.status}`}>
                {service.status === "up" ? "Operational" : service.status}
              </span>
            </div>
            <div className="history-bars" role="img" aria-label={`${service.name} 90-day availability history`}>
              {(service.history_90d ?? []).map((day) => (
                <i key={day.date} className={day.state} title={`${day.date}: ${day.state.replace("_", " ")}`} />
              ))}
            </div>
            <div className="history-axis"><span>90 days ago</span><span>Today</span></div>
          </article>
        ))}
        {data && !data.services.length && (
          <div className="empty-state"><strong>No public services configured</strong></div>
        )}
      </section>
      <section className="public-services">
        <div className="public-section-title">
          <h2>Recent incidents</h2>
          <span>{data?.recent_incidents.length ?? 0} latest</span>
        </div>
        {data?.recent_incidents.map((incident) => (
          <article key={`${incident.service}-${incident.opened_at}`} className="public-incident">
            <div>
              <strong>{incident.service}</strong>
              <span>
                Opened {new Date(incident.opened_at).toLocaleString()}
                {incident.resolved_at ? ` · Resolved ${new Date(incident.resolved_at).toLocaleString()}` : ""}
              </span>
            </div>
            <span className={`public-service-state ${incident.state === "resolved" ? "up" : "down"}`}>
              {incident.state}
            </span>
          </article>
        ))}
        {data && !data.recent_incidents.length && (
          <div className="empty-state"><strong>No incidents recorded</strong></div>
        )}
      </section>
      <footer>Powered by PulseWatch · Automatic updates every 30 seconds</footer>
    </main>
  );
}
