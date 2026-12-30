// A VIDEO ON THE NOTES PAGE (site/build.py's film): a button that wears our own
// still. A press puts the player from youtube-nocookie.com in its place, so
// nothing of YouTube's is asked for before one; it is no link, because a
// browser may connect to a link's host as the pointer passes over it. One
// plays at a time.
(function () {
  "use strict";
  var open = null;                      // the button whose place the player has

  function shut() {
    if (!open) return;
    open.nextSibling.remove();
    open.hidden = false;
    open = null;
  }

  document.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest("button[data-video]");
    if (!b) return;
    shut();
    var f = document.createElement("iframe");
    f.title = b.dataset.title;
    f.allow = "autoplay; encrypted-media; fullscreen; picture-in-picture";
    f.allowFullscreen = true;
    f.referrerPolicy = "strict-origin-when-cross-origin";    // the player refuses a page with none
    f.src = "https://www.youtube-nocookie.com/embed/" + b.dataset.video +
      "?autoplay=1&playsinline=1&rel=0";
    b.after(f);
    b.hidden = true;
    open = b;
    f.focus();
  });
})();
