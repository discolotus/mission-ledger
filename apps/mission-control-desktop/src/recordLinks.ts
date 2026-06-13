import type { MissionControlPayload, PageId, StructuredRecord } from "./types";

export interface RelatedTarget {
  token: string;
  page: PageId;
  recordId: string | null;
}

export type RelatedResolver = (token: string) => RelatedTarget | null;

// Map a related token (e.g. "F001", "run-1", "A001", "M001", "ISSUE-1") to the
// page that owns that kind of object. Used as a fallback when no structured
// record advertises the token as its owner id.
const TOKEN_PAGE_PATTERNS: Array<[RegExp, PageId]> = [
  [/^run[-_]?/i, "runs"],
  [/^A\d/i, "validation"],
  [/^M\d/i, "milestones"],
  [/^F\d/i, "tasks"],
  [/^ISSUE/i, "tasks"],
];

function pageForToken(token: string): PageId | null {
  for (const [pattern, page] of TOKEN_PAGE_PATTERNS) {
    if (pattern.test(token)) return page;
  }
  return null;
}

// Build a resolver from a snapshot. A token resolves to the page + record that
// owns it so that clicking a cross-reference jumps to the canonical view.
export function buildRelatedResolver(payload: MissionControlPayload): RelatedResolver {
  const ownerLocations = new Map<string, Array<{ page: PageId; recordId: string }>>();

  for (const [pageKey, records] of Object.entries(payload.recordsByPage)) {
    const page = pageKey as PageId;
    for (const record of (records ?? []) as StructuredRecord[]) {
      if (!record.ownerId) continue;
      const locations = ownerLocations.get(record.ownerId) ?? [];
      locations.push({ page, recordId: record.id });
      ownerLocations.set(record.ownerId, locations);
    }
  }

  return (token: string): RelatedTarget | null => {
    const trimmed = token.trim();
    if (!trimmed) return null;

    const preferredPage = pageForToken(trimmed);
    const locations = ownerLocations.get(trimmed) ?? [];

    if (preferredPage) {
      const onPreferred = locations.find((location) => location.page === preferredPage);
      return {
        token: trimmed,
        page: preferredPage,
        recordId: onPreferred?.recordId ?? locations[0]?.recordId ?? null,
      };
    }

    if (locations.length) {
      return { token: trimmed, page: locations[0].page, recordId: locations[0].recordId };
    }

    return null;
  };
}
