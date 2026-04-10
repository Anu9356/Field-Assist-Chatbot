import { useState, useEffect, useRef } from 'react';
import clsx from 'clsx';
import { use_chat } from '../../context/chat_context';
import { MessageBubble } from '../../features/chat_components/message_bubble/message_bubble';
import { use_voice } from '../../context/voice_context';
import { ChatSidebar } from '../../features/chat_components/chat_sidebar/chat_sidebar';
import { ThinkingBubble } from '../../features/chat_components/thinking_bubble/thinking_bubble';
import { SourceViewer } from '../../features/chat_components/source_viewer/source_viewer';

// Extracted UI Components
import { ChatHeader } from '../../features/chat_components/chat_header/chat_header';
import { ChatInputArea } from '../../features/chat_components/chat_input_area/chat_input_area';
import { VoiceStatusBanners } from '../../features/voice_components/voice_status_banners/voice_status_banners';
import { MicTestModal } from '../../features/voice_components/mic_test_modal/mic_test_modal'; 
import { VoiceHelpModal } from '../../features/voice_components/voice_help_modal/voice_help_modal';
import { EndChatModal } from '../../features/chat_components/end_chat_modal/end_chat_modal';
import { DiscrepancyModal } from '../../features/chat_components/discrepancy_modal/discrepancy_modal';
import { ResolutionModal } from '../../features/chat_components/resolution_modal/resolution_modal';
import { useAuth } from '../../context/auth_context';
import { useNavigate } from 'react-router-dom';

import styles from './technician_chat.module.css';

/**
 * *
 *  * Technician Chat functionality.
 *  * @returns {any} The computed result.
 */
