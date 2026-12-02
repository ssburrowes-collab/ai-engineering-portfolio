import React, { useState } from "react";
import { Trash2 } from "lucide-react";
import { cancelAppointment } from "../api";
import type { AppointmentRecord, EscalationRecord } from "../types";

interface Props {
  appointments: AppointmentRecord[];
  escalations: EscalationRecord[];
  onRefresh: () => Promise<void>;
}

export const AppointmentsView: React.FC<Props> = ({
  appointments,
  escalations,
  onRefresh,
}) => {
  const [error, setError] = useState<string | null>(null);
  const [busyCode, setBusyCode] = useState<string | null>(null);

  const handleCancel = async (code: string) => {
    setBusyCode(code);
    setError(null);
    try {
      await cancelAppointment(code);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Cancel failed");
    } finally {
      setBusyCode(null);
    }
  };

  return (
    <div>
      {error && (
        <div className="error-banner" role="alert">
          {error}
        </div>
      )}

      <div className="card">
        <h3>Appointments ({appointments.length})</h3>
        {appointments.length === 0 ? (
          <p style={{ color: "var(--muted)" }}>No appointments booked yet.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Code</th>
                <th>Patient</th>
                <th>Phone</th>
                <th>Date</th>
                <th>Time</th>
                <th>Service</th>
                <th>Status</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {appointments.map((a) => (
                <tr key={a.confirmation_code}>
                  <td>{a.confirmation_code}</td>
                  <td>{a.patient_name}</td>
                  <td>{a.phone}</td>
                  <td>{a.date}</td>
                  <td>{a.time_slot}</td>
                  <td>{a.service_type}</td>
                  <td>
                    <span className={a.status === "booked" ? "badge badge-ok" : "badge badge-warn"}>
                      {a.status}
                    </span>
                  </td>
                  <td>
                    {a.status === "booked" && (
                      <button
                        type="button"
                        className="btn btn-danger"
                        disabled={busyCode === a.confirmation_code}
                        onClick={() => handleCancel(a.confirmation_code)}
                      >
                        <Trash2 size={13} /> Cancel
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <div className="card">
        <h3>Human escalations ({escalations.length})</h3>
        {escalations.length === 0 ? (
          <p style={{ color: "var(--muted)" }}>No escalations logged.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Ticket</th>
                <th>Urgency</th>
                <th>Caller</th>
                <th>Phone</th>
                <th>Reason</th>
              </tr>
            </thead>
            <tbody>
              {escalations.map((e) => (
                <tr key={e.ticket_id}>
                  <td>{e.ticket_id}</td>
                  <td>
                    <span className={e.urgency === "urgent" ? "badge badge-warn" : "badge badge-ok"}>
                      {e.urgency}
                    </span>
                  </td>
                  <td>{e.caller_name}</td>
                  <td>{e.callback_phone}</td>
                  <td>{e.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
};
