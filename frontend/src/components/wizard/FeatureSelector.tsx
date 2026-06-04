import type { FeatureMeta } from '../../api/client';

interface Props {
  features: FeatureMeta[];
  enabled: Set<string>;
  onToggle: (key: string) => void;
}

export function FeatureSelector({ features, enabled, onToggle }: Props) {
  const groups = Array.from(new Set(features.map((f) => f.group)));
  return (
    <div className="feature-selector">
      {groups.map((group) => (
        <div key={group} className="feature-group">
          <div className="group-label">{group}</div>
          <div className="chips">
            {features
              .filter((f) => f.group === group)
              .map((f) => (
                <button
                  key={f.key}
                  type="button"
                  className={enabled.has(f.key) ? 'chip on' : 'chip'}
                  aria-pressed={enabled.has(f.key)}
                  onClick={() => onToggle(f.key)}
                >
                  {f.label}
                </button>
              ))}
          </div>
        </div>
      ))}
    </div>
  );
}
