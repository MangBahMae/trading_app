import { useEffect, useState } from "react";

const dayMs = 86_400_000;
const lastClosedDay = () => new Date(Date.now() - dayMs).toISOString().slice(0, 10);

export function useExpectedDay(live: boolean) {
  const [day, setDay] = useState(lastClosedDay);
  useEffect(() => {
    if (!live) return;
    let timer: number;
    const update = () => {
      setDay(lastClosedDay());
      window.clearTimeout(timer);
      timer = window.setTimeout(update, dayMs - Date.now() % dayMs);
    };
    update();
    document.addEventListener("visibilitychange", update);
    window.addEventListener("focus", update);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", update);
      window.removeEventListener("focus", update);
    };
  }, [live]);
  return day;
}
