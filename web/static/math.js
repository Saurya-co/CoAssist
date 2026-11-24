/* Typeset equations in chat replies with KaTeX.
 *
 * The server renders every equation into <span class="math-inline"> or
 * <span class="math-block"> holding the raw TeX source.  This script swaps
 * that text for KaTeX output and keeps working while a reply streams in,
 * because the observer below re-runs whenever the DOM changes.
 */
(function () {
  'use strict';

  function renderMath(root) {
    if (!window.katex) return false;
    const nodes = (root || document).querySelectorAll('.math-inline, .math-block');
    let rendered = 0;
    nodes.forEach(function (node) {
      if (node.dataset.mathRendered === '1') return;
      const tex = node.textContent;
      if (!tex || !tex.trim()) return;
      try {
        window.katex.render(tex, node, {
          displayMode: node.classList.contains('math-block'),
          throwOnError: false,
          strict: 'ignore',
          output: 'htmlAndMathml',
        });
        node.dataset.mathRendered = '1';
        rendered += 1;
      } catch (error) {
        console.warn('KaTeX could not render equation', tex, error);
      }
    });
    return rendered > 0;
  }

  window.renderMathInChat = renderMath;

  let queued = false;
  function schedule() {
    if (queued) return;
    queued = true;
    window.requestAnimationFrame(function () {
      queued = false;
      renderMath(document);
    });
  }

  const observer = new MutationObserver(schedule);
  observer.observe(document.documentElement, {
    childList: true,
    subtree: true,
    characterData: true,
  });
  document.addEventListener('DOMContentLoaded', schedule);
  window.addEventListener('load', schedule);
})();
