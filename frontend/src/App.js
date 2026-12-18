import React from "react";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { AuthProvider, useAuth } from "@/lib/auth";
import { Toaster } from "sonner";
import Layout from "@/components/Layout";

import Login from "@/pages/Login";
import Register from "@/pages/Register";
import ForgotPassword from "@/pages/ForgotPassword";
import ResetPassword from "@/pages/ResetPassword";
import PendingApproval from "@/pages/PendingApproval";
import Dashboard from "@/pages/Dashboard";
import QuickQuote from "@/pages/QuickQuote";
import NewShipment from "@/pages/NewShipment";
import Shipments from "@/pages/Shipments";
import ImportShipments from "@/pages/ImportShipments";
import ShipmentDetail from "@/pages/ShipmentDetail";
import AddressBook from "@/pages/AddressBook";
import MyParcels from "@/pages/MyParcels";
import Manifests from "@/pages/Manifests";
import Billing from "@/pages/Billing";
import TopUp from "@/pages/TopUp";
import PaymentSuccess from "@/pages/PaymentSuccess";
import PaymentCancel from "@/pages/PaymentCancel";
import Support from "@/pages/Support";
import MySubscription from "@/pages/MySubscription";
import AdminUsers from "@/pages/AdminUsers";
import AdminRates from "@/pages/AdminRates";
import AdminBroadcast from "@/pages/AdminBroadcast";
import ResellerCarriers from "@/pages/ResellerCarriers";
import ResellerPreferences from "@/pages/ResellerPreferences";
import SuperAdmin from "@/pages/SuperAdmin";
import CustomsTools from "@/pages/CustomsTools";

function Protected({ children }) {
  const { user, loading } = useAuth();
  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center text-slate-500">
        Caricamento…
      </div>
    );
  }
  if (!user) return <Navigate to="/login" replace />;
  return children;
}

function ApprovedRoute({ children }) {
  const { user } = useAuth();
  if (user.role === "user" && user.status !== "approved") {
    return <Navigate to="/pending" replace />;
  }
  return <Layout>{children}</Layout>;
}

function AdminRoute({ children }) {
  const { user } = useAuth();
  if (!["reseller_admin", "super_admin", "admin"].includes(user.role)) {
    return <Navigate to="/dashboard" replace />;
  }
  return <Layout>{children}</Layout>;
}

function SuperRoute({ children }) {
  const { user } = useAuth();
  if (user.role !== "super_admin") {
    return <Navigate to="/dashboard" replace />;
  }
  return children;
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<Navigate to="/login" replace />} />
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Register />} />
          <Route path="/forgot-password" element={<ForgotPassword />} />
          <Route path="/reset-password" element={<ResetPassword />} />
          <Route
            path="/pending"
            element={
              <Protected>
                <PendingApproval />
              </Protected>
            }
          />
          <Route
            path="/dashboard"
            element={
              <Protected>
                <ApprovedRoute>
                  <Dashboard />
                </ApprovedRoute>
              </Protected>
            }
          />
          <Route
            path="/quote"
            element={
              <Protected>
                <ApprovedRoute>
                  <QuickQuote />
                </ApprovedRoute>
              </Protected>
            }
          />
          <Route
            path="/shipments/new"
            element={
              <Protected>
                <ApprovedRoute>
                  <NewShipment />
                </ApprovedRoute>
              </Protected>
            }
          />
          <Route
            path="/shipments/import"
            element={
              <Protected>
                <AdminRoute>
                  <ImportShipments />
                </AdminRoute>
              </Protected>
            }
          />
          <Route
            path="/shipments"
            element={
              <Protected>
                <ApprovedRoute>
                  <Shipments />
                </ApprovedRoute>
              </Protected>
            }
          />
          <Route
            path="/shipments/:id"
            element={
              <Protected>
                <ApprovedRoute>
                  <ShipmentDetail />
                </ApprovedRoute>
              </Protected>
            }
          />
          <Route
            path="/customs-tools"
            element={
              <Protected>
                <ApprovedRoute>
                  <CustomsTools />
                </ApprovedRoute>
              </Protected>
            }
          />
          <Route
            path="/address-book"
            element={
              <Protected>
                <ApprovedRoute>
                  <AddressBook />
                </ApprovedRoute>
              </Protected>
            }
          />
          <Route
            path="/parcels"
            element={
              <Protected>
                <ApprovedRoute>
                  <MyParcels />
                </ApprovedRoute>
              </Protected>
            }
          />
          <Route
            path="/manifests"
            element={
              <Protected>
                <ApprovedRoute>
                  <Manifests />
                </ApprovedRoute>
              </Protected>
            }
          />
          <Route
            path="/billing"
            element={
              <Protected>
                <ApprovedRoute>
                  <Billing />
                </ApprovedRoute>
              </Protected>
            }
          />
          <Route
            path="/billing/topup"
            element={
              <Protected>
                <ApprovedRoute>
                  <TopUp />
                </ApprovedRoute>
              </Protected>
            }
          />
          <Route
            path="/payment/success"
            element={
              <Protected>
                <PaymentSuccess />
              </Protected>
            }
          />
          <Route
            path="/payment/cancel"
            element={
              <Protected>
                <PaymentCancel />
              </Protected>
            }
          />
          <Route
            path="/support"
            element={
              <Protected>
                <ApprovedRoute>
                  <Support />
                </ApprovedRoute>
              </Protected>
            }
          />
          <Route
            path="/admin/subscription"
            element={
              <Protected>
                <AdminRoute>
                  <MySubscription />
                </AdminRoute>
              </Protected>
            }
          />
          <Route
            path="/admin/users"
            element={
              <Protected>
                <AdminRoute>
                  <AdminUsers />
                </AdminRoute>
              </Protected>
            }
          />
          <Route
            path="/admin/rates"
            element={
              <Protected>
                <AdminRoute>
                  <AdminRates />
                </AdminRoute>
              </Protected>
            }
          />
          <Route
            path="/admin/carriers"
            element={
              <Protected>
                <AdminRoute>
                  <ResellerCarriers />
                </AdminRoute>
              </Protected>
            }
          />
          <Route
            path="/admin/preferences"
            element={
              <Protected>
                <AdminRoute>
                  <ResellerPreferences />
                </AdminRoute>
              </Protected>
            }
          />
          <Route
            path="/admin/broadcasts"
            element={
              <Protected>
                <AdminRoute>
                  <AdminBroadcast />
                </AdminRoute>
              </Protected>
            }
          />
          <Route
            path="/super-admin"
            element={
              <Protected>
                <SuperRoute>
                  <SuperAdmin />
                </SuperRoute>
              </Protected>
            }
          />
          <Route
            path="/super"
            element={
              <Protected>
                <SuperRoute>
                  <SuperAdmin />
                </SuperRoute>
              </Protected>
            }
          />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
      <Toaster richColors position="top-right" />
    </AuthProvider>
  );
}
