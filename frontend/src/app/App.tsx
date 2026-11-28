import { Route, Routes } from "react-router";
import { AnalysisPage } from "../pages/AnalysisPage";
import { HistoryPage } from "../pages/HistoryPage";
import { WatchlistPage } from "../pages/WatchlistPage";
import { SubscriptionPage } from "../pages/SubscriptionPage";
import { SupportPage } from "../pages/SupportPage";
import { AccountPage } from "../pages/AccountPage";
import { EngineeringPage } from "../pages/EngineeringPage";
import { ExecutiveOverviewPage } from "../pages/ExecutiveOverviewPage";
import { BoardMeetingPage } from "../pages/BoardMeetingPage";
import { EvolutionCenterPage } from "../pages/EvolutionCenterPage";
import { FinancialCenterPage } from "../pages/FinancialCenterPage";
import { CommandCenterPage } from "../pages/CommandCenterPage";
import { DecisionCenterPage } from "../pages/DecisionCenterPage";
import { ResearchLabPage } from "../pages/ResearchLabPage";
import { MissionControlPage } from "../pages/MissionControlPage";
import { ProductIntelligencePage } from "../pages/ProductIntelligencePage";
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
        <Route path="/founder" element={<CommandCenterPage />} />
        <Route path="/founder/board-meetings" element={<BoardMeetingPage />} />
        <Route path="/founder/evolution" element={<EvolutionCenterPage />} />
        <Route path="/founder/financial-center" element={<FinancialCenterPage />} />
        <Route path="/founder/executive-overview" element={<ExecutiveOverviewPage />} />
        <Route path="/founder/decisions" element={<DecisionCenterPage />} />
        <Route path="/founder/research-lab" element={<ResearchLabPage />} />
        <Route path="/founder/engineering" element={<EngineeringPage />} />
        <Route path="/founder/mission-control" element={<MissionControlPage />} />
        <Route
          path="/founder/product-intelligence"
          element={<ProductIntelligencePage />}
        />
        <Route
          path="/founder/intelligence-health"
          element={<IntelligenceHealthPage />}
        />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
