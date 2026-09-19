"use client";

/**
 * EducationUploadZone — drag-and-drop ingest surface with clear affordance.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { Upload } from "lucide-react";
import type { RefObject } from "react";

interface EducationUploadZoneProps {
    dragOver: boolean;
    uploading: string | null;
    hint: string;
    busyPrefix: string;
    ariaLabel: string;
    inputRef: RefObject<HTMLInputElement | null>;
    onDragOver: (e: React.DragEvent) => void;
    onDragLeave: () => void;
    onDrop: (e: React.DragEvent) => void;
    onPick: () => void;
    onFiles: (files: FileList) => void;
    className?: string;
}

export function EducationUploadZone({
    dragOver,
    uploading,
    hint,
    busyPrefix,
    ariaLabel,
    inputRef,
    onDragOver,
    onDragLeave,
    onDrop,
    onPick,
    onFiles,
    className = "",
}: EducationUploadZoneProps) {
    return (
        <button
            type="button"
            className={`edu-upload-zone shinrai-card w-full border-2 border-dashed text-center transition ${
                dragOver ? "edu-upload-zone--active" : ""
            } ${className}`.trim()}
            onClick={onPick}
            onDragOver={onDragOver}
            onDragLeave={onDragLeave}
            onDrop={onDrop}
        >
            <span className="edu-upload-zone-icon" aria-hidden="true">
                <Upload className="h-6 w-6" strokeWidth={1.75} />
            </span>
            <span className="edu-upload-zone-label">
                {uploading ? `${busyPrefix} ${uploading}…` : hint}
            </span>
            {!uploading && (
                <span className="edu-upload-zone-hint">
                    PDF · PNG · JPEG
                </span>
            )}
            <input
                ref={inputRef}
                type="file"
                multiple
                hidden
                aria-label={ariaLabel}
                onChange={(e) => {
                    if (e.target.files) onFiles(e.target.files);
                    e.target.value = "";
                }}
            />
        </button>
    );
}
