import { Loader2, StopCircle } from 'lucide-react';
import { use_chat } from '../../../context/chat_context';
import styles from './thinking_bubble.module.css'; // <--- Import Styles

export const ThinkingBubble = () => {
  const { loading_step, loading_progress, cancel_request } = use_chat();

  return (
    <div className={styles.container}>
      {/* Bot Avatar */}
      <div className={styles.avatar}>
        <Loader2 className={styles.loaderIcon} />
      </div>

      <div className={styles.bubbleBox}>
        
        {/* 1. Status Text & Dots */}
        <div className={styles.statusRow}>
          <span className={styles.statusText}>
            {loading_step || "Thinking"}
          </span>
          <span className={styles.dots}>
            <span className={styles.dot}></span>
            <span className={styles.dot}></span>
            <span className={styles.dot}></span>
          </span>
        </div>

        {/* 2. Progress Bar */}
        <div className={styles.progressTrack}>
          <div 
            className={styles.progressFill} 
            style={{ width: `${loading_progress}%` }}
          ></div>
        </div>

        {/* 3. Cancel Button */}
        <button onClick={cancel_request} className={styles.cancelButton}>
          <StopCircle size={12} />
          Stop generating
        </button>
      </div>
    </div>
  );
};