export const TechnicianChat = () => {
  const { 
    sessions,
    messages, 
    is_thinking, 
    send_message, 
    pending_scroll_to, 
    clear_pending_scroll, 
    clear_highlight,
    search_history,
    clear_search,
    search_results,
    is_searching,
    open_message,
    current_session_id,
    refresh_sessions
  } = use_chat();
  const { 
    transcript, is_listening, stop_listening, start_listening, reset_transcript,
    is_microphone_available,
    volume, autoPlay, speak, is_speaking,
    audioLevel, qualityAlert, incrementFailure, resetFailure, browserInfo
  } = use_voice();
  
  const [input, setInput] = useState('');
  const [isSidebarOpen, setIsSidebarOpen] = useState(false);
  const [isEndChatOpen, setIsEndChatOpen] = useState(false);
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const resolvedUserId = (() => {
    const direct = Number(user?.id);
    if (Number.isFinite(direct) && direct > 0) return direct;
    try {
      const token = localStorage.getItem('token') || '';
      const payload = token.split('.')[1];
      if (!payload) return null;
      const decoded = JSON.parse(atob(payload.replace(/-/g, '+').replace(/_/g, '/')));
      const id = Number(decoded?.user_id);
      return Number.isFinite(id) ? id : null;
    } catch {
      return null;
    }
  })();
  
  // Logic State
  const [autoSendEnabled, setAutoSendEnabled] = useState(true);
  const [isContinuousMode, setIsContinuousMode] = useState(false); 
  const [countdown, setCountdown] = useState<number | null>(null);
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const [showMicTest, setShowMicTest] = useState(false);
  const [showHelp, setShowHelp] = useState(false);
  const [isDiscrepancyOpen, setIsDiscrepancyOpen] = useState(false);
  const [inlineQuery, setInlineQuery] = useState('');
  const [inlineSearched, setInlineSearched] = useState(false);
  
  // Notification Modal State
  const [selectedDiscrepancyId, setSelectedDiscrepancyId] = useState<string | null>(null);

  // Refs
  const countdownIntervalRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const noSpeechTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const lastSpokenMessageIdRef = useRef<string | null>(null);
  const prevSpeakingRef = useRef(is_speaking);
  const prevListeningRef = useRef(is_listening); 
  const modeStartTimeRef = useRef<number>(0);

  // --- AUDIO LOGIC ---
  const playAudioCue = (type: 'start' | 'stop' | 'success' | 'error') => {
    try {
      if (!audioCtxRef.current) {
        const AudioContext = window.AudioContext || (window as any).webkitAudioContext;
        if (AudioContext) audioCtxRef.current = new AudioContext();
      }
      const ctx = audioCtxRef.current;
      if (!ctx) return;
      if (ctx.state === 'suspended') ctx.resume();
      const osc = ctx.createOscillator(); const gain = ctx.createGain();
      osc.connect(gain); gain.connect(ctx.destination);
      const now = ctx.currentTime; const vol = volume; 

      switch (type) {
        case 'start': // Ping
          osc.type = 'sine'; osc.frequency.setValueAtTime(600, now); osc.frequency.exponentialRampToValueAtTime(1000, now + 0.1); gain.gain.setValueAtTime(vol * 0.2, now); gain.gain.exponentialRampToValueAtTime(0.01, now + 0.1); osc.start(now); osc.stop(now + 0.15); break;
        case 'stop': // Bloop
          osc.type = 'sine'; osc.frequency.setValueAtTime(600, now); osc.frequency.exponentialRampToValueAtTime(300, now + 0.1); gain.gain.setValueAtTime(vol * 0.2, now); gain.gain.exponentialRampToValueAtTime(0.01, now + 0.1); osc.start(now); osc.stop(now + 0.15); break;
        case 'success': // Chime
          osc.type = 'triangle'; osc.frequency.setValueAtTime(800, now); osc.frequency.linearRampToValueAtTime(1200, now + 0.15); gain.gain.setValueAtTime(vol * 0.15, now); gain.gain.linearRampToValueAtTime(0.01, now + 0.2); osc.start(now); osc.stop(now + 0.25); break;
        case 'error': // Buzz
          osc.type = 'sawtooth'; osc.frequency.setValueAtTime(150, now); osc.frequency.linearRampToValueAtTime(100, now + 0.3); gain.gain.setValueAtTime(vol * 0.2, now); gain.gain.linearRampToValueAtTime(0.01, now + 0.3); osc.start(now); osc.stop(now + 0.35); break;
      }
    } catch (e) { console.warn("Audio cue failed", e); }
  };

  const handleExitVoiceMode = () => { playAudioCue('stop'); setIsContinuousMode(false); stop_listening(); };

  const currentSessionStatus = sessions.find(s => s.id === current_session_id)?.status;
  const isReadOnly = currentSessionStatus === 'completed' || currentSessionStatus === 'escalated';

  const handleToggleVoiceMode = (enable: boolean) => {
    if (isReadOnly) return;
    setVoiceError(null);
    if (enable) {
      if (!browserInfo.supportsVoice) { playAudioCue('error'); return setVoiceError("Not supported."); }
      if (!is_microphone_available) { playAudioCue('error'); return setVoiceError("Mic unavailable."); }
      stop_listening();
      setTimeout(() => {
        playAudioCue('start'); reset_transcript(); start_listening();
        setIsContinuousMode(true); setAutoSendEnabled(true);
        modeStartTimeRef.current = Date.now();
      }, 150);
    } else { handleExitVoiceMode(); }
  };

  const handleMicClick = () => {
    if (isReadOnly) return;
    setVoiceError(null);
    if (!browserInfo.supportsVoice) return setVoiceError("Browser not supported.");
    if (is_listening) { playAudioCue('stop'); stop_listening(); } 
    else { playAudioCue('start'); reset_transcript(); start_listening(); }
  };

  const handleSendMessage = async () => {
    if (isReadOnly) return;
    if (!input.trim()) return;
    
    // Mute the success chime if the user is just typing in text mode
    if (isContinuousMode || countdown !== null || is_listening) {
        playAudioCue('success');
    }
    
    const temp = input; 
    setInput(''); 
    setCountdown(null); 
    setVoiceError(null); 
    reset_transcript(); 
    await send_message(temp);
  };

  const handleDiscrepancySuccess = (result: any) => {
    // Inject the AI guidance as a system/AI message for the technician
    if (result.guidance) {
      // The send_message usually triggers a backend call. 
      // For immediate UI feedback of the report, we can rely on the fact that 
      // the discrepancy is stored. We might want to refresh history or manually 
      // add a message. Since use_chat manages state, let's assume we want to 
      // see the Guidance in the chat stream.
      // For now, let's just trigger a refresh of the history or simple notification.
      refresh_sessions(); 
    }
  };

  // --- EFFECTS ---
  // 1. Auto-Play
  useEffect(() => {
    const lastMsg = messages[messages.length - 1];
    if (!is_thinking && lastMsg?.role === 'ai' && lastMsg.id !== lastSpokenMessageIdRef.current) {
      if (autoPlay || isContinuousMode) {
        lastSpokenMessageIdRef.current = lastMsg.id;
        setTimeout(() => speak(lastMsg.content, lastMsg.id), 100);
      }
    }
  }, [messages, is_thinking, autoPlay, isContinuousMode, speak]);

  // 2. Loop
  useEffect(() => {
    if (prevSpeakingRef.current && !is_speaking && isContinuousMode) {
      setTimeout(() => { playAudioCue('start'); reset_transcript(); start_listening(); }, 200);
    }
    prevSpeakingRef.current = is_speaking;
  }, [is_speaking, isContinuousMode, start_listening, reset_transcript]);

  // 3. Auto-Send
  useEffect(() => {
    if (prevListeningRef.current && !is_listening) {
      if (transcript.trim().length > 0) {
        if (autoSendEnabled || isContinuousMode) { playAudioCue('stop'); setCountdown(isContinuousMode ? 2 : 3); }
      } else if (isContinuousMode) {
        incrementFailure(); setIsContinuousMode(false); setVoiceError('No speech detected.'); playAudioCue('error');
      }
    }
    prevListeningRef.current = is_listening;
  }, [is_listening, transcript, autoSendEnabled, isContinuousMode, incrementFailure]);

  // 4. Persistence
  useEffect(() => {
    const saved = localStorage.getItem('technician_chat_mode');
    if (saved === 'voice' && browserInfo.supportsVoice) { setIsContinuousMode(true); setAutoSendEnabled(true); }
  }, [browserInfo.supportsVoice]);
  useEffect(() => { localStorage.setItem('technician_chat_mode', isContinuousMode ? 'voice' : 'text'); }, [isContinuousMode]);

  // 5. Shortcuts
  useEffect(() => {
    const handleKD = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { if (isContinuousMode) handleExitVoiceMode(); setShowHelp(false); return; }
      
      const activeTag = (document.activeElement as HTMLElement)?.tagName;
      if (activeTag === 'INPUT' || activeTag === 'TEXTAREA') return;

      if (e.code === 'Space' && !e.repeat && !isContinuousMode && !is_listening) { e.preventDefault(); playAudioCue('start'); reset_transcript(); start_listening(); }
      if (e.code === 'KeyV' && !e.repeat) { e.preventDefault(); handleToggleVoiceMode(!isContinuousMode); }
      if (e.code === 'KeyP') { e.preventDefault(); window.speechSynthesis.speaking ? (window.speechSynthesis.paused ? window.speechSynthesis.resume() : window.speechSynthesis.pause()) : null; }
    };
    const handleKU = (e: KeyboardEvent) => { if (e.code === 'Space' && !isContinuousMode && is_listening) stop_listening(); };
    window.addEventListener('keydown', handleKD); window.addEventListener('keyup', handleKU);
    return () => { window.removeEventListener('keydown', handleKD); window.removeEventListener('keyup', handleKU); };
  }, [isContinuousMode, is_listening]);

  // 6. Click Outside
  useEffect(() => {
    if (!isContinuousMode) return;
    const handleClick = (e: MouseEvent) => {
      if (Date.now() - modeStartTimeRef.current < 500) return;
      if (!(e.target as HTMLElement).closest(`.${styles.contentPanel}`)) handleExitVoiceMode();
    };
    window.addEventListener('click', handleClick);
    return () => window.removeEventListener('click', handleClick);
  }, [isContinuousMode]);

  // 7. Error/Silence Logic
  useEffect(() => {
    if (is_listening) {
      if (voiceError) setVoiceError(null);
      if (!transcript) {
        noSpeechTimeoutRef.current = setTimeout(() => { playAudioCue('error'); stop_listening(); setVoiceError('No speech detected.'); incrementFailure(); if (isContinuousMode) setIsContinuousMode(false); }, 8000);
      } else if (noSpeechTimeoutRef.current) clearTimeout(noSpeechTimeoutRef.current);
    }
    return () => { if (noSpeechTimeoutRef.current) clearTimeout(noSpeechTimeoutRef.current); };
  }, [is_listening, transcript, isContinuousMode]);

  // 8. Input Sync
  useEffect(() => { if (is_listening) setInput(transcript); }, [transcript, is_listening]);

  // 9. Countdown
  useEffect(() => {
    if (countdown !== null && countdown > 0) countdownIntervalRef.current = setTimeout(() => setCountdown(p => p! - 1), 1000);
    else if (countdown === 0) handleSendMessage();
    return () => { if (countdownIntervalRef.current) clearTimeout(countdownIntervalRef.current); };
  }, [countdown]);

  // 10. Deep link scroll
  useEffect(() => {
    if (!pending_scroll_to) return;
    const id = `message-${pending_scroll_to}`;
    const el = document.getElementById(id);
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'center' });
      clear_pending_scroll();
      setTimeout(() => clear_highlight(), 2500);
    } else {
      // try again shortly after messages render
      const t = setTimeout(() => {
        const el2 = document.getElementById(id);
        if (el2) {
          el2.scrollIntoView({ behavior: 'smooth', block: 'center' });
          clear_pending_scroll();
          setTimeout(() => clear_highlight(), 2500);
        }
      }, 300);
      return () => clearTimeout(t);
    }
  }, [pending_scroll_to, messages, clear_pending_scroll, clear_highlight]);

  const handleInlineSearch = async () => {
    if (!inlineQuery.trim()) return;
    setInlineSearched(true);
    await search_history(inlineQuery.trim());
  };

  const handleInlineClear = () => {
    setInlineQuery('');
    setInlineSearched(false);
    clear_search();
  };

  return (
    <div className={clsx(styles.container, "bg-gray-50 dark:bg-gray-900 transition-colors duration-300" )}>
      <ChatSidebar is_mobile_open={isSidebarOpen} on_close={() => setIsSidebarOpen(false)} />
      <MicTestModal isOpen={showMicTest} onClose={() => setShowMicTest(false)} />
      <VoiceHelpModal isOpen={showHelp} onClose={() => setShowHelp(false)} />
      <EndChatModal isOpen={isEndChatOpen} onClose={() => setIsEndChatOpen(false)} userId={resolvedUserId} sessionId={current_session_id} onSaved={refresh_sessions} />
      <DiscrepancyModal 
        isOpen={isDiscrepancyOpen} 
        onClose={() => setIsDiscrepancyOpen(false)} 
        sessionId={current_session_id || ''} 
        workOrderId="WO-12345" // TODO: Get actual work order ID from context if available
        onSuccess={handleDiscrepancySuccess}
      />

      <div className={styles.contentPanel}>
        
        {/* Extracted Banners */}
        <VoiceStatusBanners 
          browserInfo={browserInfo}
          qualityAlert={qualityAlert}
          isContinuousMode={isContinuousMode}
          audioLevel={audioLevel}
          onResetFailure={resetFailure}
          onExitVoiceMode={handleExitVoiceMode}
        />

        {/* Extracted Header */}
        <ChatHeader 
          onOpenSidebar={() => setIsSidebarOpen(true)}
          isContinuousMode={isContinuousMode}
          onToggleVoiceMode={handleToggleVoiceMode}
          onOpenHelp={() => setShowHelp(true)}
          onOpenMicTest={() => setShowMicTest(true)}
          onEndChat={() => setIsEndChatOpen(true)}
          onLogout={() => { logout(); navigate('/login'); }}
          onNotificationClick={(id) => setSelectedDiscrepancyId(id)}
        />

        {isReadOnly && (
          <div className={styles.readOnlyBanner}>
            This session is read-only. Start a new chat to continue.
          </div>
        )}

        {/* Inline Search */}
        <div className={styles.inlineSearch}>
          <div className={styles.inlineSearchRow}>
            <input
              className={styles.inlineSearchInput}
              placeholder="Search in chat history..."
              value={inlineQuery}
              onChange={(e) => setInlineQuery(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter') handleInlineSearch(); }}
            />
            <button className={styles.inlineSearchBtn} onClick={handleInlineSearch}>Search</button>
            <button className={styles.inlineClearBtn} onClick={handleInlineClear}>Clear</button>
          </div>
          {is_searching && <div className={styles.inlineSearchHint}>Searching…</div>}
          {!is_searching && inlineSearched && search_results.length === 0 && (
            <div className={styles.inlineSearchHint}>No results found.</div>
          )}
          {!is_searching && search_results.length > 0 && (
            <div className={styles.inlineResults}>
              {search_results.slice(0, 5).map(r => (
                <button
                  key={`${r.session_id}-${r.message_id}-inline`}
                  className={styles.inlineResultItem}
                  onClick={() => open_message(r.session_id, r.message_id)}
                >
                  <span className={styles.inlineResultTitle}>{r.session_title || 'Chat'}</span>
                  <span className={styles.inlineResultText}>{r.summary}</span>
                </button>
              ))}
            </div>
          )}
        </div>

        <main className={styles.chatMain}>
          <div className={styles.chatContainer}>
            {messages.length === 0 && (
              <div className={styles.welcomeWrapper}>
                <div className={clsx( styles.welcomeIconBox, "bg-blue-100 dark:bg-blue-900/30 text-blue-600 dark:text-blue-400" )}>
                  <span className={styles.welcomeEmoji}>👋</span>
                </div>
                <h2 className={clsx(styles.welcomeTitle, "text-gray-900 dark:text-white")}>
                  Welcome back, Technician
                </h2>
                <p className={clsx(styles.welcomeText, "text-gray-500 dark:text-gray-400")}>
                  I can help you with manuals, safety protocols, and troubleshooting steps.
                </p>
              </div>
            )}
            {messages.map((msg) => <MessageBubble key={msg.id} message={msg} />)}
            {is_thinking && <ThinkingBubble />}
          </div>
        </main>

        {/* Extracted Footer */}
        <ChatInputArea 
          input={input}
          setInput={setInput}
          isThinking={is_thinking}
          isListening={is_listening}
          isContinuousMode={isContinuousMode}
          autoSendEnabled={autoSendEnabled}
          onToggleAutoSend={() => setAutoSendEnabled(!autoSendEnabled)}
          onMicClick={handleMicClick}
          onSubmit={handleSendMessage}
          countdown={countdown}
          onCancelCountdown={() => setCountdown(null)}
          voiceError={voiceError}
          onClearError={() => setVoiceError(null)}
          readOnly={isReadOnly}
          onReportMismatch={() => setIsDiscrepancyOpen(true)}
        />
      </div>
      <SourceViewer />

      {selectedDiscrepancyId && (
        <ResolutionModal 
          discrepancyId={selectedDiscrepancyId}
          onClose={() => setSelectedDiscrepancyId(null)}
        />
      )}
    </div>
  );
};
