import { useEffect, useRef, useState } from "react";
import { FileText, Menu, RefreshCw, Search, Moon, Sun, LifeBuoy } from "lucide-react";
import { GithubMark } from "./ui";

function MenuAlt2Icon() {
  return <svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true" focusable="false">
    <path d="M4 12H20M4 8H20M4 16H12" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
  </svg>;
}

export default function Topbar({ crumb, connected, loaded, dark, onToggleDark, onSearch, onRefresh, onMenu }: { crumb: string; connected: boolean; loaded: boolean; dark: boolean; onToggleDark: () => void; onSearch: () => void; onRefresh: () => void; onMenu: () => void }) {
  const [utilityOpen, setUtilityOpen] = useState(false);
  const utilityRef = useRef<HTMLDivElement>(null);
  const mac = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform);

  useEffect(() => {
    if (!utilityOpen) return;
    const closeOutside = (event: MouseEvent) => { if (!utilityRef.current?.contains(event.target as Node)) setUtilityOpen(false); };
    const closeEscape = (event: KeyboardEvent) => { if (event.key === "Escape") setUtilityOpen(false); };
    document.addEventListener("mousedown", closeOutside);
    document.addEventListener("keydown", closeEscape);
    return () => { document.removeEventListener("mousedown", closeOutside); document.removeEventListener("keydown", closeEscape); };
  }, [utilityOpen]);

  return <header className="topbar">
    <button className="icon-btn mobile-only" onClick={onMenu} aria-label="Open navigation"><Menu size={18} /></button>
    <div className="crumbs"><span>Workspace</span><span>/</span><strong>{crumb}</strong></div>
    <div className="top-actions">
      <button className="search-btn" onClick={onSearch} aria-label="Search"><Search size={16} /><span>Search</span><kbd>{mac ? "⌘" : "Ctrl"} K</kbd></button>
      <nav className="top-utility-links" aria-label="Help and legal">
        <a className="top-link" href="/docs"><FileText size={16} /><span>Docs</span></a>
        <a className="top-link" href="mailto:christopher-ag@cerbereag.site"><LifeBuoy size={16} /><span>Support</span></a>
        <a className="top-link" href="/terms"><FileText size={16} /><span>Legal</span></a>
      </nav>
      <div className="utility-menu-wrap" ref={utilityRef}>
        <button className="icon-btn utility-menu-trigger" onClick={() => setUtilityOpen((open) => !open)} aria-label="Open documentation, support and legal menu" aria-haspopup="menu" aria-expanded={utilityOpen} title="Help and legal links"><MenuAlt2Icon /></button>
        {utilityOpen && <div className="utility-menu" role="menu">
          <a href="/docs" role="menuitem" onClick={() => setUtilityOpen(false)}><FileText size={16} />Documentation</a>
          <a href="mailto:christopher-ag@cerbereag.site" role="menuitem" onClick={() => setUtilityOpen(false)}><LifeBuoy size={16} />Support</a>
          <a href="/terms" role="menuitem" onClick={() => setUtilityOpen(false)}><FileText size={16} />Terms of service</a>
          <a href="/privacy" role="menuitem" onClick={() => setUtilityOpen(false)}><FileText size={16} />Privacy policy</a>
        </div>}
      </div>
      <button className="icon-btn theme-toggle" onClick={onToggleDark} role="switch" aria-checked={dark} aria-label={dark ? "Switch to light mode" : "Switch to dark mode"} title={dark ? "Light mode" : "Dark mode"}>{dark ? <Sun size={17} /> : <Moon size={17} />}</button>
      <a className="icon-btn" href="https://github.com/chrismsmr-celcom/cohort" target="_blank" rel="noreferrer" aria-label="Cohort on GitHub" title="GitHub repository"><GithubMark /></a>
      <span className={`live ${!loaded ? "" : connected ? "on" : "off"}`} role="status"><i /><span>{!loaded ? "Connecting" : connected ? "Live" : "Offline"}</span></span>
      <button className="icon-btn" onClick={onRefresh} aria-label="Refresh data" title="Refresh data"><RefreshCw size={16} /></button>
    </div>
  </header>;
}
