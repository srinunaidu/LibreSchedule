// SPDX-License-Identifier: Apache-2.0
import { useEffect } from "react";

/**
 * Sets <meta name="robots"> for the current page. Restores the previous value
 * on unmount so public pages revert to the default index,follow.
 */
export function useRobotsMeta(content: "index,follow" | "noindex,nofollow"): void {
  useEffect(() => {
    const meta = upsertRobotsMeta();
    const previous = meta.getAttribute("content");
    meta.setAttribute("content", content);
    return () => {
      if (previous) {
        meta.setAttribute("content", previous);
      } else {
        meta.setAttribute("content", "index,follow");
      }
    };
  }, [content]);
}

function upsertRobotsMeta(): HTMLMetaElement {
  let meta = document.head.querySelector<HTMLMetaElement>('meta[name="robots"]');
  if (!meta) {
    meta = document.createElement("meta");
    meta.name = "robots";
    document.head.appendChild(meta);
  }
  return meta;
}
