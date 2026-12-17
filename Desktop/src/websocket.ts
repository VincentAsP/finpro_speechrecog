import { useEffect, useState } from "react";
import type { SessionStatus, TranscriptSegment, WsEvent } from "./types";

const WS_URL = "ws://127.0.0.1:8000/ws/transcribe";

export interface TranscriptionSocketState {
  connected: boolean;
  status: SessionStatus;
  segments: TranscriptSegment[];
  interim: string;
  detectedLanguage: string | null;
  rms: number;
  peak: number;
}

export function useTranscriptionSocket(): TranscriptionSocketState {
  const [connected, setConnected] = useState(false);
  const [status, setStatus] = useState<SessionStatus>("idle");
  const [segments, setSegments] = useState<TranscriptSegment[]>([]);
  const [interim, setInterim] = useState("");
  const [detectedLanguage, setDetectedLanguage] = useState<string | null>(null);
  const [rms, setRms] = useState(0);
  const [peak, setPeak] = useState(0);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let reconnectTimer: number | null = null;
    let unmounted = false;

    const connect = () => {
      if (unmounted) return;
      ws = new WebSocket(WS_URL);

      ws.onopen = () => setConnected(true);

      ws.onmessage = (event) => {
        try {
          const payload = JSON.parse(String(event.data)) as WsEvent;
          if (payload.type === "transcript_update") {
            setSegments(payload.segments);
            setInterim(payload.interim);
            setDetectedLanguage(payload.detected_language);
          } else if (payload.type === "audio_level") {
            setRms(payload.rms);
            setPeak(payload.peak);
          } else if (payload.type === "session_state") {
            setStatus(payload.status);
            if (payload.status !== "recording") {
              setRms(0);
              setPeak(0);
            }
          }
        } catch {
          // Fallback if a plain text message ever arrives
          setInterim(String(event.data));
        }
      };

      ws.onclose = () => {
        setConnected(false);
        if (!unmounted) {
          reconnectTimer = window.setTimeout(connect, 2000);
        }
      };
    };

    connect();

    return () => {
      unmounted = true;
      if (reconnectTimer !== null) clearTimeout(reconnectTimer);
      ws?.close();
    };
  }, []);

  return { connected, status, segments, interim, detectedLanguage, rms, peak };
}
