import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { deleteStream, listStreams, StreamListItem } from "../api/client";

function formatDate(value: string) {
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short"
  }).format(new Date(value));
}

function StreamList() {
  const [streams, setStreams] = useState<StreamListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<number | null>(null);

  useEffect(() => {
    let active = true;

    async function refresh(showLoading: boolean) {
      if (showLoading) setLoading(true);
      try {
        const next = await listStreams();
        if (active) {
          setStreams(next);
          setError(null);
        }
      } catch (err) {
        if (active) setError((err as Error).message);
      } finally {
        if (active && showLoading) setLoading(false);
      }
    }

    refresh(true);
    const interval = window.setInterval(() => refresh(false), 2000);
    return () => {
      active = false;
      window.clearInterval(interval);
    };
  }, []);

  async function handleDelete(stream: StreamListItem) {
    const confirmed = window.confirm(`Delete "${stream.name}"? This will stop the worker and remove its metrics.`);
    if (!confirmed) return;

    setDeletingId(stream.id);
    try {
      await deleteStream(String(stream.id));
      setStreams((current) => current.filter((item) => item.id !== stream.id));
      setError(null);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setDeletingId(null);
    }
  }

  if (loading) {
    return <div className="status-panel">Loading streams...</div>;
  }

  if (error) {
    return <div className="status-panel danger">{error}</div>;
  }

  return (
    <section className="page-section">
      <div className="section-heading">
        <h1>Streams</h1>
        <span>{streams.length} configured</span>
      </div>

      {streams.length === 0 ? (
        <div className="empty-state">
          <h2>No streams yet</h2>
          <Link to="/add" className="primary-action">+ Add stream</Link>
        </div>
      ) : (
        <div className="stream-list">
          {streams.map((stream) => (
            <article className="stream-card" key={stream.id}>
              <Link className="stream-card-main" to={`/streams/${stream.id}`}>
                <div>
                  <h2>{stream.name}</h2>
                  <p>{formatDate(stream.created_at)}</p>
                </div>
                <div className="stream-meta">
                  <span className={`status-badge ${stream.status}`}>{stream.status}</span>
                  <span>{stream.active_modality ?? "pending"}</span>
                </div>
              </Link>
              <button
                type="button"
                className="delete-action"
                disabled={deletingId === stream.id}
                onClick={() => handleDelete(stream)}
              >
                {deletingId === stream.id ? "Deleting..." : "Delete"}
              </button>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}

export default StreamList;
