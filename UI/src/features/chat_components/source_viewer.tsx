import { X, ExternalLink, FileText } from 'lucide-react';
import { use_chat } from '../../context/chat_context';

export const SourceViewer = () => {
  const { viewing_citation, set_viewing_citation } = use_chat();

  if (!viewing_citation) return null;

  return (
    <div className="fixed inset-y-0 right-0 z-50 w-full md:w-[450px] bg-white dark:bg-gray-900 shadow-2xl border-l border-gray-200 dark:border-gray-700 flex flex-col transform transition-transform duration-300">
      
      {/* Header */}
      <div className="flex items-center justify-between p-4 border-b border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-gray-800">
        <div className="flex items-center gap-3">
          <div className="p-2 bg-blue-100 dark:bg-blue-900/50 rounded-lg text-blue-600 dark:text-blue-400">
            <FileText size={20} />
          </div>
          <div>
            <h3 className="font-semibold text-sm text-gray-900 dark:text-white truncate max-w-[250px]">
              {viewing_citation.doc_name}
            </h3>
            <p className="text-xs text-gray-500">Page {viewing_citation.page_number}</p>
          </div>
        </div>
        <button 
          onClick={() => set_viewing_citation(null)}
          className="p-2 hover:bg-gray-200 dark:hover:bg-gray-700 rounded-full transition-colors"
        >
          <X size={20} className="text-gray-500" />
        </button>
      </div>

      {/* Content Area (Mock PDF Viewer) */}
      <div className="flex-1 overflow-y-auto p-6 bg-gray-100 dark:bg-gray-950">
        
        {/* Mocking the PDF View */}
        <div className="bg-white dark:bg-gray-800 p-8 shadow-sm min-h-[600px] border border-gray-200 dark:border-gray-700 mx-auto max-w-sm">
          <p className="text-xs text-gray-400 mb-8 uppercase tracking-widest text-center">
            {viewing_citation.doc_name} — OFFICIAL DOCUMENT
          </p>
          
          <div className="space-y-4">
            <div className="h-4 bg-gray-200 dark:bg-gray-700 rounded w-3/4"></div>
            <div className="h-4 bg-gray-200 dark:bg-gray-700 rounded w-full"></div>
            <div className="h-4 bg-gray-200 dark:bg-gray-700 rounded w-5/6"></div>
            <div className="h-4 bg-gray-200 dark:bg-gray-700 rounded w-full"></div>
            
            {/* Highlighted Section (The relevant part) */}
            <div className="p-4 bg-yellow-50 dark:bg-yellow-900/20 border-l-4 border-yellow-400 my-6 rounded-r">
              <p className="font-mono text-sm text-gray-800 dark:text-gray-200">
                "{viewing_citation.preview_text}"
              </p>
            </div>

            <div className="h-4 bg-gray-200 dark:bg-gray-700 rounded w-full"></div>
            <div className="h-4 bg-gray-200 dark:bg-gray-700 rounded w-4/5"></div>
          </div>
        </div>
      </div>

      {/* Footer Actions */}
      <div className="p-4 border-t border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800">
        <button className="w-full flex items-center justify-center gap-2 px-4 py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-lg text-sm font-medium transition-colors">
          <ExternalLink size={16} />
          Open Original PDF
        </button>
      </div>
    </div>
  );
};