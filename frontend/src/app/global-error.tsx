"use client";

import { RouteError, type RouteErrorProps } from "@/components/shell/route-error";

import "./globals.css";

// Last resort: the root layout itself crashed. It replaces the whole document, so it brings its own <html> and styles.
export default function GlobalError(props: RouteErrorProps) {
  return (
    <html lang="en">
      <body className="min-h-full bg-background text-foreground antialiased">
        <title>Something went wrong · Voice Agent Platform</title>
        <RouteError {...props} fullScreen />
      </body>
    </html>
  );
}
