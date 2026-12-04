import type {Engine, Settings} from './recordingTypes';

const key = 'verdict.recognition.settings.v1';
type RecognitionSettings = Pick<Settings, 'engine'|'vocabulary'|'interval'>;
export const defaults:RecognitionSettings = {engine:'whisper', vocabulary:'', interval:2};
export const validInterval = (value:number) => Number.isFinite(value) && value >= 0.5 && value <= 8;
export function loadRecognitionSettings():RecognitionSettings {
 try {
  const saved = JSON.parse(localStorage.getItem(key) || '{}');
  return {engine: ['zipformer','whisper','deepgram','audio-only'].includes(saved.engine) ? saved.engine as Engine : defaults.engine,
   vocabulary: typeof saved.vocabulary === 'string' ? saved.vocabulary.slice(0, 1000) : '',
   interval: typeof saved.interval === 'number' && validInterval(saved.interval) ? saved.interval : defaults.interval};
 } catch { return {...defaults}; }
}
export function saveRecognitionSettings(settings:RecognitionSettings) {
 try { localStorage.setItem(key, JSON.stringify({...settings, interval:validInterval(settings.interval) ? settings.interval : loadRecognitionSettings().interval})); } catch { /* Storage may be unavailable. */ }
}
