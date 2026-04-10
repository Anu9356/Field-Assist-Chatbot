import { useState, useEffect, useCallback } from 'react';
import { X, ExternalLink, FileText, Loader2, ChevronLeft, ChevronRight, Image as ImageIcon, FileSpreadsheet, Download } from 'lucide-react';
import { use_chat } from '../../../context/chat_context';
import clsx from 'clsx';
import styles from './source_viewer.module.css';

// React-PDF
import { Document, Page, pdfjs } from 'react-pdf';
import 'react-pdf/dist/Page/AnnotationLayer.css';
import 'react-pdf/dist/Page/TextLayer.css';

pdfjs.GlobalWorkerOptions.workerSrc = `//unpkg.com/pdfjs-dist@${pdfjs.version}/build/pdf.worker.min.mjs`;

// Helper to determine file type
/**
 * *
 *  * Get File Type functionality.
 *  * @param {string} filename - The filename parameter.
 *  * @returns {any} The computed result.
 */
const getFileType = (filename: string) => {
  const ext = filename.split('.').pop()?.toLowerCase() || '';
  if (['pdf'].includes(ext)) return 'pdf';
  if (['png', 'jpg', 'jpeg', 'gif', 'svg', 'webp'].includes(ext)) return 'image';
  if (['txt', 'csv', 'md', 'json', 'xml'].includes(ext)) return 'text';
  if (['xls', 'xlsx', 'csv'].includes(ext)) return 'excel';
  return 'other';
};

/**
 * *
 *  * Source Viewer functionality.
 *  * @returns {any} The computed result.
 */
