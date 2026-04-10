export interface BrowserInfo {
  name: string;
  version: string;
  supportsVoice: boolean;
  recommendation?: string;
}

/**
 * Detects the user's browser type and checks if it supports the Web Speech API.
 * @returns {BrowserInfo} Configuration object detailing the browser name, version, and its native voice support capabilities.
 */
export const detect_browser = (): BrowserInfo => {
  const ua = navigator.userAgent;
  let name = "Unknown";
  let version = "0";
  let supportsVoice = false;
  let recommendation = undefined;

  // Simple Detection Logic
  if (ua.indexOf("Edg") > -1) {
    name = "Microsoft Edge";
    supportsVoice = true; 
  } else if (ua.indexOf("Chrome") > -1) {
    name = "Google Chrome";
    supportsVoice = true;
  } else if (ua.indexOf("Firefox") > -1) {
    name = "Mozilla Firefox";
    supportsVoice = false; 
    recommendation = "Firefox does not support Voice features. Please use Chrome or Edge.";
  } else if (ua.indexOf("Safari") > -1) {
    name = "Safari";
    supportsVoice = true; 
    recommendation = "Safari is supported, but Chrome provides the best voice experience.";
  }

  // Check actual API support as final source of truth
  if (!('webkitSpeechRecognition' in window) && !('SpeechRecognition' in window)) {
    supportsVoice = false;
  }

  return { name, version, supportsVoice, recommendation };
};

/**
 * Optimizes raw markdown text for natural-sounding text-to-speech playback.
 * It removes markdown characters, expands technical abbreviations (e.g. RPM, PSI),
 * and standardizes unit measurements to spoken words.
 *
 * @param {string} rawText - The original text containing markdown or technical terms.
 * @returns {string} Clean, speech-optimized text.
 */
export const optimize_text_for_speech = (rawText: string): string => {
  let text = rawText;

  // 1. Remove Markdown
  text = text.replace(/[*_`]/g, ''); 
  text = text.replace(/\[([^\]]+)\]\([^)]+\)/g, '$1'); 
  text = text.replace(/#{1,6}\s/g, ''); 

  // 2. Structural Pauses
  text = text.replace(/^\s*[-•*]\s+/gm, '. '); 
  text = text.replace(/\n+/g, '. ');

  // 3. Technical Acronyms
  text = text.replace(/\bPSI\b/g, 'P.S.I.');
  text = text.replace(/\bRPM\b/g, 'R.P.M.');
  text = text.replace(/\bPPE\b/g, 'P.P.E.');
  text = text.replace(/\bHVAC\b/g, 'H.V.A.C.');
  text = text.replace(/\bLOTO\b/g, 'Lock out tag out');

  // 4. Units & Measurements
  text = text.replace(/ft-lbs?/gi, 'foot pounds');
  text = text.replace(/(\d+)\s?mm\b/g, '$1 millimeters');
  text = text.replace(/(\d+)\s?cm\b/g, '$1 centimeters');
  text = text.replace(/(\d+)\s?°C/g, '$1 degrees Celsius');
  text = text.replace(/(\d+)\s?°F/g, '$1 degrees Fahrenheit');
  text = text.replace(/(\d+)\s?V\b/g, '$1 volts');
  text = text.replace(/(\d+)\s?A\b/g, '$1 amps');

  return text;
};