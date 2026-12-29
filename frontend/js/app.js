import htmx from "htmx.org";
import Alpine from "alpinejs";
import MarkdownIt from "markdown-it";
import DOMPurify from "dompurify";

import { mountFreedumEditor } from "./editor.js";

// HTMX
window.htmx = htmx;

// Alpine.js
window.Alpine = Alpine;

// Markdown renderer
const markdown = new MarkdownIt({
    html: false,
    linkify: true,
    typographer: true,
});

window.FreedumMarkdown = {
    render(source) {
        const rendered = markdown.render(source);

        return DOMPurify.sanitize(rendered, {
            USE_PROFILES: {
                html: true,
            },
        });
    },
};

// Render publication bodies after the DOM is available.
function renderMarkdownContent() {
    document.querySelectorAll("[data-markdown-content]").forEach((element) => {
        if (element.dataset.markdownRendered === "true") {
            return;
        }

        const source = element.textContent ?? "";

        element.innerHTML = window.FreedumMarkdown.render(source);
        element.dataset.markdownRendered = "true";
    });
}

// Initial page integrations.
renderMarkdownContent();
mountWritingEditors();

// Also support content inserted later through HTMX.
document.body.addEventListener("htmx:afterSwap", () => {
    renderMarkdownContent();
    mountWritingEditors();
});

// Also support content inserted later through HTMX.
function mountWritingEditors() {
    document.querySelectorAll("[data-freedum-editor]").forEach((root) => {
        if (root.dataset.editorMounted === "true") {
            return;
        }

        mountFreedumEditor(root);
    });
}

// Start Alpine after registering global integrations.
Alpine.start();
