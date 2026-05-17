import { FormEvent, useState } from "react";
import { useNavigate } from "react-router-dom";
import { createStream, StreamMode } from "../api/client";

function AddStream() {
  const navigate = useNavigate();
  const [mode, setMode] = useState<StreamMode>("rgb_only");
  const [configYaml, setConfigYaml] = useState<File | null>(null);
  const [mask, setMask] = useState<File | null>(null);
  const [rgbMask, setRgbMask] = useState<File | null>(null);
  const [thermalMask, setThermalMask] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      if (!configYaml) {
        throw new Error("Config YAML is required.");
      }

      const formData = new FormData();
      formData.append("mode", mode);
      formData.append("config_yaml", configYaml);
      if (mask) formData.append("mask", mask);
      if (rgbMask) formData.append("rgb_mask", rgbMask);
      if (thermalMask) formData.append("thermal_mask", thermalMask);

      const created = await createStream(formData);
      navigate(`/streams/${created.id}`);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="page-section">
      <div className="section-heading">
        <h1>Add Stream</h1>
      </div>

      <form className="stream-form" onSubmit={handleSubmit}>
        {error && <div className="status-panel danger">{error}</div>}

        <div className="mode-tabs" role="tablist" aria-label="Mode">
          {[
            ["rgb_only", "RGB only"],
            ["thermal_only", "Thermal only"],
            ["rgb_thermal", "RGB + Thermal"]
          ].map(([value, label]) => (
            <button
              type="button"
              className={mode === value ? "selected" : ""}
              onClick={() => setMode(value as StreamMode)}
              key={value}
            >
              {label}
            </button>
          ))}
        </div>

        <label>
          Config YAML
          <input
            type="file"
            accept=".yml,.yaml"
            onChange={(event) => setConfigYaml(event.target.files?.[0] ?? null)}
            required
          />
        </label>

        <div className="subheading">Masks</div>
        {mode === "rgb_only" && (
          <label>
            RGB mask PNG
            <input type="file" accept="image/png" onChange={(event) => setMask(event.target.files?.[0] ?? null)} />
          </label>
        )}
        {mode === "thermal_only" && (
          <label>
            Thermal mask PNG
            <input type="file" accept="image/png" onChange={(event) => setMask(event.target.files?.[0] ?? null)} />
          </label>
        )}
        {mode === "rgb_thermal" && (
          <div className="form-grid">
            <label>
              RGB mask PNG
              <input type="file" accept="image/png" onChange={(event) => setRgbMask(event.target.files?.[0] ?? null)} />
            </label>
            <label>
              Thermal mask PNG
              <input type="file" accept="image/png" onChange={(event) => setThermalMask(event.target.files?.[0] ?? null)} />
            </label>
          </div>
        )}

        <div className="form-actions">
          <button type="submit" className="primary-action" disabled={submitting}>
            {submitting ? "Creating..." : "+ Create stream"}
          </button>
        </div>
      </form>
    </section>
  );
}

export default AddStream;
