/**
 * DiagramViewer.jsx
 * ST-4.1.5 – Visual viewer for diagram/schematic pages returned by EPIC-04.
 *
 * Features:
 *  • Zoom (mouse-wheel + buttons)
 *  • Pan (drag)
 *  • Reset view
 *  • Download original
 *  • Open in new tab
 *  • Mobile / tablet viewport support
 *  • Thumbnail strip for multi-page results
 *  • Keyboard: +/- zoom, arrow-keys pan, Esc close
 *
 * Usage:
 *   <DiagramViewer
 *     visual={response.visual}     // shape from rag_chain.py visual key
 *     onClose={() => setOpen(false)}
 *   />
 */

import { useState, useRef, useCallback, useEffect, type ReactNode } from "react";
import type { VisualResponse, VisualResult } from "../types";

// ── Tailwind-safe colour tokens (avoids JIT purge issues) ────────────────
const COLORS = {
  bg:          "bg-[#0f1117]",
  surface:     "bg-[#1a1d27]",
  border:      "border-[#2a2d3a]",
  accent:      "#4f8ef7",
  accentHover: "#6ba3f9",
  tag:         "bg-[#1e2235] text-[#8b9dc3]",
  thumb:       "bg-[#14162090] border-[#2a2d3a]",
  thumbActive: "border-[#4f8ef7]",
};

// ── Small sub-components ─────────────────────────────────────────────────

/**
 * *
 *  * Tag Badge component.
 *  * @param {{ label: string }} { label } - The { label } parameter.
 *  * @returns {any} The computed result.
 */
function TagBadge({ label }: { label: string }) {
  /** Render a small tag pill. */
  return (
    <span className={`inline-block text-xs px-2 py-0.5 rounded-full mr-1 mb-1 font-mono ${COLORS.tag}`}>
      {label}
    </span>
  );
}

/**
 * *
 *  * Icon Btn component.
 *  * @param {{
 *   onClick?: () => void;
 *   title?: string;
 *   children: ReactNode;
 *   disabled?: boolean;
 * }} {
 *   onClick,
 *   title,
 *   children,
 *   disabled,
 * } - The {
 *   onClick,
 *   title,
 *   children,
 *   disabled,
 * } parameter.
 *  * @returns {any} The computed result.
 */
