import { useMemo, useState } from "react";
import { Clock, Search, Star, X } from "lucide-react";
import {
  buildAvatarSvgDataUrl,
  encodeStickerToken,
  HAIR_COLORS,
  HAIR_STYLES,
  SHIRT_COLORS,
  SKIN_TONES,
  STICKER_CATEGORIES,
} from "../utils/avatarStickers";

const RECENT_KEY = "lan_recent_avatar_stickers_v2";
const FAV_KEY = "lan_fav_avatar_stickers_v2";

function readList(key) {
  try { return JSON.parse(localStorage.getItem(key) || "[]"); } catch { return []; }
}

/**
 * Expanded Avatar Sticker Picker with 20 expressions, hairstyles, skin/hair/outfit
 * colors, search, Recent, and Favourites. Emits a compact token so recipients render
 * the exact same sticker image in real time and across refreshes.
 */
export default function StickerPicker({ onSelect, onClose }) {
  const [tab, setTab] = useState("all"); // all | Emotions | Greetings | Reactions | recent | favs
  const [query, setQuery] = useState("");
  const [skinIdx, setSkinIdx] = useState(1);
  const [hairIdx, setHairIdx] = useState(0);
  const [styleIdx, setStyleIdx] = useState(0);
  const [shirtIdx, setShirtIdx] = useState(0);
  const [recent, setRecent] = useState(() => readList(RECENT_KEY));
  const [favs, setFavs] = useState(() => readList(FAV_KEY));

  const generated = useMemo(
    () => STICKER_CATEGORIES.map((expr) => {
      const token = encodeStickerToken(expr.id, skinIdx, hairIdx, styleIdx, shirtIdx);
      return {
        id: token,
        token,
        label: expr.label,
        group: expr.group,
        url: buildAvatarSvgDataUrl(expr.id, skinIdx, hairIdx, styleIdx, shirtIdx),
      };
    }),
    [skinIdx, hairIdx, styleIdx, shirtIdx]
  );

  const items = useMemo(() => {
    let base = tab === "recent" ? recent : tab === "favs" ? favs : generated;
    if (tab === "Emotions" || tab === "Greetings" || tab === "Reactions") {
      base = generated.filter((s) => s.group === tab);
    }
    const q = query.trim().toLowerCase();
    return q ? base.filter((s) => s.label.toLowerCase().includes(q)) : base;
  }, [tab, recent, favs, generated, query]);

  const pick = (sticker) => {
    const next = [sticker, ...recent.filter((r) => r.token !== sticker.token)].slice(0, 16);
    setRecent(next);
    try { localStorage.setItem(RECENT_KEY, JSON.stringify(next)); } catch { /* ignore */ }
    onSelect?.(sticker.token);
  };

  const toggleFav = (e, sticker) => {
    e.stopPropagation();
    const exists = favs.some((f) => f.token === sticker.token);
    const next = exists ? favs.filter((f) => f.token !== sticker.token) : [sticker, ...favs];
    setFavs(next);
    try { localStorage.setItem(FAV_KEY, JSON.stringify(next)); } catch { /* ignore */ }
  };

  return (
    <div
      role="dialog"
      aria-label="Avatar Sticker Picker"
      style={{
        position: "absolute",
        bottom: 64,
        left: 12,
        zIndex: 60,
        width: 376,
        maxWidth: "calc(100vw - 24px)",
        background: "var(--wa-surface, #202c33)",
        border: "1px solid var(--wa-border, rgba(134,150,160,0.22))",
        borderRadius: 16,
        boxShadow: "0 18px 44px rgba(0,0,0,0.48)",
        overflow: "hidden",
      }}
    >
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "9px 12px", borderBottom: "1px solid var(--wa-border)" }}>
        <strong style={{ fontSize: 13 }}>Avatar Stickers ({STICKER_CATEGORIES.length})</strong>
        <button type="button" className="icon-button" onClick={onClose} aria-label="Close stickers" style={{ width: 26, height: 26 }}><X size={15} /></button>
      </div>

      <div style={{ padding: "8px 10px 4px" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 6, padding: "5px 10px", borderRadius: 10, background: "rgba(255,255,255,0.06)", border: "1px solid var(--wa-border)" }}>
          <Search size={13} style={{ opacity: 0.65 }} />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search stickers (happy, sorry, gm…)"
            style={{ flex: 1, background: "transparent", border: 0, outline: "none", fontSize: 12, color: "inherit" }}
          />
          {query && <button type="button" onClick={() => setQuery("")} style={{ background: "none", border: 0, color: "inherit", cursor: "pointer", opacity: 0.7 }}>×</button>}
        </div>
      </div>

      <div style={{ display: "flex", gap: 4, padding: "6px 10px", overflowX: "auto" }}>
        {[
          ["all", "All"],
          ["Emotions", "Emotions"],
          ["Greetings", "Greetings"],
          ["Reactions", "Reactions"],
          ["recent", "Recent"],
          ["favs", "Favs"],
        ].map(([id, lbl]) => (
          <button
            key={id}
            type="button"
            className={`filter-tab ${tab === id ? "active" : ""}`}
            onClick={() => setTab(id)}
            style={{ display: "inline-flex", alignItems: "center", gap: 3, whiteSpace: "nowrap", fontSize: 11, padding: "4px 9px" }}
          >
            {id === "recent" && <Clock size={11} />}
            {id === "favs" && <Star size={11} />}
            {lbl}
          </button>
        ))}
      </div>

      {tab !== "recent" && tab !== "favs" && (
        <div style={{ display: "flex", flexDirection: "column", gap: 5, padding: "4px 10px 8px", borderBottom: "1px solid var(--wa-border)" }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
            <div style={{ display: "flex", gap: 4 }}>{SKIN_TONES.map((c, i) => <button key={c} type="button" title={`Skin tone ${i + 1}`} onClick={() => setSkinIdx(i)} style={{ width: 15, height: 15, borderRadius: "50%", background: c, border: skinIdx === i ? "2px solid #00a884" : "1px solid rgba(255,255,255,0.22)", cursor: "pointer" }} />)}</div>
            <div style={{ display: "flex", gap: 4 }}>{HAIR_COLORS.map((c, i) => <button key={c} type="button" title={`Hair color ${i + 1}`} onClick={() => setHairIdx(i)} style={{ width: 15, height: 15, borderRadius: "50%", background: c, border: hairIdx === i ? "2px solid #00a884" : "1px solid rgba(255,255,255,0.22)", cursor: "pointer" }} />)}</div>
            <div style={{ display: "flex", gap: 4 }}>{SHIRT_COLORS.map((c, i) => <button key={c} type="button" title={`Outfit color ${i + 1}`} onClick={() => setShirtIdx(i)} style={{ width: 15, height: 15, borderRadius: "50%", background: c, border: shirtIdx === i ? "2px solid #fff" : "1px solid rgba(255,255,255,0.22)", cursor: "pointer" }} />)}</div>
          </div>
          <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
            {HAIR_STYLES.map((styleName, i) => (
              <button
                key={styleName}
                type="button"
                onClick={() => setStyleIdx(i)}
                style={{
                  fontSize: 10,
                  padding: "2px 7px",
                  borderRadius: 999,
                  border: styleIdx === i ? "1px solid #00a884" : "1px solid rgba(134,150,160,0.25)",
                  background: styleIdx === i ? "rgba(0,168,132,0.18)" : "transparent",
                  color: "inherit",
                  cursor: "pointer",
                }}
              >
                {styleName}
              </button>
            ))}
          </div>
        </div>
      )}

      <div style={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 7, padding: 10, maxHeight: 245, overflowY: "auto" }}>
        {items.length === 0 ? (
          <small style={{ gridColumn: "1 / -1", textAlign: "center", opacity: 0.65, padding: 20 }}>
            {tab === "recent" ? "No recent stickers yet." : tab === "favs" ? "Click the ★ on any sticker to favourite it." : "No stickers match your search."}
          </small>
        ) : items.map((s) => {
          const isFav = favs.some((f) => f.token === s.token);
          return (
            <div key={s.token} style={{ position: "relative" }}>
              <button
                type="button"
                onClick={() => pick(s)}
                title={`Send ${s.label} sticker`}
                style={{ width: "100%", padding: "5px 3px 4px", borderRadius: 10, border: "1px solid rgba(255,255,255,0.06)", background: "rgba(255,255,255,0.04)", cursor: "pointer", display: "flex", flexDirection: "column", alignItems: "center", gap: 2 }}
              >
                <img src={s.url} alt={s.label} style={{ width: 58, height: 62, objectFit: "contain", display: "block" }} />
                <small style={{ fontSize: 9.5, opacity: 0.85, maxWidth: "100%", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{s.label}</small>
              </button>
              <button
                type="button"
                onClick={(e) => toggleFav(e, s)}
                title={isFav ? "Remove from favourites" : "Add to favourites"}
                aria-label={isFav ? `Unfavourite ${s.label}` : `Favourite ${s.label}`}
                style={{ position: "absolute", top: 3, right: 3, background: "rgba(17,27,33,0.7)", border: 0, borderRadius: "50%", width: 18, height: 18, display: "flex", alignItems: "center", justifyContent: "center", cursor: "pointer", padding: 0 }}
              >
                <Star size={10} fill={isFav ? "#f59e0b" : "none"} color={isFav ? "#f59e0b" : "#94a3b8"} />
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
}
