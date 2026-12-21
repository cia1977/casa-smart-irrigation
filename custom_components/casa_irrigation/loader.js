// Only the sidebar registers the element. HACS may also preload the module.
const tag = "casa-irrigation-panel";
if (!customElements.get(tag)) {
  const stamp = Date.now();
  let timer;
  try {
    const ui = await Promise.race([
      import("/hacsfiles/rain-bird-panel/rain-bird-panel.js?ui=" + stamp),
      new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error("Panel timeout")), 5000);
      }),
    ]);
    if (ui.apiVersion !== 1 || !(ui.Panel?.prototype instanceof HTMLElement)) {
      throw new Error("Incompatible panel");
    }
    if (!customElements.get(tag)) customElements.define(tag, ui.Panel);
  } catch (error) {
    console.info("Rain Bird – beépített felület", error);
    await import("./panel.js?ui=" + stamp);
  } finally {
    clearTimeout(timer);
  }
}
