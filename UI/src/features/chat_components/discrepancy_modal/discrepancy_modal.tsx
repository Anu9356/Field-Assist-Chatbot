import React, { useState } from 'react';
import clsx from 'clsx';
import { X, AlertTriangle, Send } from 'lucide-react';
import { api } from '../../../services/api';
import styles from './discrepancy_modal.module.css';

interface DiscrepancyModalProps {
  isOpen: boolean;
  onClose: () => void;
  sessionId: string;
  workOrderId?: string;
  onSuccess: (analysis: any) => void;
}

/**
 * *
 *  * Discrepancy Modal functionality.
 *  * @param {any} { 
 *   isOpen, onClose, sessionId, workOrderId, onSuccess 
 * } - The { 
 *   isOpen, onClose, sessionId, workOrderId, onSuccess 
 * } parameter.
 *  * @returns {any} The computed result.
 */
export const DiscrepancyModal: React.FC<DiscrepancyModalProps> = ({ 
  isOpen, onClose, sessionId, workOrderId, onSuccess 
}) => {
  const [description, setDescription] = useState('');
  const [reality, setReality] = useState('');
  const [plan, setPlan] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!isOpen) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!description.trim()) return;
    
    setIsSubmitting(true);
    setError(null);

    try {
      const res = await api.reportDiscrepancy({
        session_id: sessionId,
        work_order_id: workOrderId || 'UNKNOWN',
        description,
        reality_details: reality,
        plan_details: plan,
      });

      onSuccess(res);
      onClose();
      // Reset form
      setDescription('');
      setReality('');
      setPlan('');
    } catch (err: any) {
      setError(err.message || 'Failed to submit report');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className={styles.overlay} onClick={onClose}>
      <div 
        className={clsx(styles.modal, "bg-white dark:bg-gray-800 border-gray-200 dark:border-gray-700")} 
        onClick={e => e.stopPropagation()}
      >
        <div className={styles.header}>
          <div className={styles.titleGroup}>
            <AlertTriangle className="w-5 h-5 text-amber-500" />
            <h3 className="text-lg font-semibold text-gray-900 dark:text-white">Report Field Discrepancy</h3>
          </div>
          <button onClick={onClose} className={styles.closeButton}>
            <X className="w-5 h-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className={styles.form}>
          <div className={styles.inputGroup}>
            <label className={clsx(styles.label, "text-gray-700 dark:text-gray-300")}>What is the mismatch? *</label>
            <textarea
              required
              placeholder="e.g. Valve size mismatch on Work Order..."
              value={description}
              onChange={e => setDescription(e.target.value)}
              className={clsx(styles.textarea, "dark:bg-gray-700 dark:border-gray-600 dark:text-white")}
              rows={3}
            />
          </div>

          <div className={styles.grid}>
            <div className={styles.inputGroup}>
              <label className={clsx(styles.label, "text-gray-700 dark:text-gray-300")}>What do the plans say?</label>
              <textarea
                placeholder="e.g. Standard shows 100mm flange"
                value={plan}
                onChange={e => setPlan(e.target.value)}
                className={clsx(styles.textarea, "dark:bg-gray-700 dark:border-gray-600 dark:text-white")}
                rows={2}
              />
            </div>
            <div className={styles.inputGroup}>
              <label className={clsx(styles.label, "text-gray-700 dark:text-gray-300")}>What do you see in the field?</label>
              <textarea
                placeholder="e.g. Found 150mm flange installed"
                value={reality}
                onChange={e => setReality(e.target.value)}
                className={clsx(styles.textarea, "dark:bg-gray-700 dark:border-gray-600 dark:text-white")}
                rows={2}
              />
            </div>
          </div>

          {error && <p className="text-sm text-red-500 mt-2">{error}</p>}

          <div className={styles.footer}>
            <button type="button" onClick={onClose} className={styles.cancelBtn}>Cancel</button>
            <button 
              type="submit" 
              disabled={isSubmitting || !description.trim()} 
              className={styles.submitBtn}
            >
              {isSubmitting ? 'Analyzing...' : (
                <>
                  <Send className="w-4 h-4 mr-2" />
                  Report & Get Guidance
                </>
              )}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
