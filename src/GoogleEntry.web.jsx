import React, { useEffect, useRef, useState } from "react";
import { loadGoogle } from "./platform.web";

export function GoogleEntry({ clientId, onCredential, busy, children }) {
  const target = useRef(null);
  const callback = useRef(null);
  callback.current = busy ? null : onCredential;
  const [available, setAvailable] = useState(false);
  useEffect(() => {
    let mounted = true;
    if (!clientId) return;
    const host = target.current;
    loadGoogle().then(() => {
      if (!mounted || !host) return;
      const service = window.google.accounts.id;
      service.initialize({ client_id: clientId, callback: ({credential}) => {
        if (mounted && credential) callback.current?.(credential);
      }});
      service.renderButton(host, {
        theme: "outline", size: "large", type: "standard", shape: "rectangular", text: "continue_with",
        width: Math.max(200, Math.min(400, Math.floor(host.getBoundingClientRect().width))),
      });
      setAvailable(true);
    }).catch(() => { if (mounted) setAvailable(false); });
    return () => { mounted = false; host?.replaceChildren(); };
  }, [clientId]);
  return (
    <div style={{ position: "relative", minHeight: 44, width: "100%" }}>
      <div ref={target} aria-hidden={!available} inert={!available || busy}
        style={{ width: "100%", visibility: available ? "visible" : "hidden",
          position: available ? "relative" : "absolute", opacity: busy ? 0.55 : 1 }} />
      {!available && children}
    </div>
  );
}
