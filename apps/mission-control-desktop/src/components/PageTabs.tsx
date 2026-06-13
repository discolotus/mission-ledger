import { useEffect, useRef, useState } from "react";
import { ChevronDown } from "lucide-react";
import type { PageDefinition, PageId } from "../types";

interface PageTabsProps {
  pages: PageDefinition[];
  prototypePages?: PageDefinition[];
  activePage: PageId;
  onSelect(page: PageId): void;
}

export function PageTabs({ pages, prototypePages = [], activePage, onSelect }: PageTabsProps) {
  const activeTabRef = useRef<HTMLButtonElement | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    activeTabRef.current?.scrollIntoView({ block: "nearest", inline: "center" });
  }, [activePage]);

  useEffect(() => {
    if (!menuOpen) return;
    function handlePointer(event: MouseEvent) {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) {
        setMenuOpen(false);
      }
    }
    function handleKey(event: KeyboardEvent) {
      if (event.key === "Escape") setMenuOpen(false);
    }
    window.addEventListener("mousedown", handlePointer);
    window.addEventListener("keydown", handleKey);
    return () => {
      window.removeEventListener("mousedown", handlePointer);
      window.removeEventListener("keydown", handleKey);
    };
  }, [menuOpen]);

  const prototypeActive = prototypePages.some((page) => page.id === activePage);

  return (
    <nav className="page-tabs" aria-label="Mission Control pages">
      <div className="tab-scroller">
        {pages.map((page, index) => (
          <button
            key={page.id}
            ref={page.id === activePage ? activeTabRef : undefined}
            className={`page-tab ${page.id === activePage ? "active" : ""}`}
            type="button"
            onClick={() => onSelect(page.id)}
          >
            <span className="tab-index">{index + 1}</span>
            {page.label}
          </button>
        ))}
      </div>
      {prototypePages.length ? (
        <div className="tab-menu" ref={menuRef}>
          <button
            className={`page-tab tab-menu-trigger ${prototypeActive ? "active" : ""}`}
            type="button"
            aria-haspopup="menu"
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen((open) => !open)}
          >
            Prototypes
            <ChevronDown size={14} />
          </button>
          {menuOpen ? (
            <div className="tab-menu-list" role="menu">
              {prototypePages.map((page) => (
                <button
                  key={page.id}
                  role="menuitem"
                  className={`tab-menu-item ${page.id === activePage ? "active" : ""}`}
                  type="button"
                  onClick={() => {
                    onSelect(page.id);
                    setMenuOpen(false);
                  }}
                >
                  {page.label}
                </button>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}
    </nav>
  );
}
