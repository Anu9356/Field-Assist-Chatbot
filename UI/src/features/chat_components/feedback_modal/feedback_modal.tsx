import React, { useState } from 'react';
import styles from './feedback_modal.module.css';

interface FeedbackModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSubmit: (reason: string) => void;
}

const REASONS = [
  "Inaccurate Information",
  "Outdated Content",
  "Confusing / Unclear",
  "Not what I asked for"
];

/**
 * *
 *  * Feedback Modal functionality.
 *  * @param {any} { isOpen, onClose, onSubmit } - The { isOpen, onClose, onSubmit } parameter.
 *  * @returns {any} The computed result.
 */
export const FeedbackModal: React.FC<FeedbackModalProps> = ({ isOpen, onClose, onSubmit }) => {
  const [selectedReason, setSelectedReason] = useState<string>('');
  const [details, setDetails] = useState('');

  if (!isOpen) return null;

  const handleSubmit = () => {
    const finalReason = selectedReason + (details ? `: ${details}` : '');
    onSubmit(finalReason);
    onClose();
  };

  return (
    <div className={styles.overlay}>
      <div className={styles.modal}>
        <h3 className={styles.title}>What went wrong?</h3>
        <p className="text-sm text-gray-500 dark:text-gray-400">Help us improve this answer.</p>

        <div className={styles.options}>
          {REASONS.map(reason => (
            <button
              key={reason}
              onClick={() => setSelectedReason(reason)}
              className={`${styles.optionBtn} ${selectedReason === reason ? styles.selected : ''}`}
            >
              {reason}
            </button>
          ))}
        </div>

        <textarea
          className={styles.textarea}
          placeholder="Additional details (optional)..."
          value={details}
          onChange={(e) => setDetails(e.target.value)}
        />

        <div className={styles.actions}>
          <button onClick={onClose} className={styles.cancelBtn}>Cancel</button>
          <button 
            onClick={handleSubmit} 
            className={styles.submitBtn}
            disabled={!selectedReason}
          >
            Submit Feedback
          </button>
        </div>
      </div>
    </div>
  );
};