import React from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { BottomNav } from "./components/BottomNav";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { ThemeProvider } from "./context/ThemeContext";
import { AddPaymentPage } from "./pages/AddPaymentPage";
import { AgreementBuilderPage } from "./pages/AgreementBuilderPage";
import { BookingDetailPage } from "./pages/BookingDetailPage";
import { BookingFormPage } from "./pages/BookingFormPage";
import { BookingListPage } from "./pages/BookingListPage";
import { CalendarPage } from "./pages/CalendarPage";
import { DashboardPage } from "./pages/DashboardPage";
import { LoginPage } from "./pages/LoginPage";
import { QuotationBuilderPage } from "./pages/QuotationBuilderPage";
import { QuotationsPage } from "./pages/QuotationsPage";
import { SettingsPage } from "./pages/SettingsPage";

function AppRoutes() {
  const { token } = useAuth();

  if (!token) {
    return (
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>
    );
  }

  return (
    <div className="app-shell">
      <Routes>
        <Route path="/" element={<Navigate to="/dashboard" replace />} />
        <Route path="/login" element={<Navigate to="/dashboard" replace />} />
        <Route path="/dashboard" element={<DashboardPage />} />
        <Route path="/bookings" element={<BookingListPage />} />
        <Route path="/bookings/new" element={<BookingFormPage />} />
        <Route path="/bookings/:id" element={<BookingDetailPage />} />
        <Route path="/bookings/:id/edit" element={<BookingFormPage />} />
        <Route path="/bookings/:id/payment" element={<AddPaymentPage />} />
        <Route path="/bookings/:id/agreement" element={<AgreementBuilderPage />} />
        <Route path="/quotations" element={<QuotationsPage />} />
        <Route path="/quotations/new" element={<QuotationBuilderPage />} />
        <Route path="/quotations/:id/edit" element={<QuotationBuilderPage />} />
        <Route path="/calendar" element={<CalendarPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="*" element={<Navigate to="/dashboard" replace />} />
      </Routes>
      <BottomNav />
    </div>
  );
}

export default function App() {
  return (
    <ThemeProvider>
      <BrowserRouter>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </BrowserRouter>
    </ThemeProvider>
  );
}
