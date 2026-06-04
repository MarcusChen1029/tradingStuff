export function LiveControls({
  status,
  onPause,
  onResume,
  onStop,
}: {
  status: string;
  onPause: () => void;
  onResume: () => void;
  onStop: () => void;
}) {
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
