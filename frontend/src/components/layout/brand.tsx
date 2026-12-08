import { Leaf } from "lucide-react";

export function BrandMark({ size = 32 }: { size?: number }) {
  return (
    <span
      className="flex shrink-0 items-center justify-center rounded-[10px] bg-forest-700 text-white"
      style={{ width: size, height: size }}
      aria-hidden
    >
      <Leaf className="size-[56%]" />
    </span>
  );
}

export function Brand({ light = false }: { light?: boolean }) {
  return (
    <span className="flex items-center gap-2.5">
      <BrandMark />
      <span className={light ? "text-[17px] font-bold text-white" : "text-[17px] font-bold text-forest-950"}>
        KrishiTech
      </span>
    </span>
  );
}
