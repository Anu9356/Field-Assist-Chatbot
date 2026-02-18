import { X, ExternalLink, FileText } from 'lucide-react';
import { use_chat } from '../../../context/chat_context';
import clsx from 'clsx';
import styles from './source_viewer.module.css';

export const SourceViewer = () => {
  const { viewing_citation, set_viewing_citation } = use_chat();

  if (!viewing_citation) return null;

  const handleOpenOriginal = () => {
    if (viewing_citation.file_url) {
      window.open(viewing_citation.file_url, '_blank', 'noopener,noreferrer');
    }
  };

  return (
    <div className={styles.container}>
      
      {/* Header */}
      <div className={styles.header}>
        <div className={styles.headerContent}>
          <div className={styles.iconWrapper}>
            <FileText size={20} />
          </div>
          <div>
            <h3 className={styles.docTitle}>
              {viewing_citation.doc_name}
            </h3>
            <p className={styles.pageInfo}>Page {viewing_citation.page_number}</p>
          </div>
        </div>
        <button 
          onClick={() => set_viewing_citation(null)}
          className={styles.closeBtn}
          title="Close Viewer"
        >
          <X size={20} />
        </button>
      </div>

      {/* Content Area (Mock PDF Viewer) */}
      <div className={styles.contentArea}>
        
        {/* Mocking the PDF View */}
        <div className={styles.mockPage}>
          <p className={styles.watermark}>
            {viewing_citation.doc_name} — OFFICIAL DOCUMENT
          </p>
          
          <div className={styles.skeletonContainer}>
            <div className={clsx(styles.skeleton, styles.w75)}></div>
            <div className={clsx(styles.skeleton, styles.wFull)}></div>
            <div className={clsx(styles.skeleton, styles.w80)}></div>
            <div className={clsx(styles.skeleton, styles.wFull)}></div>
            
            {/* Highlighted Section (The relevant part) */}
            <div className={styles.highlightBox}>
              <p className={styles.highlightText}>
                "{viewing_citation.preview_text}"
              </p>
            </div>

            <div className={clsx(styles.skeleton, styles.wFull)}></div>
            <div className={clsx(styles.skeleton, styles.w85)}></div>
          </div>
        </div>
      </div>

      {/* Footer Actions */}
      <div className={styles.footer}>
        <button 
        onClick={handleOpenOriginal}
        className={styles.openBtn}
        >
          <ExternalLink size={16} />
          {viewing_citation.file_url ? "Open Original PDF" : "File Link Unavailable"}
        </button>
      </div>
    </div>
  );
};