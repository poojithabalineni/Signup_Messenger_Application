/**
 * Shared Avatar Sticker catalog & deterministic SVG renderer.
 *
 * Encodes stickers as compact tokens stored in existing message content:
 *   [[STICKER:exprId:skinIdx:hairIdx:styleIdx:shirtIdx]]
 * Also parses legacy `[Avatar Sticker: Label]` messages so previously sent
 * stickers render cleanly as actual images instead of raw placeholder text.
 */

export const STICKER_CATEGORIES = [
  { id: "happy", label: "Happy", eyes: "happy", mouth: "smile", badge: "HI!", accent: "#00a884", group: "Emotions" },
  { id: "laughing", label: "Laughing", eyes: "squint", mouth: "grin", badge: "HAHA", accent: "#f59e0b", group: "Emotions" },
  { id: "love", label: "Love", eyes: "heart", mouth: "smile", badge: "LOVE", accent: "#e11d48", group: "Emotions" },
  { id: "sad", label: "Sad", eyes: "round", mouth: "frown", badge: "AWW", accent: "#3b82f6", group: "Emotions" },
  { id: "angry", label: "Angry", eyes: "angry", mouth: "frown", badge: "GRR!", accent: "#dc2626", group: "Emotions" },
  { id: "thinking", label: "Thinking", eyes: "side", mouth: "flat", badge: "HMM…", accent: "#8b5cf6", group: "Emotions" },
  { id: "surprised", label: "Surprised", eyes: "wide", mouth: "open", badge: "WHOA", accent: "#0ea5e9", group: "Emotions" },
  { id: "excited", label: "Excited", eyes: "star", mouth: "grin", badge: "YAY!", accent: "#f97316", group: "Emotions" },
  { id: "crying", label: "Crying", eyes: "tear", mouth: "frown", badge: "SOB", accent: "#2563eb", group: "Emotions" },
  { id: "sleepy", label: "Sleepy", eyes: "closed", mouth: "yawn", badge: "ZZZ", accent: "#6366f1", group: "Emotions" },
  { id: "celebrating", label: "Celebrating", eyes: "happy", mouth: "grin", badge: "PARTY", accent: "#ec4899", group: "Greetings" },
  { id: "confused", label: "Confused", eyes: "uneven", mouth: "wavy", badge: "HUH?", accent: "#14b8a6", group: "Emotions" },
  { id: "blushing", label: "Blushing", eyes: "happy", mouth: "smile", badge: "SHY", accent: "#f43f5e", group: "Emotions", blush: true },
  { id: "facepalm", label: "Facepalm", eyes: "closed", mouth: "flat", badge: "OOPS", accent: "#a855f7", group: "Reactions", palm: true },
  { id: "thankyou", label: "Thank you", eyes: "happy", mouth: "smile", badge: "THX!", accent: "#10b981", group: "Greetings" },
  { id: "goodmorning", label: "Good morning", eyes: "happy", mouth: "grin", badge: "GM!", accent: "#eab308", group: "Greetings" },
  { id: "goodnight", label: "Good night", eyes: "closed", mouth: "smile", badge: "GN", accent: "#4f46e5", group: "Greetings" },
  { id: "congratulations", label: "Congrats", eyes: "star", mouth: "grin", badge: "WOO!", accent: "#d946ef", group: "Greetings" },
  { id: "sorry", label: "Sorry", eyes: "sad", mouth: "frown", badge: "SORRY", accent: "#64748b", group: "Reactions" },
  { id: "okay", label: "Okay", eyes: "wink", mouth: "smile", badge: "OK!", accent: "#00a884", group: "Reactions" },
];

export const SKIN_TONES = ["#fbe0c4", "#f5c9a6", "#e0a97f", "#c68652", "#8d5524"];
export const HAIR_COLORS = ["#1e293b", "#451a03", "#9a3412", "#ca8a04", "#6b7280"];
export const SHIRT_COLORS = ["#00a884", "#2563eb", "#9333ea", "#e11d48", "#f97316", "#0891b2"];
export const HAIR_STYLES = ["Classic", "Wavy", "Curly", "Bun", "Spiky"];

const TOKEN_REGEX = /^\[\[STICKER:([a-z]+):(\d+):(\d+):(\d+):(\d+)\]\]$/;
const LEGACY_REGEX = /^\[Avatar Sticker:\s*([^\]]+)\]$/i;

