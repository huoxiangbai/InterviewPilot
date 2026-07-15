"use client";

import { useEffect } from "react";
import { usePathname, useRouter } from "next/navigation";

import { isProductRouteAllowed } from "@/lib/product-surface";

export default function ProductRouteGate({ children }: { children: React.ReactNode }) {
  const pathname = usePathname() ?? "";
  const router = useRouter();
  const allowed = isProductRouteAllowed(pathname);

  useEffect(() => {
    if (!allowed) router.replace("/dashboard?notice=surface-unavailable");
  }, [allowed, router]);

  return allowed ? children : null;
}
