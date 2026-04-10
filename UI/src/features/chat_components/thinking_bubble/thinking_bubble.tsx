import { Loader2, StopCircle } from 'lucide-react';
import clsx from 'clsx';
import { use_chat } from '../../../context/chat_context';
import styles from './thinking_bubble.module.css'; 

/**
 * *
 *  * Thinking Bubble functionality.
 *  * @returns {any} The computed result.
 */
export const ThinkingBubble = () => {
  const { loading_step, loading_progress, cancel_request } = use_chat();

  return (
    <div className={styles.container}>
      {/* Bot Avatar */}
      <div className={clsx(
        styles.avatar, 
        "bg-indigo-100 dark:bg-indigo-900 border-indigo-200 dark:border-indigo-800"
      )}>
        <Loader2 className={clsx(styles.loaderIcon, "text-indigo-600 dark:text-indigo-400")} />
      </div>

      <div className={clsx(
        styles.bubbleBox, 
        "bg-white dark:bg-gray-800 border-gray-200 dark:border-gray-700"
      )}>
        
        {/* 1. Status Text & Dots */}
        <div className={styles.statusRow}>
          <span className={clsx(styles.statusText, "text-gray-700 dark:text-gray-200")}>
            {loading_step || "Thinking"}
          </span>
          <span className={styles.dots}>
            <span className={clsx(styles.dot, "bg-gray-400 dark:bg-gray-500")}></span>
            <span className={clsx(styles.dot, "bg-gray-400 dark:bg-gray-500")}></span>
            <span className={clsx(styles.dot, "bg-gray-400 dark:bg-gray-500")}></span>
          </span>
        </div>

        {/* 2. Progress Bar */}
        <div className={clsx(styles.progressTrack, "bg-gray-100 dark:bg-gray-700")}>
          <div 
            className={clsx(styles.progressFill, "bg-blue-600 dark:bg-blue-500")} 
            style={{ width: `${loading_progress}%` }}
          ></div>
        </div>

        {/* 3. Cancel Button */}
        <button 
          onClick={cancel_request} 
          className={clsx(
            styles.cancelButton, 
            "text-gray-400 dark:text-gray-500 hover:text-red-500 dark:hover:text-red-400"
          )}
        >
          <StopCircle size={12} />
          Stop generating
        </button>
      </div>
    </div>
  );
};