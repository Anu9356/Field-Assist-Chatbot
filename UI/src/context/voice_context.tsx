import { createContext, useContext, useState, type ReactNode } from 'react';
import SpeechRecognition, { useSpeechRecognition } from 'react-speech-recognition';

interface VoiceContextType {
  is_listening: boolean;
  transcript: string;
  start_listening: () => void;
  stop_listening: () => void;
  reset_transcript: () => void;
  speak: (text: string) => void;
  is_speaking: boolean;
  browser_supports_speech: boolean;
}

const VoiceContext = createContext<VoiceContextType | undefined>(undefined);

export const VoiceProvider = ({ children }: { children: ReactNode }) => {
  const {
    transcript,
    listening: is_listening,
    resetTranscript,
    browserSupportsSpeechRecognition
  } = useSpeechRecognition();

  const [is_speaking, setIsSpeaking] = useState(false);

  // --- Speech to Text (Input) ---
  const start_listening = () => {
    SpeechRecognition.startListening({ continuous: true, language: 'en-US' });
  };

  const stop_listening = () => {
    SpeechRecognition.stopListening();
  };

  // --- Text to Speech (Output) ---
  const speak = (text: string) => {
    if (!window.speechSynthesis) return;

    // Cancel any current speech
    window.speechSynthesis.cancel();

    const utterance = new SpeechSynthesisUtterance(text);
    utterance.onstart = () => setIsSpeaking(true);
    utterance.onend = () => setIsSpeaking(false);
    
    // Optional: Adjust voice/speed here
    utterance.rate = 1.0; 
    
    window.speechSynthesis.speak(utterance);
  };

  return (
    <VoiceContext.Provider value={{
      is_listening,
      transcript,
      start_listening,
      stop_listening,
      reset_transcript: resetTranscript,
      speak,
      is_speaking,
      browser_supports_speech: browserSupportsSpeechRecognition
    }}>
      {children}
    </VoiceContext.Provider>
  );
};

export const use_voice = () => {
  const context = useContext(VoiceContext);
  if (!context) throw new Error('use_voice must be used within a VoiceProvider');
  return context;
};