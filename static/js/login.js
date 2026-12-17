/*! SPDX-License-Identifier: AGPL-3.0-or-later | Copyright (C) 2026 門王 (monou.jp) */
document.querySelectorAll("[data-demo-user]").forEach(function (b) {
  b.addEventListener("click", function () {
    document.getElementById("username").value = b.getAttribute("data-demo-user");
    document.getElementById("password").value = b.getAttribute("data-demo-pass");
    document.getElementById("loginForm").requestSubmit ? document.getElementById("loginForm").requestSubmit() : document.getElementById("loginForm").submit();
  });
});
