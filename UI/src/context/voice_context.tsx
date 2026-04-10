import { createContext, useContext, useState, useEffect, useCallback, useRef, type ReactNode } from 'react';
import SpeechRecognition, { useSpeechRecognition } from 'react-speech-recognition';
import { detect_browser, optimize_text_for_speech, type BrowserInfo } from '../utils/voice_utils';

interface VoiceContextType {
  // --- Input (STT) ---
  is_listening: boolean;
  transcript: string;
  start_listening: () => Promise<void>;
  stop_listening: () => void;
  reset_transcript: () => void;
  browser_supports_speech: boolean;
  is_microphone_available: boolean;

  // --- Output (TTS) ---
  is_speaking: boolean;
  activeMessageId: string | null;
  speak: (text: string, messageId?: string) => void;
  cancel: () => void;
  pause: () => void;
  resume: () => void;

  // --- Quality Monitoring ---
  audioLevel: number;       // 0-100 (Real-time volume)
  qualityAlert: string | null; // "High Background Noise", etc.
  failureCount: number;     // Track consecutive failures
  incrementFailure: () => void;
  resetFailure: () => void;
  
  // --- Configuration ---
  voices: SpeechSynthesisVoice[];
  activeVoice: SpeechSynthesisVoice | null;
  setVoice: (voice: SpeechSynthesisVoice) => void;
  rate: number;
  setRate: (r: number) => void;
  pitch: number;
  setPitch: (p: number) => void;
  volume: number;
  setVolume: (v: number) => void;
  autoPlay: boolean;
  setAutoPlay: (enabled: boolean) => void;

  // --- Browser Info ---
  browserInfo: BrowserInfo;
}

const VoiceContext = createContext<VoiceContextType | undefined>(undefined);

/**
 * *
 *  * Voice Provider functionality.
 *  * @param {{ children: ReactNode }} { children } - The { children } parameter.
 *  * @returns {any} The computed result.
 */
