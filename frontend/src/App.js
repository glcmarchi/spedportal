import React from react;
import { BrowserRouter, Routes, Route, Navigate } from react-router-dom;
import { AuthProvider, useAuth } from @libauth;
import { Toaster } from sonner;
import Layout from @componentsLayout;

import Login from @pagesLogin;
import Register from @pagesRegister;
import ForgotPassword from @pagesForgotPassword;
import ResetPassword from @pagesResetPassword;
import PendingApproval from @pagesPendingApproval;
import Dashboard from @pagesDashboard;
import QuickQuote from @pagesQuickQuote;
import NewShipment from @pagesNewShipment;
import Shipments from @pagesShipments;
import ImportShipments from @pagesImportShipments;
import ShipmentDetail from @pagesShipmentDetail;
import AddressBook from @pagesAddressBook;
import MyParcels from @pagesMyParcels;
import Manifests from @pagesManifests;
import Billing from @pagesBilling;
import TopUp from @pagesTopUp;
import PaymentSuccess from @pagesPaymentSuccess;
import PaymentCancel from @pagesPaymentCancel;
import Support from @pagesSupport;
import MySubscription from @pagesMySubscription;
import AdminUsers from @pagesAdminUsers;
import AdminRates from @pagesAdminRates;
import AdminBroadcast from @pagesAdminBroadcast;
import ResellerCarriers from @pagesResellerCarriers;
import ResellerPreferences from @pagesResellerPreferences;
import SuperAdmin from @pagesSuperAdmin;
import CustomsTools from @pagesCustomsTools;

function Protected({ children }) {
  const { user, loading } = useAuth();
  if (loading) return div className=min-h-screen flex items-center justify-center text-slate-500Caricamento…div;
  if (!user) return Navigate to=login replace ;
  return children;
}

function ApprovedRoute({ children }) {
  const { user } = useAuth();
  if (user.role === user && user.status !== approved) return Navigate to=pending replace ;
  return Layout{children}Layout;
}

function AdminRoute({ children }) {
  const { user } = useAuth();
  if (![reseller_admin, super_admin, admin].includes(user.role)) return Navigate to=dashboard replace ;
  return Layout{children}Layout;
}

function SuperRoute({ children }) {
  const { user } = useAuth();
  if (user.role !== super_admin) return Navigate to=dashboard replace ;
  return children;
}

export default function App() {
  return (
    AuthProvider
      BrowserRouter
        Routes
          Route path= element={Navigate to=login replace } 
          Route path=login element={Login } 
          Route path=register element={Register } 
          Route path=forgot-password element={ForgotPassword } 
          Route path=reset-password element={ResetPassword } 
          Route path=pending element={ProtectedPendingApproval Protected} 
          Route path=dashboard element={ProtectedApprovedRouteDashboard ApprovedRouteProtected} 
          Route path=quote element={ProtectedApprovedRouteQuickQuote ApprovedRouteProtected} 
          Route path=shipmentsnew element={ProtectedApprovedRouteNewShipment ApprovedRouteProtected} 
          Route path=shipmentsimport element={ProtectedAdminRouteImportShipments AdminRouteProtected} 
          Route path=shipments element={ProtectedApprovedRouteShipments ApprovedRouteProtected} 
          Route path=shipmentsid element={ProtectedApprovedRouteShipmentDetail ApprovedRouteProtected} 
          Route path=address-book element={ProtectedApprovedRouteAddressBook ApprovedRouteProtected} 
          Route path=parcels element={ProtectedApprovedRouteMyParcels ApprovedRouteProtected} 
          Route path=manifests element={ProtectedApprovedRouteManifests ApprovedRouteProtected} 
          Route path=billing element={ProtectedApprovedRouteBilling ApprovedRouteProtected} 
          Route path=billingtopup element={ProtectedApprovedRouteTopUp ApprovedRouteProtected} 
          Route path=paymentsuccess element={ProtectedPaymentSuccess Protected} 
          Route path=paymentcancel element={ProtectedPaymentCancel Protected} 
          Route path=support element={ProtectedApprovedRouteSupport ApprovedRouteProtected} 
          Route path=adminsubscription element={ProtectedAdminRouteMySubscription AdminRouteProtected} 
          Route path=adminusers element={ProtectedAdminRouteAdminUsers AdminRouteProtected} 
          Route path=adminrates element={ProtectedAdminRouteAdminRates AdminRouteProtected} 
          Route path=admincarriers element={ProtectedAdminRouteResellerCarriers AdminRouteProtected} 
          Route path=adminpreferences element={ProtectedAdminRouteResellerPreferences AdminRouteProtected} 
          Route path=adminbroadcasts element={ProtectedAdminRouteAdminBroadcast AdminRouteProtected} 
          Route path=super-admin element={ProtectedSuperRouteSuperAdmin SuperRouteProtected} 
          Route path=super element={ProtectedSuperRouteSuperAdmin SuperRouteProtected} 
          Route path= element={Navigate to= replace } 
  Route path=customs-tools element={CustomsTools } 
        Routes
      BrowserRouter
      Toaster richColors position=top-right 
    AuthProvider
  );
}
