import React, { useState } from 'react';
import clsx from 'clsx';
import { AlertTriangle, AlertCircle, Activity, X } from 'lucide-react';
import styles from './voice_status_banners.module.css';

interface VoiceStatusBannersProps {
  browserInfo: { supportsVoice: boolean; recommendation?: string };
  qualityAlert: string | null;
  isContinuousMode: boolean;
  audioLevel: number;
  onResetFailure: () => void;
  onExitVoiceMode: () => void;
}

/**
 * *
 *  * Voice Status Banners functionality.
 *  * @param {any} {
 *   browserInfo,
 *   qualityAlert,
 *   isContinuousMode,
 *   audioLevel,
 *   onResetFailure,
 *   onExitVoiceMode
 * } - The {
 *   browserInfo,
 *   qualityAlert,
 *   isContinuousMode,
 *   audioLevel,
 *   onResetFailure,
 *   onExitVoiceMode
 * } parameter.
 *  * @returns {any} The computed result.
 */
export const VoiceStatusBanners: React.FC<VoiceStatusBannersProps> = ({
  browserInfo,
  qualityAlert,
  isContinuousMode,
  audioLevel,
  onResetFailure,
  onExitVoiceMode
}) => {
  const [dismissedWarning, setDismissedWarning] = useState(false);

  return (
    <div className="flex flex-col w-full">
      
      {/* 1. Browser Warning */}
      {!browserInfo.supportsVoice && !dismissedWarning && (
        <div className={clsx(
          styles.banner,
          "bg-amber-50 dark:bg-amber-900/30 border-amber-200 dark:border-amber-700"
        )}>
          <div className={styles.bannerContent}>
            <AlertTriangle className={clsx(styles.iconWrapper, "w-5 h-5 text-amber-600 dark:text-amber-400")} />
            <div className={styles.textContent}>
              <p className={clsx(styles.title, "text-amber-900 dark:text-amber-200")}>Voice features limited</p>
              <p className={clsx(styles.description, "text-amber-700 dark:text-amber-300")}>
                {browserInfo.recommendation || "Your browser doesn't support advanced voice features."}
              </p>
            </div>
          </div>
          <button 
            onClick={() => setDismissedWarning(true)} 
            className={clsx(styles.closeBtn, "text-amber-500 hover:text-amber-700 dark:hover:text-amber-300")}
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* 2. Quality Alert */}
      {qualityAlert && (
        <div className={clsx(
          styles.banner,
          "bg-red-50 dark:bg-red-900/30 border-red-200 dark:border-red-800"
        )}>
          <div className={styles.bannerContent}>
            <AlertCircle className={clsx(styles.iconWrapper, "w-4 h-4 text-red-700 dark:text-red-400")} />
            <span className={clsx(styles.title, "text-red-700 dark:text-red-300 text-xs")}>{qualityAlert}</span>
          </div>
          <button 
            onClick={onResetFailure} 
            className={clsx(styles.dismissLink, "text-red-600 dark:text-red-400 hover:text-red-800 dark:hover:text-red-200")}
          >
            Dismiss
          </button>
        </div>
      )}

      {/* 3. Voice Mode Active Banner */}
      {isContinuousMode && !qualityAlert && (
        <div 
          className={clsx(
            styles.activeBanner,
            "bg-blue-600 hover:bg-blue-700 text-white"
          )}
          onClick={onExitVoiceMode} 
          title="Click to exit"
        >
          {/* Visualizer */}
          <div className={styles.visualizerContainer}>
            <Activity className="w-3.5 h-3.5 opacity-80" />
            <div className={styles.levelTrack}>
              <div 
                className={clsx(styles.levelFill, audioLevel > 60 ? "bg-red-300" : "bg-white")}
                style={{ width: `${audioLevel}%` }}
              />
            </div>
          </div>
          
          <span className={clsx(styles.indicatorDot, "bg-red-400")} />
          <span className={styles.bannerText}>Voice Mode Active</span>
          <span className={styles.bannerSubtext}>(Press Esc to exit)</span>
        </div>
      )}
    </div>
  );
};