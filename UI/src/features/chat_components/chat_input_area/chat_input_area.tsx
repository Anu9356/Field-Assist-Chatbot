import React, { useRef, useEffect } from 'react';
import clsx from 'clsx';
import { X, Zap, Mic, MicOff, AlertCircle } from 'lucide-react';
import styles from './chat_input_area.module.css';

interface ChatInputAreaProps {
  input: string;
  setInput: (val: string) => void;
  isThinking: boolean;
  isListening: boolean;
  isContinuousMode: boolean;
  autoSendEnabled: boolean;
  onToggleAutoSend: () => void;
  onMicClick: () => void;
  onSubmit: () => void;
  countdown: number | null;
  onCancelCountdown: () => void;
  voiceError: string | null;
  onClearError: () => void;
  readOnly?: boolean;
  onReportMismatch: () => void;
}

/**
 * *
 *  * Chat Input Area functionality.
 *  * @param {any} {
 *   input, setInput, isThinking, isListening, isContinuousMode,
 *   autoSendEnabled, onToggleAutoSend, onMicClick, onSubmit,
 *   countdown, onCancelCountdown, voiceError, onClearError, readOnly,
 *   onReportMismatch
 * } - The {
 *   input, setInput, isThinking, isListening, isContinuousMode,
 *   autoSendEnabled, onToggleAutoSend, onMicClick, onSubmit,
 *   countdown, onCancelCountdown, voiceError, onClearError, readOnly,
 *   onReportMismatch
 * } parameter.
 *  * @returns {any} The computed result.
 */
export const ChatInputArea: React.FC<ChatInputAreaProps> = ({
  input, setInput, isThinking, isListening, isContinuousMode,
  autoSendEnabled, onToggleAutoSend, onMicClick, onSubmit,
  countdown, onCancelCountdown, voiceError, onClearError, readOnly,
  onReportMismatch
}) => {
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (isListening && inputRef.current) inputRef.current.focus();
  }, [isListening]);

  return (
    <footer className={clsx(
      styles.footer, 
      // Added 'relative' here to anchor the floating bubble!
      "relative bg-white dark:bg-gray-800 border-t border-gray-200 dark:border-gray-700" 
    )}>
      
      {/* Countdown Overlay (Will now float perfectly!) */}
      {countdown !== null && (
        <div className={styles.countdownOverlay}>
          <span className={styles.countdownLabel}>
            Sending in <span className={styles.countdownNumber}>{countdown}</span>...
          </span>
          <button onClick={onCancelCountdown} className={styles.cancelButton}>
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* Voice Error Overlay */}
      {voiceError && (
        <div className={styles.errorBanner}>
          <div className={styles.errorContent}>
            <AlertCircle className="w-4 h-4" /><span>{voiceError}</span>
          </div>
          <button onClick={onClearError} className={styles.closeErrorButton}>
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      <div className={styles.footerContent}>
        <div className={styles.controlsGroup}>
           <button 
             type="button" 
             onClick={onToggleAutoSend} 
             disabled={readOnly}
             className={clsx(
               styles.zapButton, 
               autoSendEnabled 
                 ? "bg-white dark:bg-gray-800 border-blue-200 dark:border-blue-800 text-blue-600 dark:text-blue-400 hover:bg-blue-50 dark:hover:bg-blue-900/30 border" 
                 : "text-gray-400 dark:text-gray-500 hover:bg-gray-100 dark:hover:bg-gray-700"
             )}
           >
             <Zap className="w-4 h-4" /> 
           </button>
           <button type="button" onClick={onMicClick} disabled={readOnly} className={clsx("p-3 rounded-full shadow-lg transition-all flex items-center justify-center", isListening ? "bg-red-500 animate-pulse scale-110" : "bg-blue-600 hover:bg-blue-700", readOnly && "opacity-50 cursor-not-allowed")}>
             {isListening ? <MicOff className="w-5 h-5 text-white" /> : <Mic className="w-5 h-5 text-white" />}
           </button>
           <button 
             type="button" 
             onClick={onReportMismatch} 
             disabled={readOnly}
             title="Report Field Mismatch"
             className={clsx(
               "p-3 rounded-full shadow-lg transition-all flex items-center justify-center bg-amber-500 hover:bg-amber-600",
               readOnly && "opacity-50 cursor-not-allowed"
             )}
           >
             <AlertCircle className="w-5 h-5 text-white" />
           </button>
        </div>

        <form onSubmit={(e) => { e.preventDefault(); if (!readOnly) onSubmit(); }} className={styles.inputForm}>
          <input 
            ref={inputRef} 
            type="text" 
            value={input} 
            onChange={(e) => { setInput(e.target.value); if(countdown !== null) onCancelCountdown(); }} 
            disabled={readOnly || isThinking || (isListening && countdown === null)} 
            placeholder={readOnly ? "This chat is read-only. Start a new chat to continue." : (isContinuousMode ? "Voice Mode Active..." : (isListening ? "Listening..." : "Ask a question..."))} 
            className={clsx(
              styles.textInput, 
              isListening 
                ? "bg-red-50 border-red-300 text-gray-900 placeholder-red-400" 
                : "bg-gray-50 dark:bg-gray-700 border-gray-300 dark:border-gray-600 text-gray-900 dark:text-white placeholder-gray-500 dark:placeholder-gray-400 focus:ring-2 focus:ring-blue-500"
            )} 
          />
          <button 
            type="submit" 
            disabled={readOnly || isThinking || !input.trim()} 
            className={clsx(
              styles.sendButton, 
              "bg-blue-600 hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed text-white"
            )}
          >
            {isThinking ? 'Wait...' : 'Send'}
          </button>
        </form>
      </div>
    </footer>
  );
};
