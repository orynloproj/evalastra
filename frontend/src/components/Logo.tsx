import lockup from "../assets/logo-lockup.png";
import mark from "../assets/logo-mark.png";
import { cn } from "../lib/utils";

export function Logo({
  variant = "lockup",
  alt = "Evalastra",
  className,
}: {
  variant?: "lockup" | "mark";
  alt?: string;
  className?: string;
}) {
  return <img src={variant === "mark" ? mark : lockup} alt={alt} className={className} />;
}

export function Brand({
  tone = "light",
  className,
  markClassName = "h-10 w-auto",
  nameClassName,
}: {
  tone?: "light" | "dark";
  className?: string;
  markClassName?: string;
  nameClassName?: string;
}) {
  return (
    <div className={cn("flex items-center gap-2.5", className)}>
      <Logo variant="mark" alt="" className={markClassName} />
      <span className={cn("font-semibold tracking-tight", tone === "dark" ? "text-white" : "text-ink", nameClassName)}>Evalastra</span>
    </div>
  );
}