function IconBtn({
  onClick,
  title,
  children,
  disabled,
}: {
  onClick?: () => void;
  title?: string;
  children: ReactNode;
  disabled?: boolean;
}) {
  /** Icon-only button with consistent sizing and hover states. */
  return (
    <button
      onClick={onClick}
      title={title}
      disabled={disabled}
      className="flex items-center justify-center w-9 h-9 rounded-lg text-[#8b9dc3]
                 hover:text-white hover:bg-[#2a2d3a] disabled:opacity-30
                 transition-all duration-150 select-none"
    >
      {children}
    </button>
  );
}

// ── Helpers ──────────────────────────────────────────────────────────────

const API_BASE = (import.meta as any).env?.VITE_API_URL || "http://localhost:8000";

/** Resolve proxy-relative URLs to absolute so the iframe can load them */
function resolveUrl(url?: string): string | undefined {
  /** Resolve proxy-relative URLs to absolute API URLs. */
  if (!url) return undefined;
  // /proxy/file?... → http://localhost:8000/proxy/file?...
  if (url.startsWith("/")) return `${API_BASE}${url}`;
  return url;
}

/** Returns true when the URL points to a PDF.
 * Handles both direct URLs (ending in .pdf) and proxy URLs
 * like /proxy/file?bucket=...&key=Safety-Manual.pdf */
function isPdf(url?: string): boolean {
  /** Return true if the URL resolves to a PDF resource. */
  if (!url) return false;
  const lower = url.toLowerCase();
  // Check path before query string
  const path = lower.split("?")[0];
  if (path.endsWith(".pdf")) return true;
  // Check key= param in proxy URLs
  const keyMatch = lower.match(/[?&]key=([^&]+)/);
  if (keyMatch) return keyMatch[1].split("%")[0].endsWith(".pdf") || decodeURIComponent(keyMatch[1]).endsWith(".pdf");
  return false;
}

/** The URL already points to the exact page via /proxy/page?page=N — just return it as-is. */
function pdfPageUrl(url: string, pageNumber?: number): string {
  /** Return the best PDF page URL (already page-specific). */
  return url;
}

// ── Zoom / pan canvas ────────────────────────────────────────────────────

const MIN_SCALE = 0.5;
const MAX_SCALE = 6.0;
const ZOOM_STEP = 0.25;

/**
 * *
 *  * Diagram Canvas component.
 *  * @param {{ src?: string; alt?: string; pageNumber?: number }} { src, alt, pageNumber } - The { src, alt, pageNumber } parameter.
 *  * @returns {any} The computed result.
 */
function DiagramCanvas({ src, alt, pageNumber }: { src?: string; alt?: string; pageNumber?: number }) {
  /** Zoom/pan canvas that renders either a PDF iframe or an image. */
  const [scale, setScale]   = useState(1);
  const [pos,   setPos]     = useState({ x: 0, y: 0 });
  const dragging = useRef(false);
  const last     = useRef({ x: 0, y: 0 });
  const [loaded, setLoaded] = useState(false);
  const isImage = src ? !isPdf(src) : false;

  // Reset when src changes; force-show after 2s if onLoad never fires (PDF iframe quirk)
  useEffect(() => {
    setScale(1);
    setPos({ x: 0, y: 0 });
    setLoaded(false);
    const timer = setTimeout(() => setLoaded(true), 2000);
    return () => clearTimeout(timer);
  }, [src]);

  const clamp = (v: number, mn: number, mx: number) => Math.max(mn, Math.min(mx, v));

  const zoom = useCallback((delta: number) => {
    setScale(s => clamp(parseFloat((s + delta).toFixed(2)), MIN_SCALE, MAX_SCALE));
  }, []);

  const pan = useCallback((dx: number, dy: number) => {
    setPos(p => ({ x: p.x + dx, y: p.y + dy }));
  }, []);

  const onWheel = (e: React.WheelEvent) => {
    if (!isImage) return; // PDF iframe handles its own scroll
    e.preventDefault();
    zoom(e.deltaY < 0 ? ZOOM_STEP : -ZOOM_STEP);
  };

  const onMouseDown = (e: React.MouseEvent) => {
    if (!isImage) return;
    dragging.current = true;
    last.current = { x: e.clientX, y: e.clientY };
  };
  const onMouseMove = (e: React.MouseEvent) => {
    if (!dragging.current) return;
    pan(e.clientX - last.current.x, e.clientY - last.current.y);
    last.current = { x: e.clientX, y: e.clientY };
  };
  const stopDrag = () => { dragging.current = false; };

  return (
    <div className="flex flex-col h-full gap-2">
      {/* Zoom controls — only useful when rendering an image */}
      {isImage && (
        <div className="flex items-center gap-1 px-2">
          <IconBtn onClick={() => zoom(ZOOM_STEP)}  title="Zoom in">
            <svg className="w-4 h-4" viewBox="0 0 20 20" fill="currentColor">
              <path fillRule="evenodd" d="M8 4a4 4 0 100 8 4 4 0 000-8zM2 8a6 6 0 1110.89 3.476l4.817 4.817a1 1 0 01-1.414 1.414l-4.816-4.816A6 6 0 012 8z" clipRule="evenodd"/>
              <path d="M7 9V7h2v2h2v2H9v2H7v-2H5V9h2z"/>
            </svg>
          </IconBtn>
          <IconBtn onClick={() => zoom(-ZOOM_STEP)} title="Zoom out">
            <svg className="w-4 h-4" viewBox="0 0 20 20" fill="currentColor">
              <path fillRule="evenodd" d="M8 4a4 4 0 100 8 4 4 0 000-8zM2 8a6 6 0 1110.89 3.476l4.817 4.817a1 1 0 01-1.414 1.414l-4.816-4.816A6 6 0 012 8z" clipRule="evenodd"/>
              <path d="M5 9h6v2H5V9z"/>
            </svg>
          </IconBtn>
          <IconBtn onClick={() => { setScale(1); setPos({ x:0, y:0 }); }} title="Reset view">
            <svg className="w-4 h-4" viewBox="0 0 20 20" fill="currentColor">
              <path fillRule="evenodd" d="M4 2a1 1 0 011 1v2.101a7.002 7.002 0 0111.601 2.566 1 1 0 11-1.885.666A5.002 5.002 0 005.999 7H9a1 1 0 010 2H4a1 1 0 01-1-1V3a1 1 0 011-1zm.008 9.057a1 1 0 011.276.61A5.002 5.002 0 0014.001 13H11a1 1 0 110-2h5a1 1 0 011 1v5a1 1 0 11-2 0v-2.101a7.002 7.002 0 01-11.601-2.566 1 1 0 01.61-1.276z" clipRule="evenodd"/>
            </svg>
          </IconBtn>
          <span className="ml-2 text-xs text-[#5a6080] font-mono select-none">
            {Math.round(scale * 100)}%
          </span>
        </div>
      )}

      {/* Canvas */}
      <div
        className="relative flex-1 overflow-hidden rounded-xl border border-[#2a2d3a]"
        style={{ background: "#0d0f18", minHeight: "360px" }}
        onWheel={isImage ? onWheel : undefined}
        onMouseDown={isImage ? onMouseDown : undefined}
        onMouseMove={isImage ? onMouseMove : undefined}
        onMouseUp={isImage ? stopDrag : undefined}
        onMouseLeave={isImage ? stopDrag : undefined}
      >
        {!loaded && (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 z-10">
            <div className="w-8 h-8 border-2 border-[#4f8ef7] border-t-transparent rounded-full animate-spin" />
            <span className="text-xs text-[#5a6080]">Loading page {pageNumber}…</span>
          </div>
        )}

        {src ? (
          isPdf(src) ? (
            /* ── PDF: use iframe so browser renders it natively ── */
            <iframe
              key={src}                          // remount on page change
              src={pdfPageUrl(src, pageNumber)}
              title={alt || "diagram"}
              onLoad={() => setLoaded(true)}
              style={{
                width:   "100%",
                height:  "100%",
                border:  "none",
                opacity: loaded ? 1 : 0,
                transition: "opacity 0.3s",
                minHeight: "360px",
              }}
            />
          ) : (
            /* ── Image: zoom + pan ── */
            <img
              src={src}
              alt={alt}
              onLoad={() => setLoaded(true)}
              draggable={false}
              style={{
                position:        "absolute",
                left:            "50%",
                top:             "50%",
                transform:       `translate(calc(-50% + ${pos.x}px), calc(-50% + ${pos.y}px)) scale(${scale})`,
                transformOrigin: "center",
                maxWidth:        "none",
                userSelect:      "none",
                cursor:          "grab",
                opacity:         loaded ? 1 : 0,
                transition:      "opacity 0.25s",
              }}
            />
          )
        ) : (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 text-[#3a3d50]">
            <svg className="w-16 h-16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1">
              <rect x="3" y="3" width="18" height="18" rx="2"/>
              <path d="M3 9h18M9 21V9"/>
            </svg>
            <p className="text-xs">No preview available</p>
          </div>
        )}
      </div>
    </div>
  );
}

// ── Thumbnail strip ──────────────────────────────────────────────────────

/**
 * *
 *  * Thumbnail Strip component.
 *  * @param {{
 *   results: VisualResult[];
 *   activeIdx: number;
 *   onSelect: (idx: number) => void;
 * }} {
 *   results,
 *   activeIdx,
 *   onSelect,
 * } - The {
 *   results,
 *   activeIdx,
 *   onSelect,
 * } parameter.
 *  * @returns {any} The computed result.
 */
function ThumbnailStrip({
  results,
  activeIdx,
  onSelect,
}: {
  results: VisualResult[];
  activeIdx: number;
  onSelect: (idx: number) => void;
}) {
  /** Render page thumbnails for multi-result navigation. */
  if (!results || results.length <= 1) return null;
  return (
    <div className="flex gap-2 overflow-x-auto pb-1 px-1 scrollbar-hide">
      {results.map((r, i) => (
        <button
          key={i}
          onClick={() => onSelect(i)}
          className={`flex-shrink-0 w-20 rounded-lg border-2 overflow-hidden transition-all
                      ${i === activeIdx ? COLORS.thumbActive : "border-[#2a2d3a] hover:border-[#3a4060]"}
                      ${COLORS.thumb} p-1`}
        >
          {r.presigned_url ? (
            <img src={resolveUrl(r.presigned_url)} alt={r.citation} className="w-full aspect-[3/4] object-cover rounded" />
          ) : (
            <div className="w-full aspect-[3/4] rounded bg-[#1a1d27] flex items-center justify-center text-[#3a3d50]">
              <svg className="w-6 h-6" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5">
                <rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18"/>
              </svg>
            </div>
          )}
          <p className="text-[10px] text-[#5a6080] mt-1 truncate text-center font-mono">
            p.{r.page_number}
          </p>
        </button>
      ))}
    </div>
  );
}

// ── Main component ───────────────────────────────────────────────────────

/**
 * *
 *  * Diagram Viewer component.
 *  * @param {{
 *   visual?: VisualResponse | null;
 *   onClose?: () => void;
 * }} {
 *   visual,
 *   onClose,
 * } - The {
 *   visual,
 *   onClose,
 * } parameter.
 *  * @returns {any} The computed result.
 */
export function DiagramViewer({
  visual,
  onClose,
}: {
  visual?: VisualResponse | null;
  onClose?: () => void;
}) {
  /** Main diagram viewer with navigation, metadata, and actions. */
  const [activeIdx, setActiveIdx] = useState(0);

  const results: VisualResult[] = visual?.results || [];
  const suggestions: VisualResult[] = visual?.suggestions || [];
  const needsClarification = visual?.needs_clarification || false;
  const clarification      = visual?.clarification_question;

  const active = results[activeIdx] || null;

  // Keyboard shortcuts
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose?.();
      if (e.key === "ArrowRight") setActiveIdx(i => Math.min(i + 1, results.length - 1));
      if (e.key === "ArrowLeft")  setActiveIdx(i => Math.max(i - 1, 0));
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [results.length, onClose]);

  if (needsClarification) {
    return (
      <div className={`rounded-2xl border p-6 ${COLORS.surface} ${COLORS.border}`}
           style={{ fontFamily: "'IBM Plex Mono', monospace" }}>
        <p className="text-sm text-[#8b9dc3] leading-relaxed">
          🔍 {clarification}
        </p>
      </div>
    );
  }

  if (!results.length) {
    return (
      <div className={`rounded-2xl border p-6 ${COLORS.surface} ${COLORS.border}`}
           style={{ fontFamily: "'IBM Plex Mono', monospace" }}>
        <p className="text-sm text-[#5a6080] mb-3">No diagrams found for this query.</p>
        {suggestions.length > 0 && (
          <>
            <p className="text-xs text-[#3a4060] uppercase tracking-widest mb-2">You might try:</p>
            {suggestions.map((s, i) => (
              <div key={i} className="flex items-center gap-2 mb-2">
                <span className="text-xs text-[#4f8ef7] font-mono">{s.citation}</span>
                {(s.diagram_types || []).map(t => <TagBadge key={t} label={t}/>)}
              </div>
            ))}
          </>
        )}
      </div>
    );
  }

  return (
    <div
      className={`flex flex-col gap-3 rounded-2xl border p-4 ${COLORS.surface} ${COLORS.border}`}
      style={{ fontFamily: "'IBM Plex Mono', monospace", minHeight: "480px" }}
    >
      {/* Header */}
      <div className="flex items-start justify-between gap-4">
        <div className="flex-1 min-w-0">
          <p className="text-xs text-[#4f8ef7] uppercase tracking-widest mb-1">
            Visual Reference · {results.length} page{results.length !== 1 ? "s" : ""}
          </p>
          {active && (
            <p className="text-sm text-white font-semibold truncate">{active.doc_name}</p>
          )}
          {active && (
            <p className="text-xs text-[#5a6080] mt-0.5">
              Page {active.page_number}
              {active.section_title ? ` · ${active.section_title}` : ""}
            </p>
          )}
        </div>

        {/* Action buttons */}
        <div className="flex items-center gap-1 flex-shrink-0">
          {active?.open_new_tab && (
            <a
              href={resolveUrl(active.open_new_tab)}
              target="_blank"
              rel="noreferrer"
              title="Open in new tab"
              className="flex items-center justify-center w-9 h-9 rounded-lg text-[#8b9dc3]
                         hover:text-white hover:bg-[#2a2d3a] transition-all"
            >
              <svg className="w-4 h-4" viewBox="0 0 20 20" fill="currentColor">
                <path d="M11 3a1 1 0 100 2h2.586l-6.293 6.293a1 1 0 101.414 1.414L15 6.414V9a1 1 0 102 0V4a1 1 0 00-1-1h-5z"/>
                <path d="M5 5a2 2 0 00-2 2v8a2 2 0 002 2h8a2 2 0 002-2v-3a1 1 0 10-2 0v3H5V7h3a1 1 0 000-2H5z"/>
              </svg>
            </a>
          )}
          {active?.download_url && (
            <a
              href={resolveUrl(active.download_url)}
              download
              title="Download"
              className="flex items-center justify-center w-9 h-9 rounded-lg text-[#8b9dc3]
                         hover:text-white hover:bg-[#2a2d3a] transition-all"
            >
              <svg className="w-4 h-4" viewBox="0 0 20 20" fill="currentColor">
                <path fillRule="evenodd" d="M3 17a1 1 0 011-1h12a1 1 0 110 2H4a1 1 0 01-1-1zm3.293-7.707a1 1 0 011.414 0L9 10.586V3a1 1 0 112 0v7.586l1.293-1.293a1 1 0 111.414 1.414l-3 3a1 1 0 01-1.414 0l-3-3a1 1 0 010-1.414z" clipRule="evenodd"/>
              </svg>
            </a>
          )}
          {onClose && (
            <IconBtn onClick={onClose} title="Close viewer">
              <svg className="w-4 h-4" viewBox="0 0 20 20" fill="currentColor">
                <path fillRule="evenodd" d="M4.293 4.293a1 1 0 011.414 0L10 8.586l4.293-4.293a1 1 0 111.414 1.414L11.414 10l4.293 4.293a1 1 0 01-1.414 1.414L10 11.414l-4.293 4.293a1 1 0 01-1.414-1.414L8.586 10 4.293 5.707a1 1 0 010-1.414z" clipRule="evenodd"/>
              </svg>
            </IconBtn>
          )}
        </div>
      </div>

      {/* Tags */}
      {active && (
        <div className="flex flex-wrap">
          {(active.diagram_types || []).map(t => <TagBadge key={t} label={t}/>)}
          {(active.equipment_tags || []).map(t => <TagBadge key={t} label={t}/>)}
        </div>
      )}

      {/* Canvas (zoom + pan) */}
      <div className="flex-1" style={{ minHeight: "320px" }}>
        <DiagramCanvas
          src={resolveUrl(active?.presigned_url)}
          alt={active?.citation || "diagram"}
          pageNumber={active?.page_number}
        />
      </div>

      {/* Thumbnail strip */}
      <ThumbnailStrip results={results} activeIdx={activeIdx} onSelect={setActiveIdx}/>

      {/* Navigation dots */}
      {results.length > 1 && (
        <div className="flex justify-center gap-1.5">
          {results.map((_, i) => (
            <button
              key={i}
              onClick={() => setActiveIdx(i)}
              className={`w-1.5 h-1.5 rounded-full transition-all
                          ${i === activeIdx ? "bg-[#4f8ef7] w-4" : "bg-[#2a2d3a] hover:bg-[#3a4060]"}`}
            />
          ))}
        </div>
      )}

      <p className="text-[10px] text-[#3a3d50] text-center select-none">
        {active && isPdf(active.presigned_url)
          ? "Use PDF controls to zoom · ← → to navigate pages · Esc to close"
          : "Scroll to zoom · Drag to pan · ← → to navigate · Esc to close"
        }
      </p>
    </div>
  );
}
