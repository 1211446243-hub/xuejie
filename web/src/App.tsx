import { Navigate, Route, Routes } from "react-router-dom";
import { LoginPage, RegisterPage } from "./pages/AuthPages";
import { HomePage } from "./pages/HomePage";
import { PaperNewPage, PaperWorkPage, PapersPage } from "./pages/PaperPages";
import { PracticeNewPage, PracticeTakePage } from "./pages/PracticePages";
import { RecordDetailPage, RecordsPage } from "./pages/RecordPages";
import { SettingsPage } from "./pages/SettingsPage";
import { StorePage } from "./pages/StorePage";
import { Layout, RequireAuth } from "./ui";

export function App() {
  return (
    <>
      <a className="skip" href="#main">
        跳到主要内容
      </a>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />
        <Route element={<RequireAuth />}>
          <Route element={<Layout />}>
            <Route path="/" element={<HomePage />} />
            <Route path="/practice" element={<PracticeNewPage />} />
            <Route path="/practice/:id" element={<PracticeTakePage />} />
            <Route path="/papers" element={<PapersPage />} />
            <Route path="/papers/new" element={<PaperNewPage />} />
            <Route path="/papers/:id" element={<PaperWorkPage />} />
            <Route path="/records" element={<RecordsPage />} />
            <Route path="/records/:id" element={<RecordDetailPage />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="/store" element={<StorePage />} />
          </Route>
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </>
  );
}
