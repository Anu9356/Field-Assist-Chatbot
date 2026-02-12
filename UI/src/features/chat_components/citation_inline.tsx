import React, { useState } from 'react';
import { use_chat } from '../../context/chat_context';

interface CitationInlineProps {
  id: string; 
}

export const CitationInline: React.FC<CitationInlineProps> = ({ id }) => {
  const { messages, set_viewing_citation } = use_chat();
  const [isHovered, setIsHovered] = useState(false);

  // Robustly find citation: search ALL messages for a citation with this ID
  // In a real app, you would pass the specific citation object down props
  const citation = messages
    .flatMap(m => m.citations || [])
    .find(c => c.id === `c${id}`);

  const handleClick = (e: React.MouseEvent) => {
    e.preventDefault(); // Stop any default link behavior
    e.stopPropagation();
    if (citation) set_viewing_citation(citation);
  };

  if (!citation) {
    return <span className="text-gray-400 text-xs mx-1">[{id}]</span>;
  }

  return (
    <span className="relative inline-block mx-1 align-baseline group">
      <button
        type="button"
        onClick={handleClick}
        onMouseEnter={() => setIsHovered(true)}
        onMouseLeave={() => setIsHovered(false)}
        className="inline-flex items-center justify-center w-5 h-5 text-[10px] font-bold text-blue-600 bg-blue-100 rounded-full hover:bg-blue-600 hover:text-white transition-colors cursor-pointer"
      >
        {id}
      </button>

      {/* Tooltip - Fixed Z-Index and Position */}
      {isHovered && (
        <span className="absolute bottom-full left-1/2 -translate-x-1/2 mb-2 w-60 p-3 bg-gray-900 text-white text-xs rounded-lg shadow-xl z-[9999] pointer-events-none block whitespace-normal">
          <span className="block font-bold text-blue-300 mb-1">{citation.doc_name}</span>
          <span className="block italic text-gray-300 mb-2 leading-tight">"{citation.preview_text}"</span>
          <span className="block text-[10px] text-gray-500">Page {citation.page_number}</span>
          {/* Arrow */}
          <span className="absolute top-full left-1/2 -translate-x-1/2 border-4 border-transparent border-t-gray-900"></span>
        </span>
      )}
    </span>
  );
};