import React, { useState } from 'react';
import clsx from 'clsx';
import { type ComparisonResponse } from '../../../types';
import { AlertTriangle, Info, AlertOctagon, CheckCircle } from 'lucide-react';

interface ComparisonPanelProps {
  comparison: ComparisonResponse;
}

/**
 * *
 *  * Comparison Panel functionality.
 *  * @param {any} { comparison } - The { comparison } parameter.
 *  * @returns {any} The computed result.
 */
export const ComparisonPanel: React.FC<ComparisonPanelProps> = ({ comparison }) => {
  const [expandProcedures, setExpandProcedures] = useState(false);

  return (
    <div className="mt-4 mb-2 border border-gray-200 dark:border-gray-700 rounded-xl overflow-hidden shadow-sm bg-white dark:bg-gray-800">
      <div className="flex bg-gray-50 dark:bg-gray-900/50 border-b border-gray-200 dark:border-gray-700">
        <div className="flex-1 p-3 text-center border-r border-gray-200 dark:border-gray-700">
          <span className="text-xs uppercase tracking-wider text-gray-500 font-semibold mb-1 block">Model A</span>
          <h3 className="text-lg font-bold text-gray-900 dark:text-white">{comparison.model_a_name}</h3>
        </div>
        <div className="flex-1 p-3 text-center">
          <span className="text-xs uppercase tracking-wider text-gray-500 font-semibold mb-1 block">Model B</span>
          <h3 className="text-lg font-bold text-gray-900 dark:text-white">{comparison.model_b_name}</h3>
        </div>
      </div>

      <div className="p-0 border-b border-gray-200 dark:border-gray-700 overflow-x-auto">
        <table className="w-full text-sm text-left">
          <tbody>
            {comparison.differences.map((diff, idx) => {
              // Hide large procedures unless toggled
              if (!expandProcedures && diff.attribute.toLowerCase().includes('procedure')) {
                  return null;
              }
              
              const isWarning = diff.severity === 'warning';
              const isCritical = diff.severity === 'critical';
              
              return (
                <tr key={idx} className="border-b last:border-0 border-gray-100 dark:border-gray-700/50">
                  <td className={clsx(
                    "p-3 align-top font-medium w-1/4 border-r border-gray-100 dark:border-gray-700/50",
                    isCritical ? "bg-red-50/50 dark:bg-red-900/10 text-red-700 dark:text-red-300" :
                    isWarning ? "bg-amber-50/50 dark:bg-amber-900/10 text-amber-700 dark:text-amber-300" :
                    "bg-gray-50/30 dark:bg-gray-800/30 text-gray-600 dark:text-gray-300"
                  )}>
                    <div className="flex items-center gap-1.5">
                      {isCritical && <AlertOctagon size={14} />}
                      {isWarning && <AlertTriangle size={14} />}
                      {!isCritical && !isWarning && <Info size={14} className="text-gray-400" />}
                      {diff.attribute}
                    </div>
                  </td>
                  <td className="p-3 align-top w-3/8 text-gray-800 dark:text-gray-200 border-r border-gray-100 dark:border-gray-700/50 whitespace-pre-wrap">
                    {diff.model_a_value}
                  </td>
                  <td className={clsx(
                    "p-3 align-top w-3/8 whitespace-pre-wrap font-medium",
                    isCritical ? "text-red-600 dark:text-red-400 bg-red-50/20 dark:bg-red-900/10" :
                    isWarning ? "text-amber-600 dark:text-amber-400 bg-amber-50/20 dark:bg-amber-900/10" :
                    "text-gray-800 dark:text-gray-200"
                  )}>
                    {diff.model_b_value}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="p-3 flex items-center justify-between bg-gray-50/50 dark:bg-gray-800/50 text-sm">
        <div className="flex items-start gap-2">
          {comparison.compatibility_verdict.toLowerCase().includes('yes') ? (
             <CheckCircle className="text-green-500 mt-0.5" size={16} />
          ) : comparison.compatibility_verdict.toLowerCase().includes('no') ? (
             <AlertOctagon className="text-red-500 mt-0.5" size={16} />
          ) : (
             <AlertTriangle className="text-amber-500 mt-0.5" size={16} />
          )}
          <div>
            <span className="font-semibold text-gray-700 dark:text-gray-300 pr-2">Compatibility Verdict:</span>
            <span className="text-gray-600 dark:text-gray-400">{comparison.compatibility_verdict}</span>
          </div>
        </div>

        {comparison.differences.some(d => d.attribute.toLowerCase().includes('procedure')) && (
            <button 
              onClick={() => setExpandProcedures(!expandProcedures)}
              className="text-xs px-3 py-1.5 bg-blue-50 dark:bg-blue-900/20 text-blue-600 dark:text-blue-400 rounded-lg hover:bg-blue-100 dark:hover:bg-blue-900/40 font-medium transition-colors"
            >
              {expandProcedures ? 'Hide Procedures' : 'View Full Procedures'}
            </button>
        )}
      </div>
    </div>
  );
};
