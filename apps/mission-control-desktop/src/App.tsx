import { useCallback, useEffect, useMemo, useState } from "react";
import { createMissionControlClient, defaultLaunchConfig } from "./api/missionControlClient";
import { AppShell } from "./components/AppShell";
import { ArtifactsPage } from "./pages/ArtifactsPage";
import { ChatPage } from "./pages/ChatPage";
import { MilestonesPage } from "./pages/MilestonesPage";
import { OverviewPage } from "./pages/OverviewPage";
import { PrototypeLayoutsPage } from "./pages/PrototypeLayoutsPage";
import { RunsPage } from "./pages/RunsPage";
import { TasksPage } from "./pages/TasksPage";
import { ValidationPage } from "./pages/ValidationPage";
import type {
  MissionControlLaunchConfig,
  MissionChoice,
  MissionControlPayload,
  PageDefinition,
  PageId,
  StructuredRecord,
} from "./types";
import { buildRelatedResolver, type RelatedResolver, type RelatedTarget } from "./recordLinks";

const client = createMissionControlClient();
const launchDefaults = defaultLaunchConfig();
const CORE_PAGE_IDS: PageId[] = [
  "overview",
  "milestones",
  "tasks",
  "validation",
  "runs",
  "artifacts",
  "chat",
];
const PROTOTYPE_PAGES: PageDefinition[] = [
  { id: "command-center", label: "Command Center" },
  { id: "active-run-focus", label: "Run Focus" },
  { id: "evidence-review", label: "Evidence Review" },
  { id: "mobile-triage", label: "Mobile Triage" },
  { id: "timeline-ledger", label: "Timeline" },
  { id: "issue-board", label: "Issue Board" },
  { id: "operator-inbox", label: "Operator Inbox" },
];

