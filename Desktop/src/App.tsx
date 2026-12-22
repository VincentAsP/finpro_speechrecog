import { useState } from "react";
import { EditorView } from "./views/EditorView";
import { LibraryView } from "./views/LibraryView";
import { LiveView } from "./views/LiveView";
import { OverlayView } from "./views/OverlayView";
import { SettingsView } from "./views/SettingsView";

type Tab = "live" | "library" | "settings";

function App() {
  if (window.location.hash === "#/overlay") {
    return <OverlayView />;
  }

  const [tab, setTab] = useState<Tab>("live");
  const [selectedRecording, setSelectedRecording] = useState<{
    id: string;
    seekSec?: number;
    highlightSegmentId?: number;
  } | null>(null);

  return (
    <main>
      <nav>
        <button
          onClick={() => {
            setSelectedRecording(null);
            setTab("live");
          }}
        >
          Live
        </button>
        <button
          onClick={() => {
            setSelectedRecording(null);
            setTab("library");
          }}
        >
          Library
        </button>
        <button
          onClick={() => {
            setSelectedRecording(null);
            setTab("settings");
          }}
        >
          Settings
        </button>
      </nav>

      <hr />

      {selectedRecording ? (
        <EditorView
          recordingId={selectedRecording.id}
          initialSeekSec={selectedRecording.seekSec}
          initialSegmentId={selectedRecording.highlightSegmentId}
          onBack={() => setSelectedRecording(null)}
        />
      ) : tab === "live" ? (
        <LiveView
          onSaved={(id) => {
            setTab("library");
            setSelectedRecording({ id });
          }}
        />
      ) : tab === "library" ? (
        <LibraryView
          onOpenRecording={(id, seekSec, highlightSegmentId) =>
            setSelectedRecording({ id, seekSec, highlightSegmentId })
          }
        />
      ) : (
        <SettingsView />
      )}
    </main>
  );
}

export default App;
