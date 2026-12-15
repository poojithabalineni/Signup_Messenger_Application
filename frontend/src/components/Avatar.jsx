import { useEffect, useState } from "react";
import api from "../api";

export default function Avatar({ person, className = "" }) {
  const label = (person?.full_name || person?.username || "?").slice(0, 2).toUpperCase();
  const picture = person?.profile_picture;
  const [imageSource, setImageSource] = useState("");

  useEffect(() => {
    let active = true;
    let objectUrl;
    setImageSource("");
    if (!picture) return undefined;
    if (!picture.startsWith("/api/users/")) {
      setImageSource(picture);
      return undefined;
    }
    const apiPath = picture.slice("/api".length);
    api.get(apiPath, { responseType: "blob" })
      .then(({ data }) => {
        objectUrl = URL.createObjectURL(data);
        if (active) setImageSource(objectUrl);
        else URL.revokeObjectURL(objectUrl);
      })
      .catch(() => {
        if (active) setImageSource("");
      });
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [picture]);

  return (
    <div className={`avatar ${className}`} aria-label={person?.full_name || "User"}>
      {imageSource ? <img src={imageSource} alt="" loading="lazy" /> : label}
    </div>
  );
}
