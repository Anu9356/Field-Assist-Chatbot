import React, { useState, useEffect, createContext, useContext } from 'react';
import { Printer, Share2, ClipboardList, CheckCircle2, BookOpen } from 'lucide-react';
import clsx from 'clsx';
import { type Citation } from '../../../types';
import { use_chat } from '../../../context/chat_context';

import styles from './procedure_viewer.module.css';

interface ProcedureContextType {
  registerStep: (id: string) => void;
  toggleStep: (id: string, checked: boolean) => void;
  stepState: Record<string, boolean>;
  stepCount: number;
}

const ProcedureContext = createContext<ProcedureContextType | null>(null);

/**
 * *
 *  * Use Procedure functionality.
 *  * @returns {any} The computed result.
 */
export const useProcedure = () => useContext(ProcedureContext);

interface ProcedureViewerProps {
  children: React.ReactNode;
  citations?: Citation[];
}

/**
 * *
 *  * Procedure Viewer functionality.
 *  * @param {any} { children, citations } - The { children, citations } parameter.
 *  * @returns {any} The computed result.
 */
export const ProcedureViewer: React.FC<ProcedureViewerProps> = ({ children, citations }) => {
  const [stepState, setStepState] = useState<Record<string, boolean>>({});
  const { set_viewing_citation } = use_chat();

  const registerStep = (id: string) => {
    setStepState((prev) => {
      if (id in prev) return prev;
      return { ...prev, [id]: false };
    });
  };

  const toggleStep = (id: string, checked: boolean) => {
    setStepState((prev) => ({ ...prev, [id]: checked }));
  };

  const stepCount = Object.keys(stepState).length;
  const completedCount = Object.values(stepState).filter(Boolean).length;
  const progressPercentage = stepCount === 0 ? 0 : Math.round((completedCount / stepCount) * 100);

  const handlePrint = () => {
    window.print();
  };

  const handleShare = () => {
    // Basic clipboard sharing for offline use context
    const textToCopy = `Procedure Steps (${completedCount}/${stepCount} completed)\n` + 
                       `======================\n` + 
                       (document.getElementById('procedure-content')?.innerText || 'No steps text found');
    navigator.clipboard.writeText(textToCopy);
    alert('Procedure copied to clipboard for sharing!');
  };

  return (
    <ProcedureContext.Provider value={{ registerStep, toggleStep, stepState, stepCount }}>
      <div className={clsx(styles.container, "procedure-viewer-container")}>
        <div className={styles.header}>
          <div className={styles.title}>
            <ClipboardList size={16} />
            Procedure Checklist
          </div>
          <div className={styles.actions}>
            <button className={styles.actionBtn} onClick={handleShare} title="Copy to clipboard">
              <Share2 size={14} />
              <span className="hidden sm:inline">Share</span>
            </button>
            <button className={styles.actionBtn} onClick={handlePrint} title="Print procedure">
              <Printer size={14} />
              <span className="hidden sm:inline">Print</span>
            </button>
          </div>
        </div>

        {citations && citations.length > 0 && (
          <div className={styles.citationsBlock}>
            <div className="flex items-center gap-1.5 font-medium mb-1">
              <BookOpen size={12} /> Data Source
            </div>
            Ref: {citations.map((c, idx) => (
              <span key={c.id}>
                <span className={styles.citationLink} onClick={() => set_viewing_citation(c)}>
                  [{c.id}] {c.doc_name} (p.{c.page_number})
                </span>
                {idx < citations.length - 1 ? ', ' : ''}
              </span>
            ))}
          </div>
        )}

        <div className={styles.progressContainer}>
          <div className={styles.progressText}>
            Progress: {completedCount} of {stepCount} steps
          </div>
          <div className={styles.progressBar}>
            <div className={styles.progressFill} style={{ width: `${progressPercentage}%` }}></div>
          </div>
          {progressPercentage === 100 && (
            <div className="ml-3 text-green-600 dark:text-green-400">
              <CheckCircle2 size={16} />
            </div>
          )}
        </div>

        <ol id="procedure-content" className={styles.list}>
          {children}
        </ol>
      </div>
    </ProcedureContext.Provider>
  );
};

interface ProcedureStepProps {
  children: React.ReactNode;
}

/**
 * *
 *  * Procedure Step functionality.
 *  * @param {any} { children, ...props } - The { children, ...props } parameter.
 *  * @returns {any} The computed result.
 */
export const ProcedureStep: React.FC<ProcedureStepProps> = ({ children, ...props }) => {
  const context = useProcedure();
  const id = React.useId();

  useEffect(() => {
    if (context) {
      context.registerStep(id);
    }
  }, [context, id]);

  if (!context) {
    return <li className="mb-1" {...props}>{children}</li>;
  }

  const isChecked = context?.stepState[id] || false;

  const handleToggle = () => {
    if (context) {
      context.toggleStep(id, !isChecked);
    }
  };

  return (
    <li className={clsx(styles.listItem, isChecked && styles.completed)} {...props}>
      <div className={styles.checkboxWrapper}>
        <input 
          type="checkbox" 
          className={styles.checkbox} 
          checked={isChecked}
          onChange={handleToggle}
        />
      </div>
      <div className={styles.stepNumber} />
      <div className={styles.stepContent}>{children}</div>
    </li>
  );
};
