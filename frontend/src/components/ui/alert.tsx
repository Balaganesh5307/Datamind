import * as React from "react";

export interface AlertProps extends React.HTMLAttributes<HTMLDivElement> {
  variant?: "default" | "destructive" | "success";
}

const variantClasses: Record<NonNullable<AlertProps["variant"]>, string> = {
  default: "border-slate-200 bg-slate-50 text-slate-900",
  destructive: "border-red-300 bg-red-50 text-red-900",
  success: "border-emerald-300 bg-emerald-50 text-emerald-900",
};

export function Alert({
  className = "",
  variant = "default",
  ...props
}: AlertProps) {
  return (
    <div
      role="alert"
      className={`rounded-md border px-4 py-3 text-sm ${variantClasses[variant]} ${className}`}
      {...props}
    />
  );
}
