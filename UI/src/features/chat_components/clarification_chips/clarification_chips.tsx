import React from 'react';
import { HelpCircle } from 'lucide-react';
import { use_chat } from '../../../context/chat_context';
import styles from './clarification_chips.module.css'; // <--- Import Styles

interface Props {
  suggestions: string[];
}

/**
 * *
 *  * Clarification Chips functionality.
 *  * @param {any} { suggestions } - The { suggestions } parameter.
 *  * @returns {any} The computed result.
 */
export const ClarificationChips: React.FC<Props> = ({ suggestions }) => {
  const { send_message } = use_chat();

  if (!suggestions || suggestions.length === 0) return null;

  return (
    <div className={styles.container}>
      <div className={styles.header}>
        <HelpCircle size={14} />
        <span>Did you mean:</span>
      </div>
      
      <div className={styles.chipList}>
        {suggestions.map((text, idx) => (
          <button
            key={idx}
            onClick={() => send_message(text)}
            className={styles.chip}
          >
            {text}
          </button>
        ))}
      </div>
    </div>
  );
};