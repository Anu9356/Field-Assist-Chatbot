import React, { useState, useEffect, useRef } from 'react';
import { X, Mic, Play, Square, AlertTriangle, CheckCircle, RefreshCw } from 'lucide-react';
import clsx from 'clsx';
import styles from './mic_test_modal.module.css';

interface MicTestModalProps {
  isOpen: boolean;
  onClose: () => void;
}

/**
 * *
 *  * Mic Test Modal functionality.
 *  * @param {any} { isOpen, onClose } - The { isOpen, onClose } parameter.
 *  * @returns {any} The computed result.
 */
export const MicTestModal: React.FC<MicTestModalProps> = ({ isOpen, onClose }) => {
  const [step, setStep] = useState<'request' | 'testing' | 'review' | 'error'>('request');
  const [audioLevel, setAudioLevel] = useState(0); // 0 to 100
  const [errorMsg, setErrorMsg] = useState('');
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [isRecording, setIsRecording] = useState(false);

  // Refs for cleanup
  const streamRef = useRef<MediaStream | null>(null);
  const audioContextRef = useRef<AudioContext | null>(null);
  const analyserRef = useRef<AnalyserNode | null>(null);
  const animationFrameRef = useRef<number | null>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const audioChunksRef = useRef<Blob[]>([]);
  const playbackAudioRef = useRef<HTMLAudioElement | null>(null);

  // Cleanup on unmount or close
  useEffect(() => {
    if (!isOpen) stopEverything();
    return () => stopEverything();
  }, [isOpen]);

  const stopEverything = () => {
    if (streamRef.current) streamRef.current.getTracks().forEach(t => t.stop());
    if (audioContextRef.current) audioContextRef.current.close();
    if (animationFrameRef.current) cancelAnimationFrame(animationFrameRef.current);
    if (playbackAudioRef.current) {
        playbackAudioRef.current.pause();
        playbackAudioRef.current = null;
    }
    setStep('request');
    setAudioLevel(0);
    setIsPlaying(false);
    setIsRecording(false);
  };

  const startTest = async () => {
    try {
      setStep('testing');
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;

      // 1. Setup Visualizer
      const audioCtx = new (window.AudioContext || (window as any).webkitAudioContext)();
      audioContextRef.current = audioCtx;
      const analyser = audioCtx.createAnalyser();
      analyser.fftSize = 256;
      analyserRef.current = analyser;

      const source = audioCtx.createMediaStreamSource(stream);
      source.connect(analyser);

      const dataArray = new Uint8Array(analyser.frequencyBinCount);

      const updateLevel = () => {
        analyser.getByteFrequencyData(dataArray);
        // Calculate average volume
        let sum = 0;
        for (let i = 0; i < dataArray.length; i++) sum += dataArray[i];
        const average = sum / dataArray.length;
        // Scale to 0-100 (approximate)
        setAudioLevel(Math.min(100, average * 2.5));
        animationFrameRef.current = requestAnimationFrame(updateLevel);
      };
      updateLevel();

    } catch (err: any) {
      console.error("Mic Error:", err);
      setStep('error');
      if (err.name === 'NotAllowedError') setErrorMsg("Permission denied. Please allow microphone access in your browser settings.");
      else if (err.name === 'NotFoundError') setErrorMsg("No microphone found. Please connect a device.");
      else setErrorMsg(err.message || "Unknown error occurred.");
    }
  };

  const startRecording = () => {
    if (!streamRef.current) return;
    setIsRecording(true);
    audioChunksRef.current = [];
    
    const recorder = new MediaRecorder(streamRef.current);
    mediaRecorderRef.current = recorder;

    recorder.ondataavailable = (e) => {
      if (e.data.size > 0) audioChunksRef.current.push(e.data);
    };

    recorder.onstop = () => {
      const audioBlob = new Blob(audioChunksRef.current, { type: 'audio/webm' });
      const url = URL.createObjectURL(audioBlob);
      setAudioUrl(url);
      setStep('review');
      setIsRecording(false);
    };

    recorder.start();
    
    // Auto-stop after 3 seconds
    setTimeout(() => {
      if (recorder.state === 'recording') recorder.stop();
    }, 3000);
  };

  const playRecording = () => {
    if (!audioUrl) return;
    const audio = new Audio(audioUrl);
    playbackAudioRef.current = audio;
    setIsPlaying(true);
    audio.onended = () => setIsPlaying(false);
    audio.play();
  };

  if (!isOpen) return null;

  return (
    <div className={styles.overlay}>
      <div className={styles.modal}>
        
        {/* Header */}
        <div className={styles.header}>
          <h3 className={styles.title}>
            <Mic className="w-5 h-5 text-blue-600 dark:text-blue-400" /> Microphone Check
          </h3>
          <button onClick={onClose} className={styles.closeBtn}>
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Content */}
        <div className={styles.content}>
          
          {step === 'request' && (
            <div className={styles.requestContainer}>
              <div className={styles.iconCircle}>
                <Mic className="w-8 h-8" />
              </div>
              <p className={styles.description}>
                We will verify your microphone works by checking the input levels and recording a short clip.
              </p>
              <button 
                onClick={startTest}
                className={styles.primaryBtn}
              >
                Start Test
              </button>
            </div>
          )}

          {step === 'testing' && (
            <div className={styles.testingContainer}>
              {/* Level Visualizer */}
              <div className="space-y-2">
                <div className={styles.levelLabel}>
                  <span>Input Level</span>
                  <span>{Math.round(audioLevel)}%</span>
                </div>
                <div className={styles.levelTrack}>
                  <div 
                    className={clsx(
                      styles.levelFill,
                      audioLevel > 50 ? styles.fillHigh : styles.fillLow
                    )}
                    style={{ width: `${audioLevel}%` }}
                  />
                </div>
                {audioLevel < 5 && (
                  <p className={styles.noAudioWarning}>
                    <AlertTriangle className="w-3 h-3" /> No audio detected. Check your connections.
                  </p>
                )}
              </div>

              <div className={styles.instructionBox}>
                <p className={clsx(styles.description, "mb-3")}>
                  Say something like "Testing 1, 2, 3"
                </p>
                {isRecording ? (
                    <div className={styles.recordingIndicator}>
                      <span className={styles.recordingText}>Recording...</span>
                      <div className={styles.progressTrackSmall}>
                        <div className={styles.progressFillAnim}></div>
                      </div>
                    </div>
                ) : (
                  <button 
                    onClick={startRecording}
                    className={styles.recordBtn}
                  >
                    Record 3s Sample
                  </button>
                )}
              </div>
            </div>
          )}

          {step === 'review' && (
            <div className={styles.reviewContainer}>
              <div className={styles.successIcon}>
                <CheckCircle className="w-8 h-8" />
              </div>
              <div>
                <h4 className="text-lg font-semibold text-gray-900 dark:text-white">Test Complete</h4>
                <p className={styles.description}>
                  Listen to your recording to confirm clarity.
                </p>
              </div>
              
              <div className={styles.actionButtons}>
                <button 
                  onClick={playRecording}
                  disabled={isPlaying}
                  className={clsx(styles.primaryBtn, "w-auto px-4 flex items-center gap-2 disabled:opacity-50")}
                >
                  {isPlaying ? <Square className="w-4 h-4 fill-current"/> : <Play className="w-4 h-4 fill-current"/>}
                  {isPlaying ? "Playing..." : "Play Recording"}
                </button>
                <button 
                  onClick={startTest}
                  className={styles.secondaryBtn}
                >
                  <RefreshCw className="w-4 h-4"/> Retest
                </button>
              </div>
            </div>
          )}

          {step === 'error' && (
            <div className={styles.errorContainer}>
              <div className={styles.errorIcon}>
                <AlertTriangle className="w-8 h-8" />
              </div>
              <h4 className="text-lg font-semibold text-gray-900 dark:text-white mb-2">Microphone Error</h4>
              <p className={styles.errorText}>
                {errorMsg}
              </p>
              <div className={styles.actionButtons}>
                <button onClick={startTest} className={clsx(styles.primaryBtn, "w-auto px-4")}>Try Again</button>
                <button onClick={onClose} className={styles.cancelBtn}>Close</button>
              </div>
            </div>
          )}

        </div>
      </div>
    </div>
  );
};