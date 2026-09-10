// Local development defaults. The website download embeds its configured origin.
const PLANB_CONFIG = { origins: ["http://127.0.0.1:8321", "http://localhost:8321"],
  defaultServer: "http://127.0.0.1:8321", providerOrigin: "" };
// origin validation
function planbConfiguredServer(value) {
  const url = new URL(value);
  if (!PLANB_CONFIG.origins.includes(url.origin) || url.username || url.password ||
      url.pathname !== "/" || url.search || url.hash) {
    throw new Error("use the waffled website address included in this extension download");
  }
  return url.origin;
}