export const SourceViewer = () => {
  const { viewing_citation, set_viewing_citation } = use_chat();
  const [numPages, setNumPages] = useState<number | null>(null);
  const [currentPage, setCurrentPage] = useState<number>(1);

  // HELPER: Swaps the internal Docker network name for localhost
  const getCleanUrl = (rawUrl: string | undefined | null) => {
    if (!rawUrl) return null;
    const baseUrl = rawUrl.split('?')[0];
    return baseUrl.replace('http://minio:9000', 'http://localhost:9000');
  };

  useEffect(() => {
    if (viewing_citation?.page_number) {
      setCurrentPage(viewing_citation.page_number);
    }
  }, [viewing_citation]);

  const highlightRenderer = useCallback(
    (textItem: { str: string }) => {
      const str = textItem.str;
      if (!viewing_citation?.preview_text || str.trim().length < 4) {
        return str;
      }
      const normalizedCitation = viewing_citation.preview_text.toLowerCase().replace(/\s+/g, ' ');
      const normalizedStr = str.toLowerCase().replace(/\s+/g, ' ');
      if (normalizedCitation.includes(normalizedStr.trim())) {
        return `<mark style="background-color: rgba(253, 224, 71, 0.4); color: transparent; padding: 2px 0; border-radius: 2px;">${str}</mark>`;
      }

      return str;
    },
    [viewing_citation]
  );

  if (!viewing_citation) return null;

  const fileType = getFileType(viewing_citation.doc_name);
  const cleanFileUrl = getCleanUrl(viewing_citation.file_url);

  const handleOpenOriginal = () => {
    if (cleanFileUrl) {
      let url = cleanFileUrl;
      if (fileType === 'pdf') url += `#page=${currentPage}`;
      window.open(url, '_blank', 'noopener,noreferrer');
    }
  };

  const onDocumentLoadSuccess = ({ numPages }: { numPages: number }) => {
    setNumPages(numPages);
  };

  return (
    <div className={styles.container}>

      {/* Header */}
      <div className={styles.header}>
        <div className={styles.headerContent}>
          <div className={styles.iconWrapper}>
            {fileType === 'image' ? <ImageIcon size={20} /> :
              fileType === 'excel' ? <FileSpreadsheet size={20} /> :
                <FileText size={20} />}
          </div>
          <div className="overflow-hidden">
            <h3 className={clsx(styles.docTitle, "truncate max-w-[250px]")} title={viewing_citation.doc_name}>
              {viewing_citation.doc_name}
            </h3>
            <p className={styles.pageInfo}>
              {fileType === 'pdf' ? 'PDF Viewer' : fileType.toUpperCase() + ' Viewer'}
            </p>
          </div>
        </div>
        <button onClick={() => set_viewing_citation(null)} className={styles.closeBtn} title="Close Viewer">
          <X size={20} />
        </button>
      </div>

      {/* Content Area */}
      <div className={clsx(styles.contentArea, "flex flex-col h-full overflow-hidden")}>
        <div className="flex-1 overflow-auto bg-gray-200 dark:bg-gray-950 flex justify-center items-center p-4 relative">

          {!cleanFileUrl ? (
            <div className="text-gray-500">No file URL provided by backend.</div>
          ) : fileType === 'pdf' ? (
            <Document
              file={cleanFileUrl}
              onLoadSuccess={onDocumentLoadSuccess}
              loading={<Loader2 className="animate-spin text-gray-500" size={32} />}
              error={<div className="text-red-500 bg-red-50 p-4 rounded-md text-sm text-center max-w-xs">Failed to load PDF</div>}
            >
              <Page
                pageNumber={currentPage}
                renderTextLayer={true}
                renderAnnotationLayer={true}
                className="shadow-lg bg-white"
                width={450}
                customTextRenderer={highlightRenderer}
              />
            </Document>

          ) : fileType === 'image' ? (

            // --- IMAGE RENDERER ---
            <img
              src={cleanFileUrl}
              alt={viewing_citation.doc_name}
              className="max-w-full max-h-full object-contain shadow-lg bg-white"
            />

          ) : fileType === 'text' ? (

            // --- TEXT/CSV RENDERER ---
            <iframe
              src={cleanFileUrl}
              className="w-full h-full bg-white rounded shadow-inner"
              title="Text Viewer"
            />

          ) : (

            // --- EXCEL / UNSUPPORTED RENDERER ---
            <div className="flex flex-col items-center justify-center text-center p-8 max-w-sm bg-white dark:bg-gray-800 rounded-xl shadow-sm border border-gray-200 dark:border-gray-700">
              <FileSpreadsheet className="text-emerald-500 mb-4" size={48} />
              <h3 className="font-semibold text-gray-800 dark:text-white mb-2">Spreadsheet Detected</h3>
              <p className="text-sm text-gray-500 dark:text-gray-400 mb-6">
                Browsers cannot preview Excel files natively. You can safely download or open this file in your spreadsheet software to view the source data.
              </p>
              <button
                onClick={handleOpenOriginal}
                className="flex items-center gap-2 px-4 py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-lg transition-colors font-medium"
              >
                <Download size={18} />
                Download File
              </button>
            </div>

          )}
        </div>
      </div>

      {/* Footer Actions & Pagination */}
      <div className={clsx(styles.footer, "flex justify-between items-center")}>

        {/* Document Pagination (ONLY for PDFs) */}
        {fileType === 'pdf' ? (
          <div className="flex items-center gap-2 text-sm text-gray-600 dark:text-gray-400">
            <button
              disabled={currentPage <= 1}
              onClick={() => setCurrentPage(p => p - 1)}
              className="p-1 hover:bg-gray-200 dark:hover:bg-gray-700 rounded disabled:opacity-50 transition-colors"
            >
              <ChevronLeft size={18} />
            </button>
            <span className="font-medium font-mono">
              {currentPage} / {numPages || '?'}
            </span>
            <button
              disabled={numPages !== null && currentPage >= numPages}
              onClick={() => setCurrentPage(p => p + 1)}
              className="p-1 hover:bg-gray-200 dark:hover:bg-gray-700 rounded disabled:opacity-50 transition-colors"
            >
              <ChevronRight size={18} />
            </button>
          </div>
        ) : (
          <div />
        )}

        <button
          onClick={handleOpenOriginal}
          className={styles.openBtn}
          disabled={!cleanFileUrl}
        >
          <ExternalLink size={16} />
          {fileType === 'excel' ? 'Download' : 'Open in Tab'}
        </button>
      </div>
    </div>
  );
};