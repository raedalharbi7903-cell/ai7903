import { Route, Routes } from "react-router";
import { AnalysisPage } from "../pages/AnalysisPage";
import { HistoryPage } from "../pages/HistoryPage";
import { WatchlistPage } from "../pages/WatchlistPage";
import { SubscriptionPage } from "../pages/SubscriptionPage";
import { SupportPage } from "../pages/SupportPage";
import { AccountPage } from "../pages/AccountPage";
import { EngineeringPage } from "../pages/EngineeringPage";
import { IntelligenceHealthPage } from "../pages/IntelligenceHealthPage";
import { NotFoundPage } from "../pages/NotFoundPage";
import { HelpPage, ProductPage, WelcomePage } from "../pages/PublicPages";
import { Layout } from "../layouts/Layout";
export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route path="/" element={<AnalysisPage />} />
        <Route path="/welcome" element={<WelcomePage />} />
        <Route path="/product" element={<ProductPage />} />
        <Route path="/help" element={<HelpPage />} />
        <Route path="/history" element={<HistoryPage />} />
        <Route path="/watchlist" element={<WatchlistPage />} />
        <Route path="/subscription" element={<SubscriptionPage />} />
        <Route path="/support" element={<SupportPage key="customer" />} />
        <Route
          path="/founder/support"
          element={<SupportPage key="founder" founder />}
        />
        <Route path="/account" element={<AccountPage />} />
        <Route path="/founder/engineering" element={<EngineeringPage />} />
        <Route
          path="/founder/intelligence-health"
          element={<IntelligenceHealthPage />}
        />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
