/* Fullscreen viewer shared by the homepage and place photo stacks. */
(function () {
  "use strict";

  window.KidsMapPhotoStackViewer = function (root, urls, alts, onChange, reduce) {
    let dlg = null, img, counter, index = 0;
    function build() {
      dlg = document.createElement("dialog");
      dlg.className = "km-pview";
      dlg.setAttribute("aria-label", root.getAttribute("aria-label") || "");
      dlg.innerHTML =
        '<button type="button" class="km-pview__close km-photo-viewer-control" aria-label="' + (root.dataset.lClose || "Close") + '"><span class="material-symbols-rounded" aria-hidden="true">close</span></button>' +
        (urls.length > 1 ? '<button type="button" class="km-pview__nav km-pview__nav--prev km-photo-viewer-control" aria-label="' + (root.dataset.lPrev || "") + '"><span class="material-symbols-rounded" aria-hidden="true">arrow_back</span></button>' +
        '<button type="button" class="km-pview__nav km-pview__nav--next km-photo-viewer-control" aria-label="' + (root.dataset.lNext || "") + '"><span class="material-symbols-rounded" aria-hidden="true">arrow_forward</span></button>' : "") +
        '<figure class="km-pview__stage"><img class="km-pview__img" alt="" draggable="false"></figure>' +
        (urls.length > 1 ? '<span class="km-pview__count" aria-live="polite"></span>' : "");
      document.body.appendChild(dlg);
      img = dlg.querySelector(".km-pview__img");
      counter = dlg.querySelector(".km-pview__count");
      dlg.querySelector(".km-pview__close").addEventListener("click", function () { dlg.close(); });
      const previous = dlg.querySelector(".km-pview__nav--prev");
      const next = dlg.querySelector(".km-pview__nav--next");
      if (previous) previous.addEventListener("click", function () { show(index - 1, 1); });
      if (next) next.addEventListener("click", function () { show(index + 1, -1); });
      dlg.addEventListener("click", function (e) { if (e.target === dlg) dlg.close(); });
      dlg.addEventListener("keydown", function (e) {
        if (e.key === "ArrowRight") show(index + 1, -1);
        else if (e.key === "ArrowLeft") show(index - 1, 1);
      });
      dlg.addEventListener("close", function () { document.documentElement.classList.remove("km-pview-open"); root.focus({ preventScroll: true }); });
      let sx = null;
      img.addEventListener("pointerdown", function (e) { sx = e.clientX; });
      img.addEventListener("pointerup", function (e) {
        if (sx === null) return;
        const dx = e.clientX - sx; sx = null;
        if (Math.abs(dx) > 50) show(index + (dx < 0 ? 1 : -1), dx < 0 ? -1 : 1);
      });
    }
    function show(i, dir) {
      index = (i + urls.length) % urls.length;
      img.classList.remove("is-in-left", "is-in-right");
      void img.offsetWidth;
      if (dir && !reduce) img.classList.add(dir < 0 ? "is-in-right" : "is-in-left");
      img.src = urls[index];
      img.alt = alts[index] || "";
      if (counter) counter.textContent = (index + 1) + " / " + urls.length;
      const preload = new Image();
      preload.src = urls[(index + 1) % urls.length];
      onChange(index);
    }
    function open(i) {
      if (dlg?.open) return;
      if (!dlg) build();
      show(i, 0);
      document.documentElement.classList.add("km-pview-open");
      if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", "");
    }

    return { open };
  };
})();
