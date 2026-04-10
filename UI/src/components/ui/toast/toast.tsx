import React, { useEffect } from 'react';
import { X, AlertCircle, CheckCircle, Info } from 'lucide-react';
import clsx from 'clsx';
import styles from './toast.module.css';

export type ToastType = 'success' | 'error' | 'info';

interface ToastProps {
  message: string;
  type: ToastType;
  onClose: () => void;
}

/**
 * *
 *  * Toast functionality.
 *  * @param {any} { message, type, onClose } - The { message, type, onClose } parameter.
 *  * @returns {any} The computed result.
 */
export const Toast: React.FC<ToastProps> = ({ message, type, onClose }) => {
  useEffect(() => {
    const timer = setTimeout(onClose, 4000);
    return () => clearTimeout(timer);
  }, [onClose]);

  return (
    <div className={clsx(styles.toast, styles[type])}>
      {type === 'error' && <AlertCircle size={18} />}
      {type === 'success' && <CheckCircle size={18} />}
      {type === 'info' && <Info size={18} />}
      
      <p className={styles.message}>{message}</p>
      
      <button onClick={onClose} className={styles.closeButton}>
        <X size={14} />
      </button>
    </div>
  );
};