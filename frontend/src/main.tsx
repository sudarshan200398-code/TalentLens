import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import { ToastProvider } from "./components/Toast";
import { RoleProvider } from "./lib/role";
import "./index.css";

try { if (localStorage.getItem("hr.theme") === "dark") document.documentElement.classList.add("dark"); } catch { /* ignore */ }

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter><RoleProvider><ToastProvider><App /></ToastProvider></RoleProvider></BrowserRouter>
  </React.StrictMode>
);
