import { StrictMode, Suspense, lazy } from "react";
import { createRoot } from "react-dom/client";
import UwPage from "./uw/UwPage";
import "./styles.css";

// "/" is the UW "Is my bus late?" page; "/map" is the live map, loaded only when opened so
// phones on the UW page don't download MapLibre.
const MapApp = lazy(() => import("./App"));
const onMap = window.location.pathname.replace(/\/+$/, "") === "/map";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {onMap ? (
      <Suspense fallback={<p style={{ padding: 16 }}>Loading map…</p>}>
        <MapApp />
      </Suspense>
    ) : (
      <UwPage />
    )}
  </StrictMode>,
);
