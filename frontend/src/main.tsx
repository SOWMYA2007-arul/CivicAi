import { StrictMode, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import "./index.css";
import { AuthProvider, homeFor, useAuth } from "./auth";
import Layout from "./components/Layout";
import { Spinner } from "./components/ui";
import type { Role } from "./types";
import Login from "./pages/Login";
import Register from "./pages/Register";
import MyComplaints from "./pages/citizen/MyComplaints";
import NewComplaint from "./pages/citizen/NewComplaint";
import CitizenComplaint from "./pages/citizen/CitizenComplaint";
import OfficerDashboard from "./pages/officer/OfficerDashboard";
import OfficerComplaint from "./pages/officer/OfficerComplaint";
import AdminDashboard from "./pages/admin/AdminDashboard";

function Guard({ roles, children }: { roles: Role[]; children: ReactNode }) {
  const { user, loading } = useAuth();
  if (loading) return <div className="p-10"><Spinner label="Loading…" /></div>;
  if (!user) return <Navigate to="/login" replace />;
  if (!roles.includes(user.role)) return <Navigate to={homeFor(user)} replace />;
  return <>{children}</>;
}

function Home() {
  const { user, loading } = useAuth();
  if (loading) return <div className="p-10"><Spinner label="Loading…" /></div>;
  return <Navigate to={homeFor(user)} replace />;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Register />} />
          <Route element={<Guard roles={["citizen"]}><Layout /></Guard>}>
            <Route path="/citizen" element={<MyComplaints />} />
            <Route path="/citizen/new" element={<NewComplaint />} />
            <Route path="/citizen/complaints/:id" element={<CitizenComplaint />} />
          </Route>
          <Route element={<Guard roles={["officer", "dept_head"]}><Layout /></Guard>}>
            <Route path="/officer" element={<OfficerDashboard />} />
            <Route path="/officer/complaints/:id" element={<OfficerComplaint />} />
          </Route>
          <Route element={<Guard roles={["admin"]}><Layout /></Guard>}>
            <Route path="/admin" element={<AdminDashboard />} />
            <Route path="/admin/complaints/:id" element={<OfficerComplaint adminView />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  </StrictMode>,
);
