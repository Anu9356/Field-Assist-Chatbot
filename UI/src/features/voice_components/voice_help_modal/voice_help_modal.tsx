import React from 'react';
import { X, Mic, Keyboard, Globe, AlertTriangle, CheckCircle, HelpCircle } from 'lucide-react';
import clsx from 'clsx';
import styles from './voice_help_modal.module.css';

interface VoiceHelpModalProps {
  isOpen: boolean;
  onClose: () => void;
}

/**
 * *
 *  * Voice Help Modal functionality.
 *  * @param {any} { isOpen, onClose } - The { isOpen, onClose } parameter.
 *  * @returns {any} The computed result.
 */
export const VoiceHelpModal: React.FC<VoiceHelpModalProps> = ({ isOpen, onClose }) => {
  if (!isOpen) return null;

  return (
    <div className={styles.overlay}>
      <div className={clsx(
        styles.modal,
        "bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700 shadow-xl"
      )}>
        
        {/* Header */}
        <div className={clsx(
          styles.header,
          "bg-gray-50 dark:bg-gray-800/50 border-gray-100 dark:border-gray-700"
        )}>
          <h2 className={clsx(styles.title, "text-gray-900 dark:text-white")}>
            <HelpCircle className="w-5 h-5 text-blue-600 dark:text-blue-500" /> Voice Assistant Guide
          </h2>
          <button 
            onClick={onClose} 
            className={clsx(
              styles.closeBtn,
              "text-gray-400 hover:text-gray-600 hover:bg-gray-200 dark:hover:text-gray-200 dark:hover:bg-gray-700"
            )}
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Scrollable Content */}
        <div className={styles.content}>
          
          {/* 1. Feature Overview */}
          <section>
            <h3 className={clsx(styles.sectionTitle, "text-gray-500 dark:text-gray-400")}>Core Features</h3>
            <div className={styles.featureGrid}>
              
              <div className={clsx(
                styles.featureCard, 
                "bg-blue-50 dark:bg-blue-900/20 border-blue-100 dark:border-blue-800"
              )}>
                <div className={clsx(styles.featureHeader, "text-blue-700 dark:text-blue-300")}>
                  <Mic className="w-4 h-4" /> Continuous Voice Mode
                </div>
                <p className={clsx(styles.featureText, "text-gray-600 dark:text-gray-300")}>
                  Toggle <strong>Voice Mode</strong> for hands-free work. The assistant listens, speaks the answer, and automatically listens for your next question.
                </p>
              </div>

              <div className={clsx(
                styles.featureCard,
                "bg-gray-50 dark:bg-gray-700/30 border-gray-100 dark:border-gray-600"
              )}>
                <div className={clsx(styles.featureHeader, "text-gray-700 dark:text-gray-200")}>
                  <Keyboard className="w-4 h-4" /> Push-to-Talk
                </div>
                <p className={clsx(styles.featureText, "text-gray-600 dark:text-gray-300")}>
                  Hold the <strong>Spacebar</strong> to speak instantly while in Text Mode. Release to send your message. Great for quick queries.
                </p>
              </div>
            </div>
          </section>

          {/* 2. Keyboard Shortcuts */}
          <section>
            <h3 className={clsx(styles.sectionTitle, "text-gray-500 dark:text-gray-400")}>Keyboard Shortcuts</h3>
            <div className={clsx(styles.tableContainer, "border-gray-200 dark:border-gray-700")}>
              <table className={styles.table}>
                <thead className={clsx("bg-gray-50 dark:bg-gray-800")}>
                  <tr>
                    <th className={clsx(styles.th, "text-gray-500 dark:text-gray-400")}>Key</th>
                    <th className={clsx(styles.th, "text-gray-500 dark:text-gray-400")}>Action</th>
                  </tr>
                </thead>
                <tbody className={clsx("bg-white dark:bg-gray-800 divide-y divide-gray-200 dark:divide-gray-700")}>
                  <tr className={styles.tr}>
                    <td className={styles.tdKey}>
                      <kbd className={clsx(styles.kbd, "bg-gray-100 dark:bg-gray-700 border-gray-300 dark:border-gray-600 text-gray-800 dark:text-gray-200")}>Space</kbd> (Hold)
                    </td>
                    <td className={clsx(styles.tdAction, "text-gray-600 dark:text-gray-300")}>Push to Talk (Text Mode)</td>
                  </tr>
                  <tr className={styles.tr}>
                    <td className={styles.tdKey}>
                      <kbd className={clsx(styles.kbd, "bg-gray-100 dark:bg-gray-700 border-gray-300 dark:border-gray-600 text-gray-800 dark:text-gray-200")}>V</kbd>
                    </td>
                    <td className={clsx(styles.tdAction, "text-gray-600 dark:text-gray-300")}>Toggle Voice Mode On/Off</td>
                  </tr>
                  <tr className={styles.tr}>
                    <td className={styles.tdKey}>
                      <kbd className={clsx(styles.kbd, "bg-gray-100 dark:bg-gray-700 border-gray-300 dark:border-gray-600 text-gray-800 dark:text-gray-200")}>P</kbd>
                    </td>
                    <td className={clsx(styles.tdAction, "text-gray-600 dark:text-gray-300")}>Play / Pause Text-to-Speech</td>
                  </tr>
                  <tr className={styles.tr}>
                    <td className={styles.tdKey}>
                      <kbd className={clsx(styles.kbd, "bg-gray-100 dark:bg-gray-700 border-gray-300 dark:border-gray-600 text-gray-800 dark:text-gray-200")}>Esc</kbd>
                    </td>
                    <td className={clsx(styles.tdAction, "text-gray-600 dark:text-gray-300")}>Stop Listening / Exit Voice Mode</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>

          {/* 3. Setup & Troubleshooting */}
          <div className={styles.infoGrid}>
            <section>
              <h3 className={clsx(styles.sectionTitle, "text-gray-500 dark:text-gray-400")}>
                <Globe className="w-4 h-4" /> Browser Support
              </h3>
              <ul className={clsx(styles.list, "text-gray-600 dark:text-gray-300")}>
                <li className={styles.listItem}>
                  <CheckCircle className="w-4 h-4 text-green-500 mt-0.5 shrink-0" />
                  <span><strong>Google Chrome</strong> (Best Experience)</span>
                </li>
                <li className={styles.listItem}>
                  <CheckCircle className="w-4 h-4 text-green-500 mt-0.5 shrink-0" />
                  <span>Microsoft Edge</span>
                </li>
                <li className={clsx(styles.listItem, "opacity-75 text-amber-600 dark:text-amber-400")}>
                  <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" />
                  <span>Firefox / Safari (Limited voice features)</span>
                </li>
              </ul>
            </section>

            <section>
              <h3 className={clsx(styles.sectionTitle, "text-gray-500 dark:text-gray-400")}>
                <AlertTriangle className="w-4 h-4" /> Troubleshooting
              </h3>
              <ul className={clsx(styles.troubleshootList, "text-gray-600 dark:text-gray-300 marker:text-gray-400")}>
                <li>Check browser permission (lock icon in URL bar).</li>
                <li>Use the <strong>"Test Microphone"</strong> tool in Settings to verify input.</li>
                <li>If the bot cuts off early, check the <strong>Auto-Send</strong> setting.</li>
                <li>Reload the page if audio stops working completely.</li>
              </ul>
            </section>
          </div>

        </div>

        {/* Footer */}
        <div className={clsx(
          styles.footer,
          "bg-gray-50 dark:bg-gray-800/50 border-gray-100 dark:border-gray-700"
        )}>
          <button onClick={onClose} className={clsx(styles.footerBtn, "bg-blue-600 hover:bg-blue-700 text-white")}>
            Close Guide
          </button>
        </div>
      </div>
    </div>
  );
};