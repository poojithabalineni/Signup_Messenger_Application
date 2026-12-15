const reactions = ["❤️", "😂", "👍", "🔥", "😮", "😢", "👏", "😍"];

export default function ReactionPicker({ onSelect }) {
  return (
    <div className="reaction-picker" role="group" aria-label="Choose a reaction">
      {reactions.map((emoji) => (
        <button type="button" key={emoji} onClick={() => onSelect(emoji)} aria-label={`React with ${emoji}`}>
          {emoji}
        </button>
      ))}
    </div>
  );
}
