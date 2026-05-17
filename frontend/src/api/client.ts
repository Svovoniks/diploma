export type StreamMode = "rgb_only" | "thermal_only" | "rgb_thermal";

export interface StreamListItem {
  id: number;
  name: string;
  mode: StreamMode;
  created_at: string;
  status: string;
  active_modality: string | null;
}

export interface StreamDetail extends StreamListItem {
  rgb_url: string | null;
  thermal_url: string | null;
  annotated_video_url: string;
  calibration_json: Record<string, unknown>;
  has_rgb_mask: boolean;
  has_thermal_mask: boolean;
  error_message: string | null;
}

export interface StreamMetrics {
  average_speed: number;
  vehicles_per_minute: number;
  avg_vehicle_count: number;
  model_fps: number;
  model_latency_ms: number;
  inference_round_trip_ms: number;
  frame_processing_ms: number;
  capture_wait_ms: number;
  line_counts: Array<{
    line_id: string;
    vehicles_per_minute: number;
  }>;
  active_modality: string | null;
  status: string;
  error_message: string | null;
}

const API_BASE = import.meta.env.VITE_API_BASE ?? "/api";
const MEDIAMTX_WEBRTC_BASE = import.meta.env.VITE_MEDIAMTX_WEBRTC_BASE ?? "http://localhost:8889";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, init);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail ?? `Request failed: ${response.status}`);
  }
  return response.json() as Promise<T>;
}

export function listStreams(): Promise<StreamListItem[]> {
  return request<StreamListItem[]>("/streams");
}

export function getStream(id: string): Promise<StreamDetail> {
  return request<StreamDetail>(`/streams/${id}`);
}

export function getMetrics(id: string): Promise<StreamMetrics> {
  return request<StreamMetrics>(`/streams/${id}/metrics`);
}

export function restartStream(id: string): Promise<{ message: string }> {
  return request<{ message: string }>(`/streams/${id}/restart`, { method: "POST" });
}

export function deleteStream(id: string): Promise<{ message: string }> {
  return request<{ message: string }>(`/streams/${id}`, { method: "DELETE" });
}

export function createStream(formData: FormData): Promise<StreamDetail> {
  return request<StreamDetail>("/streams", {
    method: "POST",
    body: formData
  });
}

export function metricsEventsUrl(id: string): string {
  return `${API_BASE}/streams/${id}/events`;
}

export function mediaMtxWebrtcUrl(id: string, sourceUrl?: string | null): string {
  const baseUrl = sourceUrl || `${MEDIAMTX_WEBRTC_BASE.replace(/\/$/, "")}/streams/${id}/annotated`;
  const url = new URL(baseUrl, window.location.href);
  url.searchParams.set("controls", "false");
  url.searchParams.set("muted", "true");
  url.searchParams.set("autoplay", "true");
  return url.toString();
}
