import React, { useState } from 'react';
import { use_chat } from '../../../context/chat_context';
import styles from './citation_inline.module.css';

interface CitationInlineProps {
  id: string; 
}

/**
 * *
 *  * Citation Inline functionality.
 *  * @param {any} { id } - The { id } parameter.
 *  * @returns {any} The computed result.
 */
export const CitationInline: React.FC<CitationInlineProps> = ({ id }) => {
  const { messages, set_viewing_citation } = use_chat();
  const [isHovered, setIsHovered] = useState(false);

  // Robustly find citation: search ALL messages for a citation with this ID
  const citation = messages
    .flatMap(m => m.citations || [])
    .find(c => c.id === `c${id}`);

  const handleClick = (e: React.MouseEvent) => {
    e.preventDefault(); // Stop any default link behavior
    e.stopPropagation();
    if (citation) set_viewing_citation(citation);
  };

  if (!citation) {
    return <span className={styles.fallback}>[{id}]</span>;
  }

  return (
    <span className={styles.container}>
      <button
        type="button"
        onClick={handleClick}
        onMouseEnter={() => setIsHovered(true)}
        onMouseLeave={() => setIsHovered(false)}
        className={styles.citationBtn}
      >
        {id}
      </button>

      {/* Tooltip */}
      {isHovered && (
        <span className={styles.tooltip}>
          <span className={styles.docName}>{citation.doc_name}</span>
          <span className={styles.previewText}>"{citation.preview_text}"</span>
          <span className={styles.pageInfo}>Page {citation.page_number}</span>
          {/* Arrow */}
          <span className={styles.arrow}></span>
        </span>
      )}
    </span>
  );
};