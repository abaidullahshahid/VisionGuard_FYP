import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import Sidebar from "./Sidebar";
import { Icon } from "./Icons";
import { officerMenuItems as menuItems } from "./roleMenuItems";
import { api, apiErrorMessage } from "./api";
import { useNotificationRefresh } from "./NotificationBell";
import SelectMenu from "./SelectMenu";

const STATUS_LABELS = { compliant: "Compliant", "non-compliant": "Non-compliant", pending: "Pending" };
const statusClass = (s) => ({ compliant: "green", "non-compliant": "red", pending: "yellow" }[s] || "gray");
const emptyFilters = { status: "", location_id: "", department: "", date_from: "", date_to: "" };
const emptyStats = { compliant: 0, nonCompliant: 0, pending: 0, total: 0, totalViolations: 0, complianceRate: null };

const localToday = () => {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
};

const formatDay = (value) => {
  if (!value) return "Unknown";
  const [year, month, day] = String(value).slice(0, 10).split("-").map(Number);
  return new Date(year, month - 1, day).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short", year: "numeric" });
};

const queryParams = (filters) => Object.fromEntries(Object.entries(filters).filter(([, value]) => value !== ""));
const analyticsParams = ({ status, ...filters }) => queryParams(filters);

function DailyTrendChart({ title, rows, series, compliance = false }) {
  const maximum = Math.max(1, ...rows.flatMap(row => series.map(item => row[item.key] || 0)));
  return (
    <section className="content-section analytics-panel">
      <h3 className="section-title">{title}</h3>
      <p>Daily counts; bar lengths share a scale from 0 to {maximum}.</p>
      <div className="table-scroll" style={{ maxHeight: 320, overflowY: "auto" }}>
        <table>
          <thead><tr><th>Date</th>{series.map(item => <th key={item.key}>{item.label}</th>)}</tr></thead>
          <tbody>
            {rows.map(row => (
              <tr key={row.date}>
                <td style={{ whiteSpace: "nowrap" }}>{row.date}</td>
                {series.map(item => (
                  <td key={item.key}>
                    {compliance && !row.compliance_records ? <span>No record</span> : (
                      <div aria-label={`${row.date}, ${item.label}: ${row[item.key] || 0}`}>
                        <strong>{row[item.key] || 0}</strong>
                        <div className="bar-track" style={{ minWidth: 48 }} aria-hidden="true">
                          <span className={`bar-fill ${item.tone}`} style={{ width: `${((row[item.key] || 0) / maximum) * 100}%` }} />
                        </div>
                      </div>
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export default function ComplianceRecords() {
  const navigate = useNavigate();
  const [records, setRecords] = useState([]);
  const [locations, setLocations] = useState([]);
  const [stats, setStats] = useState(emptyStats);
  const [analytics, setAnalytics] = useState([]);
  const requestSequence = useRef(0);
  const [filters, setFilters] = useState(emptyFilters);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [generateDate, setGenerateDate] = useState(localToday());
  const [busy, setBusy] = useState("");
  const [review, setReview] = useState(null);

  const fetchData = useCallback(async (quiet = false) => {
    const requestId = ++requestSequence.current;
    if (!quiet) setLoading(true);
    try {
      const params = queryParams(filters);
      const [recordsRes, statsRes, analyticsRes] = await Promise.all([
        api.get("/officer/compliance-records", { params }),
        api.get("/officer/compliance-stats", { params }),
        api.get("/officer/compliance-records/analytics", { params: analyticsParams(filters) }),
      ]);
      if (requestId !== requestSequence.current) return;
      setRecords(recordsRes.data || []);
      setStats({ ...emptyStats, ...(statsRes.data || {}) });
      setAnalytics(analyticsRes.data?.rows || []);
      setError("");
    } catch (requestError) {
      if (requestId !== requestSequence.current) return;
      setRecords([]);
      setStats(emptyStats);
      setAnalytics([]);
      setError(apiErrorMessage(requestError, "Failed to load compliance records.", navigate));
    } finally {
      if (requestId === requestSequence.current) setLoading(false);
    }
  }, [filters, navigate]);

  useEffect(() => {
    if (!sessionStorage.getItem("token")) {
      navigate("/login", { replace: true });
      return;
    }
    fetchData();
  }, [fetchData, navigate]);

  useEffect(() => {
    api.get("/officer/locations").then((response) => setLocations(response.data || [])).catch(() => {});
  }, []);

  // New incidents and task updates change today's record.
  useNotificationRefresh(["incident", "task_update"], () => fetchData(true));

  const generate = async () => {
    setBusy("generate");
    setError("");
    setSuccess("");
    try {
      const response = await api.post("/officer/compliance-records/generate", { date: generateDate || null });
      setSuccess(response.data.detail);
      await fetchData(true);
    } catch (requestError) {
      setError(apiErrorMessage(requestError, "Could not generate compliance records.", navigate));
    } finally {
      setBusy("");
    }
  };

  const exportCsv = async (kind = "records") => {
    const analytical = kind === "analytics";
    setBusy(analytical ? "analytics-export" : "export");
    setError("");
    try {
      const response = await api.get(analytical ? "/officer/compliance-records/analytics/export" : "/officer/compliance-records/export", {
        params: analytical ? analyticsParams(filters) : queryParams(filters), responseType: "blob",
      });
      const disposition = response.headers?.["content-disposition"] || "";
      const filename = disposition.match(/filename="([^"]+)"/)?.[1] || `visionguard-${analytical ? "analytics" : "compliance"}-${localToday()}.csv`;
      const url = window.URL.createObjectURL(new Blob([response.data], { type: "text/csv" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
      setSuccess(`Exported ${analytical ? "filtered analytical data" : `${records.length} record(s)`} to ${filename}.`);
    } catch (requestError) {
      if (requestError.response?.data instanceof Blob) {
        try { requestError.response.data = JSON.parse(await requestError.response.data.text()); } catch {}
      }
      setError(apiErrorMessage(requestError, "Could not export the CSV file.", navigate));
    } finally {
      setBusy("");
    }
  };

  const openReview = (record) => {
    setReview({ record, status: record.status_source === "officer" ? record.status : "auto", notes: record.notes || "", error: "" });
  };

  const saveReview = async (event) => {
    event.preventDefault();
    setBusy("review");
    try {
      await api.patch(`/officer/compliance-records/${review.record.id}`, { status: review.status, notes: review.notes });
      setReview(null);
      setSuccess(`Review saved for ${review.record.location} (${formatDay(review.record.record_date || review.record.date)}).`);
      await fetchData(true);
    } catch (requestError) {
      setReview((current) => ({ ...current, error: apiErrorMessage(requestError, "Could not save the review.", navigate) }));
    } finally {
      setBusy("");
    }
  };

  const rate = stats.complianceRate;
  const statCards = [
    { label: "Incident-based Compliant Records", value: rate === null || rate === undefined ? "—" : `${rate}%`, icon: "chart", tone: "blue" },
    { label: "Compliant", value: stats.compliant, icon: "check", tone: "green" },
    { label: "Pending", value: stats.pending, icon: "clock", tone: "amber" },
    { label: "Non-Compliant", value: stats.nonCompliant, icon: "x", tone: "red" },
  ];
  const total = Math.max(stats.total || 0, 1);
  const compliantPct = ((stats.compliant || 0) / total) * 100;
  const pendingPct = ((stats.pending || 0) / total) * 100;
  const nonCompliantPct = ((stats.nonCompliant || 0) / total) * 100;
  const filtered = Object.values(filters).some(Boolean);
  const departments = [...new Set(locations.map(location => location.department).filter(Boolean))].sort();
  const daily = Object.values(analytics.reduce((days, row) => {
    if (!days[row.date]) days[row.date] = { date: row.date };
    Object.entries(row).forEach(([key, value]) => {
      if (key !== "location_id" && typeof value === "number") days[row.date][key] = (days[row.date][key] || 0) + value;
    });
    return days;
  }, {})).sort((a, b) => a.date.localeCompare(b.date));

  return (
    <div className="page-layout admin-shell">
      <Sidebar menuItems={menuItems} role="officer" />
      <main className="main-content">

        <div className="topbar">
          <div>
            <div className="topbar-title">Compliance Records</div>
            <div className="dashboard-subtitle">One record per location per day, built from that day's incidents and corrective actions.</div>
          </div>
          <div className="topbar-actions">
            <button type="button" className="btn btn-primary btn-sm" onClick={() => exportCsv()} disabled={Boolean(busy) || loading}>
              <Icon name="clipboard" size={16} /> {busy === "export" ? "Exporting..." : "Export CSV"}
            </button>
          </div>
        </div>

        <div className="stats-grid">
          {statCards.map((c, i) => (
            <div key={c.label} className="stat-item" style={{ animationDelay: `${i * 0.08}s` }}>
              <div className="stat-item-header">
                <div className={`stat-icon tone-${c.tone}`}><Icon name={c.icon} /></div>
                <span className="stat-label">{c.label}</span>
              </div>
              <div className={`stat-value tone-${c.tone}`}>{loading ? "…" : (c.value ?? 0)}</div>
            </div>
          ))}
        </div>

        <div className="content-section analytics-panel compliance-overview">
          <div className="panel-heading">
            <div>
              <h2 className="section-title">Incident-based Compliance Record Mix</h2>
              <p>{stats.total || 0} record(s) · {stats.totalViolations || 0} violation(s){filtered ? " · filtered" : ""}</p>
            </div>
            <span className="live-chip">Updates automatically</span>
          </div>
          <div className="bar-track compliance-stack">
            <span className="bar-fill green" style={{ width: `${compliantPct}%` }} />
            <span className="bar-fill amber" style={{ width: `${pendingPct}%` }} />
            <span className="bar-fill red" style={{ width: `${nonCompliantPct}%` }} />
          </div>
          <div className="compliance-legend">
            <div><span className="legend-dot green" /><strong>Compliant</strong><span>No violations detected that day.</span></div>
            <div><span className="legend-dot amber" /><strong>Pending</strong><span>Violations happened and are still being handled.</span></div>
            <div><span className="legend-dot red" /><strong>Non-compliant</strong><span>Violations happened; all of them have been handled.</span></div>
          </div>
          <p>Percentage of stored location/day records marked compliant, including officer overrides. This is not a PPE usage rate or proof of monitoring coverage.</p>
        </div>

        <div className="content-section filter-section">
          <div className="section-heading">
            <div>
              <h2 className="section-title">Generate Records</h2>
              <p>Records refresh by themselves every few minutes. Use this to build a past day or refresh now.</p>
            </div>
          </div>
          <div className="compliance-generate">
            <div className="form-group">
              <label className="form-label" htmlFor="generate-date">Day</label>
              <input id="generate-date" type="date" className="form-input" max={localToday()} value={generateDate} onChange={(e) => setGenerateDate(e.target.value)} />
            </div>
            <button type="button" className="btn btn-ghost" onClick={generate} disabled={busy === "generate" || !generateDate}>
              <Icon name="activity" size={16} /> {busy === "generate" ? "Generating..." : "Generate Records"}
            </button>
          </div>
        </div>

        <div className="content-section filter-section">
          <div className="section-heading">
            <div>
              <h2 className="section-title">Filters</h2>
              <p>Date, department and location apply to records, analytics and their CSV exports. Status applies only to the records and record summary.</p>
            </div>
          </div>
          <div className="compliance-filter-grid">
            <div className="form-group">
              <label className="form-label" htmlFor="filter-status">Status</label>
              <SelectMenu
                id="filter-status"
                value={filters.status}
                options={[
                  { value: "", label: "All" },
                  { value: "compliant", label: "Compliant" },
                  { value: "pending", label: "Pending" },
                  { value: "non-compliant", label: "Non-compliant" },
                ]}
                onChange={(status) => setFilters({ ...filters, status })}
              />
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="filter-location">Location</label>
              <SelectMenu
                id="filter-location"
                value={filters.location_id}
                options={[{ value: "", label: "All locations" }, ...locations.map((location) => ({ value: String(location.id), label: location.name }))]}
                onChange={(locationId) => setFilters({ ...filters, location_id: locationId })}
              />
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="filter-department">Department</label>
              <SelectMenu
                id="filter-department"
                value={filters.department}
                options={[{ value: "", label: "All departments" }, ...departments.map(department => ({ value: department, label: department }))]}
                onChange={(department) => setFilters({ ...filters, department })}
              />
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="filter-from">From</label>
              <input id="filter-from" type="date" className="form-input" value={filters.date_from} onChange={(e) => setFilters({ ...filters, date_from: e.target.value })} />
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="filter-to">To</label>
              <input id="filter-to" type="date" className="form-input" value={filters.date_to} onChange={(e) => setFilters({ ...filters, date_to: e.target.value })} />
            </div>
            <button type="button" className="btn btn-ghost btn-sm filter-clear" onClick={() => setFilters(emptyFilters)} disabled={!filtered}>Clear</button>
          </div>
        </div>

        {error && <div className="alert alert-error" role="alert">{error}</div>}
        {success && <div className="alert alert-success" role="status">{success}</div>}

        <section className="content-section">
          <div className="section-heading">
            <div>
              <h2 className="section-title">Safety Analytics</h2>
              <p>Counts from stored incidents and compliance records, grouped by server-local day. Location and department use current location details.</p>
            </div>
            <button type="button" className="btn btn-primary btn-sm" onClick={() => exportCsv("analytics")} disabled={Boolean(busy) || loading}>
              <Icon name="clipboard" size={16} /> {busy === "analytics-export" ? "Exporting..." : "Export Analytics CSV"}
            </button>
          </div>
          <p>PPE categories count incidents missing each item; one incident may appear in several categories. No PPE usage percentages are inferred.</p>
          <p>Status trends show the current stored status for each record's date, including officer overrides, rather than a history of status changes. Dates without records are omitted; zero incidents means none recorded, not verified safety.</p>
          {loading ? <p className="loading-text">Loading analytics...</p> : daily.length === 0 ? (
            <p className="loading-text">No incident or compliance records match the analytical filters.</p>
          ) : (
            <div className="admin-analytics-grid">
              <DailyTrendChart title="PPE Violation Trends" rows={daily} series={[
                { key: "helmet", label: "Helmet", tone: "blue" },
                { key: "vest", label: "Safety vest", tone: "amber" },
                { key: "gloves", label: "Gloves", tone: "green" },
              ]} />
              <DailyTrendChart title="Restricted-area Violation Trends" rows={daily} series={[
                { key: "restricted", label: "Recorded incidents", tone: "red" },
              ]} />
              <DailyTrendChart title="Incident-based Compliance Status Trends" rows={daily} compliance series={[
                { key: "compliant", label: "Compliant", tone: "green" },
                { key: "pending", label: "Pending", tone: "amber" },
                { key: "non_compliant", label: "Non-compliant", tone: "red" },
              ]} />
              <DailyTrendChart title="Incident Frequency" rows={daily} series={[
                { key: "incidents", label: "All recorded incidents", tone: "blue" },
                { key: "ppe_incidents", label: "PPE incidents", tone: "amber" },
                { key: "uncategorized_ppe", label: "PPE without item category", tone: "red" },
              ]} />
            </div>
          )}
        </section>

        <div className="content-section">
          <h2 className="section-title">Records</h2>
          {loading ? <p className="loading-text">Loading records...</p> :
           records.length === 0 ? (
             <p className="loading-text">{filtered ? "No records match these filters." : "No compliance records yet. Click Generate Records to build today's records."}</p>
           ) : (
            <div className="table-scroll">
              <table className="compliance-table">
                <thead><tr><th>Date</th><th>Location</th><th>Status</th><th>Violations</th><th>Actions</th><th>Summary &amp; remarks</th><th /></tr></thead>
                <tbody>
                  {records.map((record) => (
                    <tr key={record.id}>
                      <td style={{ whiteSpace: "nowrap", color: "var(--text2)" }}>{formatDay(record.record_date || record.date)}</td>
                      <td style={{ fontWeight: 600 }}><span className="table-icon"><Icon name="location" size={16} /></span>{record.location}</td>
                      <td>
                        <span className={`badge badge-${statusClass(record.status)}`}>{STATUS_LABELS[record.status] || record.status}</span>
                        <div className="compliance-meta">{record.status_source === "officer" ? `Set by ${record.officer || "officer"}` : "Automatic"}</div>
                      </td>
                      <td>
                        <strong>{record.violations}</strong>
                        {record.violations > 0 && (
                          <div className="compliance-meta">{record.ppe_violations} PPE · {record.restricted_violations} restricted</div>
                        )}
                      </td>
                      <td style={{ whiteSpace: "nowrap" }}>
                        {record.actions_total ? `${record.actions_resolved}/${record.actions_total} resolved` : <span style={{ color: "var(--text3)" }}>None</span>}
                      </td>
                      <td className="compliance-summary">
                        <div>{record.summary || "—"}</div>
                        {record.notes && <div className="compliance-remarks"><strong>Officer:</strong> {record.notes}</div>}
                      </td>
                      <td><button type="button" className="btn btn-ghost btn-sm" onClick={() => openReview(record)}>Review</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {review && (
          <div className="modal-backdrop" onMouseDown={() => setReview(null)}>
            <section className="modal-card" role="dialog" aria-modal="true" aria-labelledby="review-title" onMouseDown={(event) => event.stopPropagation()}>
              <div className="modal-header">
                <div>
                  <span className="modal-eyebrow">{formatDay(review.record.record_date || review.record.date)}</span>
                  <h2 id="review-title">Review: {review.record.location}</h2>
                </div>
                <button type="button" className="modal-close" onClick={() => setReview(null)} aria-label="Close review"><Icon name="x" size={18} /></button>
              </div>
              <form onSubmit={saveReview}>
                <div className="incident-detail-grid">
                  <div><span>Violations</span><strong>{review.record.violations} ({review.record.ppe_violations} PPE, {review.record.restricted_violations} restricted)</strong></div>
                  <div><span>Corrective actions</span><strong>{review.record.actions_resolved}/{review.record.actions_total} resolved</strong></div>
                  <div className="detail-span"><span>Summary</span><strong>{review.record.summary}</strong></div>
                </div>
                <div className="form-group" style={{ marginTop: 18 }}>
                  <label className="form-label" htmlFor="review-status">Status</label>
                  <SelectMenu
                    id="review-status"
                    value={review.status}
                    options={[
                      { value: "auto", label: `Automatic (${STATUS_LABELS[review.record.auto_status] || "from incidents"})`, description: "Follows the day's incidents and actions" },
                      { value: "compliant", label: "Compliant" },
                      { value: "pending", label: "Pending" },
                      { value: "non-compliant", label: "Non-compliant" },
                    ]}
                    onChange={(status) => setReview({ ...review, status })}
                  />
                </div>
                <div className="form-group" style={{ marginTop: 14 }}>
                  <label className="form-label" htmlFor="review-notes">Officer remarks</label>
                  <textarea id="review-notes" className="form-input notes-input" rows={4} value={review.notes} onChange={(e) => setReview({ ...review, notes: e.target.value })} placeholder="e.g. Site inspected, team briefed on helmet use." />
                </div>
                {review.error && <div className="alert alert-error" role="alert">{review.error}</div>}
                <div className="modal-actions">
                  <button type="button" className="btn btn-ghost" onClick={() => setReview(null)}>Cancel</button>
                  <button type="submit" className="btn btn-primary" disabled={busy === "review"}>{busy === "review" ? "Saving..." : "Save Review"}</button>
                </div>
              </form>
            </section>
          </div>
        )}
      </main>
    </div>
  );
}
