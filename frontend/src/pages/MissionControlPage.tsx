import { IncidentObservations } from "./IncidentObservations";
import { LatencyPanel } from "./LatencyPanel";
import { RecoveryPanel } from "./RecoveryPanel";

export function MissionControlPage() {
  return (
    <div className="space-y-6">
      <header className="hero">
        <h1>مركز العمليات</h1>
      </header>
      <IncidentObservations />
      <LatencyPanel />
      <RecoveryPanel />
    </div>
  );
}
