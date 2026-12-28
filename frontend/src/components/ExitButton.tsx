// The way out when the launcher opened the editor: its page, in this same window, stops the containers.
import { useEffect, useId, useRef, useState } from "react";
import { useI18n } from "../i18n";
import { quitUrl } from "../lib/quit";

export function ExitButton({ className = "" }: { className?: string }) {
  const { t } = useI18n();
  const [url] = useState(() => (typeof window === "undefined" ? null : quitUrl(window.location.search)));
  const [confirming, setConfirming] = useState(false);
  if (!url) return null;
  return (
    <>
      <button type="button" className={`btn ${className}`} onClick={() => setConfirming(true)}>{t("quit.button")}</button>
      {confirming ? <ExitDialog onConfirm={() => window.location.replace(url)} onCancel={() => setConfirming(false)} /> : null}
    </>
  );
}

export function ExitDialog({ onConfirm, onCancel }: { onConfirm: () => void; onCancel: () => void }) {
  const { t } = useI18n();
  const ref = useRef<HTMLDialogElement | null>(null);
  const titleId = useId();

  useEffect(() => {
    const dialog = ref.current;
    if (dialog && !dialog.open && typeof dialog.showModal === "function") dialog.showModal();
  }, []);

  return (
    <dialog ref={ref} className="dialog" aria-labelledby={titleId} onClose={onCancel}>
      <h2 id={titleId}>{t("quit.title")}</h2>
      <p>{t("quit.body")}</p>
      <div className="actions actions--tight">
        <button type="button" className="btn btn--primary" onClick={onConfirm}>{t("quit.confirm")}</button>
        <button type="button" className="btn" onClick={onCancel}>{t("quit.cancel")}</button>
      </div>
    </dialog>
  );
}
