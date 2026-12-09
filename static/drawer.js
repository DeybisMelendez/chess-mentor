(function () {
  "use strict";

  var DESKTOP_QUERY = "(min-width: 769px)";

  function ready(fn) {
    if (document.readyState !== "loading") {
      fn();
    } else {
      document.addEventListener("DOMContentLoaded", fn);
    }
  }

  ready(function () {
    var drawer = document.querySelector(".drawer");
    var toggle = document.querySelector(".drawer-toggle");
    var closeBtn = document.querySelector(".drawer__close");
    var backdrop = document.querySelector(".drawer-backdrop");
    var closeIcon = document.querySelector(".drawer__close-icon--close");
    var collapseIcon = document.querySelector(".drawer__close-icon--collapse");

    if (!drawer || !toggle) {
      return;
    }

    var desktop = window.matchMedia(DESKTOP_QUERY);

    function isDesktop() {
      return desktop.matches;
    }

    /* En desktop el boton colapsa el drawer, en movil lo cierra.
       El JS es la unica fuente de verdad: el icono visible se ajusta aqui
       para que nunca se contradiga con el comportamiento. */
    function syncCloseButton() {
      var collapsed = document.body.classList.contains("drawer-collapsed");

      if (isDesktop()) {
        if (closeIcon) closeIcon.hidden = true;
        if (collapseIcon) collapseIcon.hidden = false;
        if (closeBtn) {
          closeBtn.setAttribute(
            "aria-label",
            collapsed ? "Expandir menú" : "Colapsar menú",
          );
        }
      } else {
        if (closeIcon) closeIcon.hidden = false;
        if (collapseIcon) collapseIcon.hidden = true;
        if (closeBtn) {
          closeBtn.setAttribute("aria-label", "Cerrar menú");
        }
      }
    }

    function openDrawer() {
      drawer.classList.add("is-open");
      if (backdrop) backdrop.classList.add("is-open");
      document.body.classList.add("drawer-open");
      toggle.setAttribute("aria-expanded", "true");
    }

    function closeDrawer() {
      drawer.classList.remove("is-open");
      if (backdrop) backdrop.classList.remove("is-open");
      document.body.classList.remove("drawer-open");
      toggle.setAttribute("aria-expanded", "false");
    }

    /* En desktop el drawer siempre esta visible, asi que "cerrar" no
       significa ocultarlo sino colapsarlo a un rail angosto. */
    function toggleCollapsed() {
      document.body.classList.toggle("drawer-collapsed");
      drawer.setAttribute(
        "aria-expanded",
        document.body.classList.contains("drawer-collapsed") ? "false" : "true",
      );
      syncCloseButton();
    }

    toggle.addEventListener("click", function () {
      if (drawer.classList.contains("is-open")) {
        closeDrawer();
      } else {
        openDrawer();
      }
    });

    if (closeBtn) {
      closeBtn.addEventListener("click", function () {
        // Se reevalua el breakpoint al hacer clic por si matchMedia no
        // notificó el cambio (por ejemplo al redimensionar la ventana).
        if (window.matchMedia(DESKTOP_QUERY).matches) {
          toggleCollapsed();
        } else {
          closeDrawer();
          syncCloseButton();
        }
      });
    }

    if (backdrop) {
      backdrop.addEventListener("click", closeDrawer);
    }

    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && drawer.classList.contains("is-open")) {
        closeDrawer();
      }
    });

    /* Al cambiar de movil a escritorio (o al revés) se resetea el estado
       para no dejar el drawer en una posicion incoherente. */
    function handleBreakpointChange(e) {
      if (e.matches) {
        // Pasamos a escritorio: el drawer es fijo y no necesita overlay
        drawer.classList.remove("is-open");
        if (backdrop) backdrop.classList.remove("is-open");
        document.body.classList.remove("drawer-open");
        toggle.setAttribute("aria-expanded", "false");
      } else {
        // Pasamos a movil: si estaba colapsado, se expande
        document.body.classList.remove("drawer-collapsed");
      }
      syncCloseButton();
    }

    if (typeof desktop.addEventListener === "function") {
      desktop.addEventListener("change", handleBreakpointChange);
    } else if (typeof desktop.addListener === "function") {
      desktop.addListener(handleBreakpointChange);
    }

    // Close drawer on mobile when navigating
    var navLinks = drawer.querySelectorAll("a");
    navLinks.forEach(function (link) {
      link.addEventListener("click", function () {
        if (!isDesktop()) {
          closeDrawer();
        }
      });
    });

    syncCloseButton();
  });
})();
