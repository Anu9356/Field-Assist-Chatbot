import React, { useEffect, useState } from 'react';
import clsx from 'clsx';
import { X, CheckCircle, Clock } from 'lucide-react';
import { api } from '../../../services/api';

interface ResolutionModalProps {
  discrepancyId: string;
  onClose: () => void;
}

/**
 * *
 *  * Resolution Modal functionality.
 *  * @param {any} { discrepancyId, onClose } - The { discrepancyId, onClose } parameter.
 *  * @returns {any} The computed result.
 */
export const ResolutionModal: React.FC<ResolutionModalProps> = ({ discrepancyId, onClose }) => {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const fetchDisc = async () => {
      try {
        const res = await api.getDiscrepancyById(discrepancyId);
        setData(res);
      } catch (err) {
        console.error("Failed to fetch discrepancy", err);
      } finally {
        setLoading(false);
      }
    };
    fetchDisc();
  }, [discrepancyId]);

  if (loading) {
    return (
      <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-sm">
        <div className="bg-white dark:bg-gray-800 p-8 rounded-xl shadow-xl border border-gray-200 dark:border-gray-700 animate-pulse text-gray-500">
          Loading report details...
        </div>
      </div>
    );
  }

  if (!data) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm animate-in fade-in duration-200">
      <div className="bg-white dark:bg-gray-800 rounded-xl shadow-2xl w-full max-w-lg border border-gray-200 dark:border-gray-700 overflow-hidden flex flex-col max-h-[90vh]">
        <div className="p-4 border-b border-gray-100 dark:border-gray-700 bg-gray-50 dark:bg-gray-800 flex justify-between items-center">
          <h2 className="text-lg font-semibold text-gray-900 dark:text-white flex items-center gap-2">
            Discrepancy Update
          </h2>
          <button 
            onClick={onClose}
            className="p-1 rounded bg-gray-200 dark:bg-gray-700 text-gray-500 hover:text-gray-800 dark:hover:text-white transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="p-6 overflow-y-auto space-y-4">
          <div className="flex justify-between items-center bg-gray-50 dark:bg-gray-700/50 p-3 rounded-lg border border-gray-100 dark:border-gray-700">
            <span className="text-sm text-gray-500 dark:text-gray-400">Status</span>
            <span className={clsx("flex items-center gap-1 font-medium", data.status === 'Resolved' ? "text-green-600 dark:text-green-400" : "text-amber-500")}>
              {data.status === 'Resolved' ? <CheckCircle className="w-4 h-4" /> : <Clock className="w-4 h-4" />}
              {data.status}
            </span>
          </div>

          <div>
            <h3 className="text-xs uppercase tracking-wider font-semibold text-gray-400 mb-2">Original Report</h3>
            <p className="text-sm text-gray-800 dark:text-gray-200 bg-gray-50 dark:bg-gray-700/50 p-3 rounded-lg border border-gray-100 dark:border-gray-700">
              {data.description}
            </p>
          </div>

          {data.resolution_guidance && (
            <div className="mt-4 border-t border-gray-100 dark:border-gray-700 pt-4">
              <h3 className="text-xs uppercase tracking-wider font-semibold text-blue-500 mb-2">Engineer Guidance</h3>
              <div className="bg-blue-50 dark:bg-blue-900/20 text-blue-800 dark:text-blue-200 text-sm p-4 rounded-lg border border-blue-100 dark:border-blue-800/50 shadow-inner">
                {data.resolution_guidance}
              </div>
            </div>
          )}
        </div>

        <div className="p-4 border-t border-gray-100 dark:border-gray-700 bg-gray-50 dark:bg-gray-800 flex justify-end">
          <button 
            onClick={onClose}
            className="px-6 py-2 bg-blue-600 hover:bg-blue-700 text-white text-sm font-medium rounded-lg transition-colors shadow-sm"
          >
            Acknowledge
          </button>
        </div>
      </div>
    </div>
  );
};