export const VoiceProvider = ({ children }: { children: ReactNode }) => {
  const {
    transcript,
    listening: is_listening,
    resetTranscript,
    browserSupportsSpeechRecognition,
    isMicrophoneAvailable
  } = useSpeechRecognition();

  const [browserInfo, setBrowserInfo] = useState<BrowserInfo>({ name: 'Loading...', version: '', supportsVoice: true });
  
  // --- Quality State ---
  const [audioLevel, setAudioLevel] = useState(0);
  const [qualityAlert, setQualityAlert] = useState<string | null>(null);
  const [failureCount, setFailureCount] = useState(0);
  
  // Audio Analysis Refs
  const audioContextRef = useRef<AudioContext | null>(null);
  const analyserRef = useRef<AnalyserNode | null>(null);
  const sourceRef = useRef<MediaStreamAudioSourceNode | null>(null);
  const animationFrameRef = useRef<number | null>(null);

  useEffect(() => {
    setBrowserInfo(detect_browser());
  }, []);

  // --- Noise Analysis Logic ---
  const startAudioAnalysis = async () => {
    try {
      // Don't restart if already running
      if (audioContextRef.current?.state === 'running') return;

      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      
      const audioCtx = new (window.AudioContext || (window as any).webkitAudioContext)();
      audioContextRef.current = audioCtx;
      const analyser = audioCtx.createAnalyser();
      analyser.fftSize = 256;
      analyserRef.current = analyser;

      const source = audioCtx.createMediaStreamSource(stream);
      sourceRef.current = source;
      source.connect(analyser);

      const dataArray = new Uint8Array(analyser.frequencyBinCount);

      const updateLevel = () => {
        if (!analyserRef.current) return;
        analyserRef.current.getByteFrequencyData(dataArray);
        
        let sum = 0;
        for (let i = 0; i < dataArray.length; i++) sum += dataArray[i];
        const average = sum / dataArray.length;
        // Scale 0-255 to roughly 0-100
        const normalized = Math.min(100, average * 2.5); 
        
        setAudioLevel(normalized);
        animationFrameRef.current = requestAnimationFrame(updateLevel);
      };
      updateLevel();
    } catch (e) {
      console.warn("Audio analysis failed (mic might be busy):", e);
    }
  };

  const stopAudioAnalysis = () => {
    if (animationFrameRef.current) cancelAnimationFrame(animationFrameRef.current);
    if (sourceRef.current) {
        sourceRef.current.mediaStream.getTracks().forEach(t => t.stop());
        try { sourceRef.current.disconnect(); } catch(e) {}
    }
    if (audioContextRef.current) audioContextRef.current.close();
    setAudioLevel(0);
  };

  // --- Input Control ---
  const start_listening = async () => {
    if (browserInfo.supportsVoice) {
      await SpeechRecognition.startListening({ continuous: false, language: 'en-US' });
      startAudioAnalysis(); 
    }
  };

  const stop_listening = () => {
    SpeechRecognition.stopListening();
    stopAudioAnalysis(); 
  };

  // --- Failure Tracking ---
  const incrementFailure = () => {
    setFailureCount(prev => {
      const newCount = prev + 1;
      if (newCount >= 3) {
        setQualityAlert("Multiple recognition failures. Try moving to a quieter location.");
      }
      return newCount;
    });
  };

  const resetFailure = () => {
    setFailureCount(0);
    setQualityAlert(null);
  };

  // Reset alert if transcript appears (success!)
  useEffect(() => {
    if (transcript.length > 0) {
      resetFailure();
    }
  }, [transcript]);

  // --- TTS State ---
  const [is_speaking, setIsSpeaking] = useState(false);
  const [activeMessageId, setActiveMessageId] = useState<string | null>(null);
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [activeVoice, setActiveVoice] = useState<SpeechSynthesisVoice | null>(null);
  
  // Settings (with Persistence)
  const [rate, setRate] = useState(() => parseFloat(localStorage.getItem('tts_rate') || '1.0'));
  const [volume, setVolume] = useState(() => parseFloat(localStorage.getItem('tts_volume') || '1.0'));
  const [pitch, setPitch] = useState(1.0);
  
  // CHANGED DEFAULT TO FALSE
  const [autoPlay, setAutoPlay] = useState(() => localStorage.getItem('tts_autoplay') === 'true');

  useEffect(() => { localStorage.setItem('tts_rate', rate.toString()); }, [rate]);
  useEffect(() => { localStorage.setItem('tts_volume', volume.toString()); }, [volume]);
  useEffect(() => { localStorage.setItem('tts_autoplay', autoPlay.toString()); }, [autoPlay]);

  // Load Voices
  useEffect(() => {
    const loadVoices = () => {
      const available = window.speechSynthesis.getVoices();
      setVoices(available);
      if (available.length > 0 && !activeVoice) {
        const bestVoice = available.find(v => v.name.includes("Google US English")) 
                       || available.find(v => v.name.includes("Natural") && v.lang.startsWith("en"))
                       || available.find(v => v.lang === "en-US")
                       || available[0];
        setActiveVoice(bestVoice);
      }
    };
    loadVoices();
    if (window.speechSynthesis.onvoiceschanged !== undefined) {
      window.speechSynthesis.onvoiceschanged = loadVoices;
    }
  }, [activeVoice]);

  // --- Speak Function ---
  const speak = useCallback((text: string, messageId: string | null = null) => {
    if (!window.speechSynthesis) return;
    window.speechSynthesis.cancel();
    setActiveMessageId(messageId);

    const processedText = optimize_text_for_speech(text);
    const utterance = new SpeechSynthesisUtterance(processedText);
    
    if (activeVoice) utterance.voice = activeVoice;
    utterance.rate = rate;
    utterance.pitch = pitch;
    utterance.volume = volume;

    utterance.onstart = () => setIsSpeaking(true);
    utterance.onend = () => { setIsSpeaking(false); setActiveMessageId(null); };
    utterance.onerror = () => { setIsSpeaking(false); setActiveMessageId(null); };

    window.speechSynthesis.speak(utterance);
  }, [activeVoice, rate, pitch, volume]);

  const cancel = () => { window.speechSynthesis.cancel(); setIsSpeaking(false); setActiveMessageId(null); };
  const pause = () => window.speechSynthesis.pause();
  const resume = () => window.speechSynthesis.resume();

  return (
    <VoiceContext.Provider value={{
      // Input
      is_listening,
      transcript,
      start_listening,
      stop_listening,
      reset_transcript: resetTranscript,
      browser_supports_speech: browserSupportsSpeechRecognition,
      is_microphone_available: isMicrophoneAvailable,
      
      // Quality
      audioLevel, 
      qualityAlert, 
      failureCount, 
      incrementFailure, 
      resetFailure,

      // Output
      is_speaking, activeMessageId, speak, cancel, pause, resume,
      
      // Config
      voices, activeVoice, setVoice: setActiveVoice,
      rate, setRate, pitch, setPitch, volume, setVolume,
      autoPlay, setAutoPlay,
      
      // Info
      browserInfo
    }}>
      {children}
    </VoiceContext.Provider>
  );
};

/**
 * *
 *  * Use_voice functionality.
 *  * @returns {any} The computed result.
 */
export const use_voice = () => {
  const context = useContext(VoiceContext);
  if (!context) throw new Error('use_voice must be used within a VoiceProvider');
  return context;
};