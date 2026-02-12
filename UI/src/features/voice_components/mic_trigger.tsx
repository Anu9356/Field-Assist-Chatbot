import React from 'react';
import { Mic, MicOff } from 'lucide-react';
import { use_voice } from '../../context/voice_context';
import clsx from 'clsx';

interface MicTriggerProps {
  on_result: (text: string) => void; // Callback when user stops speaking
}

export const MicTrigger: React.FC<MicTriggerProps> = ({ on_result }) => {
  const { 
    is_listening, 
    start_listening, 
    stop_listening, 
    transcript, 
    reset_transcript,
    browser_supports_speech 
  } = use_voice();

  // Handle the toggle
  const handle_toggle = () => {
    if (is_listening) {
      stop_listening();
      // When stopping, send the final text back to the parent
      if (transcript.trim()) {
        on_result(transcript);
        reset_transcript();
      }
    } else {
      reset_transcript();
      start_listening();
    }
  };

  // If browser doesn't support it, don't render anything
  if (!browser_supports_speech) return null;

  return (
    <button
      type="button" // Important: prevent form submission
      onClick={handle_toggle}
      className={clsx(
        "p-3 rounded-full shadow-lg transition-all duration-300 flex items-center justify-center",
        is_listening 
          ? "bg-red-500 hover:bg-red-600 animate-pulse scale-110" // Visual cue for listening
          : "bg-blue-600 hover:bg-blue-700" // Idle state
      )}
    >
      {is_listening ? (
        <MicOff className="w-6 h-6 text-white" />
      ) : (
        <Mic className="w-6 h-6 text-white" />
      )}
    </button>
  );
};