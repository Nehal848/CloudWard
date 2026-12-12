import { useEffect } from 'react';
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import Footer from './components/Footer';
import Navbar from './components/Navbar';
import { AuthProvider, useAuth } from './context/AuthContext';
import AdminPage from './pages/AdminPage';
import AlertsPage from './pages/AlertsPage';
import ArchitecturePage from './pages/ArchitecturePage';
import DocsPage from './pages/DocsPage';
import FinOpsPage from './pages/FinOpsPage';
import IntelligencePage from './pages/IntelligencePage';
import LoginPage from './pages/LoginPage';
import NotFoundPage from './pages/NotFoundPage';
import OverviewPage from './pages/OverviewPage';
import ProjectDetailPage from './pages/ProjectDetailPage';
import SimulatorPage from './pages/SimulatorPage';

function ScrollToTop() {
  const { pathname, hash } = useLocation();
  useEffect(() => {
    if (hash) {
      const target = document.getElementById(hash.slice(1));
      if (target) {
        target.scrollIntoView({ behavior: 'smooth' });
        return;
      }
    }
    window.scrollTo({ top: 0, behavior: 'instant' });
  }, [pathname, hash]);
  return null;
}

function RequireAuth({ children }) {
  const { auth } = useAuth();
  const location = useLocation();
  if (!auth.signedIn) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }
  return children;
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <ScrollToTop />
        <div className="min-h-screen flex flex-col bg-ground text-inkPrimary">
          <a
            href="#main-content"
            className="sr-only focus:not-sr-only focus:fixed focus:top-4 focus:left-4 focus:z-50 btn-primary button-sm"
          >
            Skip to main content
          </a>
          <Navbar />
          <main id="main-content" className="flex-1">
            <Routes>
              <Route path="/" element={<OverviewPage />} />
              <Route path="/login" element={<LoginPage />} />
              <Route path="/admin" element={<RequireAuth><AdminPage /></RequireAuth>} />
              <Route path="/projects/:projectId" element={<RequireAuth><ProjectDetailPage /></RequireAuth>} />
              <Route path="/alerts" element={<RequireAuth><AlertsPage /></RequireAuth>} />
              <Route path="/finops" element={<RequireAuth><FinOpsPage /></RequireAuth>} />
              <Route path="/intelligence" element={<RequireAuth><IntelligencePage /></RequireAuth>} />
              <Route path="/architecture" element={<RequireAuth><ArchitecturePage /></RequireAuth>} />
              <Route path="/simulator" element={<RequireAuth><SimulatorPage /></RequireAuth>} />
              <Route path="/docs" element={<RequireAuth><DocsPage /></RequireAuth>} />
              <Route path="/404" element={<NotFoundPage />} />
              <Route path="*" element={<NotFoundPage />} />
            </Routes>
          </main>
          <Footer />
        </div>
      </BrowserRouter>
    </AuthProvider>
  );
}
