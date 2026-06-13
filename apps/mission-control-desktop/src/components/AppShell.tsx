import type { ReactNode } from "react";
import type {
  MissionControlLaunchConfig,
  MissionChoice,
  MissionControlPayload,
  PageDefinition,
  PageId,
} from "../types";
import { PageTabs } from "./PageTabs";
import { StatusHeader } from "./StatusHeader";

interface AppShellProps {
  payload: MissionControlPayload;
  pages: PageDefinition[];
  prototypePages: PageDefinition[];
  activePage: PageId;
  launchConfig: MissionControlLaunchConfig;
  missionChoices: MissionChoice[];
  discovering: boolean;
  discoveryError: string | null;
  loading: boolean;
  error: string | null;
  children: ReactNode;
  footer: string;
  onConfigChange(config: MissionControlLaunchConfig): void;
  onDiscoverMissions(): void;
  onRenameMission(title: string): Promise<void>;
  onPageChange(page: PageId): void;
  onRefresh(): void;
}

export function AppShell({
  payload,
  pages,
  prototypePages,
  activePage,
  launchConfig,
  missionChoices,
  discovering,
  discoveryError,
  loading,
  error,
  children,
  footer,
  onConfigChange,
  onDiscoverMissions,
  onRenameMission,
  onPageChange,
  onRefresh,
}: AppShellProps) {
  return (
    <div className="app-shell">
      <StatusHeader
        payload={payload}
        launchConfig={launchConfig}
        missionChoices={missionChoices}
        discovering={discovering}
        discoveryError={discoveryError}
        loading={loading}
        error={error}
        onConfigChange={onConfigChange}
        onDiscoverMissions={onDiscoverMissions}
        onRenameMission={onRenameMission}
        onRefresh={onRefresh}
      />
      <PageTabs
        pages={pages}
        prototypePages={prototypePages}
        activePage={activePage}
        onSelect={onPageChange}
      />
      <main className="page-region">{children}</main>
      <footer className="status-footer">{footer}</footer>
    </div>
  );
}
