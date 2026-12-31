import { useCallback, useEffect, useRef, useState } from "react";
import { Check, RotateCcw, RotateCw, X, ZoomIn, ZoomOut } from "lucide-react";

const CROP_SIZE = 280;
const EXPORT_SIZE = 512;

export default function ProfilePictureCropper({ file, onConfirm, onCancel }) {
  const [imageUrl, setImageUrl] = useState("");
  const [imgObj, setImgObj] = useState(null);
  const [zoom, setZoom] = useState(1);
  const [rotation, setRotation] = useState(0);
  const [offset, setOffset] = useState({ x: 0, y: 0 });
  const [dragging, setDragging] = useState(false);
  const [shape, setShape] = useState("circle");
  const dragStart = useRef({ x: 0, y: 0, ox: 0, oy: 0 });
  const canvasRef = useRef(null);

  useEffect(() => {
    if (!file) return undefined;
    const url = URL.createObjectURL(file);
    setImageUrl(url);
    const img = new Image();
    img.onload = () => {
      setImgObj(img);
      setZoom(1);
      setRotation(0);
      setOffset({ x: 0, y: 0 });
    };
    img.src = url;
    return () => URL.revokeObjectURL(url);
  }, [file]);

  const drawToCanvas = useCallback((canvas, size) => {
    if (!canvas || !imgObj) return;
    const ctx = canvas.getContext("2d");
    canvas.width = size;
    canvas.height = size;
    ctx.clearRect(0, 0, size, size);
    ctx.fillStyle = "#0f172a";
    ctx.fillRect(0, 0, size, size);

    const scaleRatio = size / CROP_SIZE;
    const minSide = Math.min(imgObj.naturalWidth, imgObj.naturalHeight);
    const baseScale = size / minSide;

    ctx.save();
    ctx.translate(size / 2 + offset.x * scaleRatio, size / 2 + offset.y * scaleRatio);
    ctx.rotate((rotation * Math.PI) / 180);
    ctx.scale(baseScale * zoom, baseScale * zoom);
    ctx.drawImage(imgObj, -imgObj.naturalWidth / 2, -imgObj.naturalHeight / 2);
    ctx.restore();
  }, [imgObj, offset, rotation, zoom]);

  useEffect(() => {
    drawToCanvas(canvasRef.current, CROP_SIZE);
  }, [drawToCanvas]);

  const onPointerDown = (e) => {
    setDragging(true);
    dragStart.current = { x: e.clientX, y: e.clientY, ox: offset.x, oy: offset.y };
    e.currentTarget.setPointerCapture?.(e.pointerId);
  };

  const onPointerMove = (e) => {
    if (!dragging) return;
    setOffset({
      x: dragStart.current.ox + (e.clientX - dragStart.current.x),
      y: dragStart.current.oy + (e.clientY - dragStart.current.y),
    });
  };

  const onPointerUp = () => setDragging(false);

  const reset = () => {
    setZoom(1);
    setRotation(0);
    setOffset({ x: 0, y: 0 });
  };

  const handleConfirm = () => {
    if (!imgObj) return;
    const out = document.createElement("canvas");
    drawToCanvas(out, EXPORT_SIZE);
    out.toBlob((blob) => {
      if (!blob) return;
      const cropped = new File([blob], "profile-avatar.jpg", { type: "image/jpeg" });
      onConfirm?.(cropped);
    }, "image/jpeg", 0.92);
  };

  if (!file || !imageUrl) return null;

  return (
    <div className="modal-backdrop" role="presentation" onClick={onCancel}>
      <section
        className="group-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="crop-title"
        style={{ maxWidth: 420 }}
        onClick={(e) => e.stopPropagation()}
      >
        <header>
          <div>
            <span className="eyebrow">PROFILE PICTURE EDITOR</span>
            <h2 id="crop-title">Crop &amp; Position</h2>
          </div>
          <button type="button" className="icon-button" onClick={onCancel} aria-label="Cancel crop"><X size={18} /></button>
        </header>

        <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 12, padding: "8px 0" }}>
          <div
            style={{
              width: CROP_SIZE,
              height: CROP_SIZE,
              overflow: "hidden",
              borderRadius: shape === "circle" ? "50%" : "14px",
              border: "2px solid var(--accent, #6366f1)",
              cursor: dragging ? "grabbing" : "grab",
              touchAction: "none",
              background: "#0f172a",
            }}
            onPointerDown={onPointerDown}
            onPointerMove={onPointerMove}
            onPointerUp={onPointerUp}
            onPointerCancel={onPointerUp}
          >
            <canvas ref={canvasRef} style={{ width: CROP_SIZE, height: CROP_SIZE, display: "block" }} />
          </div>

          <small style={{ opacity: 0.75 }}>Drag to reposition your face inside the frame.</small>

          <div style={{ display: "flex", alignItems: "center", gap: 8, width: "100%" }}>
            <button type="button" className="icon-button" onClick={() => setZoom((z) => Math.max(0.6, +(z - 0.1).toFixed(2)))} aria-label="Zoom out">
              <ZoomOut size={16} />
            </button>
            <input
              type="range"
              min="0.6"
              max="3"
              step="0.05"
              value={zoom}
              onChange={(e) => setZoom(parseFloat(e.target.value))}
              style={{ flex: 1 }}
              aria-label="Zoom level"
            />
            <button type="button" className="icon-button" onClick={() => setZoom((z) => Math.min(3, +(z + 0.1).toFixed(2)))} aria-label="Zoom in">
              <ZoomIn size={16} />
            </button>
          </div>

          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", justifyContent: "center" }}>
            <button type="button" className="secondary-button" onClick={() => setRotation((r) => (r + 90) % 360)}>
              <RotateCw size={14} /> Rotate
            </button>
            <button type="button" className="secondary-button" onClick={() => setShape((s) => (s === "circle" ? "square" : "circle"))}>
              Preview: {shape === "circle" ? "Circle" : "Square"}
            </button>
            <button type="button" className="secondary-button" onClick={reset}>
              <RotateCcw size={14} /> Reset
            </button>
          </div>
        </div>

        <footer>
          <button type="button" className="secondary-button" onClick={onCancel}>Cancel</button>
          <button type="button" className="primary-button" onClick={handleConfirm}>
            <Check size={14} /> Confirm &amp; Use
          </button>
        </footer>
      </section>
    </div>
  );
}
