// main.jsx — starting point of the React app. It puts <App /> inside <div id="root">.
import { createRoot } from "react-dom/client";
import App from "./App";

createRoot(document.getElementById("root")).render(<App />);
