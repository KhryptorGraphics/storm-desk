import { NavLink, Route, Routes, Navigate } from "react-router-dom";
import NewRunPage from "./pages/NewRunPage";
import RunsPage from "./pages/RunsPage";
import RunDetailPage from "./pages/RunDetailPage";
import ArticleListPage from "./pages/ArticleListPage";
import ArticleViewPage from "./pages/ArticleViewPage";
import SettingsPage from "./pages/SettingsPage";
import ErrorBoundary from "./components/ErrorBoundary";
import { ToastProvider } from "./components/Toast";
export default function App() {
  return (
    <ErrorBoundary>
      <ToastProvider>
        <div className="app-layout">
          <nav className="sidebar">
            <h3>STORM</h3>
            <NavLink to="/runs" className={({ isActive }) => (isActive ? "active" : "")}>
              Runs
            </NavLink>
            <NavLink to="/runs/new" className={({ isActive }) => (isActive ? "active" : "")}>
              New Run
            </NavLink>
            <NavLink to="/articles" className={({ isActive }) => (isActive ? "active" : "")}>
              Articles
            </NavLink>
            <NavLink to="/settings" className={({ isActive }) => (isActive ? "active" : "")}>
              Settings
            </NavLink>
          </nav>
          <main className="main">
            <Routes>
              <Route path="/" element={<Navigate to="/runs" replace />} />
              <Route path="/runs" element={<RunsPage />} />
              <Route path="/runs/new" element={<NewRunPage />} />
              <Route path="/runs/:id" element={<RunDetailPage />} />
              <Route path="/articles" element={<ArticleListPage />} />
              <Route path="/articles/:id" element={<ArticleViewPage />} />
              <Route path="/settings" element={<SettingsPage />} />
            </Routes>
          </main>
        </div>
      </ToastProvider>
    </ErrorBoundary>
  );
}