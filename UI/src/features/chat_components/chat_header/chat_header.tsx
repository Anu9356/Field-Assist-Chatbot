import React, { useState, useEffect, useRef } from 'react';
import clsx from 'clsx';
import { Menu, Settings, Mic, MessageSquare, Volume2, HelpCircle, CheckCircle, AlertTriangle } from 'lucide-react';
import { use_voice } from '../../../context/voice_context';
import { NotificationBell } from '../../../components/notification_bell/notification_bell';
import styles from './chat_header.module.css'; 

interface ChatHeaderProps {
  onOpenSidebar: () => void;
  isContinuousMode: boolean;
  onToggleVoiceMode: (enable: boolean) => void;
  onOpenHelp: () => void;
  onOpenMicTest: () => void;
  onEndChat: () => void;
  onLogout: () => void;
  onNotificationClick?: (discrepancyId: string) => void;
}

/**
 * *
 *  * Chat Header functionality.
 *  * @param {any} { 
 *   onOpenSidebar, 
 *   isContinuousMode, 
 *   onToggleVoiceMode, 
 *   onOpenHelp, 
 *   onOpenMicTest,
 *   onEndChat,
 *   onLogout,
 *   onNotificationClick
 * } - The { 
 *   onOpenSidebar, 
 *   isContinuousMode, 
 *   onToggleVoiceMode, 
 *   onOpenHelp, 
 *   onOpenMicTest,
 *   onEndChat,
 *   onLogout,
 *   onNotificationClick
 * } parameter.
 *  * @returns {any} The computed result.
 */
