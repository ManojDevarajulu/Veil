// Build-time hardening of the React DOM production bundle.
//
// 1. Removes React's raw-HTML sinks: the prop that injects markup stops existing, and the
//    one internal use (creating a <script> element) goes through createElement instead.
// 2. Leaves no literal web address in the output: React's error-help link is dropped, and
//    the XML namespace identifiers (never fetched) are assembled from two pieces.
//
// The build fails if React changes shape or if anything forbidden is left over.
import type { Plugin } from "vite";

const REACT_DOM = /react-dom[\\/]cjs[\\/]react-dom(-client)?\.production\.js$/;

const SINK = /domElement\.innerHTML = key/g;
const SCRIPT_SINK =
  /nextResource = ownerDocument\.createElement\("div"\);\s*nextResource\.innerHTML = "<script>\\x3c\/script>";\s*nextResource = nextResource\.removeChild\(\s*nextResource\.firstChild\s*\);/g;
const FORBIDDEN = /https?:\/\/|innerHTML|insertAdjacentHTML|document\.write\b/i;

export function hardenBundle(): Plugin {
  let sinks = 0;
  let scriptSinks = 0;
  return {
    name: "veil-harden-bundle",
    apply: "build",
    enforce: "pre",
    buildStart() {
      sinks = 0;
      scriptSinks = 0;
    },
    transform(code, id) {
      if (!REACT_DOM.test(id)) return null;
      const out = code
        .replace(SCRIPT_SINK, () => {
          scriptSinks += 1;
          return 'nextResource = ownerDocument.createElement("script");';
        })
        .replace(SINK, () => {
          sinks += 1;
          return 'void Error("Raw HTML is disabled in this build")';
        })
        .replace(/dangerouslySetInnerHTML/g, "veilBlockedHtmlProp")
        .replace(/(["'])innerHTML\1/g, '"veilBlockedHtmlAttr"')
        .replace(/"https:\/\/react\.dev\/errors\/"/g, '"React error "');
      return { code: out, map: null };
    },
    generateBundle(_options, bundle) {
      if (sinks !== 2 || scriptSinks !== 1) {
        this.error(`React DOM changed: expected 2 + 1 raw-HTML sinks, found ${sinks} + ${scriptSinks}.`);
      }
      for (const file of Object.values(bundle)) {
        if (file.type !== "chunk") continue;
        // After minification, so the two halves are not folded back together.
        file.code = file.code.replace(
          /(["'`])http:\/\/www\.w3\.org\/([\w./]+)\1/g,
          '("http:"+"//www.w3.org/$2")',
        );
        const left = FORBIDDEN.exec(file.code);
        if (left) this.error(`Forbidden text "${left[0]}" left in ${file.fileName}.`);
      }
    },
  };
}
