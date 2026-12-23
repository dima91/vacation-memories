// A searchable list of FFmpeg's colours with a swatch each: it sets the colour of the transitions added next (Media panel)
// or the one of the transition selected (Detail panel).
import { useId, useState } from "react";
import type { FfmpegColor } from "../api/types";
import { useI18n } from "../i18n";
import { hexOf, matching } from "../lib/colors";

interface Props {
  colors: readonly FfmpegColor[];
  /** The colour name or `#RRGGBB` that is current. */
  value: string;
  label: string;
  disabled?: boolean;
  onPick: (name: string) => void;
}

export function ColorPicker({ colors, value, label, disabled = false, onPick }: Props) {
  const { t } = useI18n();
  const id = useId();
  const [query, setQuery] = useState("");
  const shown = matching(colors, query);
  const current = colors.find((color) => color.name.toLowerCase() === value.toLowerCase());
  return (
    <div className="colors">
      <label htmlFor={`${id}-search`}>{label}</label>
      <p className="colors__current">
        <span className="colors__chip" style={{ background: hexOf(colors, value) }} aria-hidden="true" />
        {t("colors.current", { name: current?.name ?? value })}
      </p>
      <input id={`${id}-search`} type="search" value={query} placeholder={t("colors.search")} aria-label={t("colors.search")} disabled={disabled}
        onChange={(event) => setQuery(event.target.value)} />
      <ul className="colors__list" aria-label={label}>
        {shown.map((color) => {
          const picked = current?.name === color.name;
          return (
            <li key={color.name}>
              <button type="button" className={`colors__item${picked ? " is-selected" : ""}`} aria-pressed={picked} disabled={disabled} onClick={() => onPick(color.name)}>
                <span className="colors__chip" style={{ background: color.hex }} aria-hidden="true" />
                {color.name}
              </button>
            </li>
          );
        })}
      </ul>
      {shown.length === 0 ? <p className="help">{t("colors.none")}</p> : null}
    </div>
  );
}
