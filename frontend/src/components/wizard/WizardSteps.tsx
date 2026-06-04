interface Props {
  steps: string[];
  current: number;
}

export function StepRail({ steps, current }: Props) {
  return (
    <ol className="step-rail">
      {steps.map((label, i) => (
        <li
          key={label}
          className={i === current ? 'step active' : i < current ? 'step done' : 'step'}
          aria-current={i === current ? 'step' : undefined}
        >
          <span className="step-num">{i + 1}</span>
          {label}
        </li>
      ))}
    </ol>
  );
}
