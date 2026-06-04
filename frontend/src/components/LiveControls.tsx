interface Props {
  status: string;
  onStart?: () => void;
  onPause: () => void;
  onResume: () => void;
  onStop: () => void;
}

export function LiveControls({
  status,
  onStart,
  onPause,
  onResume,
  onStop,
}: Props) {
  // Fresh bot (or finished session) — needs to be started
  if (status === 'trained' || status === 'stopped' || status === 'error') {
    return (
      <div className="live-controls">
        <button className="go-live" onClick={onStart} disabled={!onStart}>
          ● Go live
        </button>
      </div>
    );
  }

  // Untrained
  if (status === 'draft') {
    return (
      <div className="live-controls">
        <button disabled title="Train the model first">
          ● Go live
        </button>
      </div>
    );
  }

  // Live or paused — pause/resume + kill
  return (
    <div className="live-controls">
      {status === 'live' ? (
        <button onClick={onPause}>❚❚ Pause</button>
      ) : (
        <button onClick={onResume}>▶ Resume</button>
      )}
      <button className="kill" onClick={onStop}>
        ⨯ Kill switch
      </button>
    </div>
  );
}
