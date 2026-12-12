// What the dashboard card uses from Home Assistant's frontend, typed for
// `tsc --noEmit` (tsconfig.json). Dev-only, like the ESLint config: nothing in
// types/ ships, and the card stays plain JavaScript with no build step.
//
// Only the members the card actually sets or reads are declared. A new one the
// card starts using goes here, so the checker keeps telling a typo apart from
// something Home Assistant provides.

export {};

declare global {
  /** Home Assistant's `<ha-map>` (Leaflet underneath). */
  interface HaMapElement extends HTMLElement {
    hass: unknown;
    autoFit: boolean;
    zoom: number;
    themeMode: "auto" | "light" | "dark";
  }

  /** Home Assistant's `<ha-form>`, which draws the card editor. */
  interface HaFormElement extends HTMLElement {
    hass: unknown;
    schema: unknown[];
    data: Record<string, unknown>;
    computeLabel: (schema: { name: string }) => string;
    computeHelper: (schema: { name: string }) => string;
  }

  interface HTMLElementTagNameMap {
    "ha-map": HaMapElement;
    "ha-form": HaFormElement;
  }

  interface Window {
    /** The card picker's list of custom cards. */
    customCards?: Array<{
      type: string;
      name: string;
      description?: string;
      preview?: boolean;
      documentationURL?: string;
    }>;
    /** Home Assistant's loader for its built-in cards. */
    loadCardHelpers(): Promise<{ createCardElement(config: Record<string, unknown>): HTMLElement }>;
  }
}
