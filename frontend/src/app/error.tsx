"use client";

import { RouteError, type RouteErrorProps } from "@/components/shell/route-error";

// A crash while rendering this part of the app shows a way out instead of a blank page.
export default function Error(props: RouteErrorProps) {
  return <RouteError {...props} fullScreen />;
}
