import { useId, type CSSProperties } from "react";
import { ScanLine } from "lucide-react";
import sheet from "@/assets/qiming-states-transparent.png";
import { stateInfo, type AvatarState } from "@/lib/agent";

// Viewports reference the supplied artwork directly; no generated substitute.
const frames: Record<AvatarState, string> = {
  idle: "20 35 330 386",
  thinking: "421 25 367 396",
  reading: "819 55 397 365",
  hint: "1235 62 425 359",
  acting: "6 485 563 365",
  success: "609 499 512 351",
  failure: "1210 512 453 339",
};
export function DigitalAgent({
  state = "idle",
  compact = false,
}: {
  state?: AvatarState;
  compact?: boolean;
}) {
  const info = stateInfo[state];
  const clipId = useId();
  const [x, y, width, height] = frames[state].split(" ").map(Number);
  return (
    <div
      className={`digital-agent state-${state} ${compact ? "compact" : ""}`}
      style={{ "--state-color": info.color } as CSSProperties}
    >
      <div className="avatar-stage">
        <div className="avatar-orbit orbit-one" />
        <div className="avatar-orbit orbit-two" />
        <div className="avatar-cross cross-one">+</div>
        <div className="avatar-cross cross-two">+</div>
        <div className="avatar-art" key={state}>
          <svg
            viewBox={frames[state]}
            role="img"
            aria-label={`启明数字人：${info.label}`}
          >
            <defs>
              <clipPath id={clipId}>
                <rect x={x} y={y} width={width} height={height} />
              </clipPath>
            </defs>
            <image
              href={sheet}
              width="1671"
              height="941"
              preserveAspectRatio="none"
              clipPath={`url(#${clipId})`}
            />
          </svg>
        </div>
        <div className="avatar-platform" />
        <div className="avatar-scan" />
      </div>
      <div className="avatar-caption">
        <span className="state-light" />
        <strong>{info.label}</strong>
        <ScanLine size={15} />
      </div>
      {!compact && (
        <div className="avatar-wave" aria-hidden="true">
          {Array.from({ length: 25 }, (_, i) => (
            <i
              key={i}
              style={{
                animationDelay: `${i * 0.075}s`,
                height: `${5 + ((i * 7) % 19)}px`,
              }}
            />
          ))}
        </div>
      )}
    </div>
  );
}