export default function App() {
  const [launchConfig, setLaunchConfig] = useState<MissionControlLaunchConfig>(launchDefaults);
  const [payload, setPayload] = useState<MissionControlPayload | null>(null);
  const [activePage, setActivePage] = useState<PageId>(() => defaultActivePage());
  const [selectedRecordId, setSelectedRecordId] = useState<string | null>(null);
  const [expandedRecordIds, setExpandedRecordIds] = useState<Set<string>>(() => new Set());
  const [selectedFeatureId, setSelectedFeatureId] = useState<string | null>(null);
  const [activePaneIndex, setActivePaneIndex] = useState(0);
  const [missionChoices, setMissionChoices] = useState<MissionChoice[]>([]);
  const [discovering, setDiscovering] = useState(false);
  const [discoveryError, setDiscoveryError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadSnapshot = useCallback(async () => {
    setLoading(true);
    try {
      const nextPayload = await client.loadSnapshot(launchConfig);
      setPayload(nextPayload);
      setError(null);
      setSelectedFeatureId((current) => current || nextPayload.overview.activeFeature.id);
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : String(loadError));
    } finally {
      setLoading(false);
    }
  }, [launchConfig]);

  const discoverMissions = useCallback(async () => {
    setDiscovering(true);
    try {
      const discovery = await client.discoverMissions();
      setMissionChoices(discovery.roots.flatMap((root) => root.missions));
      setDiscoveryError(null);
    } catch (discoverError) {
      setDiscoveryError(
        discoverError instanceof Error ? discoverError.message : String(discoverError),
      );
    } finally {
      setDiscovering(false);
    }
  }, []);

  useEffect(() => {
    void discoverMissions();
  }, [discoverMissions]);

  useEffect(() => {
    if (!missionChoices.length) return;
    const hasCurrent = missionChoices.some(
      (choice) =>
        choice.root === launchConfig.missionRoot && choice.missionId === launchConfig.missionId,
    );
    if (hasCurrent) return;
    const [firstChoice] = missionChoices;
    setLaunchConfig((current) => ({
      ...current,
      missionRoot: firstChoice.root,
      missionId: firstChoice.missionId,
    }));
  }, [launchConfig.missionId, launchConfig.missionRoot, missionChoices]);

  useEffect(() => {
    void loadSnapshot();
    const timer = window.setInterval(() => {
      void loadSnapshot();
    }, 2000);
    return () => window.clearInterval(timer);
  }, [loadSnapshot]);

  const currentRecords = useMemo(() => {
    if (!payload) return [];
    return payload.recordsByPage[activePage] || [];
  }, [activePage, payload]);
  const showPrototypes = useMemo(
    () => import.meta.env.DEV || new URLSearchParams(window.location.search).has("prototypes"),
    [],
  );
  const corePages = useMemo<PageDefinition[]>(() => payload?.pages ?? [], [payload?.pages]);
  const prototypePages = useMemo<PageDefinition[]>(
    () => (showPrototypes ? PROTOTYPE_PAGES : []),
    [showPrototypes],
  );
  const pages = useMemo(() => [...corePages, ...prototypePages], [corePages, prototypePages]);
  const resolveRelated = useMemo<RelatedResolver>(
    () => (payload ? buildRelatedResolver(payload) : () => null),
    [payload],
  );
  const navigateRelated = useCallback((target: RelatedTarget) => {
    setActivePage(target.page);
    setSelectedRecordId(target.recordId);
  }, []);

  const moveSelectedRecord = useCallback(
    (direction: number) => {
      if (!currentRecords.length) return;
      const currentIndex = currentRecords.findIndex((record) => record.id === selectedRecordId);
      const nextIndex = Math.max(
        0,
        Math.min(currentRecords.length - 1, (currentIndex < 0 ? 0 : currentIndex) + direction),
      );
      setSelectedRecordId(currentRecords[nextIndex].id);
    },
    [currentRecords, selectedRecordId],
  );

  const toggleRecord = useCallback((recordId: string) => {
    setExpandedRecordIds((current) => {
      const next = new Set(current);
      if (next.has(recordId)) {
        next.delete(recordId);
      } else {
        next.add(recordId);
      }
      return next;
    });
  }, []);

  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      if (isTypingTarget(event.target)) return;
      const pageFromNumber = pageByShortcut(event.key);
      if (pageFromNumber) {
        setActivePage(pageFromNumber);
        setSelectedRecordId(null);
        event.preventDefault();
        return;
      }
      if ((event.metaKey && event.key.toLowerCase() === "r") || event.key.toLowerCase() === "r") {
        void loadSnapshot();
        event.preventDefault();
        return;
      }
      if (event.key === "ArrowRight" || event.key.toLowerCase() === "l") {
        setActivePage((current) => nextPage(current, 1, payload));
        setSelectedRecordId(null);
        event.preventDefault();
        return;
      }
      if (event.key === "ArrowLeft" || event.key.toLowerCase() === "h") {
        setActivePage((current) => nextPage(current, -1, payload));
        setSelectedRecordId(null);
        event.preventDefault();
        return;
      }
      if (activePage === "overview" && event.key === "Tab") {
        setActivePaneIndex((current) => (current + (event.shiftKey ? -1 : 1) + 4) % 4);
        event.preventDefault();
        return;
      }
      if (event.key === "ArrowDown" || event.key.toLowerCase() === "j") {
        moveSelectedRecord(1);
        event.preventDefault();
        return;
      }
      if (event.key === "ArrowUp" || event.key.toLowerCase() === "k") {
        moveSelectedRecord(-1);
        event.preventDefault();
        return;
      }
      if (event.key === "Enter" && selectedRecordId) {
        toggleRecord(selectedRecordId);
        event.preventDefault();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [activePage, loadSnapshot, moveSelectedRecord, payload, selectedRecordId, toggleRecord]);

  async function sendChat(message: string) {
    setSending(true);
    try {
      const nextPayload = await client.appendChat(launchConfig, message);
      setPayload(nextPayload);
      setError(null);
    } catch (sendError) {
      setError(sendError instanceof Error ? sendError.message : String(sendError));
    } finally {
      setSending(false);
    }
  }

  async function renameMission(title: string) {
    const nextPayload = await client.renameMission(launchConfig, title);
    setPayload(nextPayload);
    setMissionChoices((current) =>
      current.map((choice) =>
        choice.root === launchConfig.missionRoot && choice.missionId === launchConfig.missionId
          ? { ...choice, title: nextPayload.mission.title }
          : choice,
      ),
    );
    setError(null);
  }

  if (!payload) {
    return (
      <div className="startup-screen">
        <div>
          <span>Mission Control</span>
          <strong>{loading ? "Loading snapshot" : "Snapshot unavailable"}</strong>
          {error ? <p>{error}</p> : null}
        </div>
      </div>
    );
  }

  return (
    <AppShell
      payload={payload}
      pages={corePages}
      prototypePages={prototypePages}
      activePage={activePage}
      launchConfig={launchConfig}
      missionChoices={missionChoices}
      discovering={discovering}
      discoveryError={discoveryError}
      loading={loading}
      error={error}
      footer={footerForPage(activePage)}
      onConfigChange={(config) => {
        setLaunchConfig(config);
        setSelectedRecordId(null);
        setSelectedFeatureId(null);
      }}
      onDiscoverMissions={discoverMissions}
      onRenameMission={renameMission}
      onPageChange={(page) => {
        setActivePage(page);
        setSelectedRecordId(null);
      }}
      onRefresh={loadSnapshot}
    >
      {renderPage({
        payload,
        activePage,
        selectedRecordId,
        expandedRecordIds,
        selectedFeatureId,
        activePaneIndex,
        sending,
        pages,
        currentRecords,
        onSelectRecord: setSelectedRecordId,
        onToggleRecord: toggleRecord,
        onSelectFeature: setSelectedFeatureId,
        onSendChat: sendChat,
        resolveRelated,
        onNavigateRelated: navigateRelated,
      })}
    </AppShell>
  );
}

