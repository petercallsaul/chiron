import { useEffect, useRef } from "react";
import { X } from "lucide-react";

interface FigureDialogProps {
  figure: { title: string; src: string; caption: string; category: string } | null;
  onClose: () => void;
}

export function FigureDialog({ figure, onClose }: FigureDialogProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (figure) {
      if (!dialog.open) dialog.showModal();
    } else if (dialog.open) {
      dialog.close();
    }
  }, [figure]);

  return (
    <dialog
      ref={dialogRef}
      className="app-dialog is-wide"
      aria-labelledby="figure-dialog-title"
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => {
        if (e.target === dialogRef.current) onClose();
      }}
    >
      <div className="dialog-header">
        <h2 id="figure-dialog-title">{figure?.title ?? "Benchmark Figure"}</h2>
        <button
          type="button"
          className="icon-btn"
          aria-label="Close figure preview"
          onClick={onClose}
        >
          <X size={18} strokeWidth={1.75} aria-hidden="true" />
        </button>
      </div>
      <div className="dialog-body" data-lenis-prevent>
        {figure && (
          <>
            <img
              src={figure.src}
              alt={figure.title}
              className="dialog-figure-img"
            />
            <p className="section-desc" style={{ marginTop: 0 }}>
              <strong>{figure.category}:</strong> {figure.caption}
            </p>
          </>
        )}
      </div>
    </dialog>
  );
}