function hairMarkup(styleIdx, hair) {
  switch (styleIdx % HAIR_STYLES.length) {
    case 1: // Wavy
      return `<path d="M16 48 Q24 14 50 18 Q76 14 84 48 Q78 28 50 28 Q22 28 16 48 Z" fill="${hair}"/><path d="M16 46 Q12 62 20 74 Q22 60 22 48 Z" fill="${hair}"/><path d="M84 46 Q88 62 80 74 Q78 60 78 48 Z" fill="${hair}"/>`;
    case 2: // Curly
      return `<circle cx="28" cy="28" r="13" fill="${hair}"/><circle cx="50" cy="21" r="15" fill="${hair}"/><circle cx="72" cy="28" r="13" fill="${hair}"/><circle cx="20" cy="44" r="11" fill="${hair}"/><circle cx="80" cy="44" r="11" fill="${hair}"/>`;
    case 3: // Bun
      return `<circle cx="50" cy="14" r="12" fill="${hair}"/><path d="M18 46 Q50 14 82 46 Q74 28 50 28 Q26 28 18 46 Z" fill="${hair}"/>`;
    case 4: // Spiky
      return `<path d="M18 48 L22 24 L36 30 L48 12 L58 28 L74 18 L82 48 Q68 28 50 28 Q32 28 18 48 Z" fill="${hair}"/>`;
    default: // Classic
      return `<path d="M18 48 Q50 10 82 48 Q74 27 50 27 Q26 27 18 48 Z" fill="${hair}"/>`;
  }
}

function eyesMarkup(type) {
  switch (type) {
    case "heart":
      return `<text x="36" y="57" font-size="15" text-anchor="middle" fill="#ef4444">❤</text><text x="64" y="57" font-size="15" text-anchor="middle" fill="#ef4444">❤</text>`;
    case "star":
      return `<text x="36" y="56" font-size="15" text-anchor="middle" fill="#f59e0b">★</text><text x="64" y="56" font-size="15" text-anchor="middle" fill="#f59e0b">★</text>`;
    case "wink":
      return `<circle cx="36" cy="52" r="4.2" fill="#0f172a"/><path d="M58 52 Q64 47 70 52" stroke="#0f172a" stroke-width="3" fill="none" stroke-linecap="round"/>`;
    case "squint":
      return `<path d="M30 52 Q36 46 42 52" stroke="#0f172a" stroke-width="3" fill="none" stroke-linecap="round"/><path d="M58 52 Q64 46 70 52" stroke="#0f172a" stroke-width="3" fill="none" stroke-linecap="round"/>`;
    case "closed":
      return `<path d="M30 53 Q36 58 42 53" stroke="#0f172a" stroke-width="2.8" fill="none" stroke-linecap="round"/><path d="M58 53 Q64 58 70 53" stroke="#0f172a" stroke-width="2.8" fill="none" stroke-linecap="round"/>`;
    case "angry":
      return `<line x1="29" y1="45" x2="42" y2="50" stroke="#0f172a" stroke-width="3" stroke-linecap="round"/><line x1="71" y1="45" x2="58" y2="50" stroke="#0f172a" stroke-width="3" stroke-linecap="round"/><circle cx="36" cy="54" r="3.8" fill="#0f172a"/><circle cx="64" cy="54" r="3.8" fill="#0f172a"/>`;
    case "tear":
      return `<circle cx="36" cy="52" r="4" fill="#0f172a"/><circle cx="64" cy="52" r="4" fill="#0f172a"/><ellipse cx="34" cy="63" rx="2.6" ry="4.5" fill="#38bdf8"/><ellipse cx="66" cy="63" rx="2.6" ry="4.5" fill="#38bdf8"/>`;
    case "sad":
      return `<line x1="29" y1="48" x2="41" y2="44" stroke="#0f172a" stroke-width="2.5" stroke-linecap="round"/><line x1="71" y1="48" x2="59" y2="44" stroke="#0f172a" stroke-width="2.5" stroke-linecap="round"/><circle cx="36" cy="54" r="3.8" fill="#0f172a"/><circle cx="64" cy="54" r="3.8" fill="#0f172a"/>`;
    case "side":
      return `<circle cx="38" cy="52" r="4" fill="#0f172a"/><circle cx="66" cy="52" r="4" fill="#0f172a"/><path d="M58 44 Q64 41 70 44" stroke="#0f172a" stroke-width="2.4" fill="none" stroke-linecap="round"/>`;
    case "wide":
      return `<circle cx="36" cy="52" r="6" fill="#fff" stroke="#0f172a" stroke-width="2"/><circle cx="36" cy="52" r="3" fill="#0f172a"/><circle cx="64" cy="52" r="6" fill="#fff" stroke="#0f172a" stroke-width="2"/><circle cx="64" cy="52" r="3" fill="#0f172a"/>`;
    case "uneven":
      return `<circle cx="36" cy="52" r="5" fill="#0f172a"/><circle cx="64" cy="52" r="3" fill="#0f172a"/><path d="M29 44 Q36 40 43 44" stroke="#0f172a" stroke-width="2.4" fill="none"/>`;
    default:
      return `<circle cx="36" cy="52" r="4" fill="#0f172a"/><circle cx="64" cy="52" r="4" fill="#0f172a"/>`;
  }
}

