import { Link, Route, Routes, useLocation } from "react-router-dom";
import AddStream from "./pages/AddStream";
import StreamDetail from "./pages/StreamDetail";
import StreamList from "./pages/StreamList";

function App() {
  const location = useLocation();
  return (
    <div className="app-shell">
      <header className="topbar">
        <Link className="brand" to="/">Traffic Detection</Link>
        <nav className="nav-actions">
          {location.pathname !== "/add" && <Link className="primary-action" to="/add">+ Add stream</Link>}
        </nav>
      </header>
      <main>
        <Routes>
          <Route path="/" element={<StreamList />} />
          <Route path="/add" element={<AddStream />} />
          <Route path="/streams/:id" element={<StreamDetail />} />
        </Routes>
      </main>
    </div>
  );
}

export default App;
