import React from "react";
import { PlateColor } from "@/types";

export function PlateBadge({
  display,
  color = "white",
}: {
  display: string;
  color?: PlateColor;
}) {
  const isYellow = color === "yellow";
  const isBlue = color === "blue";
  const isRed = color === "red";

  let bgClass = "bg-white text-slate-900 border-slate-300";
  if (isYellow) bgClass = "bg-amber-100 text-amber-950 border-amber-300";
  if (isBlue) bgClass = "bg-blue-100 text-blue-950 border-blue-300";
  if (isRed) bgClass = "bg-red-100 text-red-950 border-red-300";

  return (
    <span
      className={`inline-block font-mono font-black text-xs px-2.5 py-1 rounded-md border-2 tracking-wider shadow-2xs ${bgClass}`}
    >
      {display}
    </span>
  );
}
