"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { PRODUCT_MODE } from "@/lib/product-surface";

/**
 * Root page now redirects to /home.
 * Handles backward compatibility for /?session=xxx URLs.
 */
export default function HomePage() {
  const router = useRouter();

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const sessionId = params.get("session");
    const capability = params.get("capability");
    const tools = params.getAll("tool");

    if (PRODUCT_MODE === "interviewpilot") {
      router.replace("/dashboard");
      return;
    }

    let target = sessionId ? `/home/${sessionId}` : "/home";

    const query: string[] = [];
    if (capability) query.push(`capability=${encodeURIComponent(capability)}`);
    tools.forEach((t) => query.push(`tool=${encodeURIComponent(t)}`));
    if (query.length) target += `?${query.join("&")}`;

    router.replace(target);
  }, [router]);

  return null;
}
