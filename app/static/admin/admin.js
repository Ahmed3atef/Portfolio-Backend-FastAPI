// portfolio.admin: small progressive enhancements. Everything works without JS.
(() => {
    "use strict";

    // `grep` box: live-filter table rows
    for (const input of document.querySelectorAll("input[data-filter]")) {
        const body = document.querySelector(input.dataset.filter);
        if (!body) continue;
        input.addEventListener("input", () => {
            const needle = input.value.trim().toLowerCase();
            for (const row of body.rows) {
                row.hidden = needle !== "" && !row.textContent.toLowerCase().includes(needle);
            }
        });
    }

    // "/" focuses the filter, like in many dev tools
    document.addEventListener("keydown", (event) => {
        if (event.key !== "/" || /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName ?? "")) return;
        const filter = document.querySelector("input[data-filter]");
        if (filter) { event.preventDefault(); filter.focus(); }
    });

    // File inputs: show the chosen file name and an image preview
    for (const input of document.querySelectorAll('input[type="file"]')) {
        input.addEventListener("change", () => {
            const file = input.files?.[0];
            const label = document.querySelector(`[data-filename-for="${input.id}"]`);
            if (label) label.textContent = file ? `— ${file.name} (${Math.ceil(file.size / 1024)} KB)` : "";
            const preview = document.querySelector(`img[data-preview-for="${input.id}"]`);
            if (preview && file && file.type.startsWith("image/")) {
                preview.src = URL.createObjectURL(file);
                preview.classList.remove("hidden");
            }
        });
    }
})();