function renderPage({
  payload,
  activePage,
  selectedRecordId,
  expandedRecordIds,
  selectedFeatureId,
  activePaneIndex,
  sending,
  pages,
  onSelectRecord,
  onToggleRecord,
  onSelectFeature,
  onSendChat,
  resolveRelated,
  onNavigateRelated,
}: {
  payload: MissionControlPayload;
  activePage: PageId;
  selectedRecordId: string | null;
  expandedRecordIds: Set<string>;
  selectedFeatureId: string | null;
  activePaneIndex: number;
  sending: boolean;
  pages: { id: PageId; label: string }[];
  currentRecords: StructuredRecord[];
  onSelectRecord(recordId: string): void;
  onToggleRecord(recordId: string): void;
  onSelectFeature(featureId: string): void;
  onSendChat(message: string): Promise<void>;
  resolveRelated: RelatedResolver;
  onNavigateRelated(target: RelatedTarget): void;
}) {
  if (activePage === "overview") {
    return (
      <OverviewPage
        payload={payload}
        selectedFeatureId={selectedFeatureId}
        activePaneIndex={activePaneIndex}
        onSelectFeature={onSelectFeature}
        resolveRelated={resolveRelated}
        onNavigateRelated={onNavigateRelated}
      />
    );
  }
  if (activePage === "milestones") return <MilestonesPage payload={payload} />;
  if (activePage === "tasks") {
    return (
      <TasksPage
        payload={payload}
        selectedRecordId={selectedRecordId}
        expandedRecordIds={expandedRecordIds}
        onSelectRecord={onSelectRecord}
        onToggleRecord={onToggleRecord}
        resolveRelated={resolveRelated}
        onNavigateRelated={onNavigateRelated}
      />
    );
  }
  if (activePage === "validation") {
    return (
      <ValidationPage
        payload={payload}
        selectedRecordId={selectedRecordId}
        expandedRecordIds={expandedRecordIds}
        onSelectRecord={onSelectRecord}
        onToggleRecord={onToggleRecord}
        resolveRelated={resolveRelated}
        onNavigateRelated={onNavigateRelated}
      />
    );
  }
  if (activePage === "runs") {
    return (
      <RunsPage
        payload={payload}
        selectedRecordId={selectedRecordId}
        expandedRecordIds={expandedRecordIds}
        onSelectRecord={onSelectRecord}
        onToggleRecord={onToggleRecord}
        resolveRelated={resolveRelated}
        onNavigateRelated={onNavigateRelated}
      />
    );
  }
  if (activePage === "artifacts") {
    return (
      <ArtifactsPage
        payload={payload}
        selectedRecordId={selectedRecordId}
        expandedRecordIds={expandedRecordIds}
        onSelectRecord={onSelectRecord}
        onToggleRecord={onToggleRecord}
        resolveRelated={resolveRelated}
        onNavigateRelated={onNavigateRelated}
      />
    );
  }
  if (activePage === "chat") {
    return <ChatPage payload={payload} sending={sending} onSend={onSendChat} />;
  }
  if (pages.some((page) => page.id === activePage)) {
    return <PrototypeLayoutsPage payload={payload} layout={activePage} />;
  }
  return (
    <OverviewPage
      payload={payload}
      selectedFeatureId={null}
      activePaneIndex={0}
      onSelectFeature={() => {}}
      resolveRelated={resolveRelated}
      onNavigateRelated={onNavigateRelated}
    />
  );
}

function pageByShortcut(key: string): PageId | null {
  const index = Number(key) - 1;
  return Number.isInteger(index) && CORE_PAGE_IDS[index] ? CORE_PAGE_IDS[index] : null;
}

function defaultActivePage(): PageId {
  const page = new URLSearchParams(window.location.search).get("page");
  const pageIds = new Set<PageId>([
    ...CORE_PAGE_IDS,
    ...PROTOTYPE_PAGES.map((item) => item.id),
  ]);
  return pageIds.has(page as PageId) ? (page as PageId) : "overview";
}

function nextPage(current: PageId, direction: number, payload: MissionControlPayload | null): PageId {
  const pages = (payload?.pages.map((page) => page.id) || CORE_PAGE_IDS) as PageId[];
  const currentIndex = pages.indexOf(current);
  if (currentIndex < 0) return pages[0];
  return pages[(currentIndex + direction + pages.length) % pages.length];
}

function footerForPage(page: PageId) {
  const base =
    "Keys: 1-7 core pages | left/right tabs | up/down/j/k select | Enter expand | r refresh";
  if (!CORE_PAGE_IDS.includes(page)) {
    return `${base} | prototype layout`;
  }
  return page === "chat" ? `${base} | c/i compose` : base;
}

function isTypingTarget(target: EventTarget | null) {
  if (!(target instanceof HTMLElement)) return false;
  return target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable;
}