function mouthMarkup(type) {
  switch (type) {
    case "grin":
      return `<path d="M34 65 Q50 83 66 65 Z" fill="#fff" stroke="#0f172a" stroke-width="2.5" stroke-linejoin="round"/>`;
    case "frown":
      return `<path d="M36 75 Q50 64 64 75" stroke="#0f172a" stroke-width="3.2" fill="none" stroke-linecap="round"/>`;
    case "open":
    case "yawn":
      return `<ellipse cx="50" cy="72" rx="6" ry="${type === "yawn" ? 7 : 5.5}" fill="#0f172a"/>`;
    case "wavy":
      return `<path d="M36 71 Q43 67 50 71 T64 71" stroke="#0f172a" stroke-width="2.8" fill="none" stroke-linecap="round"/>`;
    case "flat":
      return `<line x1="39" y1="71" x2="61" y2="71" stroke="#0f172a" stroke-width="3" stroke-linecap="round"/>`;
    default:
      return `<path d="M36 67 Q50 79 64 67" stroke="#0f172a" stroke-width="3.2" fill="none" stroke-linecap="round"/>`;
  }
}

export function encodeStickerToken(exprId, skinIdx = 0, hairIdx = 0, styleIdx = 0, shirtIdx = 0) {
  return `[[STICKER:${exprId}:${skinIdx}:${hairIdx}:${styleIdx}:${shirtIdx}]]`;
}

export function buildAvatarSvgDataUrl(exprId, skinIdx = 0, hairIdx = 0, styleIdx = 0, shirtIdx = 0) {
  const expr = STICKER_CATEGORIES.find((c) => c.id === exprId) || STICKER_CATEGORIES[0];
  const skin = SKIN_TONES[skinIdx % SKIN_TONES.length];
  const hair = HAIR_COLORS[hairIdx % HAIR_COLORS.length];
  const shirt = SHIRT_COLORS[shirtIdx % SHIRT_COLORS.length];

  const blush = expr.blush
    ? `<ellipse cx="28" cy="62" rx="6" ry="3.5" fill="#fb7185" opacity="0.55"/><ellipse cx="72" cy="62" rx="6" ry="3.5" fill="#fb7185" opacity="0.55"/>`
    : "";
  const palm = expr.palm
    ? `<ellipse cx="64" cy="56" rx="10" ry="12" transform="rotate(-14 64 56)" fill="${skin}" stroke="#0f172a" stroke-width="1.6"/>`
    : "";

  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 112">
    <circle cx="50" cy="54" r="46" fill="${expr.accent}" opacity="0.14"/>
    <rect x="20" y="82" width="60" height="24" rx="12" fill="${shirt}"/>
    <circle cx="50" cy="54" r="31" fill="${skin}"/>
    ${hairMarkup(styleIdx, hair)}
    ${blush}
    ${eyesMarkup(expr.eyes)}
    ${mouthMarkup(expr.mouth)}
    ${palm}
    <rect x="46" y="4" width="50" height="21" rx="10.5" fill="#111b21" stroke="${expr.accent}" stroke-width="2.2"/>
    <text x="71" y="18.2" font-size="9.5" font-weight="800" font-family="system-ui,sans-serif" text-anchor="middle" fill="#e9edef">${expr.badge}</text>
  </svg>`;
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

export function parseStickerMessage(content) {
  if (!content || typeof content !== "string") return null;
  const trimmed = content.trim();
  const match = trimmed.match(TOKEN_REGEX);
  if (match) {
    const [, exprId, s, h, st, sh] = match;
    const expr = STICKER_CATEGORIES.find((c) => c.id === exprId);
    if (!expr) return null;
    const skinIdx = Number(s) || 0;
    const hairIdx = Number(h) || 0;
    const styleIdx = Number(st) || 0;
    const shirtIdx = Number(sh) || 0;
    return {
      exprId: expr.id,
      label: expr.label,
      token: trimmed,
      url: buildAvatarSvgDataUrl(expr.id, skinIdx, hairIdx, styleIdx, shirtIdx),
    };
  }
  // Support legacy `[Avatar Sticker: Sad]` messages seamlessly
  const legacy = trimmed.match(LEGACY_REGEX);
  if (legacy) {
    const labelText = legacy[1].trim().toLowerCase();
    const expr = STICKER_CATEGORIES.find(
      (c) => c.label.toLowerCase() === labelText || c.id === labelText
    ) || STICKER_CATEGORIES[0];
    return {
      exprId: expr.id,
      label: expr.label,
      token: encodeStickerToken(expr.id, 0, 0, 0, 0),
      url: buildAvatarSvgDataUrl(expr.id, 0, 0, 0, 0),
    };
  }
  return null;
}

export function formatStickerPreview(content) {
  const parsed = parseStickerMessage(content);
  if (!parsed) return content;
  return `Sticker · ${parsed.label}`;
}
