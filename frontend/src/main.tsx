import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import StaffApp from "./StaffApp";
import "@fontsource-variable/inter"; // bundled: every PC sees the same font, no external request
import "./theme.css";
import "./styles.css";

const isStaffRoute = () => window.location.hash.startsWith("#/staff");

// Dos portales con sesiones separadas: analistas (por defecto) y staff (#/staff).
function Root() {
  const [staff, setStaff] = useState(isStaffRoute());
  useEffect(() => {
    const onChange = () => setStaff(isStaffRoute());
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return staff ? <StaffApp /> : <App />;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
);
