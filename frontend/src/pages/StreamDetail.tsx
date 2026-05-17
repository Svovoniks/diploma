import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { deleteStream, getMetrics, getStream, mediaMtxWebrtcUrl, metricsEventsUrl, restartStream, StreamDetail as StreamDetailType, StreamMetrics } from "../api/client";

function StreamDetail() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const [stream, setStream] = useState<StreamDetailType | null>(null);
  const [metrics, setMetrics] = useState<StreamMetrics | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getStream(id).then(setStream).catch((err: Error) => setError(err.message));
  }, [id]);

  useEffect(() => {
    let closed = false;
    getMetrics(id)
      .then((next) => {
        if (!closed) setMetrics(next);
      })
      .catch((err: Error) => {
        if (!closed) setError(err.message);
      });

    const events = new EventSource(metricsEventsUrl(id));
    events.onmessage = (event) => {
      setMetrics(JSON.parse(event.data) as StreamMetrics);
      setError(null);
    };
    events.onerror = () => {
      if (!closed) setError("Live metrics connection lost. Retrying...");
    };
    return () => {
      closed = true;
      events.close();
    };
  }, [id]);

  async function handleRestart() {
    setError(null);
    await restartStream(id);
    const refreshed = await getStream(id);
    setStream(refreshed);
    setMetrics(null);
  }

  async function handleDelete() {
    if (!stream) return;
    const confirmed = window.confirm(`Delete "${stream.name}"? This will stop the worker and remove its metrics.`);
    if (!confirmed) return;

    setError(null);
    await deleteStream(id);
    navigate("/");
  }

  if (error) {
    return <div className="status-panel danger">{error}</div>;
  }

  if (!stream) {
    return <div className="status-panel">Loading stream...</div>;
  }

  const activeModality = metrics?.active_modality ?? stream.active_modality ?? "pending";
  const status = metrics?.status ?? stream.status;
  const message = metrics ? metrics.error_message : stream.error_message;
  const lineCounts = metrics?.line_counts ?? [];

  return (
    <section className="page-section">
      <div className="section-heading">
        <div>
          <Link className="back-link" to="/">Streams</Link>
          <h1>{stream.name}</h1>
        </div>
        <div className="detail-actions">
          <span className={`status-badge ${status}`}>{status}</span>
          <span className="modality-badge">{activeModality}</span>
          <button type="button" onClick={handleRestart}>Restart</button>
          <button type="button" className="delete-action" onClick={handleDelete}>Delete</button>
        </div>
      </div>

      {message && <div className="status-panel danger">{message}</div>}

      <div className="detail-layout">
        <div className="video-panel">
          <iframe
            src={mediaMtxWebrtcUrl(id, stream.annotated_video_url)}
            title={`${stream.name} detections`}
            allow="autoplay; fullscreen; encrypted-media; picture-in-picture"
          />
        </div>
        <aside className="metrics-panel">
          <div>
            <span>Model processing FPS</span>
            <strong>{metrics?.model_fps.toFixed(1) ?? "0.0"}</strong>
          </div>
          <div className="timing-metrics">
            <span>Processing timings</span>
            <ul>
              <li>
                <span>Camera wait</span>
                <strong>{metrics?.capture_wait_ms.toFixed(0) ?? "0"} ms</strong>
              </li>
              <li>
                <span>Model</span>
                <strong>{metrics?.model_latency_ms.toFixed(0) ?? "0"} ms</strong>
              </li>
              <li>
                <span>Inference request</span>
                <strong>{metrics?.inference_round_trip_ms.toFixed(0) ?? "0"} ms</strong>
              </li>
              <li>
                <span>Full frame</span>
                <strong>{metrics?.frame_processing_ms.toFixed(0) ?? "0"} ms</strong>
              </li>
            </ul>
          </div>
          <div>
            <span>Average speed</span>
            <strong>{metrics?.average_speed.toFixed(1) ?? "0.0"} km/h</strong>
          </div>
          <div>
            <span>Total line crossings per minute</span>
            <strong>{metrics?.vehicles_per_minute ?? 0}</strong>
          </div>
          <div className="line-counts">
            <span>Crossings by line per minute</span>
            {lineCounts.length > 0 ? (
              <ul>
                {lineCounts.map((line) => (
                  <li key={line.line_id}>
                    <span>{line.line_id}</span>
                    <strong>{line.vehicles_per_minute}</strong>
                  </li>
                ))}
              </ul>
            ) : (
              <strong>0</strong>
            )}
          </div>
          <div>
            <span>Average in frame count per minute</span>
            <strong>{metrics?.avg_vehicle_count.toFixed(1) ?? "0.0"}</strong>
          </div>
        </aside>
      </div>
    </section>
  );
}

export default StreamDetail;