export const ChatHeader: React.FC<ChatHeaderProps> = ({ 
  onOpenSidebar, 
  isContinuousMode, 
  onToggleVoiceMode, 
  onOpenHelp, 
  onOpenMicTest,
  onEndChat,
  onLogout,
  onNotificationClick
}) => {
  const { browserInfo, volume, setVolume, rate, setRate, autoPlay, setAutoPlay } = use_voice();
  const [showSettings, setShowSettings] = useState(false);
  const settingsRef = useRef<HTMLDivElement>(null);

  // Close settings when clicking outside
  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (settingsRef.current && !settingsRef.current.contains(event.target as Node)) {
        setShowSettings(false);
      }
    };
    if (showSettings) {
      document.addEventListener('mousedown', handleClickOutside);
    }
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
    };
  }, [showSettings]);

  return (
    <header className={clsx(styles.header, "bg-white dark:bg-gray-800 border-b border-gray-200 dark:border-gray-700 transition-colors")}>
      <div className={styles.headerContent}>
        <button className={clsx(styles.mobileMenuBtn, "text-gray-600 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-700")} onClick={onOpenSidebar}>
          <Menu className="w-6 h-6" />
        </button>
        <h1 className={clsx(styles.headerTitle, "text-gray-800 dark:text-white")}>AI Assistant</h1>
      </div>
      
      <div className="flex items-center gap-3">
         <button onClick={onLogout} className={clsx(styles.logoutBtn, "text-red-600 hover:bg-red-50 dark:text-red-400 dark:hover:bg-red-900/20")}>
           Logout
         </button>
         <button onClick={onEndChat} className={clsx(styles.endChatBtn, "text-gray-700 hover:bg-gray-100 dark:text-gray-200 dark:hover:bg-gray-700")}>
           End Chat
         </button>
         {/* Mode Switcher */}
         <div className={clsx(styles.modeSwitcher, "bg-gray-100 dark:bg-gray-700 border border-gray-200 dark:border-gray-600", !browserInfo.supportsVoice && "opacity-50 cursor-not-allowed")}>
           <div className={clsx(styles.modeGlider, isContinuousMode && styles.gliderRight, "bg-white dark:bg-gray-600 shadow-sm")} />
           <button onClick={() => onToggleVoiceMode(false)} className={clsx(styles.modeBtn, !isContinuousMode ? "text-gray-900 dark:text-white" : "text-gray-500 dark:text-gray-400")}>
             <MessageSquare className="w-4 h-4" /><span className="hidden sm:inline">Text</span>
           </button>
           <button onClick={() => browserInfo.supportsVoice && onToggleVoiceMode(true)} disabled={!browserInfo.supportsVoice} className={clsx(styles.modeBtn, isContinuousMode ? "text-gray-900 dark:text-white" : "text-gray-500 dark:text-gray-400")}>
             <Mic className="w-4 h-4" /><span className="hidden sm:inline">Voice</span>
           </button>
         </div>

         {/* Help Button */}
         <button onClick={onOpenHelp} className="p-2 text-gray-400 hover:text-gray-600 dark:hover:text-gray-300 transition-colors" title="Voice Guide">
            <HelpCircle className="w-5 h-5" />
         </button>

         {/* Notifications */}
         <NotificationBell onNotificationClick={onNotificationClick} />

         {/* Settings Button & Dropdown (FIXED) */}
         <div className="relative" ref={settingsRef}>
           <button 
             onClick={() => setShowSettings(!showSettings)} 
             className={clsx(
               styles.voiceModeToggle, 
               showSettings ? "bg-gray-100 dark:bg-gray-700 text-gray-900 dark:text-white" : "text-gray-500 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-700"
             )}
             title="Settings"
           >
             <Settings className="w-5 h-5" />
           </button>

           {showSettings && (
             <div className="absolute top-full right-0 mt-2 w-72 bg-white dark:bg-gray-800 shadow-xl border border-gray-200 dark:border-gray-700 rounded-xl p-4 z-50 animate-in fade-in zoom-in-95 duration-200">
                <h3 className="text-sm font-semibold text-gray-900 dark:text-white mb-3 flex items-center gap-2">
                   <Volume2 className="w-4 h-4" /> Voice Settings
                </h3>
                
                {/* Browser Status */}
                <div className="mb-4 p-3 bg-gray-50 dark:bg-gray-700/50 rounded-lg border border-gray-100 dark:border-gray-700">
                   <div className="flex items-center justify-between mb-1">
                     <span className="text-xs font-medium text-gray-500 dark:text-gray-400">Browser Status</span>
                     {browserInfo.supportsVoice ? (
                       <span className="flex items-center gap-1 text-[10px] text-green-600 font-medium bg-green-50 px-1.5 py-0.5 rounded-full border border-green-100">
                         <CheckCircle className="w-3 h-3" /> Compatible
                       </span>
                     ) : (
                       <span className="flex items-center gap-1 text-[10px] text-red-600 font-medium bg-red-50 px-1.5 py-0.5 rounded-full border border-red-100">
                         <AlertTriangle className="w-3 h-3" /> Unsupported
                       </span>
                     )}
                   </div>
                   <div className="flex items-center gap-2 text-xs text-gray-700 dark:text-gray-200">
                     <span>{browserInfo.name} detected</span>
                   </div>
                </div>

                <div className="mb-4 flex items-center justify-between">
                  <span className="text-xs text-gray-600 dark:text-gray-300">Auto-play responses</span>
                  <button onClick={() => setAutoPlay(!autoPlay)} className={clsx("w-8 h-4 rounded-full relative transition-colors", autoPlay ? "bg-blue-600" : "bg-gray-300 dark:bg-gray-600")}>
                    <span className={clsx("absolute top-0.5 left-0.5 w-3 h-3 bg-white rounded-full shadow transition-transform", autoPlay ? "translate-x-4" : "translate-x-0")}/>
                  </button>
                </div>

                <div className="mb-4">
                  <div className="flex justify-between text-xs text-gray-500 mb-1"><span>Volume</span><span>{Math.round(volume * 100)}%</span></div>
                  <input type="range" min="0" max="1" step="0.1" value={volume} onChange={(e) => setVolume(parseFloat(e.target.value))} className="w-full h-1.5 bg-gray-200 rounded-lg accent-blue-600"/>
                </div>

                <div className="mb-4">
                  <div className="text-xs text-gray-500 mb-2">Speaking Rate</div>
                  <div className="flex gap-1 bg-gray-100 dark:bg-gray-700 p-1 rounded-lg">
                    {[0.75, 1.0, 1.25, 1.5].map((speed) => (
                       <button key={speed} onClick={() => setRate(speed)} className={clsx("flex-1 text-xs font-medium py-1 rounded", rate === speed ? "bg-white dark:bg-gray-600 shadow text-blue-600 dark:text-blue-300" : "text-gray-500 dark:text-gray-400 hover:text-gray-900")}>{speed}x</button>
                    ))}
                  </div>
                </div>

                <div className="mt-4 pt-3 border-t border-gray-100 dark:border-gray-700">
                  <button onClick={() => { onOpenMicTest(); setShowSettings(false); }} className="w-full flex items-center justify-between px-3 py-2 bg-blue-50 dark:bg-blue-900/20 text-blue-700 dark:text-blue-300 rounded-lg text-xs font-medium hover:bg-blue-100 dark:hover:bg-blue-900/30 transition-colors">
                    <span className="flex items-center gap-2"><Mic className="w-3.5 h-3.5" /> Test Microphone</span><span className="text-blue-400">Run Check</span>
                  </button>
                </div>
             </div>
           )}
         </div>
      </div>
    </header>
  );
};
