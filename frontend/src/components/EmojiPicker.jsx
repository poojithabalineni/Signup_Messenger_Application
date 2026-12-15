import { useMemo, useState } from "react";
import { Search, Smile } from "lucide-react";

const groups = {
  Recent: [],
  Faces: ["😀", "😃", "😄", "😁", "😅", "😂", "🙂", "😉", "🥰", "😍", "🤔", "😎", "😭", "🤗", "😴", "🤩"],
  Hands: ["👋", "🤝", "👏", "🙌", "👍", "👎", "🙏", "💪", "✌️", "🤞", "🫶", "👌"],
  Objects: ["❤️", "✨", "🔥", "💡", "🎉", "🎁", "☕", "🌈", "⭐", "💯", "🎧", "📎"],
};
const emojiSearchTerms = {
  "😀": "grinning smile happy face",
  "😃": "smiley happy face",
  "😄": "smile happy face",
  "😁": "grin happy face",
  "😅": "nervous sweat smile",
  "😂": "laugh tears funny",
  "🙂": "slight smile face",
  "😉": "wink face",
  "🥰": "love hearts face",
  "😍": "heart eyes love",
  "🤔": "thinking question",
  "😎": "cool sunglasses",
  "😭": "cry sad tears",
  "🤗": "hug face",
  "😴": "sleep tired",
  "🤩": "star struck excited",
  "👋": "wave hello hand",
  "🤝": "handshake deal",
  "👏": "clap applause",
  "🙌": "celebrate praise",
  "👍": "thumb up yes",
  "👎": "thumb down no",
  "🙏": "pray thanks please",
  "💪": "strong muscle",
  "✌️": "peace victory",
  "🤞": "fingers crossed luck",
  "🫶": "heart hands love",
  "👌": "okay hand",
  "❤️": "red heart love",
  "✨": "sparkle shine",
  "🔥": "fire hot",
  "💡": "idea light bulb",
  "🎉": "party celebration",
  "🎁": "gift present",
  "☕": "coffee tea",
  "🌈": "rainbow",
  "⭐": "star",
  "💯": "hundred perfect",
  "🎧": "headphones music",
  "📎": "paperclip attachment",
};

export default function EmojiPicker({ onSelect, onClose }) {
  const [category, setCategory] = useState("Recent");
  const [search, setSearch] = useState("");
  const recent = useMemo(() => {
    try {
      return JSON.parse(localStorage.getItem("lan_recent_emojis") || "[]");
    } catch {
      return [];
    }
  }, []);
  const emojis = useMemo(() => {
    const list = category === "Recent" ? recent : groups[category] || [];
    if (!search) return list;
    const query = search.toLowerCase();
    return Object.entries(emojiSearchTerms)
      .filter(([emoji, terms]) => emoji.includes(query) || terms.includes(query))
      .map(([emoji]) => emoji);
  }, [category, recent, search]);

  const choose = (emoji) => {
    const current = recent.filter((item) => item !== emoji);
    localStorage.setItem("lan_recent_emojis", JSON.stringify([emoji, ...current].slice(0, 12)));
    onSelect(emoji);
    onClose();
  };

  return (
    <section className="emoji-picker" aria-label="Emoji picker">
      <label><Search size={15} /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search emoji" aria-label="Search emoji" /></label>
      <div className="emoji-tabs">
        {Object.keys(groups).map((item) => <button type="button" key={item} className={category === item ? "active" : ""} onClick={() => { setCategory(item); setSearch(""); }} title={item}>{item === "Recent" ? <Smile size={16} /> : item[0]}</button>)}
      </div>
      <div className="emoji-grid">{emojis.map((emoji, index) => <button type="button" key={`${emoji}-${index}`} onClick={() => choose(emoji)} aria-label={`Add emoji ${emoji}`}>{emoji}</button>)}</div>
      {emojis.length === 0 && <small className="quiet-empty">{search ? "No emojis found" : "Your recent emojis will appear here"}</small>}
    </section>
  );
}
