import React, { useMemo, useState } from "react";
import { RefreshCw, Trash2, X } from "lucide-react";
import { cancelAppointment } from "../api";
import { formatShortDate, type AppointmentRecord, type EscalationRecord } from "../types";

interface Props {
  loading: boolean;
  appointments: AppointmentRecord[];
  escalations: EscalationRecord[];
  onRefresh: () => Promise<void>;
}

const URGENCY_RANK: Record<EscalationRecord["urgency"], number> = {
  urgent: 0,
  medium: 1,
  low: 2,
};

function urgencyBadgeClass(urgency: EscalationRecord["urgency"]): string {
  if (urgency === "urgent") return "badge badge-danger";
  if (urgency === "medium") return "badge badge-warn";
  return "badge badge-neutral";
}

export const AppointmentsView: React.FC<Props> = ({
  loading,
  appointments,
  escalations,
  onRefresh,
}) => {
  const [error, setError] = useState<string | null>(null);
  const [busyCode, setBusyCode] = useState<string | null>(null);
  const [confirmCode, setConfirmCode] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<"all" | "booked" | "cancelled">("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [refreshing, setRefreshing] = useState(false);

  const filteredAppointments = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return appointments.filter((a) => {
      if (statusFilter !== "all" && a.status !== statusFilter) return false;
      if (
        q &&
        !`${a.confirmation_code} ${a.patient_name} ${a.phone} ${a.service_type} ${a.date}`
          .toLowerCase()
          .includes(q)
      ) {
        return false;
      }
      return true;
    });
  }, [appointments, statusFilter, searchQuery]);

  const sortedEscalations = useMemo(() => {
    return [...escalations].sort(
      (a, b) => (URGENCY_RANK[a.urgency] ?? 9) - (URGENCY_RANK[b.urgency] ?? 9),
    );
  }, [escalations]);

  const handleCancel = async (code: string) => {
    setBusyCode(code);
    setError(null);
    try {
      await cancelAppointment(code);
      setConfirmCode(null);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Cancel failed");
    } finally {
      setBusyCode(null);
    }
  };

  const handleManualRefresh = async () => {
    setRefreshing(true);
    try {
      await onRefresh();
    } finally {
      setRefreshing(false);
    }
  };

  const bookedCount = appointments.filter((a) => a.status === "booked").length;

  return (
    <div>
      {error && (
        <div className="error-banner" role="alert">
          <div className="row-between">
            <span>{error}</span>
            <button
              type="button"
              className="btn btn-sm"
              aria-label="Dismiss error"
              onClick={() => setError(null)}
            >
              <X size={14} aria-hidden="true" />
            </button>
          </div>
        </div>
      )}

      <div className="card">
        <div className="row-between mb-sm">
          <h2>
            Appointments ({bookedCount} active / {appointments.length} total)
          </h2>
          <div className="row">
            <input
              type="search"
              aria-label="Search appointments"
              placeholder="Search patient, code, or date..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
            />
            <select
              aria-label="Filter appointment status"
              value={statusFilter}
              onChange={(e) =>
                setStatusFilter(e.target.value as "all" | "booked" | "cancelled")
              }
            >
              <option value="all">All statuses</option>
              <option value="booked">Booked only</option>
              <option value="cancelled">Cancelled only</option>
            </select>
            <button
              type="button"
              className="btn btn-sm"
              disabled={refreshing}
              onClick={() => void handleManualRefresh()}
            >
              <RefreshCw size={14} aria-hidden="true" />
              <span>{refreshing ? "Refreshing..." : "Refresh"}</span>
            </button>
          </div>
        </div>

        {loading && appointments.length === 0 ? (
          <div className="skeleton-block">Loading clinic schedule...</div>
        ) : filteredAppointments.length === 0 ? (
          <p className="muted">
            {appointments.length === 0
              ? "No appointments booked yet."
              : "No appointments match the current search or filter."}
          </p>
        ) : (
          <div className="table-wrap">
            <table className="responsive-table">
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Patient</th>
                  <th>Phone</th>
                  <th>Date</th>
                  <th>Time</th>
                  <th>Service</th>
                  <th>Status</th>
                  <th>Booked</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {filteredAppointments.map((a) => (
                  <tr key={a.confirmation_code}>
                    <td data-label="Code">
                      <code>{a.confirmation_code}</code>
                    </td>
                    <td data-label="Patient">{a.patient_name}</td>
                    <td data-label="Phone" className="num">
                      {a.phone}
                    </td>
                    <td data-label="Date" className="num">
                      {a.date}
                    </td>
                    <td data-label="Time" className="num">
                      {a.time_slot}
                    </td>
                    <td data-label="Service">{a.service_type}</td>
                    <td data-label="Status">
                      <span
                        className={a.status === "booked" ? "badge badge-ok" : "badge badge-neutral"}
                      >
                        {a.status}
                      </span>
                    </td>
                    <td data-label="Booked" className="muted small">
                      {formatShortDate(a.created_at)}
                    </td>
                    <td data-label="Action">
                      {a.status === "booked" &&
                        (confirmCode === a.confirmation_code ? (
                          <div className="row">
                            <button
                              type="button"
                              className="btn btn-sm btn-danger-solid"
                              disabled={busyCode === a.confirmation_code}
                              onClick={() => void handleCancel(a.confirmation_code)}
                            >
                              {busyCode === a.confirmation_code
                                ? "Cancelling..."
                                : `Confirm cancel`}
                            </button>
                            <button
                              type="button"
                              className="btn btn-sm"
                              disabled={busyCode === a.confirmation_code}
                              onClick={() => setConfirmCode(null)}
                            >
                              Keep
                            </button>
                          </div>
                        ) : (
                          <button
                            type="button"
                            className="btn btn-sm btn-danger"
                            aria-label={`Cancel appointment ${a.confirmation_code} for ${a.patient_name}`}
                            disabled={busyCode === a.confirmation_code}
                            onClick={() => setConfirmCode(a.confirmation_code)}
                          >
                            <Trash2 size={13} aria-hidden="true" />
                            <span>Cancel</span>
                          </button>
                        ))}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="card">
        <h2>Human escalations ({sortedEscalations.length})</h2>
        {loading && escalations.length === 0 ? (
          <div className="skeleton-block">Loading escalation tickets...</div>
        ) : sortedEscalations.length === 0 ? (
          <p className="muted">No escalations logged.</p>
        ) : (
          <div className="table-wrap">
            <table className="responsive-table">
              <thead>
                <tr>
                  <th>Ticket</th>
                  <th>Urgency</th>
                  <th>Caller</th>
                  <th>Phone</th>
                  <th>Reason</th>
                  <th>Logged</th>
                </tr>
              </thead>
              <tbody>
                {sortedEscalations.map((e) => (
                  <tr key={e.ticket_id}>
                    <td data-label="Ticket">
                      <code>{e.ticket_id}</code>
                    </td>
                    <td data-label="Urgency">
                      <span className={urgencyBadgeClass(e.urgency)}>{e.urgency}</span>
                    </td>
                    <td data-label="Caller">{e.caller_name}</td>
                    <td data-label="Phone" className="num">
                      {e.callback_phone}
                    </td>
                    <td data-label="Reason">{e.reason}</td>
                    <td data-label="Logged" className="muted small">
                      {formatShortDate(e.created_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
